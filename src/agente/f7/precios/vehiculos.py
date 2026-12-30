"""Buscador de vehículos de buscar_precio, tolerante a cómo escribe la gente por WhatsApp.

Cambio pedido por Mateo el 16/11/2026. El buscador que venía de n8n solo
encontraba el vehículo si el cliente escribía las palabras juntas y en el
mismo orden que en la planilla. Por eso «Corolla XLI» no encontraba la fila
«COROLLA RESPALDO T.DIVIDIDOS-  XLI 2017».

Cómo decide, en tres pasos:

1. Limpia igual el texto del cliente y cada rótulo de la planilla: minúsculas,
   sin tildes ni signos, letras dobles colapsadas (CAMRRY = camry), letras
   separadas de números (rav4 = RAV 4), sin años, sin fechas (8-2026+) y sin
   cilindradas (1.6). Aparta el relleno de WhatsApp, las notas de la planilla
   (respaldo, cabezal, cabina…) y las versiones (XEI, GNC…), que no definen el
   modelo pero sirven para desempatar.
2. Compara palabra por palabra. Acepta errores de tipeo en palabras largas,
   palabras pegadas o separadas (ecosport = ECO SPORT) y otro orden. Los
   números se comparan exactos: 208 no es 2008.
3. Decide:
   - candidatas: el modelo está claro. Puede haber varias filas del mismo
     modelo; el resto del motor pregunta cuál o filtra por año.
   - opciones: hay dos o más posibilidades reales (gol saveiro, una variante
     que la planilla no trae). Se le ofrecen al cliente.
   - confusion: la marca no cierra con el modelo (Toyota Raptor), está muy mal
     escrito (delta por Celta) o no es un vehículo (asdasd). Se le pide de nuevo.
   - no_encontrado: es un vehículo (nombró la marca o un modelo con números)
     que no está en la lista. Se lo invita al taller a tomar las medidas.

Regla de oro: nunca elegir otro vehículo. Ante la duda, se pregunta.

Corrección del 20/11/2026 (campaña de pruebas). Cabina simple y doble cabina son
vehículos distintos:
- si el cliente nombró una cabina, la fila de la otra no sirve (Saveiro cabina
  simple no es Saveiro DOBLE CABINA). Si el modelo está pero no con esa cabina,
  es no_encontrado;
- si no nombró ninguna, una fila que es de una sola cabina no se elige sola: va
  como opciones, junto con las demás variantes del modelo (Saveiro cross).
"""

from __future__ import annotations

import math
import os
import re
import unicodedata
from functools import lru_cache

from .motor import MARCAS, modelo_legible, palabras, separar_marca

# Lo que le dice el agente al cliente (textos de Mateo, 16/11/2026; van tal cual).
# confusion: la marca no cierra con el modelo, está muy mal escrito o no es un vehículo.
TEXTO_CONFUSION = ("Creo que tuviste una confusion, repetime tu modelo de vehiculo asi veo si contamos "
                   "con las medidas")
# no_encontrado: un vehículo de verdad que no está en la lista (fundas y tipo tapizado).
TEXTO_SIN_MEDIDAS = ("No contamos con las medidas de tu vehiculo, te invito a pasar por nuestro taller en "
                     "CABA para tomarlas y asi poder confeccionar las fundas")

# -- Vocabulario ---------------------------------------------------------------

# Palabras de WhatsApp que no nombran el vehículo.
RELLENO = {
    "tengo", "tiene", "es", "un", "una", "el", "la", "los", "las", "lo", "mi", "mis", "su", "de", "del",
    "para", "por", "auto", "autos", "coche", "carro", "camioneta", "camionetas", "vehiculo", "vehiculos",
    "modelo", "mod", "version", "ano", "anio", "anos", "fundas", "funda", "precio", "precios", "cuanto",
    "sale", "salen", "quiero", "queria", "necesito", "seria", "que", "q", "con", "y", "a", "al", "en",
    "hola", "buenas", "buen", "dia", "tardes", "porfa", "gracias", "marca", "tipo", "soy", "tenemos",
    "nuestro", "nuestra", "usado", "the", "o", "me", "te", "se", "si", "no", "era",
}

# Notas de configuración que la planilla agrega al nombre del vehículo.
NOTAS = {
    "respaldo", "respaldos", "entero", "enteros", "divididos", "dividido", "dividida", "divididas",
    "cabezal", "cabezales", "incorp", "incorporado", "incorporados", "con", "sin", "apoya", "apoyabrazos",
    "brazos", "brazo", "delantero", "delanteros", "delantera", "delanteras", "trasero", "traseros", "como",
    "butaca", "butacas", "butacon", "plazas", "plaza", "asientos", "asiento", "hasta", "y", "demas", "de",
    "la", "el", "los", "las", "del", "camion", "cabina", "doble", "simple", "nuevo", "nueva", "viejo", "vieja",
    "gen", "generacion", "truck", "van", "puertas", "puerta", "prtas", "ptas", "filas", "fila", "4x4", "4x2",
    "alternativa", "alternativas", "alternat", "otros", "otras", "todos", "todas", "nuevas", "solo",
    "habitaculo", "combo", "generation", "th", "desde", "enero", "febrero", "marzo", "abril", "mayo", "junio", "julio",
    "agosto", "septiembre", "setiembre", "octubre", "noviembre", "diciembre",
}

# Versiones, motor y equipamiento: el cliente las agrega y la planilla casi nunca las trae.
VERSIONES = {
    "xli", "xei", "seg", "gli", "glx", "gl", "gls", "gti", "gt", "gts", "se", "le", "lx", "ex", "exl", "lt",
    "ltz", "ls", "xl", "xls", "xlt", "srv", "srx", "limited", "highline", "comfortline", "confortline",
    "trendline", "titanium", "sel", "full", "pack", "plus", "active", "zetec", "feel", "tendance", "allure",
    "griffe", "intens", "dynamique", "privilege", "expression", "authentique", "confort", "life", "pure",
    "style", "drive", "precision", "attractive", "atractive", "essence", "sporting", "trekking", "freedom",
    "volcano", "ranch", "endurance", "working", "dx", "sx", "base", "premier", "platinum", "diesel", "nafta",
    "gnc", "turbo", "tdi", "tsi", "hdi", "cvt", "automatico", "automatica", "aut", "manual", "awd", "16v",
    "8v", "v6", "v8", "mt", "at", "cd", "cs", "lts", "sedan", "hatch", "hatchback", "rs", "ss", "zen",
    "intense", "iconic", "evolution", "outsider", "techno", "luxury", "comfort", "premium", "elite", "fire",
}

