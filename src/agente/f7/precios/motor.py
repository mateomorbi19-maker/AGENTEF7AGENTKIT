"""Motor de precios de F7: port exacto de referencia-f7/logica/precios/motor.mjs.

Es el mismo código que corre hoy embebido en los nodos «Validar pedido» y
«Resolver cotizacion» del subflujo de n8n. No usa red, credenciales, modelo
ni reloj. Los importes salen solo de celdas numéricas de la planilla.

Mismas reglas, mismas regex y mismos textos que el original. Lo que hace
falta para que Python se porte como JavaScript está al principio (espacios,
`trim`, `String()`, `$`, orden de claves).

Corrección del 20/11/2026 (campaña de pruebas). n8n ya no se usa y el motor dejó
de seguirlo en estos puntos, marcados en el código con «Corrección del 20/11»:
- el año decide entre generaciones (ONIX GEN 1 / GEN 2) y entre las opciones
  del buscador; el año que dio el cliente vale más que el escrito en el modelo;
- una fila de una cabina que el cliente no nombró no se elige por descarte;
- la variante que el cliente eligió entre las ya ofrecidas se cotiza sin volver
  a preguntar (`ofrecidas`);
- año no cubierto, configuración que no coincide con nada y fila sin precio
  numérico se marcan con `requiere_derivacion`: pasan a una persona;
- techo, paneles, relleno o volante pedidos como «tapiceria» van por «Otros»;
- en alfombra, «habitáculo» o «completa» no eligen fila;
- el nombre que ve el cliente va sin la nota interna de la planilla.

Pedido de Mateo del 24/11/2026 (conversación 14 de Chatwoot), marcado con «24/11»:
- la cotización trae solo lo que se pudo cotizar: «pendiente de confirmación» no sale nunca;
- puede tener más de un mensaje (`mensajes`): el mismo producto para varios vehículos no
  repite el texto completo, y con el texto fijo de envío cada vehículo siguiente va aparte;
- ese texto fijo no se pierde porque el pedido tenga además otros productos;
- con más de un vehículo en el pedido, la pregunta por el año dice de cuál;
- una fila sin ningún importe pasa a una persona sin preguntar el año.

Promo de diciembre (pedido de Mateo del 1/12/2026), marcado con «1/12»:
- la columna CREDITO de la planilla es el total en 3 cuotas: si la fila la trae, las cuotas son
  ese importe y no el de transferencia;
- con `promo=True` (la herramienta lo decide con la fecha, el motor sigue sin reloj) el juego
  completo de fundas a medida y de tipo tapizado se cotiza con los textos de `promo.py`.
"""

from __future__ import annotations

import json
import math
import re
import unicodedata
from decimal import ROUND_HALF_UP, Decimal

from . import promo as promo_dic

# ---------------------------------------------------------------------------
# Lo mínimo para que Python se comporte como JavaScript.
# ---------------------------------------------------------------------------

# `\s` y `trim()` de JavaScript: estos espacios, ni uno más ni uno menos.
_JS_ESPACIOS = (
    "\t\n\x0b\x0c\r \xa0 " + "".join(chr(c) for c in range(0x2000, 0x200B))
    + "    　﻿"
)
_CLASE_ESPACIOS = (
    r"\t\n\x0b\x0c\r \xa0  -     　﻿"
)
MAX_SAFE = 2**53 - 1


def _rx(patron: str) -> re.Pattern:
    """Compila una regex escrita como en JS: `\\s` de JS, `$` = fin del texto, `\\b` y `\\d` ASCII."""
    salida: list[str] = []
    i = 0
    en_clase = False
    while i < len(patron):
        c = patron[i]
        if c == "\\":
            sig = patron[i + 1]
            if sig == "s":
                salida.append(_CLASE_ESPACIOS if en_clase else "[" + _CLASE_ESPACIOS + "]")
            else:
                salida.append(c + sig)
            i += 2
            continue
        if en_clase:
            if c == "]":
                en_clase = False
        elif c == "[":
            en_clase = True
        elif c == "$":
            salida.append(r"\Z")
            i += 1
            continue
        salida.append(c)
        i += 1
    return re.compile("".join(salida), re.ASCII)


def js_trim(texto: str) -> str:
    """`String.prototype.trim()`."""
    return texto.strip(_JS_ESPACIOS)


def js_numero(valor: float) -> str:
    """`String(numero)` de JavaScript."""
    if isinstance(valor, int) and not isinstance(valor, bool) and abs(valor) < 10**21:
        return str(valor)
    valor = float(valor)
    if math.isnan(valor):
        return "NaN"
    if math.isinf(valor):
        return "Infinity" if valor > 0 else "-Infinity"
    if valor == 0:
        return "0"
    signo = "-" if valor < 0 else ""
    _, digitos_t, exp = Decimal(repr(abs(valor))).as_tuple()
    digitos = "".join(map(str, digitos_t)).rstrip("0") or "0"
    exp += len("".join(map(str, digitos_t))) - len(digitos)
    k = len(digitos)
    n = exp + k
    if k <= n <= 21:
        return signo + digitos + "0" * (n - k)
    if 0 < n <= 21:
        return signo + digitos[:n] + "." + digitos[n:]
    if -6 < n <= 0:
        return signo + "0." + "0" * (-n) + digitos
    e = n - 1
    exp_txt = ("+" if e > 0 else "-") + str(abs(e))
    if k == 1:
        return signo + digitos + "e" + exp_txt
    return signo + digitos[0] + "." + digitos[1:] + "e" + exp_txt


def js_str(valor) -> str:
    """`String(valor)` de JavaScript (None hace de null)."""
    if valor is None:
        return "null"
    if valor is True:
        return "true"
    if valor is False:
        return "false"
    if isinstance(valor, (int, float)):
        return js_numero(valor)
    if isinstance(valor, str):
        return valor
    if isinstance(valor, (list, tuple)):
        return ",".join("" if v is None else js_str(v) for v in valor)
    return "[object Object]"


def es_numero(valor) -> bool:
    """`typeof valor === 'number'`."""
    return isinstance(valor, (int, float)) and not isinstance(valor, bool)


def es_entero(valor) -> bool:
    """`Number.isInteger(valor)`."""
    if isinstance(valor, bool) or not es_numero(valor):
        return False
    if isinstance(valor, float):
        return math.isfinite(valor) and valor.is_integer()
    return True


def es_entero_seguro(valor) -> bool:
    """`Number.isSafeInteger(valor)`."""
    return es_entero(valor) and abs(valor) <= MAX_SAFE


def numero_json(valor):
    """Un número como lo deja JSON en JS: los enteros sin «.0»."""
    if isinstance(valor, float) and math.isfinite(valor) and valor.is_integer() and abs(valor) <= MAX_SAFE:
        return int(valor)
    return valor


def js_largo(texto: str) -> int:
    """`.length` de JS: cuenta unidades UTF-16."""
    return len(texto.encode("utf-16-le")) // 2


def _clave_indice(clave: str) -> bool:
    return bool(re.fullmatch(r"0|[1-9][0-9]*", clave)) and int(clave) < 2**32 - 1


def js_claves(objeto: dict) -> list[str]:
    """`Object.keys()`: primero las claves que son índices, en orden numérico; después el resto."""
    indices = sorted((k for k in objeto if _clave_indice(k)), key=int)
    return indices + [k for k in objeto if not _clave_indice(k)]


def _js_round(x: float) -> int:
    """`Math.round()`: el medio redondea hacia arriba."""
    piso = math.floor(x)
    return piso + 1 if x - piso >= 0.5 else piso


def _sin_undefined(v):
    return "" if v is None else v


# ---------------------------------------------------------------------------
# Motor (motor.mjs)
# ---------------------------------------------------------------------------

PRODUCTOS = {
    "fundas": "Fundas a medida",
    "tipo tapizado": "TIPO TAPIZADO",
    "tapiceria": "TAPICERIA",
    "alfombra": "Termoformadas",
    "funda baul": "Funda Baúl - Antiderrame",
    "cobertor caja": "Cobertores de caja ",
    "espuma": "ESPUMAS",
    "otros": "Otros",
    "cubrevolante": "Otros",
}

ROTULOS = {
    "fundas": "Fundas a medida", "tipo tapizado": "Fundas tipo tapizado",
    "tapiceria": "Tapicería", "alfombra": "Alfombra termoformada",
    "funda baul": "Funda de baúl antiderrame", "cobertor caja": "Cobertor de caja",
    "espuma": "Espuma", "otros": "Producto o servicio", "cubrevolante": "Cubrevolante",
}
ASIENTOS = {"fundas", "tipo tapizado", "tapiceria"}
MEDIOS = ["efectivo", "transferencia", "cuotas"]
REGLA_CUOTAS = ("Autorización expresa de Mateo: cuotas = columna CREDITO si la fila la trae (promo de diciembre, "
                "1/12); si no, el importe de transferencia. No se usa la columna POSNET.")

_RX_CONTROL = re.compile("[\u0000-\u001f\u007f]")
_RX_ESPACIOS = _rx(r"\s+")
_RX_DIACRITICOS = re.compile("[̀-ͯ]")
_RX_NO_PALABRA = _rx(r"[^a-z0-9]+")
_RX_TEXTO_PLANO = _rx(r"[*_`#\[\]<>]")


def limpiar(valor) -> str:
    texto = js_str(_sin_undefined(valor))
    return js_trim(_RX_ESPACIOS.sub(" ", _RX_CONTROL.sub(" ", texto)))


def normal(valor) -> str:
    return _RX_DIACRITICOS.sub("", unicodedata.normalize("NFD", limpiar(valor))).lower()


def palabras(valor) -> str:
    return js_trim(_RX_NO_PALABRA.sub(" ", normal(valor)))


def objeto(valor) -> bool:
    return isinstance(valor, dict)


def texto_plano(valor) -> str:
    return _RX_TEXTO_PLANO.sub("", limpiar(valor))


_FALTA = object()
_RX_ANIO_TEXTO = _rx(r"^\d{4}$")

# Corrección del 20/11 (campaña de pruebas): la tapicería es de butacas. Un trabajo que no es de
# butacas y llega como «tapiceria» (techo, paneles de puerta, relleno, volante) se consulta en
# «Otros» con el nombre de ese trabajo.
_TRABAJOS_SIN_BUTACAS = (
    (_rx(r"\btechos?\b"), "tapizado de techo"),
    (_rx(r"\bpanel(?:es)?\b|\bpuertas?\b"), "paneles de puerta"),
    (_rx(r"\brellenos?\b"), "relleno"),
    (_rx(r"\bvolantes?\b"), "tapizado de volante"),
)
# Lo que describe al vehículo y no es un trabajo: «5 puertas», «techo panorámico».
_RX_DATO_DEL_VEHICULO = _rx(r"\b\d+\s*(?:puertas?|ptas|prtas)\b|\btechos?\s+(?:panoramico|solar|corredizo)\b")


def trabajo_sin_butacas(consulta) -> str | None:
    """El trabajo que pide una consulta de «tapiceria» cuando no es de butacas; si no, None."""
    if not objeto(consulta) or normal(consulta.get("producto")) != "tapiceria":
        return None
    texto = palabras(f"{consulta.get('configuracion') or ''} {consulta.get('modelo') or ''}")
    texto = _RX_DATO_DEL_VEHICULO.sub(" ", texto)
    return next((trabajo for rx, trabajo in _TRABAJOS_SIN_BUTACAS if rx.search(texto)), None)