# Marcas y formas de escribirlas que no están en motor.MARCAS (que no se toca:
# también la usa la lectura de la planilla).
MARCAS_EXTRA = {
    "chevy": "chevrolet", "chev": "chevrolet", "volks": "volkswagen", "wolkswagen": "volkswagen",
    "volkswagem": "volkswagen", "wv": "volkswagen", "mb": "mercedes", "merce": "mercedes", "benz": "mercedes",
    "mercedesbenz": "mercedes", "reno": "renault", "renol": "renault", "renaul": "renault",
    "peugot": "peugeot", "pegeot": "peugeot", "citroem": "citroen", "hiundai": "hyundai",
    "hundai": "hyundai", "nisan": "nissan", "toyta": "toyota", "mitsubichi": "mitsubishi", "susuki": "suzuki",
    "jepp": "jeep", "jep": "jeep", "landrover": "land rover", "alfa": "alfa romeo", "alfaromeo": "alfa romeo",
    "ssang yong": "ssangyong", "byd": "byd", "gwm": "gwm", "great wall": "gwm", "haval": "haval",
    "jac": "jac", "jmc": "jmc", "baic": "baic", "dfsk": "dfsk", "mg": "mg", "ds": "ds", "geely": "geely",
    "foton": "foton", "lifan": "lifan", "changan": "changan", "dongfeng": "dongfeng", "jetour": "jetour",
    "omoda": "omoda", "volvo": "volvo", "porsche": "porsche", "lexus": "lexus", "mazda": "mazda",
    "isuzu": "isuzu", "seat": "seat", "skoda": "skoda", "opel": "opel", "smart": "smart", "tesla": "tesla",
    "ferrari": "ferrari", "lamborghini": "lamborghini", "maserati": "maserati", "jaguar": "jaguar",
    "infiniti": "infiniti", "acura": "acura", "cadillac": "cadillac", "lincoln": "lincoln", "gmc": "gmc",
    "hummer": "hummer", "saab": "saab", "daihatsu": "daihatsu", "daewoo": "daewoo", "chrysler": "chrysler",
    "scania": "scania", "agrale": "agrale", "jaecoo": "jaecoo", "kaiyi": "kaiyi", "lancia": "lancia",
    "rover": "rover", "pontiac": "pontiac", "plymouth": "plymouth", "proton": "proton", "tata": "tata",
    "mahindra": "mahindra", "ssangyong": "ssangyong", "kia": "kia", "audi": "audi", "bmw": "bmw",
}

# Palabra que, junto a ese modelo, nombra otro vehículo (Corolla Cross, C3 Aircross).
# «Toyota SW4-Innova 1ra y 2da fila (2016 en adelante)»: es la fila de la SW4. Estas palabras no son
# algo que el cliente no haya dicho: el otro vehículo que comparte la fila y la nota de los años.
_NO_AGREGA = {"innova", "adelante"}
_OTRO_VEHICULO = {"cross": {"corolla"}, "aircross": {"c3", "c4"}}

_PRIMER_ANO, _ULTIMO_ANO = 1950, 2035
_MINIMO = 0.78  # parecido mínimo para considerar que dos palabras son la misma
_RX_NUMERO = re.compile(r"\d")
_RX_PARTES = re.compile(r"[a-z]+|\d+")
_RX_MILES = re.compile(r"\b(\d{1,3})\.(\d{3})\b")                              # 1.500 = 1500
_RX_T_PUNTO = re.compile(r"\bt\s*\.\s*(?=entero|dividid)")                     # T.ENTERO, T.DIVIDIDOS
# Mes y año pegados (8-2026, 10/2025). Con espacios no: «RAV 4 - 2015» es el RAV 4.
_RX_FECHA = re.compile(r"\b\d{1,2}[-/](?:19|20)\d{2}\b")
_RX_CILINDRADA = re.compile(r"\b\d[.,]\d{1,2}[a-z]*\b")                        # 1.6, 2,0, 1.5x, 2.0tsi
_RX_TRACCION = re.compile(r"\b(\d)\s*x\s*(\d)\b")                              # 4 x 4 = 4x4
_RX_CANTIDADES = re.compile(r"\b\d+\s*(?:puertas|prtas|ptas|plazas|asientos|butacas|filas)\b")
_ESTILO_PRODUCTO = {"de", "del", "la", "el", "los", "las", "para", "y", "con", "a", "en"}


# -- Palabras ------------------------------------------------------------------


def _sin_tildes(texto: str) -> str:
    return "".join(c for c in unicodedata.normalize("NFD", texto) if unicodedata.category(c) != "Mn").lower()


def _partir(palabra: str) -> list[str]:
    """Separa letras de números, salvo las siglas cortas pegadas a un número.

    bj40, hb20, sw4, rav4, i10 y 500x quedan juntas (son el nombre). corolla2018 y
    gol2010 se separan (es el año). 4x4 queda igual.
    """
    if re.fullmatch(r"\dx\d", palabra):
        return [palabra]
    partes = _RX_PARTES.findall(palabra)
    if len(partes) == 2:
        a, b = partes
        if a.isalpha() and b.isdigit() and len(a) <= 3 and not _es_ano(b):
            return [palabra]
        if a.isdigit() and b.isalpha() and len(b) == 1:
            return [palabra]
    return partes


def tokens(texto) -> list[str]:
    """Las palabras de un texto, limpias y comparables.

    Sin tildes ni signos; sin fechas (8-2026), cilindradas (1.6) ni cantidades
    de puertas o plazas; «4 x 4» queda «4x4»; letras separadas de números
    (rav4 = rav 4) salvo una letra sola seguida de número, que queda junta
    (c3, s10, i10, l200), así «C-3», «c 3» y «C3» son lo mismo.
    """
    t = _sin_tildes(str(texto or ""))
    t = _RX_MILES.sub(r"\1\2", t)
    t = _RX_T_PUNTO.sub(" ", t)
    t = _RX_FECHA.sub(" ", t)
    t = _RX_CILINDRADA.sub(" ", t)
    t = _RX_TRACCION.sub(r"\1x\2", t)
    t = _RX_CANTIDADES.sub(" ", t)
    t = palabras(t)
    partes: list[str] = []
    for palabra in t.split():
        partes.extend(_partir(palabra))
    juntas: list[str] = []
    for parte in partes:
        if juntas and len(juntas[-1]) == 1 and juntas[-1].isalpha() and parte.isdigit():
            juntas[-1] += parte
        else:
            juntas.append(parte)
    return juntas


def _colapsar(token: str) -> str:
    """Letras repetidas seguidas cuentan una vez: camrry = camry, corolla = corola."""
    return re.sub(r"([a-z])\1+", r"\1", token)


def _fonetica(token: str) -> str:
    """Cómo suena en castellano rioplatense: b/v, s/z/c, ll/y, k/c/q, h muda."""
    t = _colapsar(token)
    t = t.replace("ph", "f").replace("qu", "k").replace("ch", "#")
    t = re.sub(r"c(?=[ei])", "s", t)
    t = t.replace("c", "k").replace("z", "s").replace("v", "b").replace("w", "b").replace("y", "i")
    t = t.replace("x", "ks").replace("h", "").replace("#", "ch")
    return _colapsar(t)


def _distancia(a: str, b: str, tope: int) -> int:
    """Damerau-Levenshtein (con letras dadas vuelta). Devuelve tope + 1 si se pasa."""
    if abs(len(a) - len(b)) > tope:
        return tope + 1
    previa2: list[int] | None = None
    previa = list(range(len(b) + 1))
    for i in range(1, len(a) + 1):
        actual = [i] + [0] * len(b)
        for j in range(1, len(b) + 1):
            costo = 0 if a[i - 1] == b[j - 1] else 1
            actual[j] = min(previa[j] + 1, actual[j - 1] + 1, previa[j - 1] + costo)
            if previa2 is not None and j > 1 and a[i - 1] == b[j - 2] and a[i - 2] == b[j - 1]:
                actual[j] = min(actual[j], previa2[j - 2] + 1)
        if min(actual) > tope:
            return tope + 1
        previa2, previa = previa, actual
    return min(previa[len(b)], tope + 1)