def normalizar_entrada(entrada) -> dict:
    errores: list[str] = []
    if not objeto(entrada):
        return {"ok": False, "entrada": None, "errores": ["La solicitud debe ser un objeto."], "hojas": []}
    extras = [k for k in entrada if k not in ("consultas", "modalidad", "tipo_solicitud", "metodo_pago")]
    if extras:
        errores.append("La solicitud contiene campos no admitidos.")
    modalidad = normal(entrada.get("modalidad"))
    tipo = normal(entrada.get("tipo_solicitud"))
    metodo_pago = "transferencia" if "metodo_pago" not in entrada else normal(entrada["metodo_pago"])
    if metodo_pago not in ("transferencia", "efectivo", "cuotas", "debito", "otro"):
        errores.append("metodo_pago debe ser transferencia, efectivo, cuotas, debito u otro.")
    if modalidad not in ("caba", "envio"):
        errores.append("modalidad debe ser caba o envio.")
    if tipo not in ("consulta", "comparacion", "combo"):
        errores.append("tipo_solicitud debe ser consulta, comparacion o combo.")
    lista = entrada.get("consultas")
    if not isinstance(lista, list) or len(lista) < 1 or len(lista) > 10:
        errores.append("Se necesitan entre 1 y 10 consultas.")
    consultas = []
    for index, consulta in enumerate(lista[:10] if isinstance(lista, list) else []):
        if not objeto(consulta):
            errores.append(f"Consulta {index + 1}: debe ser un objeto.")
            consultas.append(None)
            continue
        if any(k not in ("producto", "modelo", "anio", "configuracion", "cantidad") for k in consulta):
            errores.append(f"Consulta {index + 1}: contiene campos no admitidos.")
        producto = normal(consulta.get("producto"))
        if producto not in PRODUCTOS:
            errores.append(f"Consulta {index + 1}: producto no admitido.")
        cantidad = consulta.get("cantidad", _FALTA)
        cantidad = 1 if cantidad is _FALTA else cantidad
        if not es_entero(cantidad) or cantidad < 1 or cantidad > 10:
            errores.append(f"Consulta {index + 1}: cantidad debe ser un entero entre 1 y 10.")
        result = {"producto": producto, "cantidad": numero_json(cantidad)}
        for campo in ("modelo", "configuracion"):
            valor = consulta.get(campo)
            if valor is None or valor == "":
                continue
            if not isinstance(valor, str) or js_largo(limpiar(valor)) > 160:
                errores.append(f"Consulta {index + 1}: {campo} debe ser texto de hasta 160 caracteres.")
            elif limpiar(valor):
                result[campo] = limpiar(valor)
        anio = consulta.get("anio")
        if anio is not None and anio != "":
            if isinstance(anio, str) and _RX_ANIO_TEXTO.search(js_trim(anio)):
                anio = int(js_trim(anio))
            if not es_entero(anio) or anio < 1900 or anio > 2100:
                errores.append(f"Consulta {index + 1}: anio debe ser un año de cuatro dígitos entre 1900 y 2100.")
            else:
                result["anio"] = numero_json(anio)
        trabajo = trabajo_sin_butacas(result)
        if trabajo:
            # Corrección del 20/11: sigue el camino de «otros», sin configuración ni año.
            result = {"producto": "otros", "cantidad": result["cantidad"], "modelo": trabajo}
        consultas.append(result)
    if errores:
        return {"ok": False, "entrada": None, "errores": errores, "hojas": []}
    hojas = list(dict.fromkeys(PRODUCTOS[c["producto"]] for c in consultas))
    return {"ok": True, "entrada": {"consultas": consultas, "modalidad": modalidad, "tipo_solicitud": tipo,
                                    "metodo_pago": metodo_pago}, "errores": [], "hojas": hojas}


def centavos(valor):
    if not es_numero(valor) or not math.isfinite(valor) or valor <= 0:
        return None
    x = valor * 100
    n = _js_round(x)
    if abs(n) > MAX_SAFE or abs(x - n) > 0.000001:
        return None
    return n


_RX_MEDIO_NO = _rx(r"posnet|cuotas")
_RX_EFECTIVO = _rx(r"\befectivo\b")
_RX_TRANSF = _rx(r"\btran(?:sf|f)")
_RX_CREDITO = _rx(r"\bcredito\b")


def medio(valor):
    v = normal(valor)
    if _RX_MEDIO_NO.search(v):
        return None
    if _RX_EFECTIVO.search(v):
        return "efectivo"
    if _RX_TRANSF.search(v):
        return "transferencia"
    # 1/12: la columna CREDITO de la planilla de diciembre es el total en 3 cuotas.
    if _RX_CREDITO.search(v):
        return "credito"
    return None


_RX_RESPALDO = _rx(r"^respaldo$")
_RX_ASIENTO = _rx(r"^asiento$")
_RX_PLAZAS = _rx(r"\b(\d+)\s+(?:plazas|asientos|butacas)\b")
_RX_JUEGO = _rx(r"juego completo")
_RX_BUTACON = _rx(r"\bbutacon|\bbutacones|3 cuerpos|butaca entera")


def configuracion(valor) -> str:
    v = palabras(valor)
    if _RX_RESPALDO.search(v):
        return "respaldo"
    if _RX_ASIENTO.search(v):
        return "asiento"
    n = _RX_PLAZAS.search(v)
    if n:
        return f"{js_numero(float(int(n.group(1))))} plazas"
    if _RX_JUEGO.search(v):
        return "5 plazas"
    if _RX_BUTACON.search(v):
        return "butaca y butacón"
    if v in ("delanteras", "dos asientos", "dos plazas"):
        return "2 plazas"
    return v


MARCAS = {
    "volkswagen": "volkswagen", "vw": "volkswagen", "renault": "renault",
    "peugeot": "peugeot", "peugueot": "peugeot", "citroen": "citroen", "fiat": "fiat", "ford": "ford",
    "chevrolet": "chevrolet", "audi": "audi", "bmw": "bmw", "nissan": "nissan",
    "jeep": "jeep", "honda": "honda", "toyota": "toyota", "hyundai": "hyundai", "hyunday": "hyundai",
    "mitsubishi": "mitsubishi", "chery": "chery", "cherry": "chery",
    "mercedes benz": "mercedes", "mercedez benz": "mercedes", "mercedes": "mercedes", "mercedez": "mercedes",
    "suzuki": "suzuki", "kia": "kia", "chrysler": "chrysler", "land rover": "land rover",
    "dodge": "dodge", "alfa romeo": "alfa romeo", "subaru": "subaru", "iveco": "iveco", "ivecco": "iveco",
    "scania": "scania", "mini": "mini", "ram": "ram", "ssangyong": "ssangyong",
}
CLAVES_MARCAS = sorted(MARCAS, key=lambda m: -len(m))


def separar_marca(valor) -> dict:
    v = normal(valor)
    for marca in CLAVES_MARCAS:
        if v == marca or v.startswith(f"{marca} "):
            return {"marca": MARCAS[marca], "texto": js_trim(v[len(marca):])}
    return {"marca": None, "texto": v}


def letra_columna(index: int) -> str:
    result = ""
    n = index + 1
    while n > 0:
        result = chr(65 + (n - 1) % 26) + result
        n = (n - 1) // 26
    return result


_RX_CIERRA_SECCION = _rx(r"lista de.*alternativas|^proximos articulos$")
_RX_MARCA_Y_MODELO = _rx(r"marca y modelo")


def _celda(fila, col):
    return fila[col] if 0 <= col < len(fila) else None


def leer_hoja(sheet):
    if not objeto(sheet) or not isinstance(sheet.get("values"), list) or any(
            not isinstance(row, list) for row in sheet["values"]):
        return None
    valores = sheet["values"]
    filas = []
    esquema = None
    marca = None
    tiene_encabezado = False
    for index, row in enumerate(valores):
        primera = palabras(_celda(row, 0))
        if _RX_CIERRA_SECCION.search(primera):
            esquema = None
            continue
        # Algunas secciones incluyen marca y modelo en su título (SsangYong Musso).
        # El encabezado siguiente establece que este texto es un separador, no tarifa.
        siguiente = valores[index + 1] if index + 1 < len(valores) else None
        marca_seccion = separar_marca(_celda(row, 0))["marca"]
        if (marca_seccion and _RX_MARCA_Y_MODELO.search(palabras(_celda(siguiente, 0) if siguiente is not None else None))
                and not any(es_numero(v) for v in row[1:])):
            marca = marca_seccion
            esquema = None
            continue
        es_grupos = bool(_RX_MARCA_Y_MODELO.search(primera)) or (
            primera == "vehiculos" and any(palabras(c) == "respaldo" for c in row))
        es_plana = palabras(_celda(row, 1)) == "vehiculo modelo" or primera == "producto servicio"
        if es_grupos or es_plana:
            esquema = {"modelo": 1 if es_plana and primera != "producto servicio" else 0,
                       "agrupado": es_grupos, "grupos": {}, "columnas": {}}
            grupo = "unidad"
            for col in range(1, len(row)):
                if es_grupos and limpiar(row[col]):
                    grupo = configuracion(row[col])
                esquema["grupos"][col] = {"clave": grupo, "rotulo": limpiar(row[col]) if es_grupos else "Unidad"}
                if es_grupos and not limpiar(row[col]):
                    previo = esquema["grupos"].get(col - 1)
                    esquema["grupos"][col]["rotulo"] = (previo["rotulo"] if previo else None) or grupo
                m = medio(row[col])
                if es_plana and m:
                    esquema["columnas"][col] = m
            if esquema["columnas"]:
                tiene_encabezado = True
            continue
        # Una marca es separador; nunca se toma como un vehículo sin precio.
        # 17/12: «RAM» tiene importes en su renglón: es la tarifa del vehículo, no el título de la marca.
        if (esquema["modelo"] if esquema else None) != 1 and primera in MARCAS and not (
                esquema and any(centavos(v) is not None for v in row[1:])):
            marca = MARCAS[primera]
            continue
        if not esquema:
            continue
        for col in range(1, len(row)):
            m = medio(row[col])
            if m and esquema["agrupado"] and col not in esquema["grupos"] and (col - 1) in esquema["grupos"]:
                esquema["grupos"][col] = dict(esquema["grupos"][col - 1])
            if m and col in esquema["grupos"]:
                esquema["columnas"][col] = m
                tiene_encabezado = True
        modelo = limpiar(_celda(row, esquema["modelo"]))
        if not modelo or medio(modelo):
            continue
        grupos: dict = {}
        for col in sorted(esquema["grupos"]):
            grupo = esquema["grupos"][col]
            if col <= esquema["modelo"]:
                continue
            if grupos.get(grupo["clave"]) is None:
                grupos[grupo["clave"]] = {"rotulo": grupo["rotulo"], "precios": {}, "columnas": {}}
            m = esquema["columnas"].get(col)
            if not m:
                continue
            valor = _celda(row, col)
            if centavos(valor) is not None:
                grupos[grupo["clave"]]["precios"][m] = valor
            grupos[grupo["clave"]]["columnas"][m] = {
                "columna": letra_columna(col), "celda": f"{letra_columna(col)}{index + 1}", "valor": valor}
        fuente = {}
        if "sheetId" in sheet:
            fuente["sheetId"] = sheet["sheetId"]
        fuente.update({"hoja": sheet.get("title"), "fila": index + 1, "modelo": modelo})
        filas.append({"modelo": modelo,
                      "marca": separar_marca(_celda(row, 0))["marca"] if esquema["modelo"] == 1 else marca,
                      "grupos": grupos, "fuente": fuente})
    return filas if tiene_encabezado else None


def ano_corto(valor: str) -> int:
    n = int(valor)
    return (2000 + n if n < 40 else 1900 + n) if len(valor) == 2 else n


_MESES = "enero|febrero|marzo|abril|mayo|junio|julio|agosto|septiembre|setiembre|octubre|noviembre|diciembre"
_RX_CLAUSULAS = _rx(r"\s*\/\s*")
_RX_TIENE_ANOS = _rx(r"\b(?:19|20)\d{2}\b|\b\d{2}\s*\+")
_RX_ALTERNATIVAS = _rx(r"\balternativas?\b")
_RX_LETRA = _rx(r"[a-z]")
_RX_HASTA_MES = _rx(r"\bhasta\s+(\d{1,2})\/(\d{2}|(?:19|20)\d{2})\b")
_RX_MES_NOMBRE = _rx(r"\b(hasta|desde)?\s*(" + _MESES + r")\s+((?:19|20)\d{2})\s*(\+|en adelante)?")
_RX_MES_GUION = _rx(r"\b(\d{1,2})\s*-\s*((?:19|20)\d{2})\s*\+")
_RX_LISTA_ANOS = _rx(r"\b(?:19|20)\d{2}(?:\s*\/\s*(?:19|20)\d{2})+\b")
_RX_ANO = _rx(r"(?:19|20)\d{2}")
_RX_ANO_BARRA_DIGITO = _rx(r"\b(?:19|20)\d{2}\s*\/\s*\d\b")
_RX_RANGO = _rx(r"\b((?:19|20)\d{2}|\d{2})\s*(?:-|hasta|al|a)\s*((?:19|20)\d{2}|\d{2})\b")
_RX_PREVIO_ENUM = _rx(r"\d\s*[-/]\s*$")
_RX_POSTERIOR_ENUM = _rx(r"^\s*[-/]\s*\d")
_RX_ACTUAL = _rx(r"\b((?:19|20)\d{2})\s*-\s*actual\b")
_RX_HASTA_ANO = _rx(r"\bhasta\s+((?:19|20)\d{2})\b")
_RX_DESDE_ANO = _rx(r"\bdesde\s+((?:19|20)\d{2})\b")
_RX_ANO_MAS = _rx(r"\b((?:19|20)\d{2}|\d{2})\s*(?:\+|en adelante)")
_RX_MAS_ANO = _rx(r"\+\s*((?:19|20)\d{2}|\d{2})\b")
_RX_ANO_ABIERTO = _rx(r"\b(?:19|20)\d{2}\s*-\s*(?=$|\))")
_RX_ANO_SUELTO = _rx(r"\b(?:19|20)\d{2}\b")
_RX_GENERACION = _rx(r"\bgen(?:eracion)?\s*\d+\b")


def describir_modelo(valor) -> dict:
    separado = separar_marca(valor)
    texto = separado["texto"]
    rangos: list[dict] = []
    # Una alternativa o una segunda cláusula de modelo puede tener sus propios
    # años. No se une ese alcance por OR con el rango del modelo solicitado.
    clausulas = _RX_CLAUSULAS.split(texto)
    tiene_anos = bool(_RX_TIENE_ANOS.search(texto))
    # Pedido de Mateo (1/12): «ALTERNATIVAS 13+» es otro año desde el que vale la fila, no una
    # duda. Va aparte (`alternativas`) para que el año del cliente alcance para cotizarla.
    por_alternativas = bool(_RX_ALTERNATIVAS.search(texto))
    estado = {"ambiguo": tiene_anos and len([c for c in clausulas if _RX_LETRA.search(c)]) > 1}
    fronteras: list[int] = []

    # La API recibe año, no mes: en el año de una frontera mensual se pide confirmar.
    def hasta_mes(m):
        mes, anio = m.group(1), m.group(2)
        if int(mes) < 1 or int(mes) > 12:
            estado["ambiguo"] = True
        y = ano_corto(anio)
        rangos.append({"min": 1900, "max": y})
        fronteras.append(y)
        return " "
    texto = _RX_HASTA_MES.sub(hasta_mes, texto)

    def mes_nombre(m):
        direccion, anio, abierto = m.group(1), m.group(3), m.group(4)
        y = int(anio)
        if direccion == "hasta":
            rangos.append({"min": 1900, "max": y})
        elif direccion == "desde" or abierto:
            rangos.append({"min": y, "max": 2100})
        else:
            rangos.append({"min": y, "max": y})
            estado["ambiguo"] = True
        fronteras.append(y)
        return " "
    texto = _RX_MES_NOMBRE.sub(mes_nombre, texto)

    def mes_guion(m):
        y = int(m.group(2))
        if int(m.group(1)) < 1 or int(m.group(1)) > 12:
            estado["ambiguo"] = True
        rangos.append({"min": y, "max": 2100})
        fronteras.append(y)
        return " "
    texto = _RX_MES_GUION.sub(mes_guion, texto)

    # Las listas con barras son años puntuales, nunca intervalos interpolados.
    def lista_anos(m):
        for y in (int(a) for a in _RX_ANO.findall(m.group(0))):
            rangos.append({"min": y, "max": y})
        return " "
    texto = _RX_LISTA_ANOS.sub(lista_anos, texto)

    def ano_barra(m):
        # Pedido de Mateo (1/12): con el año alcanza para cotizar. «2015/6» son 2015 y 2016
        # (tipo tapizado «RANGER 2015/6»). Antes era una descripción ambigua.
        y = int(_RX_ANO.search(m.group(0)).group(0))
        otro = y - y % 10 + int(m.group(0)[-1])
        if otro <= y:
            estado["ambiguo"] = True
            return " "
        rangos.extend({"min": a, "max": a} for a in (y, otro))
        return " "
    texto = _RX_ANO_BARRA_DIGITO.sub(ano_barra, texto)

    # Solo formatos de año presentes explícitamente; no se inventan generaciones.
    def rango(m):
        original, offset = m.string, m.start()
        # Renaul 9-11-12-18-19-21 enumera modelos; no años.
        if _RX_PREVIO_ENUM.search(original[:offset]) or _RX_POSTERIOR_ENUM.search(original[m.end():]):
            return m.group(0)
        minimo, maximo = ano_corto(m.group(1)), ano_corto(m.group(2))
        if minimo > maximo:
            estado["ambiguo"] = True
            return " "
        rangos.append({"min": minimo, "max": maximo})
        return " "
    texto = _RX_RANGO.sub(rango, texto)

    def actual(m):
        rangos.append({"min": int(m.group(1)), "max": 2100})
        return " "
    texto = _RX_ACTUAL.sub(actual, texto)

    def hasta_ano(m):
        rangos.append({"min": 1900, "max": int(m.group(1))})
        return " "
    texto = _RX_HASTA_ANO.sub(hasta_ano, texto)

    def desde_ano(m):
        rangos.append({"min": int(m.group(1)), "max": 2100})
        return " "
    texto = _RX_DESDE_ANO.sub(desde_ano, texto)

    def ano_abierto(m):
        rangos.append({"min": ano_corto(m.group(1)), "max": 2100})
        return " "
    texto = _RX_ANO_MAS.sub(ano_abierto, texto)
    texto = _RX_MAS_ANO.sub(ano_abierto, texto)

    def ano_incompleto(m):
        estado["ambiguo"] = True
        return " "
    texto = _RX_ANO_ABIERTO.sub(ano_incompleto, texto)

    # Un número que por sí solo nombra el modelo (Peugeot 2008) no es un año.
    def ano_suelto(m):
        if not palabras(m.string[:m.start()]):
            return m.group(0)
        rangos.append({"min": int(m.group(0)), "max": int(m.group(0))})
        return " "
    texto = _RX_ANO_SUELTO.sub(ano_suelto, texto)
    return {"marca": separado["marca"], "base": palabras(texto), "rangos": rangos,
            "ambiguo": estado["ambiguo"] or por_alternativas, "fronterasMensuales": fronteras,
            "alternativas": por_alternativas and not estado["ambiguo"]}


def contiene(texto: str, consulta: str) -> bool:
    return bool(consulta) and f" {consulta} " in f" {texto} "


def distancia(a: str, b: str) -> int:
    previa = list(range(len(b) + 1))
    for i in range(1, len(a) + 1):
        actual = [i]
        for j in range(1, len(b) + 1):
            actual.append(min(actual[j - 1] + 1, previa[j] + 1, previa[j - 1] + (0 if a[i - 1] == b[j - 1] else 1)))
        previa = actual
    return previa[len(b)]


def evidencia(row: dict, grupo: str) -> dict:
    g = row["grupos"].get(grupo)
    return {**row["fuente"], "configuracion": (g["rotulo"] if g else None) or grupo,
            "columnas": (g["columnas"] if g else None) or {}, "regla_cuotas": REGLA_CUOTAS}


def opciones(filas: list[dict]) -> list[dict]:
    mapa: dict = {}
    for row in filas:
        mapa[normal(row["modelo"])] = {"modelo": row["modelo"]}
    return list(mapa.values())[:12]


# Prueba del 21/11: paneles y espuma también son trabajos de taller (guion: «Tapicería, paneles,
# relleno y techo: CABA, no envío»).
_RX_SERVICIO = _rx(r"\b(?:relleno|limpieza|techo|tapizado|tapiceria|panel|paneles|espuma|espumas)\b")


def solo_taller(consulta) -> bool:
    """¿El trabajo se hace solo en el taller de CABA? Tapicería, espuma y los servicios de «Otros»."""
    if not objeto(consulta):
        return False
    producto = normal(consulta.get("producto"))
    if producto in ("tapiceria", "espuma"):
        return True
    return producto == "otros" and bool(
        _RX_SERVICIO.search(palabras(f"{consulta.get('modelo') or ''} {consulta.get('configuracion') or ''}")))
# Corrección del 20/11 (campaña de pruebas): configuraciones que en alfombra solo repiten el producto.
_ALFOMBRA_ENTERA = {"habitaculo", "completa", "completo", "juego", "todas", "de", "del", "el", "la", "las", "los"}


NO_ESTA_EN_LA_LISTA = "No encontré ese modelo o producto en la lista consultada."
# Los motivos que solo sirven con una lista de opciones al lado (ver `aclarar` en resolver).
_MOTIVOS_DE_LISTA = ("No encontré una coincidencia exacta.", "Encontré más de una variante.")
# Prueba del 21/11 (R26): antes era «Confirmá el año del vehículo para esta variante publicada.
# Opción publicada: …».
PREGUNTA_ANIO = "De qué año es tu vehículo?"
# 24/12, pedido de Mateo: la pregunta por el vehículo es siempre esta (el modelo escribió «Qué
# modelo de vehículo tenés?» en la conversación 10). Está también en el guion, pasos 2 y 3.
PREGUNTA_MODELO = "Qué modelo de vehículo buscas proteger y renovar?"
# Prueba del 21/11 (R06): «Unidad» es el nombre interno de la configuración de lo que no es un
# asiento. Si el modelo la copia de una cotización anterior, no dice nada.
# Lo que hace de una alfombra otra cosa que la de habitáculo común.
_RX_ALFOMBRA_AMPLIADA = re.compile(r"\bcombo\b|\bbaul\b|\bover ?mat\b|\b3ra fila\b|\btercera fila\b")
_RX_ASIENTOS = re.compile(r"\b(\d) (?:asientos|plazas|a)\b")
_SIN_CONFIGURACION = {"unidad", "unidades", "un", "una", "1"}


def _sin_cabina(rotulo) -> str:
    """El modelo sin marca, años ni cabina: «HILUX CABINA DOBLE - 2005/2015» y «HILUX 2026» son «hilux»."""
    return " ".join(p for p in describir_modelo(rotulo)["base"].split()
                    if p not in ("cabina", "cabinas", "cab", "doble", "simple"))


def _con_cuotas(precios: dict) -> dict:
    """Pone el importe de las cuotas. Excepción comercial explícita: cuotas usa la celda de
    transferencia, incluso en Otros, donde POSNET tiene un importe diferente. 1/12: si la fila trae
    la columna CREDITO (planilla de diciembre), las cuotas son ese importe. «credito» no queda como
    medio aparte."""
    credito = precios.pop("credito", None)
    if centavos(credito) is not None:
        precios["cuotas"] = credito
    elif "transferencia" in precios:
        precios["cuotas"] = precios["transferencia"]
    return precios


def _precios_para(row: dict, grupo: str, modalidad: str) -> dict:
    """Los precios que se cotizarían con esa fila (los mismos pasos que más abajo en resolver)."""
    g = row["grupos"].get(grupo)
    precios = dict((g["precios"] if g else None) or {})
    if modalidad == "envio":
        precios.pop("efectivo", None)
    return _con_cuotas(precios)


def fila_en_fundas(consulta: dict, modelo, fundas_a_medida, modalidad: str, cabina_cliente=None) -> dict | None:
    """La fila de fundas a medida que se cotizaría para ese nombre de vehículo, o None si no se define una."""
    if not fundas_a_medida or not modelo:
        return None
    pedida = {"producto": "fundas", "modelo": modelo, "cantidad": 1}
    if consulta.get("anio"):
        pedida["anio"] = consulta["anio"]
    fila = resolver(pedida, fundas_a_medida, modalidad, (), cabina_cliente)
    return fila if fila["estado"] == "cotizado" else None


def del_mismo_vehiculo(hallado: dict, consulta: dict, filas: list[dict], propia: dict, en_fundas) -> dict:
    """Lo hallado en la hoja TIPO TAPIZADO, sin las filas de otro vehículo parecido al del cliente.

    29/12, barrido del recorrido de fundas. Mateo: las dos opciones van si «su modelo de vehículo
    aparece en la lista de precios de tipo tapizado». Esa lista es corta y el buscador elige lo más
    parecido: a un Gol le daba el Gol Trend; a una Sharan, la Suran; y a una Range Rover, que se
    parece a Ranger, le pedía que repitiera el modelo. La hoja de fundas a medida tiene casi todos
    los autos: `propia` es la fila del cliente ahí y `en_fundas(nombre)`, la de cualquier nombre.

    Una fila es de otro vehículo si trae en el nombre algo que el cliente no escribió y, en fundas a
    medida, ese nombre es otra fila. Si el cliente no nombró la suya tal cual («polo», que puede ser
    un Polo Track), no se descarta nada.
    """
    from .vehiculos import agrega_al_nombre, sobrantes

    def nombre(row) -> str:
        return describir_modelo(row["modelo"])["base"]  # sin los años: «RANGER 2015/6» es «ranger»

    def es_la_suya(row) -> bool:
        otra = en_fundas(nombre(row))
        return otra is not None and normal(otra["modelo"]) == normal(propia["modelo"])

    indices = hallado["indices"]
    if hallado["estado"] == "confusion":
        quedan = [i for i in indices if es_la_suya(filas[i])]
    elif sobrantes(consulta.get("modelo"), propia["modelo"], propia.get("marca_fila"), consulta.get("configuracion")):
        return hallado
    else:
        quedan = [i for i in indices if not agrega_al_nombre(consulta.get("modelo"), nombre(filas[i]),
                                                             filas[i].get("marca")) or es_la_suya(filas[i])]
    if quedan == indices and hallado["estado"] != "confusion":
        return hallado
    return {"estado": "candidatas" if quedan else "no_encontrado", "indices": quedan}