@lru_cache(maxsize=200_000)
def parecido(a: str, b: str) -> float:
    """Qué tan parecidas son dos palabras (0 = nada, 1 = iguales)."""
    if a == b:
        return 1.0
    if _RX_NUMERO.search(a) or _RX_NUMERO.search(b):
        # Los números nombran el modelo: exactos. Las letras pegadas pueden sonar
        # igual (rav4 = RAB 4 de la planilla).
        pa, pb = _RX_PARTES.findall(a), _RX_PARTES.findall(b)
        if len(pa) == len(pb) and all(
                x == y if x.isdigit() or y.isdigit() else _fonetica(x) == _fonetica(y) for x, y in zip(pa, pb)):
            return 0.93
        return 0.0
    ca, cb = _colapsar(a), _colapsar(b)
    corto = min(len(ca), len(cb))
    if corto <= 2:
        return 0.0  # ka, up, gt: solo iguales
    if ca == cb:
        return 0.97
    for x, y in ((ca, cb), (cb, ca)):
        if x.startswith("es") and len(x) >= 5 and x[1:] == y:
            return 0.95  # esprinter = sprinter, estrada = strada
    fa, fb = _fonetica(a), _fonetica(b)
    if fa == fb:
        return 0.93
    if corto >= 4 and (ca + "s" == cb or cb + "s" == ca):
        return 0.9  # plural: argo = argos
    if corto <= 4:
        # Palabras cortas: dos letras dadas vuelta (hvr = hrv) valen. Una letra cambiada
        # (clia / clio) solo para ofrecerla como opción. gol no es golf: no se agregan letras.
        if len(ca) == len(cb) and _distancia(ca, cb, 1) == 1:
            return 0.85 if sorted(ca) == sorted(cb) else (0.79 if corto == 4 else 0.0)
        return 0.0
    tope = 2 if corto >= 7 else 1
    d = _distancia(ca, cb, tope)
    if d <= tope:
        return 0.88 if d == 1 else 0.78
    # Dos errores en una palabra mediana, si suena casi igual (hylus = hilux).
    if min(len(fa), len(fb)) >= 4 and _distancia(fa, fb, 1) <= 1:
        return 0.8
    return 0.0


def _seguro(a: str, b: str, p: float) -> bool:
    """Un parecido es seguro si es casi igual, o si no cambia cómo empieza la palabra.

    «delta» y «celta» se parecen, pero son otro auto: eso se pregunta.
    """
    if p >= 0.93:
        return True
    if p < 0.8:
        return False  # dos errores, o una letra cambiada en una palabra corta: se pregunta
    return _colapsar(a)[:1] == _colapsar(b)[:1] or _fonetica(a)[:1] == _fonetica(b)[:1]


# -- Marcas --------------------------------------------------------------------

_ALIAS_MARCAS = {**{palabras(k): v for k, v in MARCAS.items()}, **MARCAS_EXTRA}
_UNA_PALABRA = {k: v for k, v in _ALIAS_MARCAS.items() if " " not in k}
_VARIAS = {k: v for k, v in _ALIAS_MARCAS.items() if " " in k}


def _marca_de(token: str, siguiente: str | None = None) -> str | None:
    """Si la palabra es una marca (también mal escrita). Las cortas (ds, mg, ram) solo
    si no van pegadas a un número: «ds3» es un modelo."""
    if token in _UNA_PALABRA:
        if len(token) <= 3 and siguiente is not None and siguiente.isdigit():
            return None
        return _UNA_PALABRA[token]
    if len(token) >= 5 and not _RX_NUMERO.search(token):
        for alias, marca in _UNA_PALABRA.items():
            if len(alias) >= 5 and _distancia(token, alias, 1) <= 1:
                return marca
    return None


def _marca_al_principio(lista: list[str]) -> tuple[str | None, list[str]]:
    """La marca escrita al principio de un rótulo de la planilla (BYD Shark, PEUGUEOT 2008)."""
    if len(lista) >= 2:
        doble = f"{lista[0]} {lista[1]}"
        for alias, marca in _VARIAS.items():
            if doble == alias or _distancia(doble, alias, 1) <= 1:
                return marca, lista[2:]
    if lista:
        marca = _marca_de(lista[0], lista[1] if len(lista) > 1 else None)
        if marca and len(lista) > 1:
            return marca, lista[1:]
    return None, lista


def separar_marca_consulta(lista: list[str]) -> tuple[str | None, list[str]]:
    """Encuentra la marca en cualquier lugar del texto del cliente (también mal escrita o partida)."""
    for i in range(len(lista) - 1):
        doble = f"{lista[i]} {lista[i + 1]}"
        for alias, marca in _VARIAS.items():
            if doble == alias or _distancia(doble, alias, 1) <= 1:
                return marca, lista[:i] + lista[i + 2:]
        junta = lista[i] + lista[i + 1]
        if junta in _UNA_PALABRA and len(junta) >= 5:
            return _UNA_PALABRA[junta], lista[:i] + lista[i + 2:]
    for i, token in enumerate(lista):
        marca = _marca_de(token, lista[i + 1] if i + 1 < len(lista) else None)
        if marca:
            return marca, lista[:i] + lista[i + 1:]
    return None, lista


# -- La planilla ----------------------------------------------------------------


def _es_ano(token: str) -> bool:
    return token.isdigit() and len(token) == 4 and _PRIMER_ANO <= int(token) <= _ULTIMO_ANO


# Corrección del 20/11 (campaña de pruebas). Cabina simple y doble cabina son vehículos
# distintos: la fila de una no sirve para la otra. Y si el cliente no nombró la cabina, una
# fila que es de una sola cabina no es «la de siempre»: no se elige sola.


_CABINA = {"cabina", "cabinas", "cab"}


def _cabinas(lista: list[str]) -> frozenset[str]:
    """Las cabinas que nombra un texto ya separado en palabras: simple, doble, las dos o ninguna."""
    if not any(t in _CABINA for t in lista):
        return frozenset()
    return frozenset(t for t in ("simple", "doble") if t in lista)


def misma_cabina(rotulo, detalle) -> bool:
    """¿El detalle solo nombra una cabina y la fila es de esa cabina?

    Sirve para la configuración de alfombra: «cabina doble» coincide con una fila que dice
    «DOBLE CABINA», aunque no esté escrita en el mismo orden.
    """
    dicho = tokens(detalle)
    return bool(_cabinas(dicho)) and all(t in _CABINA or t in ("simple", "doble") for t in dicho) and (
        _cabinas(dicho) <= _cabinas(tokens(rotulo)))


def _cabinas_del_cliente(modelo, detalle=None) -> frozenset[str]:
    """La cabina que nombró el cliente junto al vehículo o en la configuración.

    Junto al vehículo alcanza con «simple» o «doble» (hilux doble), salvo que hable de la
    tracción. En la configuración tiene que decir «cabina»: ahí «doble» puede ser otra cosa.
    """
    lista = tokens(modelo)
    sueltas = frozenset() if "traccion" in lista else frozenset(t for t in ("simple", "doble") if t in lista)
    return (_cabinas(lista) or sueltas) | _cabinas(tokens(detalle))


def solo_cabina(detalle) -> bool:
    """¿El detalle no dice otra cosa que la cabina? («cabina doble», «doble cabina»)."""
    dicho = tokens(detalle)
    return bool(_cabinas(dicho)) and all(t in _CABINA or t in ("simple", "doble") for t in dicho)


def cabinas_nombradas(texto) -> frozenset[str]:
    """Las cabinas que nombra un texto: simple, doble, las dos o ninguna."""
    return _cabinas(tokens(texto))


def cabina_dicha(texto) -> str | None:
    """«simple» o «doble» si el texto nombra una sola cabina; None si no nombra ninguna o nombra las dos."""
    dichas = _cabinas(tokens(texto))
    return next(iter(dichas)) if len(dichas) == 1 else None


def cabina_sin_nombrar(rotulo, modelo=None, detalle=None) -> bool:
    """¿La fila es de una sola cabina (simple o doble) y el cliente no la nombró?

    `modelo` y `detalle` son el vehículo y la configuración que llegaron en la consulta.
    """
    de_la_fila = _cabinas(tokens(rotulo))
    return len(de_la_fila) == 1 and not de_la_fila & _cabinas_del_cliente(modelo, detalle)


@lru_cache(maxsize=8192)
def _fila(rotulo: str, marca_seccion: str | None, con_marcas: bool) -> dict:
    """Lo que importa de una fila para buscar: marca, palabras del modelo y el resto."""
    todas = tokens(rotulo)
    marca = None
    if con_marcas:
        marca, todas = _marca_al_principio(todas)
        while marca and len(todas) > 1 and _marca_de(todas[0], todas[1]) == marca:
            # 17/12: la marca escrita dos veces («Volkswagen Volkswagen Vento MK6 2011 -18»).
            todas = todas[1:]
        marca = marca or separar_marca(rotulo)["marca"] or marca_seccion
    modelo, extras = [], []
    for t in todas:
        if con_marcas and (t in NOTAS or t in VERSIONES):
            extras.append(t)
        elif not con_marcas and t in _ESTILO_PRODUCTO:
            continue
        else:
            modelo.append(t)
    # Los años no nombran el modelo, salvo un número al principio del nombre
    # («2008», «Peugeot 2008 (Hasta Junio 2024)», «2008/3008»): ese es el modelo.
    modelo = [t for i, t in enumerate(modelo) if not _es_ano(t) or (i == 0 and todas and todas[0] == t)]
    if not modelo:
        # Una fila que solo tiene palabras «de versión» (ADVENTURE, SR): esas la nombran.
        modelo = [t for t in extras if t not in NOTAS] or list(extras)
        extras = [t for t in extras if t not in modelo]
    return {"marca": marca, "modelo": modelo, "extras": extras, "cabinas": _cabinas(tokens(rotulo))}


# Palabras de la fila que solo acompañan a los años: no cuentan como «algo que el cliente no dijo».
_NOTAS_DE_ANIOS = frozenset({
    "hasta", "desde", "actual", "adelante", "en", "y", "de", "del", "al", "enero", "febrero", "marzo", "abril", "mayo",
    "junio", "julio", "agosto", "septiembre", "setiembre", "octubre", "noviembre", "diciembre",
})


def sobrantes(modelo, rotulo, marca_seccion=None, detalle=None, neutras=frozenset()) -> int:
    """Cuántas palabras de la fila no dijo el cliente, del modelo o de la versión. 0: la nombró tal cual.

    Pedido de Mateo (1/12, conversación 14): entre variantes que el año no distingue («208» y
    «208 GT») se cotiza la que el cliente nombró, sin ofrecerle la lista. `neutras` son palabras
    que para ese producto no distinguen nada (en alfombra, «habitáculo»).
    """
    info = _fila(str(rotulo or ""), marca_seccion, True)
    _, consulta, extras = _limpiar_consulta(str(modelo or ""), True)
    dichas = set(extras) | set(tokens(detalle))
    explicadas = _alinear(consulta, info["modelo"])[1] if consulta and info["modelo"] else set()
    resto = [t for j, t in enumerate(info["modelo"]) if j not in explicadas]
    resto += [t for t in info["extras"] if t not in dichas]
    return sum(1 for t in resto if t not in neutras and t not in _NOTAS_DE_ANIOS)


def palabras_explicadas(modelo, rotulo, marca_seccion=None) -> frozenset[int]:
    """Qué palabras de lo que dijo el cliente explica la fila (por posición).

    Dos filas son variantes del mismo modelo si explican las mismas: «208» y «208 GT» explican
    «208». «Corolla G12» y «T-Cross» no lo son para «Corolla Cross»: cada una explica una palabra
    distinta, son dos vehículos.
    """
    info = _fila(str(rotulo or ""), marca_seccion, True)
    _, consulta, _ = _limpiar_consulta(str(modelo or ""), True)
    if not consulta or not info["modelo"]:
        return frozenset()
    # Un número que puede ser el año («compass 16», «eco sport 05») no nombra el modelo.
    hay_otras = len(consulta) > 1
    return frozenset(i for i in _alinear(consulta, info["modelo"])[0] if not _puede_ser_ano(consulta[i], hay_otras))


def nombra_la_cabeza(modelo, rotulo, marca_seccion=None) -> bool:
    """¿Lo que dijo el cliente explica la primera palabra del nombre de la fila?

    «Raptor» nombra «Ford Raptor 2023+», pero no «Ford F-150 Raptor 2020 +»: ese es otro vehículo.
    """
    info = _fila(str(rotulo or ""), marca_seccion, True)
    _, consulta, _ = _limpiar_consulta(str(modelo or ""), True)
    if not consulta or not info["modelo"]:
        return True
    return 0 in _alinear(consulta, info["modelo"])[1]


def agrega_al_nombre(modelo, rotulo, marca_seccion=None) -> bool:
    """¿La fila trae en el nombre algo que el cliente no escribió tal cual? («GOL TREND» para «gol»).

    A diferencia de `sobrantes`, no perdona los parecidos: «SURAN» para «sharan» también cuenta. Es
    la señal de que la fila puede ser de otro vehículo (ver `del_mismo_vehiculo` en motor.py).
    """
    info = _fila(str(rotulo or ""), marca_seccion, True)
    dichas = {unida for unida, _ in _unidades(tokens(modelo))}
    escritas = {j for unida, idx in _unidades(info["modelo"]) if unida in dichas for j in idx}
    return len(escritas) < len(info["modelo"])


def _unidades(lista: list[str]) -> list[tuple[str, tuple[int, ...]]]:
    """Cada palabra sola y las uniones de 2 y 3 seguidas (t cross = tcross, eco sport = ecosport).

    Una unión tiene que tener letras: «1 8» no es «18».
    """
    salida = [(t, (i,)) for i, t in enumerate(lista)]
    for largo in (2, 3):
        for i in range(len(lista) - largo + 1):
            partes = lista[i:i + largo]
            unida = "".join(partes)
            # «t cross», «x terra», «cr v» se unen; «clase c» no: esa letra final es la clase.
            letra_final = len(partes[-1]) == 1 and partes[-1].isalpha()
            if not unida.isdigit() and not (letra_final and len(partes[-2]) > 3):
                salida.append((unida, tuple(range(i, i + largo))))
    return salida


def _alinear(consulta: list[str], fila: list[str]) -> tuple[dict[int, tuple[float, bool]], set[int]]:
    """Empareja palabras de la consulta con palabras de la fila, sin repetir ninguna.

    Devuelve, por cada palabra de la consulta encontrada, (parecido, seguro), y qué
    palabras de la fila quedaron explicadas.
    """
    pares = []
    for uq, iq in _unidades(consulta):
        for uf, jf in _unidades(fila):
            if len(iq) > 1 and len(jf) > 1:
                continue
            p = parecido(uq, uf)
            if p >= _MINIMO:
                pares.append((p, len(iq) + len(jf), iq, jf, _seguro(uq, uf, p)))
    pares.sort(key=lambda x: (-x[0], -x[1]))
    usadas_q: dict[int, tuple[float, bool]] = {}
    usadas_f: set[int] = set()
    for p, _, iq, jf, seguro in pares:
        if any(i in usadas_q for i in iq) or any(j in usadas_f for j in jf):
            continue
        for i in iq:
            usadas_q[i] = (p, seguro)
        usadas_f.update(jf)
    return usadas_q, usadas_f


# -- La búsqueda ----------------------------------------------------------------