def resolver(consulta: dict, filas: list[dict], modalidad: str, ofrecidas=(), cabina_cliente=None,
             fundas_a_medida=None) -> dict:
    # `ofrecidas` (corrección del 20/11): las opciones que la herramienta ya le ofreció al cliente
    # en turnos anteriores de la conversación, como las devuelve clave_opcion.
    # `fundas_a_medida` (29/12): las filas de esa hoja. En el tipo tapizado sirven para saber de qué
    # vehículo habla el cliente (ver del_mismo_vehiculo). Sin ellas se busca como siempre.
    item = {"producto": consulta["producto"], "modelo": consulta.get("modelo") or None,
            "estado": "requiere_aclaracion", "precios": {}, "cantidad": consulta["cantidad"], "fuentes": []}

    def aclarar(motivo, posibles=(), derivar=False):
        r = {**item, "motivo": motivo}
        if posibles:
            r["opciones"] = list(posibles)
        if len(posibles) < 2 and motivo.startswith(_MOTIVOS_DE_LISTA):
            # Ronda del 14/12 (D2), decisión de Mateo: al cliente no le llegan textos internos. «Confirmá
            # cuál de estas opciones corresponde» sin una lista para elegir (alfombra de Saveiro, que
            # solo tiene cabina simple) no es una pregunta: pasa a una persona.
            derivar = True
        if derivar:
            # Corrección del 20/11 (campaña de pruebas): esto no lo puede resolver el cliente.
            # El motivo no se le manda: el resumen para el modelo pide pasarlo a una persona.
            r["requiere_derivacion"] = "revision_especial"
        return r

    if modalidad == "envio" and (consulta["producto"] in ("tapiceria", "espuma") or (
            consulta["producto"] == "otros" and _RX_SERVICIO.search(palabras(consulta.get("modelo"))))):
        return {**item, "estado": "sin_precio",
                "motivo": "Este servicio se realiza de forma presencial en CABA y no está disponible para envío."}
    if consulta["producto"] != "cubrevolante" and not consulta.get("modelo"):
        return aclarar("Confirmá el nombre del producto o servicio que querés consultar." if consulta["producto"] == "otros"
                       else PREGUNTA_MODELO)
    if consulta["producto"] == "espuma" and configuracion(consulta.get("configuracion")) not in ("asiento", "respaldo"):
        return aclarar("Confirmá si necesitás espuma de asiento o de respaldo.",
                       [{"configuracion": "asiento"}, {"configuracion": "respaldo"}])
    busqueda = describir_modelo("CUBRE VOLANTE" if consulta["producto"] == "cubrevolante" else consulta.get("modelo"))
    ano_modelo = None
    if len(busqueda["rangos"]) == 1:
        # Pedido de Mateo (1/12): entre variantes decide el año. Si junto al modelo llegó un rango
        # («Duster 2017+», «Suran 2017-2019»), vale como el año en que arranca. Un «hasta 2015»
        # no dice el año.
        unico = busqueda["rangos"][0]
        ano_modelo = unico["min"] if unico["min"] > 1900 else None
    # Corrección del 20/11 (campaña de pruebas): si el año que dio el cliente no es el escrito en
    # el modelo (llegó «HILUX 2017», la variante de otra hoja, con anio 2020), vale el del
    # cliente. Antes se le pedía confirmar «el año escrito en el modelo», que él nunca escribió.
    anio = consulta.get("anio") or ano_modelo

    # Cambio pedido por Mateo el 16/11/2026. El buscador de n8n (coincide / cercana)
    # solo encontraba el vehículo escrito casi igual que en la planilla. Ahora elige
    # las filas vehiculos.buscar, que tolera cómo escribe la gente por WhatsApp. Desde
    # acá (años, configuración, variantes, precio) sigue el motor de n8n tal cual.
    from .vehiculos import (TEXTO_CONFUSION, TEXTO_SIN_MEDIDAS, cabina_dicha, cabina_sin_nombrar, misma_cabina,
                            nombra_la_cabeza, palabras_explicadas, sobrantes, solo_cabina)
    from .vehiculos import buscar as buscar_vehiculo

    # Prueba del 21/11 (R06, R40): la cabina que escribió el cliente, si la consulta no trae una.
    detalle_cabina = consulta.get("configuracion")
    if (cabina_cliente in ("simple", "doble") and consulta["producto"] not in ("otros", "cubrevolante")
            and not cabina_dicha(f"{consulta.get('modelo') or ''} cabina")
            and not cabina_dicha(consulta.get("configuracion"))):
        detalle_cabina = f"{consulta.get('configuracion') or ''} cabina {cabina_cliente}"

    def otra_cabina(row) -> bool:
        """Corrección del 20/11: la fila es de una cabina (simple o doble) que el cliente no nombró."""
        return cabina_sin_nombrar(row["modelo"], consulta.get("modelo"), detalle_cabina)

    # Corrección del 20/11 (campaña de pruebas): la configuración va aparte, por si nombra la cabina.
    modelo_buscado = "CUBRE VOLANTE" if consulta["producto"] == "cubrevolante" else consulta.get("modelo")
    hallado = buscar_vehiculo(modelo_buscado, filas, detalle_cabina)

    # Pedido de Mateo (30/11, conversación 27): si el cliente no dice «cabina simple», se cotiza
    # como doble cabina, en todas las hojas. Antes se le ofrecían todas las variantes con los
    # rótulos de la planilla («HILUX CABINA DOBLE - 2005/2015 o HILUX 2026 o HILUX CABINA SIMPLE»).
    # La fila que no nombra la cabina es la de doble cabina (la planilla solo aclara la simple).
    # Si de ese modelo solo hay filas de cabina simple (alfombra de Saveiro), sigue como antes.
    # «ambas»: el cliente nombró las dos cabinas (dos vehículos); no se sabe cuál es de cuál.
    nombro_cabina = bool(cabina_dicha(f"{consulta.get('modelo') or ''} cabina")
                         or cabina_dicha(consulta.get("configuracion"))
                         or cabina_cliente in ("simple", "doble", "ambas"))
    supone_doble = False
    if not nombro_cabina and consulta["producto"] not in ("otros", "cubrevolante"):
        con_doble = f"{consulta.get('configuracion') or ''} cabina doble".strip()
        doble = buscar_vehiculo(modelo_buscado, filas, con_doble)
        if doble["estado"] == "candidatas" and doble["indices"] and (
                set(doble["indices"]) != set(hallado["indices"]) or hallado["estado"] != "candidatas"
                # 14/12: las mismas filas, todas de doble cabina («Gol Saveiro» → Saveiro DOBLE CABINA).
                or all(cabina_dicha(filas[i]["modelo"]) == "doble" for i in doble["indices"])):
            familias = {_sin_cabina(filas[i]["modelo"]) for i in doble["indices"]}
            sin_cabina = [i for i in hallado["indices"] if i not in doble["indices"]
                          and not cabina_dicha(filas[i]["modelo"]) and _sin_cabina(filas[i]["modelo"]) in familias]
            hallado = {"estado": "candidatas", "indices": doble["indices"] + sin_cabina}
            detalle_cabina = con_doble
            supone_doble = True
    es_tapizado = consulta["producto"] == "tipo tapizado"
    sin_medidas = {**item, "estado": "no_encontrado", "motivo": TEXTO_SIN_MEDIDAS}

    def en_fundas(nombre):
        return fila_en_fundas(consulta, nombre, fundas_a_medida, modalidad, cabina_cliente)

    propia = en_fundas(consulta.get("modelo")) if es_tapizado else None
    if propia and hallado["indices"]:
        hallado = del_mismo_vehiculo(hallado, consulta, filas, propia, en_fundas)
    # Corrección del 20/11 (campaña de pruebas): con opciones y el año dado, primero decide el año.
    en_duda = hallado["estado"] == "opciones" and bool(hallado["indices"])
    if not en_duda and (hallado["estado"] != "candidatas" or not hallado["indices"]):
        # Textos de Mateo (16/11): si se confundió, que repita el vehículo; si el vehículo
        # no está, que pase por el taller a tomar las medidas (fundas y tipo tapizado).
        # Prueba del 21/11 (R46): en tipo tapizado la lista es corta. Un vehículo que no se
        # parece a ninguna fila casi siempre es un auto de verdad sin esa tarifa (Sandero Stepway),
        # no una confusión del cliente: va el texto de «no contamos con las medidas».
        # Lo mismo vale para las otras listas cortas (alfombras, funda de baúl, cobertores, espuma):
        # ahí pasa a una persona. En fundas a medida y tapicería, que tienen casi todos los autos,
        # algo que no se parece a nada sí se le pide de nuevo.
        sin_parecidos = hallado["estado"] == "confusion" and not hallado["indices"]
        lista_corta = consulta["producto"] not in ("fundas", "tapiceria")
        if consulta["producto"] in ("otros", "cubrevolante"):
            motivo = NO_ESTA_EN_LA_LISTA
        elif hallado["estado"] == "confusion" and not (lista_corta and sin_parecidos):
            motivo = TEXTO_CONFUSION
        elif consulta["producto"] in ("fundas", "tipo tapizado"):
            motivo = TEXTO_SIN_MEDIDAS
        else:
            motivo = NO_ESTA_EN_LA_LISTA
        if motivo == NO_ESTA_EN_LA_LISTA:
            # Prueba del 21/11 (R32): ese texto de sistema ya no se le manda al cliente. Lo que no
            # está en la lista (un techo, una funda de baúl para ese auto) pasa a una persona.
            return {**item, "estado": "no_encontrado", "motivo": motivo, "requiere_derivacion": "revision_especial"}
        return {**item, "estado": "no_encontrado", "motivo": motivo}
    candidatas = [filas[i] for i in hallado["indices"]]
    # Pedido de Mateo (1/12): entre las variantes de un mismo modelo decide el año, sin preguntar
    # cuál. Son variantes si todas explican las mismas palabras del cliente («208» y «208 GT»).
    # «Corolla G12» y «T-Cross» para «Corolla Cross» no lo son: cada una explica una palabra
    # distinta, son dos vehículos y ahí se sigue preguntando cuál.
    mismo_modelo = not en_duda and len({palabras_explicadas(consulta.get("modelo"), row["modelo"], row.get("marca"))
                                        for row in candidatas}) == 1
    if mismo_modelo:
        # Tampoco es una variante otro vehículo que solo comparte una palabra: si el cliente dijo
        # «Raptor», «Ford F-150 Raptor» no es una variante de «Ford Raptor».
        propias = [row for row in candidatas
                   if nombra_la_cabeza(consulta.get("modelo"), row["modelo"], row.get("marca"))]
        if propias and len(propias) < len(candidatas):
            candidatas = propias
    if consulta["producto"] == "alfombra" and not _RX_ALFOMBRA_AMPLIADA.search(
            palabras(f"{consulta.get('modelo') or ''} {consulta.get('configuracion') or ''}")):
        # 17/12: la alfombra sin más es la de habitáculo, como en los demás vehículos. Para la SW4 se
        # cotizaba el combo con baúl («SW4 SC Combo 5 Asientos») sin que el cliente lo pidiera.
        comunes = [row for row in candidatas if not _RX_ALFOMBRA_AMPLIADA.search(palabras(row["modelo"]))]
        candidatas = comunes or candidatas
    elif consulta["producto"] == "alfombra":
        # «Combo 7 asientos» no es el combo de 5.
        dichos = _RX_ASIENTOS.findall(palabras(f"{consulta.get('modelo') or ''} {consulta.get('configuracion') or ''}"))
        de_esos = [row for row in candidatas if set(dichos) & set(_RX_ASIENTOS.findall(palabras(row["modelo"])))]
        candidatas = de_esos or candidatas
    todas_por_modelo = candidatas
    def rangos_de(row) -> list:
        """Los años que cubre la fila.

        Regla de Mateo: una fila con un año suelto («Renegade 2013», «Tracker 2010») vale desde
        ese año en adelante, hasta el año anterior al de la fila siguiente del mismo vehículo
        (HILUX 2013 cubre 2013 a 2016 si existe HILUX 2017). El 25/11 la pidió para TIPO TAPIZADO
        y el 1/12, para todos los productos. Los rangos escritos («2017-2019», «hasta 2015») quedan
        como están.
        """
        rangos = describir_modelo(row["modelo"])["rangos"]
        inicios = sorted({r["min"] for otra in todas_por_modelo for r in describir_modelo(otra["modelo"])["rangos"]})
        return [{**r, "max": next((i - 1 for i in inicios if i > r["min"]), 2100)} if r["min"] == r["max"] else r
                for r in rangos]

    if anio:
        candidatas = [row for row in candidatas if not describir_modelo(row["modelo"])["rangos"] or any(
            r["min"] <= anio <= r["max"] for r in rangos_de(row))]
        # Corrección del 20/11 (campaña de pruebas): una fila sin años pero de una cabina que el
        # cliente no nombró (HILUX CABINA SIMPLE) no es «la de siempre». No absorbe un año que
        # las demás no cubren, ni compite con la fila general de ese año (HILUX 2026).
        con_anos = [row for row in candidatas if describir_modelo(row["modelo"])["rangos"]]
        if any(not otra_cabina(row) for row in con_anos) or (
                not con_anos and len(candidatas) < len(todas_por_modelo)):
            candidatas = [row for row in candidatas if describir_modelo(row["modelo"])["rangos"]
                          or not otra_cabina(row)]
        if not candidatas and es_tapizado:
            # 29/12 (Mateo): «si elige las fundas tipo tapizado y sus medidas no están, hay que
            # invitarlo a pasar por el taller». La lista dice desde qué año hay medidas: antes de ese
            # año no las hay. Pasaba a Candela sin respuesta (Ranger 2012, Onix 2014, Tracker 2023).
            return sin_medidas
        if not candidatas:
            return aclarar("El año indicado no está cubierto por las variantes publicadas.",
                           opciones(todas_por_modelo), derivar=True)
        # Una fila con años que cubre el del cliente es más específica que la fila del
        # mismo nombre sin años (DUSTER frente a DUSTER 2017+). Otros nombres no se descartan.
        # Corrección del 20/11 (campaña de pruebas): otra generación del mismo modelo es el mismo
        # nombre. Con ONIX GEN 2 (2020+) cubriendo el año, ONIX GEN 1 queda descartada.
        def sin_generacion(row):
            return palabras(_RX_GENERACION.sub(" ", describir_modelo(row["modelo"])["base"]))

        especificas = {sin_generacion(row) for row in candidatas if describir_modelo(row["modelo"])["rangos"]}
        if especificas:
            candidatas = [row for row in candidatas if describir_modelo(row["modelo"])["rangos"]
                          or sin_generacion(row) not in especificas]
    # 29/12: una fila sin ningún importe no compite con la que lo tiene, si es del mismo vehículo:
    # «Chery Tiggo» son dos filas, «TIGGO 3» vacía y «TIGGO 3 - 5» con el precio, y preguntaba el año
    # y pasaba a Candela. «FOCUS 3» no es del mismo vehículo que «TIGGO 3».
    con_importe = [set(palabras(row["modelo"]).split()) for row in candidatas
                   if any(g["precios"] for g in row["grupos"].values())]
    candidatas = [row for row in candidatas if any(g["precios"] for g in row["grupos"].values())
                  or not any(set(palabras(row["modelo"]).split()) <= otra for otra in con_importe)]
    # Corrección del 20/11 (campaña de pruebas): si ya se le ofrecieron estas opciones y ahora llega
    # el nombre exacto de una (208 frente a 208 GT, DUSTER frente a DUSTER 2017+), es esa. No se
    # vuelve a preguntar ni, más abajo, se le pide confirmar el año de la variante que eligió.
    pedida = clave_opcion(consulta.get("modelo"))
    elegida = [row for row in candidatas if clave_opcion(row["modelo"]) == pedida] if pedida in ofrecidas else []
    es_asiento = consulta["producto"] in ASIENTOS
    if es_asiento:
        grupo = configuracion(consulta.get("configuracion") or "5 plazas")
    elif consulta["producto"] == "espuma":
        grupo = configuracion(consulta.get("configuracion"))
    else:
        grupo = "unidad"

    if propia and grupo == "5 plazas" and not any(
            (row["grupos"].get(grupo) or {}).get("precios") for row in candidatas):
        # 29/12: está en la lista de tipo tapizado pero sin el juego completo (PARTNER 2018, sin importes;
        # DUSTER, solo las delanteras), y en fundas a medida es un auto de cinco plazas: no hay medidas.
        return sin_medidas

    def mismo_precio(varias_filas) -> bool:
        return len({json.dumps(_precios_para(row, grupo, modalidad), sort_keys=True) for row in varias_filas}) == 1

    def sobra(row) -> int:
        neutras = frozenset(_ALFOMBRA_ENTERA | {"todos", "todas"}) if consulta["producto"] == "alfombra" else frozenset()
        return sobrantes(consulta.get("modelo"), row["modelo"], row.get("marca"), detalle_cabina, neutras)

    colapsado = False
    if elegida:
        candidatas = elegida
    elif (en_duda and es_asiento and len(candidatas) > 1 and len({row.get("marca") for row in candidatas}) == 1
          and all(nombra_la_cabeza(consulta.get("modelo"), row["modelo"], row.get("marca")) and not otra_cabina(row)
                  for row in candidatas) and mismo_precio(candidatas)):
        # 17/12: «Gol Power» ofrecía «Gol, Gol Trend o Gol Country?», que valen lo mismo. Son variantes
        # del modelo que nombró el cliente: se define una sin preguntar (D2 del 14/12).
        candidatas = [min(candidatas, key=sobra)]
        colapsado = True
    elif en_duda and not (len(candidatas) == 1 and len(todas_por_modelo) > 1):
        # Ninguna era segura: se ofrecen las que el año no descartó. Si quedó una sola, es esa.
        return aclarar("No encontré una coincidencia exacta. Confirmá cuál de estas opciones corresponde.",
                       opciones(candidatas))
    if not es_asiento and consulta["producto"] != "espuma" and consulta.get("configuracion"):
        detalle = palabras(consulta["configuracion"])
        # Corrección del 20/11 (campaña de pruebas): la cabina coincide aunque la planilla la
        # escriba en otro orden («cabina doble» = DOBLE CABINA).
        # Prueba del 21/11 (R06): la fila que no dice cabina es la de doble cabina (la planilla
        # solo aclara «Cabina Simple»). La fila de la otra cabina ya la descartó el buscador.
        filtradas = [row for row in candidatas if contiene(palabras(row["modelo"]), detalle)
                     or misma_cabina(row["modelo"], consulta["configuracion"])
                     or (cabina_dicha(consulta["configuracion"]) == "doble" and solo_cabina(consulta["configuracion"])
                         and not cabina_dicha(row["modelo"]))]
        if not filtradas and all(p in _SIN_CONFIGURACION for p in detalle.split()):
            filtradas = candidatas
        # Corrección del 20/11 (campaña de pruebas): la alfombra termoformada ya es de habitáculo.
        # «habitáculo», «completa» o «juego» repiten el producto y no eligen una fila: se ignoran.
        if not filtradas and consulta["producto"] == "alfombra" and all(
                p in _ALFOMBRA_ENTERA for p in detalle.split()):
            filtradas = candidatas
        if not filtradas:
            return aclarar("La configuración indicada necesita confirmación para este producto.",
                           opciones(candidatas), derivar=True)
        candidatas = filtradas
    # Pedido de Mateo (30/11): con la doble cabina supuesta, si quedan variantes del mismo modelo
    # (HILUX CABINA DOBLE - 2005/2015 y HILUX 2026) y valen lo mismo, no hace falta elegir: se
    # cotiza. Si el precio cambia con el año, se pregunta el año, sin la lista de rótulos.
    #
    # Pedido de Mateo (1/12, conversación 14): vale para cualquier modelo con más de una fila, en
    # todos los productos. No se le ofrece la lista («208 GT o 208?», «Peugeot 208 Generacion 1
    # (2014-2020) ALTERNATIVAS 13+ o Peugeot 208 Generacion 2 2020+?»): lo único que se pregunta
    # es el año. Con el año se cotiza la fila que arranca en ese año o antes («Tracker 2010» para
    # una Tracker 2017 si la siguiente es «Tracker 2020»). Lo que el año no distingue, porque la
    # planilla no trae años («208» y «208 GT»), se resuelve por la fila que el cliente nombró tal
    # cual; si tampoco alcanza, pasa a una persona.
    def distintas(varias_filas) -> bool:
        return len({normal(row["modelo"]) for row in varias_filas}) > 1

    def inicio(row):
        """El año desde el que vale la fila para este cliente (None si la fila no trae años)."""
        desde = [r["min"] for r in rangos_de(row) if not anio or r["min"] <= anio <= r["max"]]
        return max(desde) if desde else None

    def con_cada_anio() -> list[dict]:
        """La misma consulta con cada año que puede cambiar algo: los bordes de las filas, uno viejo y uno nuevo."""
        bordes = {r[k] + d for row in todas_por_modelo for r in describir_modelo(row["modelo"])["rangos"]
                  for k in ("min", "max") for d in (-1, 0, 1)}
        return [resolver({**consulta, "anio": a}, filas, modalidad, ofrecidas, cabina_cliente, fundas_a_medida)
                for a in sorted({a for a in bordes if 1980 <= a <= 2027} | {1995, 2026})]

    def igual_con_cualquier_anio() -> dict | None:
        """17/12: la cotización, si con todos los años posibles sale el mismo importe.

        «208» tiene dos filas sin años (208 y 208 GT, más cara) y con cualquier año se cotiza la 208;
        «Ranger» y «Nueva Ranger (2016+)» valen lo mismo. Preguntar el año no cambiaba nada: se
        cotiza (D2 del 14/12: se define un modelo y, si el año varía, lo ve Candela). Si algún año
        cambia el importe o no tiene precio, se sigue preguntando.
        """
        salen = con_cada_anio()
        if any(r["estado"] != "cotizado" for r in salen) or len(
                {json.dumps(r["precios"], sort_keys=True) for r in salen}) != 1:
            return None
        return min(salen, key=lambda r: sobrantes(consulta.get("modelo"), r["modelo"], r.get("marca_fila"), detalle_cabina))

    # Si el cliente nombró las dos cabinas (dos vehículos), no se sabe cuál es de cuál: sigue como antes.
    if distintas(candidatas) and not elegida and (mismo_modelo or supone_doble) and cabina_cliente != "ambas":
        if anio and not mismo_precio(candidatas):
            fechadas = [row for row in candidatas if inicio(row) is not None]
            if fechadas:
                # La fila con años que cubre el del cliente le gana a la que no dice años, y entre
                # las que lo cubren, la que arrancó último (KANGOO 2015 + frente a KANGOO HASTA 2015).
                tope = max(inicio(row) for row in fechadas)
                candidatas = [row for row in fechadas if inicio(row) == tope]
        if distintas(candidatas) and not mismo_precio(candidatas):
            if not anio:
                return igual_con_cualquier_anio() or aclarar(PREGUNTA_ANIO)
            menos = min(sobra(row) for row in candidatas)
            nombradas = [row for row in candidatas if sobra(row) == menos]
            if distintas(nombradas) and not mismo_precio(nombradas):
                return aclarar("Encontré más de una variante. Confirmá cuál corresponde a tu vehículo.",
                               opciones(candidatas), derivar=True)
            candidatas = nombradas
        if distintas(candidatas):
            # Valen lo mismo: no hace falta elegir. Se cotiza con la de doble cabina si se supuso
            # la cabina, y si no con la más cercana a lo que dijo el cliente.
            candidatas = [min(candidatas, key=lambda row: (
                not (supone_doble and cabina_dicha(row["modelo"]) == "doble"), sobra(row)))]
            colapsado = True
    if not any(grupo in row["grupos"] for row in candidatas):
        disponibles = list(dict.fromkeys(
            g for row in candidatas for g in js_claves(row["grupos"]) if row["grupos"][g]["precios"]))
        # Ronda del 14/12 (D2): con una sola opción no hay nada para elegir; pasa a una persona.
        return aclarar("Confirmá la configuración entre las opciones disponibles para este modelo.",
                       [{"configuracion": c} for c in disponibles], derivar=len(disponibles) < 2)
    grupos: dict[str, dict] = {}
    for row in candidatas:
        g = row["grupos"].get(grupo)
        precios = dict((g["precios"] if g else None) or {})
        if modalidad == "envio":
            precios.pop("efectivo", None)
        precios = _con_cuotas(precios)
        clave = json.dumps([normal(row["modelo"]), grupo, precios], ensure_ascii=False, separators=(",", ":"))
        if clave not in grupos:
            grupos[clave] = {"row": row, "precios": precios, "fuentes": []}
        grupos[clave]["fuentes"].append(evidencia(row, grupo))
    item["fuentes"] = [f for g in grupos.values() for f in g["fuentes"]]
    if len(grupos) != 1:
        conflicto = len({normal(row["modelo"]) for row in candidatas}) == 1
        return aclarar("Hay importes distintos publicados para el mismo producto. Hay que confirmar el precio." if conflicto
                       else "Encontré más de una variante. Confirmá cuál corresponde a tu vehículo.", opciones(candidatas),
                       derivar=conflicto)  # D2 (14/12): eso no lo resuelve el cliente
    elegido = next(iter(grupos.values()))
    if otra_cabina(elegido["row"]):
        # Corrección del 20/11 (campaña de pruebas): quedó una sola fila, pero es de una cabina
        # que el cliente no nombró. No se cotiza por descarte: se le confirma.
        return aclarar("No encontré una coincidencia exacta. Confirmá cuál de estas opciones corresponde.",
                       opciones(candidatas), derivar=True)  # D2 (14/12): sin texto de sistema
    descripcion = describir_modelo(elegido["row"]["modelo"])
    # Ronda del 14/12 (D2), decisión de Mateo: «nada de ambigüedades, tiene que definir un modelo
    # siempre; si el año varía, Candela se encarga más adelante». Quedó una sola fila: se cotiza esa,
    # aunque su rótulo sea difícil de leer («Polo / Polo track +2018 (Hachback 5 puertas)») o el año
    # caiga en el cambio de modelo. Antes salía «La descripción de años está incompleta o es
    # ambigua. Hay que confirmar la variante. Opción publicada: …» y después pasaba a Candela.
    # Conversación 14 (24/11): una fila sin ningún importe (tipo tapizado «PARTNER 2018») no tiene
    # nada para cotizar con ningún año. No se pregunta el año: sigue hasta «sin precio», que pasa
    # a una persona. Antes se preguntaba y, con la respuesta, la conversación pasaba igual.
    if not anio and descripcion["rangos"] and not elegida and elegido["precios"] and not colapsado:
        return aclarar(PREGUNTA_ANIO, opciones(candidatas))
    if es_tapizado and modalidad == "envio" and not anio and not elegida and elegido["precios"] and any(
            r["estado"] != "cotizado" for r in con_cada_anio()):
        # 29/12 (Mateo): con envío, si para saber si hay medidas hace falta el año, «hay que preguntar
        # el año». Todas las filas de Ranger valen lo mismo y por eso no se preguntaba, pero arrancan
        # en 2015: sin el año se le ofrecía el tipo tapizado a una de 2010. En el taller no hace
        # falta: las medidas se pueden tomar.
        return aclarar(PREGUNTA_ANIO, opciones(candidatas))
    plazas_fila = _RX_PLAZAS.search(palabras(elegido["row"]["modelo"]))
    if es_asiento and grupo == "5 plazas" and plazas_fila and int(plazas_fila.group(1)) != 5:
        return aclarar("La cantidad de plazas del modelo no coincide con la configuración de la tarifa. "
                       "Hay que confirmarla antes de cotizar.", opciones(candidatas), derivar=True)  # D2 (14/12)
    g = elegido["row"]["grupos"].get(grupo)
    rotulo = (g["rotulo"] if g else None) or grupo
    result = {**item, "modelo": elegido["row"]["modelo"], "configuracion": rotulo, "precios": elegido["precios"],
              "fuentes": elegido["fuentes"], "estado": "cotizado" if elegido["precios"] else "sin_precio"}
    if elegido["row"].get("marca"):
        # 8/12: la marca del bloque de la planilla, para nombrar «Peugeot 208» y no «208 2019».
        result["marca_fila"] = elegido["row"]["marca"]
    sueltos = [r["min"] for r in descripcion["rangos"] if r["min"] == r["max"]]
    rotulo_fila = js_str(elegido["row"]["modelo"])
    if colapsado and supone_doble:
        # Valía lo mismo para todos los años: se nombra sin los años de la fila («Hilux Cabina Doble»).
        result["modelo_visible"] = describir_modelo(elegido["row"]["modelo"])["base"]
    elif colapsado:
        # Varias filas del mismo modelo que valen lo mismo: se nombra como lo pidió el cliente,
        # no con el rótulo de una de ellas («Peugeot 208 Generacion 2 2020+»).
        pedido_como = " ".join(p.upper() if p.upper() in _SIGLAS else p for p in limpiar(consulta.get("modelo")).split())
        marca_fila = separar_marca(rotulo_fila)["marca"]
        if pedido_como and marca_fila and not separar_marca(pedido_como)["marca"]:
            pedido_como = f"{marca_fila} {pedido_como}"  # la alfombra «para Peugeot 2008», no «para 2008»
        result["modelo_visible"] = pedido_como or rotulo_fila
    elif descripcion["alternativas"]:
        # «Peugeot 208 Generacion 1 (2014-2020) ALTERNATIVAS 13+»: lo de «alternativas» es una nota.
        corte = _RX_ALTERNATIVAS.search(normal(rotulo_fila))
        result["modelo_visible"] = limpiar(rotulo_fila[:corte.start()] if corte else rotulo_fila) or rotulo_fila
    elif anio and sueltos and len(sueltos) == len(descripcion["rangos"]) and anio not in sueltos:
        # La fila «Renegade 2013» cotiza una Renegade 2017: al cliente se le nombra con su año
        # (desde el 1/12, en todos los productos). «2005/2015» también queda en el año del cliente.
        lista = _RX_LISTA_ANOS.search(rotulo_fila) or _RX_ANO_BARRA_DIGITO.search(rotulo_fila)
        result["modelo_visible"] = (rotulo_fila[:lista.start()] + str(anio) + rotulo_fila[lista.end():] if lista
                                    else rotulo_fila.replace(str(sueltos[0]), str(anio), 1))
    if result["estado"] == "sin_precio":
        result["motivo"] = "La lista no tiene un precio numérico disponible para esta configuración y modalidad."
        result["requiere_derivacion"] = "revision_especial"  # Corrección del 20/11: pasa a una persona
    return result