def _limpiar_consulta(texto: str, con_marcas: bool) -> tuple[str | None, list[str], list[str]]:
    """Marca, palabras del modelo y palabras de versión o nota que escribió el cliente."""
    if not con_marcas:
        return None, [t for t in tokens(texto) if t not in _ESTILO_PRODUCTO], []
    lista = [t for t in tokens(texto) if t not in RELLENO]
    marca, lista = separar_marca_consulta(lista)
    if marca == "rover" and "range" in lista:
        # 17/12: el Range Rover es un modelo de Land Rover; «rover» ahí no es la marca Rover.
        marca = "land rover"
        lista.insert(lista.index("range") + 1, "rover")
    # Palabras que nombran el modelo (no versiones ni notas): «2008 allure» sigue siendo el 2008.
    letras = [t for t in lista if not t.isdigit() and t not in VERSIONES and t not in NOTAS]
    modelo, extras = [], []
    for i, t in enumerate(lista):
        if _es_ano(t) and (letras or i > 0):
            continue  # «corolla 2018», «2008 del 2019»: el año lo usa el resto del motor
        if t in NOTAS or t in VERSIONES:
            extras.append(t)
        else:
            modelo.append(t)
    if not modelo:
        # «adventure», «sr»: palabras de versión que en la planilla son un modelo.
        modelo = [t for t in extras if t not in NOTAS]
        extras = [t for t in extras if t in NOTAS]
    return marca, modelo, extras


def _clase(token: str) -> str:
    """Para ver si dos palabras sueltas se contradicen: números y letras solas."""
    if _RX_NUMERO.search(token):
        return "numero"
    if len(token) == 1:
        return "letra"
    return "palabra"


def _puede_ser_ano(token: str, hay_otras: bool) -> bool:
    """Un número que probablemente es el año: 2018, o 18 si el cliente nombró el modelo."""
    return _es_ano(token) or (hay_otras and token.isdigit() and len(token) == 2)


def _sin_resultado(marca: str | None, consulta: list[str]) -> dict:
    """Nada sirve. Si nombró la marca o un modelo con números, es un vehículo de verdad
    que no está en la lista; si no (asdasd, auto rojo, solo «toyota»), que lo repita."""
    if consulta and (marca or any(_RX_NUMERO.search(t) for t in consulta)):
        return {"estado": "no_encontrado", "indices": []}
    return {"estado": "confusion", "indices": []}