def dinero(valor) -> str:
    """`'$' + valor.toLocaleString('es-AR', ...)`: punto de miles; decimales solo si no es entero."""
    if es_entero(valor):
        return "$" + f"{int(valor):,}".replace(",", ".")
    d = Decimal(repr(float(valor))).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
    signo = "-" if d < 0 else ""
    entero, decimales = f"{abs(d):f}".split(".")
    return "$" + signo + f"{int(entero):,}".replace(",", ".") + "," + decimales


# Cambios que pidió Mateo el 16/11/2026. El resto del motor es el port de n8n.
# - Ninguna cotización termina con una pregunta: se da la información y el
#   cliente sigue la conversación.
# - Con envío, el juego completo de fundas a medida sale con este texto fijo.
#   El importe sale de la planilla (columna de transferencia del juego
#   completo). El 10% no se calcula acá.
COTIZACION_FUNDAS_ENVIO = (
    "El juego completo de fundas en cuero automotor y a medida tiene un valor de {importe}{vehiculo} "
    "en el diseño y color que elijas.\n\n"
    "Abonando en transferencia tenes un 10% de descuento realizando una seña en el encargo "
    "y el restante previo a su envio.(abonas en dos partes)\n\n"
    "También podes abonar en 3 cuotas sin interés los días miércoles y sábado en el precio indicado"
)
# Pedido de Mateo del 24/11/2026 (conversación 14 de Chatwoot). Los textos son de él.
# - El mismo producto para varios vehículos no repite el mensaje completo: el primero lleva su
#   texto de siempre y cada uno de los siguientes, una línea corta.
# - Con el texto fijo de envío, el primero dice de qué vehículo es el precio («… un valor de $X
#   para tu Hilux en el diseño…») y cada vehículo siguiente va en un mensaje aparte, sin punto
#   final. En los demás casos los siguientes van en el mismo mensaje, en párrafo aparte.
# - Se dice «tu» y no «la/el» para no errarle al género del vehículo.
PARA_TU_VEHICULO = " para tu {vehiculo}"
OTRO_VEHICULO_CON_ENVIO = "Para tu {vehiculo} tiene un valor de {importe}"
OTRO_VEHICULO = "Para tu {vehiculo} sale {importe}."
# - Con más de un vehículo en el pedido, la pregunta por el año dice de cuál.
PREGUNTA_ANIO_DE = "De qué año es tu {vehiculo}?"
# Ronda del 14/12 (D6), decisión de Mateo: la pregunta por el año dice por qué se pregunta («De que
# año es tu vehiculo, pregunta para confirmar que contemos con las medidad para la alfombra»).
RAZON_DEL_ANIO = " Pregunto para confirmar que contemos con las medidas para {producto}"
RAZON_DEL_ANIO_SIN_PRODUCTO = " Pregunto para confirmar que contemos con las medidas"
_PRODUCTO_DE_LA_RAZON = {
    "fundas": "las fundas", "tipo tapizado": "las fundas tipo tapizado", "alfombra": "la alfombra",
    "funda de baul": "la funda de baúl", "tapiceria": "el tapizado",
}
# Lo que no lleva vehículo: en «otros» el modelo es el nombre del artículo.
_SIN_VEHICULO = ("otros", "cubrevolante")