def buscar(modelo: str, filas: list[dict], detalle: str | None = None) -> dict:
    """Elige las filas de una hoja que corresponden a lo que escribió el cliente.

    Devuelve {"estado": "candidatas" | "opciones" | "confusion" | "no_encontrado",
    "indices": [...]}.

    `detalle` es la configuración que llegó aparte del vehículo. Solo se mira si nombra la
    cabina (en alfombra llega «cabina simple»).
    """
    # Todas las hojas se leen igual: también las que no tienen secciones por marca
    # (ESPUMAS) traen la marca en el nombre («FIAT UNO S R»).
    con_marcas = True
    infos = [_fila(str(f.get("modelo") or ""), f.get("marca"), con_marcas) for f in filas]
    marca, consulta, extras = _limpiar_consulta(str(modelo or ""), con_marcas)
    # Corrección del 20/11 (campaña de pruebas): la cabina que nombró el cliente, junto al
    # vehículo o en la configuración.
    cabinas = _cabinas_del_cliente(modelo, detalle)
    # 17/12: RAM es marca y también modelo. En fundas hay una sola fila («RAM», en el bloque DODGE) que
    # vale para la 1500 y la 2500; en alfombras la planilla la trae como marca («RAM 1.500 & 2500»).
    if marca == "ram" or (marca in (None, "dodge") and "ram" in consulta):
        if any(info["modelo"] == ["ram"] for info in infos):
            marca, consulta = None, ["ram"]
        else:
            marca, consulta = "ram", [t for t in consulta if t != "ram"]
    if _cabinas(tokens(detalle)):
        extras = extras + [t for t in ("cabina", *sorted(cabinas)) if t not in extras]
    sin_esa_cabina = False
    perdidas: set[str] = set()  # palabras del cliente que explicaba una fila descartada por la cabina

    # El vocabulario de la hoja (con las palabras unidas) y cuánto distingue cada palabra.
    conteo: dict[str, int] = {}
    vocabulario: set[str] = set()
    for info in infos:
        for t in set(info["modelo"]):
            conteo[_colapsar(t)] = conteo.get(_colapsar(t), 0) + 1
        vocabulario.update(u for u, _ in _unidades(info["modelo"]))
        vocabulario.update(info["extras"])
    total_filas = max(len(infos), 1)

    def conocida(t: str) -> bool:
        return any(parecido(t, v) >= _MINIMO for v in vocabulario)

    separadas = []
    for t in consulta:
        if not conocida(t) and not _RX_NUMERO.search(t):
            # «golcito», «corsita», «fiestita»: el diminutivo de un modelo.
            for fin, agrega in (("cito", ""), ("cita", "a"), ("ito", "o"), ("ita", "a"), ("ito", ""), ("ita", "")):
                if t.endswith(fin) and len(t) - len(fin) >= 2 and conocida(t[:-len(fin)] + agrega):
                    t = t[:-len(fin)] + agrega
                    break
        if con_marcas and not conocida(t):
            # «minicooper», «vwgol»: la marca vino pegada al modelo.
            for corte in range(2, len(t) - 1):
                propia = _UNA_PALABRA.get(t[:corte])
                if propia and conocida(t[corte:]):
                    marca = marca or propia
                    t = t[corte:]
                    break
        separadas.append(t)
    consulta = separadas
    # 17/12: estos son otro vehículo, no una versión. Si la hoja no los trae (tipo tapizado no tiene
    # Corolla Cross), no se cotiza el que comparte el nombre.
    if any(otro in consulta and not conocida(otro) and set(consulta) & de for otro, de in _OTRO_VEHICULO.items()):
        return {"estado": "no_encontrado", "indices": []}

    # Lo que no se parece a nada de la hoja (una versión que la planilla no trae, un
    # apodo) no cuenta. Si no queda nada conocido, no hay modelo: se pregunta.
    # Los números y las letras sueltas se quedan siempre: «Tiggo 7» no es «Tiggo 3»
    # y «Clase C» no es «Clase A», aunque el 7 o la C no estén en la planilla.
    conocidas = [t for t in consulta if _RX_NUMERO.search(t) or len(t) == 1 or conocida(t) or any(
        conocida(u) for u, idx in _unidades(consulta) if len(idx) > 1 and t in u)]
    hay_letras = any(not t.isdigit() for t in conocidas)
    # «corolla 18»: con el modelo nombrado, un número de dos cifras suelto es el año
    # (no si va después de una sigla: «bj 40», «hb 20»).
    conocidas = [t for i, t in enumerate(conocidas) if not (
        hay_letras and t.isdigit() and len(t) == 2
        and not (i > 0 and conocidas[i - 1].isalpha() and len(conocidas[i - 1]) <= 3))]
    if not conocidas:
        return _sin_resultado(marca, consulta)
    consulta = conocidas
    hay_otras = len(consulta) > 1

    def peso(t: str) -> float:
        valor = math.log(1 + total_filas / conteo.get(_colapsar(t), 1))
        # Las siglas de dos letras (SR, GT, XL) suelen ser versiones: pesan menos.
        return valor / 2 if t.isalpha() and len(t) <= 2 else valor

    total = sum(peso(t) for t in consulta)
    con_letras = any(not t.isdigit() for t in consulta)
    resultados = []
    for indice, info in enumerate(infos):
        encontradas, explicadas = _alinear(consulta, info["modelo"])
        if not encontradas:
            continue
        if con_letras and all(consulta[i].isdigit() for i in encontradas):
            continue  # «rav 4» no es «SW4» solo porque coincide el 4
        faltan = [consulta[i] for i in range(len(consulta)) if i not in encontradas]
        sobran = [info["modelo"][j] for j in range(len(info["modelo"])) if j not in explicadas]
        # 29/12: un número de una cifra solo tampoco alcanza, si la fila trae un nombre que el cliente no
        # dijo. «mg 3» tomaba el precio del «FOCUS 3» y «mg 5», el del «St4/5/6»: la hoja no conoce la
        # palabra «mg», se descarta más arriba y quedaba el número. Con la marca de la fila sí vale
        # («chery 5» es el Tiggo 5).
        if (all(consulta[i].isdigit() and len(consulta[i]) == 1 for i in encontradas)
                and not (marca and marca == info["marca"])
                and any(not s.isdigit() or len(s) > 2 for s in sobran)):
            continue
        # Números o letras sueltas distintos de los dos lados: es otro modelo
        # (Tiggo 5 no es Tiggo 7; Clase C no es Clase A). Un año no cuenta.
        if any(_clase(f) != "palabra" and not _puede_ser_ano(f, hay_otras)
               and any(_clase(s) == _clase(f) for s in sobran) for f in faltan):
            continue
        # Corrección del 20/11 (campaña de pruebas): cabina simple y doble cabina se contradicen
        # (Saveiro cabina simple no es Saveiro DOBLE CABINA).
        if cabinas and info["cabinas"] and not cabinas & info["cabinas"]:
            sin_esa_cabina = True
            perdidas.update(consulta[i] for i in encontradas)
            continue
        de_mas = sum(1 for s in sobran if _clase(s) == "palabra" and len(s) >= 3 and s not in _NO_AGREGA)
        puntaje = sum(peso(consulta[i]) * p for i, (p, _) in encontradas.items())
        # Las versiones y notas que el cliente sí dijo (XLI, doble cabina) suman un poco.
        if extras and info["extras"]:
            puntaje += 0.6 * len(_alinear(extras, info["extras"])[1])
        resultados.append({
            "indice": indice,
            "puntaje": puntaje,
            "cubre": sum(peso(consulta[i]) for i in encontradas) / total,
            "faltan": faltan,
            # Lo que la fila tiene y el cliente no dijo (CROSS en COROLLA CROSS) le resta.
            "sobran": de_mas,
            "marca": info["marca"],
            "seguro": all(s for _, s in encontradas.values()),
            "explica": tuple(sorted(_colapsar(info["modelo"][j]) for j in explicadas)),
            # Corrección del 20/11: es de una sola cabina y el cliente no nombró ninguna.
            "otra_cabina": len(info["cabinas"]) == 1 and not cabinas,
            # El cliente nombró la cabina; la fila no dice cabina y agrega otra cosa al nombre
            # (Saveiro cross).
            "otra_variante": bool(cabinas) and not info["cabinas"] and de_mas > 0,
        })
    if sin_esa_cabina:
        # La planilla distingue cabinas para este modelo: una fila que no dice cabina y agrega
        # otra cosa al nombre es otra variante, no la que pidió el cliente.
        resultados = [r for r in resultados if not r["otra_variante"]]
    if not resultados:
        if sin_esa_cabina:
            # El modelo está en la lista, pero no con esa cabina: no es una confusión.
            return {"estado": "no_encontrado", "indices": []}
        return _sin_resultado(marca, consulta)

    def mejores(lista: list[dict]) -> list[dict]:
        """Las que más explican lo que dijo el cliente y, entre esas, las que menos agregan."""
        tope = max(r["puntaje"] for r in lista)
        primeras = [r for r in lista if r["puntaje"] >= tope - 1e-9]
        menos = min(r["sobran"] for r in primeras)
        return [r for r in primeras if r["sobran"] == menos]

    if marca:
        # Las filas sin marca (hojas sin secciones) sirven para cualquier marca.
        propias = [r for r in resultados if r["marca"] in (marca, None)]
        if not propias:
            # La marca no cierra con el modelo (Toyota Raptor): nunca se cotiza, se le
            # pide que lo repita. Si el modelo tampoco se parece a nada, no lo tenemos.
            fuertes = [r for r in mejores(resultados) if not r["faltan"] and r["seguro"]]
            if fuertes:
                return {"estado": "confusion", "indices": [r["indice"] for r in fuertes][:12]}
            return _sin_resultado(marca, consulta)
        resultados = propias

    elegidas = mejores(resultados)
    indices = [r["indice"] for r in elegidas]
    base = set(elegidas[0]["explica"])
    cabezas = {_colapsar(infos[r["indice"]]["modelo"][0]) for r in elegidas if infos[r["indice"]]["modelo"]}

    def por_la_ultima_palabra(filas_halladas: list[dict]) -> list[int]:
        """Las filas del vehículo que el cliente nombró con dos modelos de la misma marca, o ninguna.

        Ronda del 14/12 (G1), decisión de Mateo: dijo «Sandero Stepway» y se le preguntó «SANDERO o
        STEPWEEY?», cuando el modelo ya lo había dicho. Si lo que dijo son filas de la misma marca,
        cada una con una parte del nombre, el vehículo es el de la última palabra (el Stepway; «Duster
        Oroch» es la Oroch; «Fox Suran», la Suran, que después se distingue por el año).
        La fila tiene que empezar con lo que dijo el cliente y no agregar más que la cabina o el año:
        «Ranger Raptor» no es «F-150 RAPTOR». Con marcas distintas (funda de baúl «Corolla Cross»:
        Corolla G12 o T-Cross) sigue la lista.
        """
        letras = [t for t in consulta if not t.isdigit()]
        if len(letras) < 2:
            return []
        con_la_ultima = [r for r in filas_halladas if letras[-1] not in r["faltan"]]
        las_demas = [r for r in filas_halladas if letras[-1] in r["faltan"]]

        def dichas_por(grupo) -> set:
            return {t for t in letras if any(t not in r["faltan"] for r in grupo)}

        def sin_nada_de_mas(r) -> bool:
            modelo = infos[r["indice"]]["modelo"]
            explicadas = _alinear(consulta, modelo)[1]
            return 0 in explicadas and not any(
                _clase(s) == "palabra" and len(s) >= 3 and _colapsar(s) not in ("doble", "cabina", "simple")
                for j, s in enumerate(modelo) if j not in explicadas)

        marcas = {r["marca"] for r in filas_halladas}
        if (not con_la_ultima or not las_demas or None in marcas
                or not all(r["seguro"] for r in filas_halladas)
                or dichas_por(con_la_ultima) & dichas_por(las_demas)
                or dichas_por(con_la_ultima) | dichas_por(las_demas) != set(letras)):
            return []
        # Dos modelos nombrados juntos son el de la última palabra solo si son de la misma marca.
        del_ultimo = [r["indice"] for r in con_la_ultima if sin_nada_de_mas(r)][:12] if len(marcas) == 1 else []
        if del_ultimo:
            return del_ultimo
        # Re-prueba del 15/12 (VE3): «Ford Fiesta Kinetic» ofrecía «Eco Kinectic o Fiesta o Fiesta
        # Kinect o Fiesta Max / Xl?». La última palabra es una versión, no otro vehículo: la fila que
        # la explica (ECO KINECTIC) arranca con un modelo que el cliente no dijo. El vehículo es el
        # que sí dijo (Fiesta) y, de sus filas, la que trae esa versión (FIESTA KINECT); si ninguna
        # la trae, las del modelo solo («Ka Kinetic» es el Ka).
        # Prueba del 29/12 (T04): vale también entre marcas distintas, con dos resguardos (más abajo).
        # «corsa clasic» ofrecía «Polo Clasic o Corsa - Corsa Wagon?»: «clasic» es la versión del
        # POLO CLASIC, y el Polo no lo nombró nadie. Bien escrito («Corsa Classic») ya iba al Corsa.
        def cabeza_dicha(r) -> bool:
            return 0 in _alinear(consulta, infos[r["indice"]]["modelo"])[1]

        def empieza_con_otro_modelo(r) -> bool:
            # «ECO KINECTIC» empieza con un modelo que el cliente no dijo. «T-CROSS» no: la T es
            # parte de su nombre, y «Corolla Cross» sigue siendo una pregunta entre dos vehículos.
            primera = infos[r["indice"]]["modelo"][0]
            # «ecosport kinetic» sí dice el ECO de ECO KINECTIC, pegado a otra palabra.
            pegada = any(_colapsar(c).startswith(_colapsar(primera)) for c in consulta)
            return not cabeza_dicha(r) and not pegada and _clase(primera) == "palabra" and len(primera) >= 3

        if not all(empieza_con_otro_modelo(r) for r in con_la_ultima):
            return []
        familia = [r for r in las_demas if cabeza_dicha(r)]
        if not familia:
            return []

        def es_una_version(r) -> bool:
            # La palabra que explica esa fila distingue variantes de su modelo: otra fila de la misma
            # marca empieza igual y no la trae (POLO CLASIC junto a POLO TRACK). En «Grand vitara» o
            # «Daily / eDaily» esa palabra es el nombre de otro vehículo.
            propia = infos[r["indice"]]
            suyas = {_colapsar(propia["modelo"][j]) for j in _alinear(consulta, propia["modelo"])[1]}
            return any(otra is not propia and otra["modelo"] and otra["marca"] == propia["marca"]
                       and _colapsar(otra["modelo"][0]) == _colapsar(propia["modelo"][0])
                       and not suyas & {_colapsar(t) for t in otra["modelo"]} for otra in infos)

        # Entre marcas distintas sigue la lista si la palabra de más puede ser otro vehículo («gol y
        # vitara») o si lo que nombró se parece a dos modelos distintos (Voyager y Voyage).
        if len(marcas) != 1 and not (all(es_una_version(r) for r in con_la_ultima)
                                     and len({r["explica"] for r in familia}) == 1):
            return []

        def trae_la_version(r) -> bool:
            modelo = infos[r["indice"]]["modelo"]
            explicadas = _alinear(consulta, modelo)[1]
            dicha = _colapsar(letras[-1])
            for j, s in enumerate(modelo):
                suya = _colapsar(s)
                comun = len(os.path.commonprefix([dicha, suya]))
                if j not in explicadas and comun >= 4 and comun >= 0.6 * min(len(dicha), len(suya)):
                    return True
            return False

        con_la_version = [r["indice"] for r in familia if trae_la_version(r)]
        if con_la_version:
            return con_la_version[:12]
        menos = min(r["sobran"] for r in familia)
        return [r["indice"] for r in familia if r["sobran"] == menos][:12]

    # Lo que el cliente dijo con letras y ninguna fila elegida explica.
    faltan = set(elegidas[0]["faltan"])
    for r in elegidas[1:]:
        faltan &= set(r["faltan"])
    faltan = {t for t in faltan if not t.isdigit()}
    if faltan & perdidas:
        # Corrección del 20/11 (campaña de pruebas): nombró un modelo cuya única fila se descartó
        # por la cabina (gol saveiro cabina simple). No se cotiza el otro: esa variante no está.
        return {"estado": "no_encontrado", "indices": []}
    if faltan:
        # Otra fila lo explica y es del mismo modelo (eco sport kinetic → ECO KINECTIC),
        # o lo que sobra es el nombre de otro modelo (gol saveiro): que elija.
        otras = [r for r in sorted(resultados, key=lambda r: -r["puntaje"])
                 if r["indice"] not in indices and any(t not in r["faltan"] for t in faltan)
                 and (set(r["explica"]) & base
                      or _colapsar(infos[r["indice"]]["modelo"][0]) in cabezas
                      or any(parecido(t, infos[r["indice"]]["modelo"][0]) >= 0.85 for t in faltan))]
        if otras:
            # Prueba del 21/11 (R09): dijo «ecosport kinetik» y se le preguntaba «ECO SPORT o ECO
            # KINECTIC?». Si una sola fila explica sin dudas lo que a la elegida le falta, y es del
            # mismo modelo (empieza igual), es esa.
            # «Sin dudas» acá es que cada palabra que faltaba se parece a una de esa fila y empieza
            # igual (kinetik / KINECTIC): al ser la única variante del mismo modelo, alcanza.
            if len(otras) == 1 and not faltan & set(otras[0]["faltan"]) and (
                    _colapsar(infos[otras[0]["indice"]]["modelo"][0]) in cabezas) and all(
                    any(parecido(t, m) >= _MINIMO and _colapsar(t)[:1] == _colapsar(m)[:1]
                        for m in infos[otras[0]["indice"]]["modelo"]) for t in faltan):
                return {"estado": "candidatas", "indices": [otras[0]["indice"]]}
            ultimas = por_la_ultima_palabra(elegidas + otras)
            if ultimas:
                return {"estado": "candidatas", "indices": ultimas}
            return {"estado": "opciones", "indices": (indices + [r["indice"] for r in otras])[:12]}
        # Dio un detalle que la planilla no tiene y el modelo tiene variantes
        # (Fiesta Kinetic → FIESTA, FIESTA KINECT, FIESTA MAX): que elija.
        familia = [r for r in resultados if r["indice"] not in indices and set(r["explica"]) >= base
                   and r["sobran"] > 0]
        if familia:
            return {"estado": "opciones", "indices": (indices + [r["indice"] for r in familia])[:12]}
    if not faltan and len({r["explica"] for r in elegidas}) > 1:
        # Empate entre dos modelos nombrados juntos («Fox Suran»): también vale la última palabra.
        ultimas = por_la_ultima_palabra(elegidas)
        if ultimas:
            return {"estado": "candidatas", "indices": ultimas}
    if elegidas[0]["cubre"] < 0.5:
        return {"estado": "opciones", "indices": indices[:12]}
    if not all(r["seguro"] for r in elegidas):
        # Muy mal escrito: un parecido que cambia cómo empieza la palabra (delta / celta),
        # dos errores, o una letra cambiada en una palabra corta (clia). Que lo repita.
        return {"estado": "confusion", "indices": indices[:12]}
    if len({r["explica"] for r in elegidas}) > 1 and not all(
            all(p >= 0.93 for p, _ in _alinear(consulta, infos[r["indice"]]["modelo"])[0].values())
            for r in elegidas):
        # Mal escrito y parecido a modelos distintos: que lo repita.
        return {"estado": "confusion", "indices": indices[:12]}
    if all(r["otra_cabina"] for r in elegidas):
        # Corrección del 20/11 (campaña de pruebas): una fila de una cabina que el cliente no
        # nombró (Saveiro DOBLE CABINA) no se elige sola. Se ofrece con las demás variantes
        # del modelo (Saveiro cross).
        variantes = [r["indice"] for r in resultados if r["indice"] not in indices and r["seguro"]
                     and set(r["explica"]) >= base]
        return {"estado": "opciones", "indices": (indices + variantes)[:12]}
    return {"estado": "candidatas", "indices": indices[:12]}


# -- El nombre que ve el cliente --------------------------------------------------
# Pedido de Mateo del 8/12 (campaña del 6/12, C05): en los mensajes al cliente el vehículo va como
# lo nombró él. El nombre de la fila es lenguaje interno de la planilla («Etios Nuevo y Viejo»,
# «Toyota Etios Hatch & Sedan (Todos)», «RANGER 2015/6»): no se le muestra.

# Paréntesis, «2015/6», «Gen 2» y «ALTERNATIVAS 13+» (con lo que le sigue) son notas de la planilla.
_RX_NOTAS_DEL_NOMBRE = re.compile(
    r"\([^()]*\)?|\b(?:19|20)\d{2}\s*/\s*\d{1,4}\b|\bgen(?:eraci[oó]n)?\s*\d+\b|\balternativas?\b.*", re.IGNORECASE)
# Las palabras del nombre, como están escritas. «Argo - Cronos - Pulse» y «Hatch & Sedan» se separan.
_RX_PALABRA_DEL_NOMBRE = re.compile(r"[^\s/&+,;]+")


# Modelos que la planilla trae mal escritos (STEPWEEY, COMPAST, FARTBACK): así los escribe el cliente.
_BIEN_ESCRITOS = {"stepway", "kinetic", "captur", "compass", "cherokee", "fastback", "trafic", "country", "celica",
                  "lounge", "hrv", "camry"}