def lleva_texto_de_envio(item: dict, pedido: dict) -> bool:
    """¿Es un juego completo de fundas a medida, cotizado, con envío y sin medio raro?"""
    if pedido.get("modalidad") != "envio" or pedido.get("metodo_pago") not in ("transferencia", "cuotas"):
        return False
    return (item["producto"] == "fundas" and item["estado"] == "cotizado" and item["cantidad"] == 1
            and configuracion(item.get("configuracion")) == "5 plazas"
            and centavos(item["precios"].get("transferencia")) is not None)


# 1/12 (promo de diciembre): el juego completo de fundas a medida y de tipo tapizado, de a un
# juego, sale con el texto de Mateo de su modalidad. En el taller el valor es el de EFECTIVO y con
# envío el de TRANSFERENCIA, con cualquier medio pedido: el texto ya dice cómo se paga.
_TEXTOS_DE_DICIEMBRE = {
    ("fundas", "caba"): promo_dic.FUNDAS_TALLER, ("fundas", "envio"): promo_dic.FUNDAS_ENVIO,
    ("tipo tapizado", "caba"): promo_dic.TAPIZADO_TALLER, ("tipo tapizado", "envio"): promo_dic.TAPIZADO_ENVIO,
}


def importe_de_diciembre(item: dict, pedido: dict):
    """El valor que dice el texto de diciembre: efectivo en el taller, transferencia con envío."""
    return item["precios"].get("efectivo" if pedido.get("modalidad") == "caba" else "transferencia")