# Modelos que también son una palabra común («una idea del precio», «qué clase de fundas», «para Santa Fe»).
# Solos no alcanzan para saber que habla de un vehículo: hace falta la marca u otra palabra del modelo.
_TAMBIEN_PALABRAS = {"idea", "linea", "punto", "clase", "super", "max", "cargo", "city", "mini", "eco", "fee", "fe",
                     "mod", "borra", "pick", "santa", "rio", "sport", "cross", "grand", "trail", "track", "face", "stilo"}
# Lo que vale solo pegado al vehículo («gol trend highline», «ranger doble cabina», «clio mio»).
_PEGADAS = VERSIONES | {"cabina", "cabinas", "cab", "doble", "simple", "mio"}


def solo_nombra_vehiculos(texto, filas: list[dict], permitidas) -> bool:
    """¿Lo único que trae el texto, además de las palabras `permitidas`, son vehículos de la lista?

    Los modelos tienen que estar escritos como en `filas` (o sonar igual): por parecido, «empresa» sería
    un Impreza, «Salta» un Santa Fe y «moto» un Mito. Pegados al vehículo valen la versión, la cabina y
    un número. Con una sola palabra que no se conozca, no.
    """
    lista = tokens(texto)
    modelos = [_fila(str(f.get("modelo") or ""), f.get("marca"), True)["modelo"] for f in filas]
    vocabulario = {u for modelo in modelos for u, _ in _unidades(modelo)}
    hallados = [(u, idx) for u, idx in _unidades(lista)
                if u in _BIEN_ESCRITOS or any(parecido(u, v) >= 0.93 for v in vocabulario)]
    del_modelo = {i for _, idx in hallados for i in idx}
    # «eco sport» y «t cross» son el modelo entero («santa fe» también es la ciudad).
    juntas = {i for u, idx in hallados for i in idx if len(idx) > 1 and u != "santafe"}
    marca = seguro = pegado = False
    for i, t in enumerate(lista):
        siguiente = lista[i + 1] if i + 1 < len(lista) else None
        corto = t.isdigit() and len(t) <= 2
        if i in del_modelo and t not in permitidas and not (corto and not pegado):
            seguro = seguro or i in juntas or not (t in _TAMBIEN_PALABRAS or corto or _es_ano(t) or len(t) == 1)
            pegado = True
        elif _marca_de(t, siguiente):
            marca = pegado = True
        elif t in permitidas or _colapsar(t) in permitidas:
            pegado = False
        elif not (_es_ano(t) or pegado and t in _PEGADAS):
            return False
    return seguro or (marca and any(i in del_modelo and lista[i] not in permitidas for i in range(len(lista))))


def palabras_dichas(textos) -> frozenset[str]:
    """Las palabras de los mensajes del cliente, solas y de a 2 y 3 juntas («eco sport» = ecosport)."""
    return frozenset(u for texto in textos or () for u, _ in _unidades(tokens(texto)))


def _dicha(junta: str, dichas: frozenset[str]) -> bool:
    return junta in dichas or any(parecido(junta, d) >= _MINIMO for d in dichas)


def nombre_natural(modelo, dichas: frozenset[str] = frozenset(), marca_fila: str | None = None) -> str:
    """El vehículo como lo nombra el cliente, sin años, notas ni variantes de la planilla.

    `modelo` es el que llegó en el pedido: casi siempre lo que escribió el cliente («Etios»), pero a
    veces el modelo copia el nombre de la fila («Fiat Argo - Cronos - Pulse (Todos)»). Con `dichas`
    (palabras_dichas de sus mensajes) quedan solo las palabras que él escribió, también mal escritas
    («corsa clasic»). Si no escribió ninguna del modelo, sale el pedido sin las notas. Un modelo que
    es solo un número lleva la marca («Peugeot 2008»): «para 2008» parece un año.
    """
    crudas = []
    for cruda in _RX_PALABRA_DEL_NOMBRE.findall(_RX_NOTAS_DEL_NOMBRE.sub(" ", str(modelo or ""))):
        cruda = cruda.strip("-–.:!?¿¡\"'")
        partes = tokens(cruda)
        if partes and not all(t in RELLENO for t in partes):  # «y», «de», «para»
            crudas.append((cruda, partes))
    clases = []
    for i, (cruda, partes) in enumerate(crudas):
        siguiente = crudas[i + 1][1][0] if i + 1 < len(crudas) else None
        if len(partes) == 1 and _marca_de(partes[0], siguiente):
            clase = "marca"
        elif all(t in NOTAS for t in partes):
            clase = "nota"
        elif all(t in VERSIONES for t in partes):
            clase = "version"
        elif all(_es_ano(t) for t in partes):
            clase = "ano"
        else:
            clase = "modelo"
        clases.append(clase)
    # 8/12: la cabina cambia el precio. «Cabina» y su «simple» o «doble» no son una nota: se conservan
    # (con lo que dijo el cliente, solo si él la nombró).
    for i, (_, partes) in enumerate(crudas):
        if partes == ["cabina"]:
            clases[i] = "cabina"
            for j in (i - 1, i + 1):
                if 0 <= j < len(crudas) and crudas[j][1] in (["simple"], ["doble"]):
                    clases[j] = "cabina"
    # Un número al principio es el modelo (2008, 3008) si no hay otra palabra que lo nombre; si no, es el año.
    con_letras = any(c == "modelo" and not "".join(p).isdigit() for (_, p), c in zip(crudas, clases))
    for i, clase in enumerate(clases):
        if clase == "ano" and not con_letras and all(c in ("marca", "nota", "version") for c in clases[:i]):
            clases[i] = "modelo"
            break
    palabras_ = [(cruda, "".join(partes), clase) for (cruda, partes), clase in zip(crudas, clases) if clase != "ano"]
    elegidas = [(cruda, clase) for cruda, _, clase in palabras_ if clase != "nota"]
    if dichas:
        suyas = [(cruda, clase) for cruda, junta, clase in palabras_ if _dicha(junta, dichas)]
        if any(clase == "modelo" for _, clase in suyas):
            elegidas = suyas
    if not any(clase == "marca" for _, clase in elegidas) and elegidas and all(
            "".join(tokens(cruda)).isdigit() for cruda, _ in elegidas):
        marca = next((cruda for cruda, _, clase in palabras_ if clase == "marca"), None) or marca_fila
        if marca:
            elegidas.insert(0, (marca, "marca"))
    return modelo_legible(" ".join(cruda for cruda, _ in elegidas))