def cuota_de_diciembre(item: dict) -> int:
    """El valor de cada una de las 3 cuotas: el total en cuotas dividido por 3, para arriba, en pesos."""
    return -(-centavos(item["precios"]["cuotas"]) // 300)


def texto_de_diciembre(item: dict, pedido: dict, promo: bool) -> str | None:
    """El texto de la promo de diciembre para el ítem, o None si no le toca (1/12)."""
    texto = _TEXTOS_DE_DICIEMBRE.get((item["producto"], pedido.get("modalidad")))
    if (not promo or texto is None or item["estado"] != "cotizado" or item["cantidad"] != 1
            or configuracion(item.get("configuracion")) != "5 plazas"
            or pedido.get("metodo_pago") not in ("transferencia", "efectivo", "cuotas")):
        return None
    if centavos(importe_de_diciembre(item, pedido)) is None or centavos(item["precios"].get("cuotas")) is None:
        return None
    return texto


def clave_vehiculo(modelo) -> str:
    """Un vehículo como lo nombra el pedido, para saber si dos consultas hablan del mismo.

    Sin la marca, sin el año y sin espacios: «Eco Sport», «Ford Ecosport» y «eco sport 2015» son uno.
    """
    return (describir_modelo(modelo)["base"] or clave_opcion(modelo)).replace(" ", "")


def vehiculos_del_pedido(consultas) -> list[str]:
    """Los vehículos distintos que nombra un pedido, como los devuelve clave_vehiculo."""
    claves: list[str] = []
    for consulta in consultas or []:
        if not objeto(consulta) or consulta.get("producto") in _SIN_VEHICULO or not consulta.get("modelo"):
            continue
        clave = clave_vehiculo(consulta["modelo"])
        if clave and clave not in claves:
            claves.append(clave)
    return claves


def es_pregunta_de_anio(texto) -> bool:
    """¿El texto es la pregunta por el año, con el vehículo nombrado o sin nombrar?"""
    antes, despues = PREGUNTA_ANIO_DE.split("{vehiculo}")
    if isinstance(texto, str) and RAZON_DEL_ANIO_SIN_PRODUCTO in texto:
        texto = texto[:texto.index(RAZON_DEL_ANIO_SIN_PRODUCTO)]
    return isinstance(texto, str) and (texto == PREGUNTA_ANIO or (
        texto.startswith(antes) and texto.endswith(despues) and len(texto) > len(antes) + len(despues)))

_SIGLAS = {"VW", "BMW", "BAIC", "BYD", "JAC", "JMC", "GWM", "DFSK", "MG", "DS", "RAM", "GTI", "GLI", "GLX", "GTS",
           "GT", "HDI", "TDI", "TSI", "SUV", "SW", "HRV", "CRV", "AMG"}
_ENLACES = {"de", "del", "con", "sin", "y", "a", "al", "desde", "hasta", "en", "para"}


def _letra_o_numero(c: str) -> bool:
    return unicodedata.category(c)[0] in ("L", "N")


def _capitalizar_palabra(palabra: str, posicion: int) -> str:
    if any(c in "0123456789" for c in palabra) or palabra.upper() in _SIGLAS:
        return palabra
    if palabra != palabra.upper() and palabra != palabra.lower():
        return palabra
    baja = palabra.lower()
    if posicion > 0 and baja in _ENLACES:
        return baja
    if ord(baja[0]) > 0xFFFF:
        # charAt(0) en JS toma medio par sustituto y lo deja igual.
        return baja
    return baja[0].upper() + baja[1:]


# Corrección del 20/11 (campaña de pruebas): una nota interna de la planilla dentro del nombre
# («KANGOO Viejo y Nuevo ( Que años? ») no se le muestra al cliente. Es nota interna un
# paréntesis con «?» o un paréntesis sin cerrar; «(2020+)» y «(Todos)» quedan como están.
_RX_NOTA_INTERNA = _rx(r"\([^()]*\?[^()]*\)|\([^()]*$")


def nombre_limpio(valor) -> str:
    """El nombre de una fila sin la nota interna de la planilla."""
    return limpiar(_RX_NOTA_INTERNA.sub(" ", limpiar(valor)))


def clave_opcion(valor) -> str:
    """Un nombre de fila como se compara con el que eligió el cliente.

    Sin la marca adelante (el cliente la agrega o la saca), sin nota interna, signos ni mayúsculas.
    """
    return palabras(texto_plano(separar_marca(nombre_limpio(valor))["texto"]))


def modelo_legible(valor) -> str:
    """Solo presentación: conserva intactos modelo, fuente, rango y precios del resultado."""
    texto = texto_plano(nombre_limpio(valor))
    partes: list[str] = []
    i = 0
    while i < len(texto):
        if _letra_o_numero(texto[i]):
            j = i
            while j < len(texto) and _letra_o_numero(texto[j]):
                j += 1
            partes.append(_capitalizar_palabra(texto[i:j], i))
            i = j
        else:
            partes.append(texto[i])
            i += 1
    return "".join(partes)


_RX_N_PLAZAS = _rx(r"^\d+ plazas$")


def descripcion_natural(item: dict, para: str | None = None) -> str:
    """El producto en palabras. `para` nombra el vehículo («para Etios»); sin pasar, el nombre de la fila."""
    modelo = modelo_legible(item.get("modelo_visible") or item.get("modelo"))
    if para is None:
        para = " para " + modelo if modelo else ""
    cantidad = item["cantidad"]
    cant = js_str(cantidad)
    if item["producto"] in ("fundas", "tipo tapizado"):
        grupo = configuracion(item.get("configuracion"))
        completo = grupo == "5 plazas"
        cobertura = grupo if _RX_N_PLAZAS.search(grupo) else modelo_legible(item.get("configuracion")).lower()
        juegos = ("El juego" + (" completo" if completo else "") if cantidad == 1
                  else "Los " + cant + " juegos" + (" completos" if completo else ""))
        return (juegos + " de " + ROTULOS[item["producto"]].lower() + para
                + (" (" + cobertura + (" cada uno" if cantidad > 1 else "") + ")" if cobertura else ""))
    if item["producto"] == "tapiceria":
        return (("El trabajo de tapicería" if cantidad == 1 else "Los " + cant + " trabajos de tapicería") + para
                + (" (" + modelo_legible(item["configuracion"]).lower() + ")" if item.get("configuracion") else ""))
    nombres = {
        "alfombra": ["La alfombra termoformada", "Las " + cant + " alfombras termoformadas"],
        "funda baul": ["La funda de baúl antiderrame", "Las " + cant + " fundas de baúl antiderrame"],
        "cobertor caja": ["El cobertor de caja", "Los " + cant + " cobertores de caja"],
        "cubrevolante": ["El cubrevolante", "Los " + cant + " cubrevolantes"],
        "espuma": ["La espuma", "Las " + cant + " espumas"],
    }
    if item["producto"] == "otros":
        return modelo if cantidad == 1 else "Las " + cant + " unidades de " + modelo
    nombre = (nombres.get(item["producto"]) or [None, None])[0 if cantidad == 1 else 1] or ROTULOS[item["producto"]]
    pieza = (" de " + modelo_legible(item["configuracion"]).lower()
             if item["producto"] == "espuma" and item.get("configuracion") else "")
    return nombre + pieza + ("" if item["producto"] == "cubrevolante" else para)


_RX_ARTICULO = _rx(r"^(El|La|Los|Las) ")


def _por_su_fila(item: dict) -> str:
    """Un vehículo que el cliente nombra igual que otro del pedido, sin año que los distinga: con su fila."""
    return modelo_legible(item.get("modelo_visible") or item.get("modelo"))

_RX_CABINA_NOMBRADA = _rx(r"\bcabina (?:simple|doble)\b|\b(?:simple|doble) cabina\b")

# Pedido de Mateo del 8/12 (campaña del 6/12, C05): «todo junto» dice que es el total de la compra.
TOTAL_DE_LA_COMPRA = "Por {productos}, el total de la compra es de {importe}{medio}."
_MEDIO_DEL_TOTAL = {"transferencia": " por transferencia", "efectivo": " en efectivo",
                    "cuotas": " en 3 cuotas sin interés"}


def cierra_con_la_del_taller(items: list[dict], pedido: dict) -> bool:
    """¿La cotización cierra con «Quisieras visitarnos para conocer la calidad del trabajo…»?

    Pedido de Mateo del 29/12: toda cotización de fundas a medida o de tipo tapizado para colocar
    en el taller cierra con esa pregunta, también fuera de la promo de diciembre. Con envío no se
    lo invita al taller, y alfombras, cubrevolantes y el resto siguen sin pregunta de cierre.
    """
    metodo = pedido.get("metodo_pago")
    return pedido.get("modalidad") == "caba" and any(
        item["producto"] in ("fundas", "tipo tapizado") and item["estado"] == "cotizado"
        and centavos(item["precios"].get(metodo)) is not None for item in items)


def mensajes(items: list[dict], totales, pedido: dict, promo: bool = False,
             dichas: frozenset = frozenset(), solo_cuotas: bool = False) -> list[str]:
    """Los mensajes de la cotización: uno por globo de WhatsApp, en el orden en que salen.

    Pedido de Mateo del 24/11 (conversación 14): traen solo lo que se pudo cotizar. Lo que falta no
    se nombra acá («pendiente de confirmación» no sale nunca): lo resuelve la aclaración o el
    pase a una persona. Si nada se cotizó, no hay mensaje.

    1/12: con `promo`, el juego completo de fundas a medida y de tipo tapizado sale con el texto
    de diciembre, en un mensaje propio, y la cotización cierra con la pregunta de su modalidad.

    29/12: la cotización de fundas a medida o de tipo tapizado para el taller cierra siempre con
    la pregunta del taller (`cierra_con_la_del_taller`).

    31/12 (Mateo): esa pregunta es el último mensaje, aparte. La cotización queda tal cual.

    8/12 (campaña del 6/12): el vehículo se nombra como lo nombró el cliente (`dichas` son las
    palabras de sus mensajes), en todos los mensajes, y «todo junto» dice el total de la compra.
    """
    from .vehiculos import nombre_natural

    metodo = pedido["metodo_pago"]
    rotulo = (" en efectivo" if metodo == "efectivo" else " en total, en 3 cuotas sin interés" if metodo == "cuotas"
              else " por transferencia")
    cotizados = [n for n, item in enumerate(items)
                 if item["estado"] == "cotizado" and centavos(item["precios"].get(metodo)) is not None]
    if not cotizados:
        return []
    consultas = pedido.get("consultas") or []

    def pedido_para(n: int):
        """El vehículo de un ítem como llegó en el pedido (el ítem cotizado trae el nombre de la fila)."""
        consulta = consultas[n] if n < len(consultas) and objeto(consultas[n]) else {}
        return consulta.get("modelo") or items[n].get("modelo")

    def vehiculo(n: int) -> str:
        """El vehículo del ítem como lo nombró el cliente y, si dio el año, con su año (regla del 25/11:
        no con el de la fila). Vacío si el producto no lleva vehículo."""
        if items[n]["producto"] in _SIN_VEHICULO:
            return ""
        consulta = consultas[n] if n < len(consultas) and objeto(consultas[n]) else {}
        modelo = js_str(pedido_para(n) or "")
        # La cabina que llegó como configuración también se nombra («Ranger cabina simple»).
        cabina = _RX_CABINA_NOMBRADA.search(normal(consulta.get("configuracion")))
        if cabina and not _RX_CABINA_NOMBRADA.search(normal(modelo)):
            modelo = f"{modelo} {cabina.group(0)}"
        nombre = nombre_natural(modelo, dichas,
                                items[n].get("marca_fila") or separar_marca(items[n].get("modelo"))["marca"])
        anio = consulta.get("anio")
        if not (isinstance(anio, int) and not isinstance(anio, bool)):
            # El año que llegó pegado al modelo («Duster 2019»). Un rango («Duster 2017+») es de la fila.
            rangos = describir_modelo(modelo)["rangos"]
            anio = rangos[0]["min"] if len(rangos) == 1 and rangos[0]["min"] == rangos[0]["max"] > 1900 else None
        if nombre and isinstance(anio, int) and not isinstance(anio, bool):
            # Re-prueba del 15/12 (B2): el modelo copió el rótulo de la fila («AMAROK 2026») y la
            # cotización salió «para tu Amarok 2026». El año se nombra si lo dijo el cliente.
            if not dichas or str(anio) in dichas or str(anio)[2:] in dichas:
                nombre = f"{nombre} {anio}"
        return nombre

    def oracion(n: int, nombre: str | None = None) -> str:
        item = items[n]
        unitario = item["precios"].get(metodo)
        subtotal = (item.get("subtotales") or {}).get(metodo)
        importe = subtotal if subtotal is not None else unitario
        unidad = ("juego" if item["producto"] in ("fundas", "tipo tapizado")
                  else "trabajo" if item["producto"] == "tapiceria" else "unidad")
        detalle = ((" (" if metodo == "cuotas" else " en total (") + dinero(unitario) + " por " + unidad + ")"
                   if item["cantidad"] > 1 else "")
        nombre = vehiculo(n) if nombre is None else nombre
        return (descripcion_natural(item, " para " + nombre if nombre else "")
                + (" salen " if item["cantidad"] > 1 else " sale ") + dinero(importe) + rotulo + detalle + ".")

    # «Todo junto»: el total de la compra en una sola oración. Solo si se cotizó todo. Si todo es
    # para el mismo vehículo, se lo nombra una vez, al final de los productos.
    if (pedido["tipo_solicitud"] == "combo" and len(cotizados) == len(items)
            and centavos((totales or {}).get(metodo)) is not None
            and not (len(items) == 1 and (lleva_texto_de_envio(items[0], pedido)
                                          or texto_de_diciembre(items[0], pedido, promo)))):
        nombres = [vehiculo(n) for n in range(len(items))]
        distintos = list(dict.fromkeys(nombre for nombre in nombres if nombre))
        para = " para " if any(items[n]["cantidad"] > 1 for n, nombre in enumerate(nombres) if nombre) else " para tu "
        productos = [_RX_ARTICULO.sub(lambda m: m.group(0).lower(), descripcion_natural(
            item, para + nombres[n] if nombres[n] and len(distintos) > 1 else ""), count=1)
            for n, item in enumerate(items)]
        juntos = ", ".join(productos[:-1]) + " y " + productos[-1] if len(productos) > 1 else productos[0]
        if len(distintos) == 1:
            juntos += para + distintos[0]
        total = TOTAL_DE_LA_COMPRA.format(productos=juntos, importe=dinero(totales[metodo]),
                                          medio=_MEDIO_DEL_TOTAL[metodo])
        return [total, promo_dic.PREGUNTA_TALLER] if cierra_con_la_del_taller(items, pedido) else [total]

    # El mismo producto, con la misma cobertura, para varios vehículos, va junto: el primero con
    # su texto y los demás cortos. Con más de un juego cada uno conserva su oración (lleva el total
    # y el valor por juego).
    grupos: list[list[int]] = []
    por_clave: dict = {}
    vistos: set = set()
    for n in cotizados:
        item = items[n]
        cobertura = configuracion(item.get("configuracion"))
        con_vehiculo = item["producto"] not in _SIN_VEHICULO
        # El mismo vehículo pedido dos veces se cotiza una sola. Dos vehículos distintos que
        # comparten la fila de la planilla («Voyager / Grand Voyager») no son el mismo.
        igual = (item["producto"], normal(item.get("modelo")), cobertura, item["cantidad"],
                 clave_vehiculo(pedido_para(n)) if con_vehiculo else None)
        if igual in vistos:
            continue
        vistos.add(igual)
        clave = (item["producto"], cobertura) if con_vehiculo and item["cantidad"] == 1 else None
        if clave is not None and clave in por_clave:
            por_clave[clave].append(n)
            continue
        grupos.append([n])
        if clave is not None:
            por_clave[clave] = grupos[-1]

    piezas: list[tuple[str, str]] = []  # (clase, texto): fijo, aparte, oracion o corto
    for grupo in grupos:
        # Cada vehículo se nombra como lo nombró el cliente, con su año si lo dio (Duster 2010 y
        # Duster 2019). Dos que nombra igual y sin año se distinguen por el nombre de su fila.
        nombres = [vehiculo(n) for n in grupo]
        repetidos = [normal(nombre) for nombre in nombres]
        nombres = [nombre if repetidos.count(normal(nombre)) < 2 else _por_su_fila(items[n])
                   for n, nombre in zip(grupo, nombres)]
        primero, otros = items[grupo[0]], list(zip(grupo[1:], nombres[1:]))
        # 8/12 (C07): el texto fijo y el de diciembre dicen de qué vehículo es el precio también con
        # uno solo. A la Hilux le llegó el mismo mensaje que a la Ranger, sin nombrarla.
        para_tu = PARA_TU_VEHICULO.format(vehiculo=nombres[0]) if nombres[0] else ""
        diciembre = texto_de_diciembre(primero, pedido, promo)
        if diciembre and metodo == "cuotas" and solo_cuotas:
            # Ronda del 14/12 (E1, E5), decisión de Mateo: ya tiene la cotización y preguntó por las
            # cuotas. Va la cotización en cuotas, sola: el texto entero ya lo recibió y no se le repite.
            for n, nombre in zip(grupo, nombres):
                if texto_de_diciembre(items[n], pedido, promo):
                    cuota = dinero(cuota_de_diciembre(items[n]))
                    piezas.append(("cuotas", promo_dic.CUOTAS_PARA.format(vehiculo=nombre, cuota=cuota) if nombre
                                   else promo_dic.CUOTAS.format(cuota=cuota)))
                else:
                    piezas.append(("oracion", oracion(n, nombre)))
        elif diciembre:
            # 1/12: como el texto fijo de envío, cada vehículo siguiente va en un mensaje aparte.
            piezas.append(("diciembre", diciembre.format(
                importe=dinero(importe_de_diciembre(primero, pedido)), cuota=dinero(cuota_de_diciembre(primero)),
                vehiculo=para_tu)))
            piezas.extend(("aparte", OTRO_VEHICULO_CON_ENVIO.format(
                vehiculo=nombre, importe=dinero(importe_de_diciembre(items[n], pedido)
                                                if texto_de_diciembre(items[n], pedido, promo)
                                                else items[n]["precios"][metodo]))) for n, nombre in otros)
        elif lleva_texto_de_envio(primero, pedido):
            piezas.append(("fijo", COTIZACION_FUNDAS_ENVIO.format(
                importe=dinero(primero["precios"]["transferencia"]), vehiculo=para_tu)))
            piezas.extend(("aparte", OTRO_VEHICULO_CON_ENVIO.format(
                vehiculo=nombre, importe=dinero(items[n]["precios"]["transferencia"]))) for n, nombre in otros)
        else:
            piezas.append(("oracion", oracion(grupo[0], nombres[0])))
            piezas.extend(("corto", OTRO_VEHICULO.format(
                vehiculo=nombre, importe=dinero(items[n]["precios"][metodo]))) for n, nombre in otros)

    # Un mensaje, con un párrafo por pieza. La línea corta del texto de envío va en un mensaje
    # aparte y lo que la sigue, en otro. En una comparación las oraciones seguidas comparten párrafo.
    # 1/12: el texto de diciembre va solo en su mensaje, tal cual lo dio Mateo.
    comparacion = pedido["tipo_solicitud"] == "comparacion"
    globos: list[list[str]] = []
    anterior = None
    for clase, texto in piezas:
        if not globos or "aparte" in (clase, anterior) or "diciembre" in (clase, anterior):
            globos.append([texto])
        elif comparacion and clase == anterior == "oracion":
            globos[-1][-1] += " " + texto
        else:
            globos[-1].append(texto)
        anterior = clase
    if any(clase == "diciembre" for clase, _ in piezas):
        # 1/12: la pregunta de cierre de Mateo, una vez, al final. 31/12: en su propio mensaje.
        globos.append([promo_dic.PREGUNTA_TALLER if pedido["modalidad"] == "caba" else promo_dic.PREGUNTA_ENVIO])
    elif cierra_con_la_del_taller(items, pedido) and not any(clase == "cuotas" for clase, _ in piezas):
        # 29/12: para el taller, también fuera de la promo. La respuesta de las cuotas solas no la
        # repite: esa pregunta ya salió con la cotización y sigue sin contestar.
        globos.append([promo_dic.PREGUNTA_TALLER])
    return ["\n\n".join(parrafos) for parrafos in globos]


def _filas_de_fundas(sheets) -> list[dict] | None:
    """Las filas de la hoja de fundas a medida, si vino. Solo orienta la búsqueda: si falta, no traba nada."""
    hojas = [s for s in sheets if objeto(s) and normal(s.get("title")) == normal(PRODUCTOS["fundas"])]
    return leer_hoja(hojas[0]) if len(hojas) == 1 else None


def cotizar(entrada, sheets, consultado_en=None, ofrecidas=(), cabina_cliente=None, promo=False,
            textos_cliente=(), solo_cuotas=False) -> dict:
    """`textos_cliente` (8/12): los mensajes del cliente, para nombrar el vehículo como lo nombró él.

    `solo_cuotas` (14/12): el cliente ya recibió el texto de diciembre; si ahora pide las cuotas, va
    solo la cotización en cuotas.
    """
    from .vehiculos import nombre_natural, palabras_dichas

    # mensajes_cotizacion (24/11): los mensajes de la cotización, uno por globo. mensaje_cotizacion
    # sigue siendo el texto entero (su unión), que es el que se compara para no repetirla.
    salida = {"estado": "entrada_invalida", "items": [], "totales": None, "mensaje_cotizacion": None,
              "mensajes_cotizacion": [], "aclaraciones": [], "consultado_en": consultado_en,
              "pregunta_comercial_incluida": False}
    validada = normalizar_entrada(entrada)
    if not validada["ok"]:
        return {**salida, "aclaraciones": validada["errores"]}
    pedido = validada["entrada"]
    salida["metodo_pago"] = pedido["metodo_pago"]
    if pedido["metodo_pago"] == "efectivo" and pedido["modalidad"] == "envio":
        return {**salida, "estado": "metodo_no_disponible",
                "aclaraciones": ["El efectivo es solo para el taller de CABA. ¿Preferís venir al taller o mantener el envío?"]}
    if pedido["metodo_pago"] in ("debito", "otro"):
        return {**salida, "estado": "metodo_no_confirmado",
                "aclaraciones": ["Ese medio de pago necesita confirmación de Candela."]}
    if not isinstance(sheets, list):
        return {**salida, "estado": "error_consulta", "aclaraciones": ["No se pudo consultar la lista de precios."]}
    datos: dict[str, list] = {}
    for titulo in validada["hojas"]:
        coincidencias = [s for s in sheets if objeto(s) and normal(s.get("title")) == normal(titulo)]
        if len(coincidencias) != 1:
            return {**salida, "estado": "error_consulta", "aclaraciones": [
                "No se pudo identificar una única hoja de precios para todos los productos solicitados."]}
        filas = leer_hoja(coincidencias[0])
        if filas is None:
            return {**salida, "estado": "error_consulta", "aclaraciones": ["No se pudo interpretar la lista de precios."]}
        datos[titulo] = filas
    fundas_a_medida = _filas_de_fundas(sheets)
    items = [resolver(c, datos[PRODUCTOS[c["producto"]]], pedido["modalidad"], ofrecidas, cabina_cliente,
                      fundas_a_medida) for c in pedido["consultas"]]
    for item in items:
        if item["estado"] == "cotizado" and centavos(item["precios"].get(pedido["metodo_pago"])) is None:
            item["estado"] = "sin_precio"
            item["motivo"] = ("No encontré un valor " + {"transferencia": "por transferencia", "efectivo": "en efectivo",
                                                          "cuotas": "en cuotas"}[pedido["metodo_pago"]]
                              + " confirmado para este producto.")
        if item["estado"] != "cotizado" or item["cantidad"] == 1:
            continue
        importes = [(m, centavos(valor) * item["cantidad"]) for m, valor in item["precios"].items()]
        if any(abs(total) > MAX_SAFE for _, total in importes):
            return {**salida, "estado": "error_consulta", "aclaraciones": ["El importe no se puede calcular de forma segura."]}
        item["subtotales"] = {m: numero_json(total / 100) for m, total in importes}
    cotizados = sum(1 for i in items if i["estado"] == "cotizado")
    estado = ("cotizado" if cotizados == len(items) else "parcial" if cotizados > 0
              else "requiere_aclaracion" if any(i["estado"] == "requiere_aclaracion" for i in items) else "no_disponible")
    totales = None
    if pedido["tipo_solicitud"] == "combo" and cotizados == len(items):
        comunes = [m for m in MEDIOS if all(centavos(item["precios"].get(m)) is not None for item in items)]
        sumas = [(m, sum(centavos(item["precios"][m]) * item["cantidad"] for item in items)) for m in comunes]
        if any(abs(total) > MAX_SAFE for _, total in sumas):
            return {**salida, "estado": "error_consulta", "aclaraciones": ["El importe no se puede calcular de forma segura."]}
        if sumas:
            totales = {m: numero_json(total / 100) for m, total in sumas}
    dichas = palabras_dichas(textos_cliente)
    if len(vehiculos_del_pedido(pedido["consultas"])) > 1:
        # Pedido de Mateo del 24/11: con más de un vehículo, la pregunta por el año dice de cuál,
        # con el nombre que le dio el cliente (8/12).
        for consulta, item in zip(pedido["consultas"], items):
            nombre = nombre_natural(consulta.get("modelo"), dichas)
            if item.get("motivo") == PREGUNTA_ANIO and nombre:
                item["motivo"] = PREGUNTA_ANIO_DE.format(vehiculo=nombre)
    for item in items:
        if es_pregunta_de_anio(item.get("motivo")) and RAZON_DEL_ANIO_SIN_PRODUCTO not in item["motivo"]:
            producto = _PRODUCTO_DE_LA_RAZON.get(normal(item.get("producto")))
            item["motivo"] += (RAZON_DEL_ANIO.format(producto=producto) if producto else RAZON_DEL_ANIO_SIN_PRODUCTO)
    aclaraciones = list(dict.fromkeys(i["motivo"] for i in items if i.get("motivo")))
    globos = mensajes(items, totales, pedido, promo, dichas, solo_cuotas)
    return {**salida, "estado": estado, "items": items, "totales": totales, "aclaraciones": aclaraciones,
            # Desde el 16/11 ninguna cotización lleva pregunta final (pedido de Mateo). 1/12: salvo
            # la de la promo de diciembre. 29/12: y la de fundas para el taller, siempre. 31/12: esa
            # pregunta es el último mensaje de la cotización.
            "pregunta_comercial_incluida": bool(globos) and promo_dic.es_la_pregunta(globos[-1]),
            # 14/12: la cotización en cuotas va sola; la pregunta de la promo ya salió y sigue pendiente.
            "pregunta_de_la_promo_pendiente": bool(solo_cuotas and pedido["metodo_pago"] == "cuotas" and any(
                texto_de_diciembre(item, pedido, promo) for item in items)),
            "mensaje_cotizacion": "\n\n".join(globos) or None, "mensajes_cotizacion": globos}
