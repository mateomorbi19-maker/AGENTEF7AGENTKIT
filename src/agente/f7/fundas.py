"""El recorrido de fundas. Pedido de Mateo del 29/12/2026 (es guion).

Las frases, tal cual, están en `textos.py`. El recorrido:

1. El modelo del vehículo, si falta («Qué modelo de vehículo buscas proteger y renovar?»).
2. Envío o taller, con la pregunta de siempre. Antes ya no van la presentación ni el video.
3. Si pide el precio sin contestar esa pregunta: `INSISTE_1`; la segunda vez, `INSISTE_2`; de ahí en
   adelante, otra vez `INSISTE_1`, las veces que haga falta. No se cotiza ni pasa a Candela.
4. Con la modalidad, antes de cotizar se le muestra qué hay para su vehículo:
   - en el taller, las dos opciones (fundas a medida y tipo tapizado), figure o no en TIPO TAPIZADO;
   - con envío, las dos solo si figura en TIPO TAPIZADO (si para saberlo hace falta el año, se
     pregunta antes); si no figura, solo las fundas a medida.
5. Las dos opciones: dos textos, el video comparativo y `PREGUNTA_DOS_OPCIONES`. Después, la
   cotización de la que elija (o de las dos, si pide el precio de las dos), sin otro video.
6. Solo fundas a medida: un texto, su video y `PREGUNTA_SOLO_FUNDAS`. Si quiere el valor, la
   cotización; si quiere elegir, el catálogo de WhatsApp y `PREGUNTA_DISENOS`, y cuando elige, la
   cotización. (El catálogo va en lugar de las fotos de los diseños y la carta de colores.)

Cómo se reparte el trabajo:
- `compuerta` corre dentro de buscar_precio, antes de cotizar: decide si toca mostrar un paso.
  No manda nada: deja el paso en `ContextoTurno.paso_de_fundas` y el turno lo muestra al final.
- El turno contesta sin el modelo lo que es respuesta a una pregunta del recorrido (insistir con
  el precio, elegir una de las dos, querer el valor o los diseños, elegir un diseño) y el cambio
  entre envío y taller antes de elegir.
- `sin_material_no_pedido` frena el video de fundas que el modelo mande por su cuenta: el video
  lo muestra el recorrido.

Lo que este módulo recuerda de la conversación queda en `sesion.registro("turno")["fundas"]`:
el último paso que se le mostró al cliente y el pedido de precio que quedó esperando su respuesta.
"""

from __future__ import annotations

import re
import unicodedata

from .modalidad import nombra_la_modalidad
from .precios import herramienta as precios
from .precios import promo
from .precios.motor import PRODUCTOS, es_pregunta_de_anio, leer_hoja
from .precios.salida_agente import derivar_en_vez_de_repetir
from .precios.vehiculos import TEXTO_SIN_MEDIDAS, solo_nombra_vehiculos, tokens
from .prompt import (
    clasificar_fase,
    elige_fundas_a_medida,
    elige_tipo_tapizado,
    nombra_funda_completa,
    nombra_tipo_tapizado,
)
from .salida import _pregunto_otra_cosa
from .textos import (
    DOS_OPCIONES,
    INSISTE_1,
    INSISTE_2,
    PREGUNTA_DISENOS,
    PREGUNTA_DOS_OPCIONES,
    PREGUNTA_SOLO_FUNDAS,
    SOLO_FUNDAS,
)

# El material que manda el recorrido va como otro pedido del mismo turno (ver multimedia.ejecutar).
SUFIJO = "multimedia-recorrido-v1"
VIDEO_COMPARATIVO = "MP01"
# Los pasos que se le muestran al cliente. «anio» es la pregunta del año: no cuenta como mostrado.
PASO_DOS, PASO_SOLO, PASO_DISENOS, PASO_ANIO = "dos", "solo", "disenos", "anio"
MOSTRADOS = (PASO_DOS, PASO_SOLO, PASO_DISENOS)
# Lo que se manda en cada paso: los textos, el material y la pregunta.
TEXTOS_DEL_PASO = {PASO_DOS: DOS_OPCIONES, PASO_SOLO: SOLO_FUNDAS}
PREGUNTA_DEL_PASO = {PASO_DOS: PREGUNTA_DOS_OPCIONES, PASO_SOLO: PREGUNTA_SOLO_FUNDAS}
MATERIAL_DEL_PASO = {
    PASO_DOS: [{"producto": "fundas", "contenido": "comparacion", "formato": "video"},
               {"producto": "tipo tapizado", "contenido": "comparacion", "formato": "video"}],
    PASO_SOLO: [{"producto": "fundas", "contenido": "presentacion", "formato": "video"}],
}

# Lo que recibe el modelo cuando buscar_precio no cotiza porque antes van las opciones.
INSTRUCCIONES_DEL_PASO = (
    "No se consultó ni envió una cotización: antes de cotizar fundas el flujo le muestra al cliente las opciones "
    "para su vehículo, con su video y su pregunta. Eso ya sale solo en este turno: no escribas nada de precios ni "
    "de las opciones, no mandes material y no reintentes. Si el cliente preguntó además otra cosa concreta, "
    "respondé solo eso en un párrafo, sin importes ni preguntas. Esto no es motivo para pasar la conversación: "
    "no invoques derivar_humano por este resultado."
)
INSTRUCCIONES_DEL_ANIO = (
    "No se consultó ni envió una cotización. Copiá continuacion_obligatoria literalmente: hace falta el año para "
    "saber qué fundas se le pueden ofrecer. No mandes material ni reintentes en este turno."
)
# Lo que recibe el modelo cuando manda el video de fundas sin que el cliente lo haya pedido.
SIN_MATERIAL = {
    "estado": "sin_envio",
    "indicacion": (
        "El cliente no pidió ver material en este mensaje: no se le mandó nada. En el recorrido de fundas el video "
        "lo manda el flujo cuando el cliente ya eligió envío o taller, junto con las opciones para su vehículo. No "
        "anuncies ni prometas un video. Seguí con el paso que toca: el modelo del vehículo si falta, la pregunta "
        "de envío o taller si falta, o buscar_precio si ya están los dos."
    ),
}

_A = re.ASCII
_DIACRITICOS = re.compile("[\u0300-\u036f]")
_RX_PIDE_PRECIO = re.compile(
    r"\b(?:cuanto|precios?|valor(?:es)?|sale|salen|saldria[n]?|cuesta|cuestan|cotizacion|cotiza\w*|presupuesto)\b", _A)
_RX_FUNDAS = re.compile(r"\b(?:fundas?|forros?|cubre\s?(?:asientos?|butacas?))\b|\btipo\s+tapizados?\b", _A)
# Otro producto o trabajo concreto. «Butacas» o «asientos» solos no dicen cuál.
_RX_OTRO_PRODUCTO = re.compile(
    r"\balfombras?\b|\b(?:cubre\s?)?volantes?\b|\bbaul\b|\bcobertor(?:es)?\b|\btecho\b|\bpaneles\b|\bespuma\b"
    r"|\brelleno\b|\b(?:re)?tapi[zc](?:ar\w*|an|en|as|o|amos|eria|ero)\b", _A)
_RX_MEDIO_DE_PAGO = re.compile(r"\b(?:efectivo|transferencia|tarjeta|credito|debito|cuotas?)\b", _A)
_RX_NIEGA = re.compile(r"\b(?:no|ni|ningun[ao]?s?|tampoco|nada|sin)\b", _A)
_RX_POSTERGA = re.compile(
    r"\b(?:lo|la|las|los) (?:pienso|veo|consulto|charlo|hablo)\b|\bte aviso\b|\bdespues\b|\bmas tarde\b|\bluego\b"
    r"|\bvoy a (?:ver|pensar|consultar)\b|\bme fijo\b", _A)
# A la pregunta de envío o taller, no elige: le da lo mismo o todavía no sabe.
_RX_NO_SE_DECIDE = re.compile(
    r"\b(?:da|dan|es|seria) (?:igual|lo mismo)\b|\bindistinto\b|\bcualquiera\b|\b(?:lo|la|el|como) que (?:sea|convenga)\b"
    r"|\bcomo (?:sea|(?:te|les|le|me)? ?(?:quieras?|quieran|convenga|quede|parezca|resulte)\b)"
    r"|\bno (?:lo )?se\b|\bni idea\b|\bno tengo idea\b|\bno estoy segur[oa]\b|\b(?:todavia|aun) no\b"
    r"|\bno (?:lo )?(?:decidi|defini|pense)\b", _A)
# …pero habla de otra cosa: el año, el color, el modelo.
_RX_OTRO_DATO = re.compile(r"\ban(?:o|io)s?\b|\bcolor(?:es)?\b|\bdisen\w*|\bmodelos?\b|\bversion\b|\bmaterial\b", _A)
# «Las butacas no son las originales», «con asientos de Vento», «le cambié las butacas». No lo son «los
# asientos de una Amarok» (los de su vehículo) ni «por encima del tapizado original».
_RX_BUTACAS_DE_OTRO = re.compile(
    r"\badaptad[oa]s?\b|\brecaro\b|\breformad[oa]s?\b|\bmodificad[oa]s?\b"
    r"|\bno (?:(?:son|es|ser|eran|tiene|trae)\b(?: \w+){0,3} )?original(?:es)?\b"
    r"|\b(?:cambie|cambiamos|cambiaron|puse|pusimos|pusieron|puest[oa]s|cambiad[oa]s)\b(?: \w+){0,4} (?:butacas?|asientos?)\b"
    r"|\bcon (?:las |los )?(?:butacas?|asientos?) (?:de|del) (?!(?:adelante|atras|delante|cuero|tela|pana)\b)\w+"
    r"|\b(?:butacas?|asientos?) (?:que )?(?:son|eran|vienen) (?:de|del) (?!(?:cuero|tela|pana|fabrica)\b)\w+"
    r"|\bcreo que son de\b|\b(?:butacas?|asientos?) de otr[oa]\b", _A)
_RX_A_MEDIDA = re.compile(r"\ba\s+medida\b", _A)
_RX_LAS_DOS = re.compile(r"\b(?:las|los)\s+dos\b|\bamb[ao]s\b|\bcada\s+un[ao]\b|\b(?:de\s+)?tod[ao]s\b", _A)
# Prueba del 29/12: «la primera para los dos» elige una opción para sus dos vehículos.
_RX_PARA_LOS_DOS = re.compile(
    r"\b(?:para|en|a|de)\s+(?:(?:las|los|mis)\s+dos|amb[ao]s|tod[ao]s)\b", _A)
_RX_LA_OTRA = re.compile(r"\b(?:la|las|el|los)\s+otr[ao]s?\b", _A)
_RX_ANIO = re.compile(r"\b(?:19[5-9]\d|20[0-4]\d)\b")
# Dice o cambia el vehículo: eso lo lee el modelo.
_RX_DICE_EL_VEHICULO = re.compile(r"\b(?:tengo|es|para|otr[ao]) (?:un|una|el|la|mi)\b", _A)
# A «Quisieras elegir el diseño y color o simplemente saber su valor ?»: quiere elegir.
_RX_QUIERE_ELEGIR = re.compile(
    r"\beleg\w*|\belij\w*|\bdisen\w*|\bcolor(?:es)?\b|\bopciones\b|\bfotos?\b|\bmostra\w*|\bmuestr\w*|\bmodelos\b"
    r"|\b(?:las|los)\s+dos\b|\bamb[ao]s\b", _A)
_RX_CLAUSULAS = re.compile(r"[,;.!?\n]+|\s+y\s+|\s+o\s+|\bpero\b")
# A «Hay alguna de estas opciones que te haya gustado?»: uno de los diseños, un color o una forma de señalar.
_RX_DISENO = re.compile(r"\b(?:baston(?:es)?|vip|hexagonal(?:es)?|hexagonos?|diamantes?|ultra|rombos?)\b", _A)
_RX_COLOR = re.compile(
    r"\b(?:negr[oa]s?|gris(?:es)?|roj[oa]s?|azul(?:es)?|beige|marron(?:es)?|blanc[oa]s?|bordo|suela|camel|habano"
    r"|chocolate|tostado|crema|verdes?|amarill[oa]s?|naranjas?|celestes?|violetas?|combinad[oa]s?)\b", _A)
_RX_SENIALA = re.compile(
    r"\b(?:primer[oa]?s?|segund[oa]s?|tercer[oa]?s?|cuart[oa]s?|quint[oa]s?|sext[oa]s?|ultim[oa]s?)\b"
    r"|\b(?:el|la|opcion|numero|nro|foto|diseno|modelo)\s+(?:[1-6]|uno|dos|tres|cuatro|cinco|seis)\b"
    r"|\bme gust\w*|\bme encant\w*|\bme quedo con\b|\bprefiero\b|\bquiero (?:el|la|ese|esa|este|esta)\b"
    r"|\btod[oa]s\b|\bcualquiera\b", _A)
_RX_SI = re.compile(r"^\W*(?:si+|sip|sisi|claro|obvio)\b", _A)
_RX_PRIMERA = re.compile(r"\bprimer[oa]s?\b", _A)
_RX_SEGUNDA = re.compile(r"\b(?:segund[oa]s?|ultim[oa]s?)\b", _A)


# Ronda corta del 29/12: las palabras de un pedido de fundas que no agregan nada («hola, me pasas precio
# de las fundas para mi…»). Lo que no está acá ni es el vehículo lo contesta el modelo.
_DE_UN_PEDIDO = frozenset("""
    hola ola holis buenas buen buenos dia dias tarde tardes noche noches que tal q k como estas esta estan andas andan
    va todo bien gracias porfa porfavor favor por disculpa disculpe perdon consulta consultita
    busco buscando estoy ando quiero queria kiero kisiera quisiera necesito necesitaria necesitamos me interesa interesan
    interesaria interesado interesada consultar consultaba preguntar saber averiguar tenes tienen tendran tendrias hay
    hacen haces venden fabrican trabajan podes podrias podrian puede pueden pasas pasame pasan pasarme decime decirme das dan
    precio precios valor valores cuanto kuanto cto sale salen saldria saldrian cuesta cuestan costaria costo vale valen
    cotizacion cotizar cotizarme cotizame presupuesto
    funda fundas forro forros asiento asientos butaca butacas juego completo cuero a medida medidas
    para p pa de del d el la los las lo un una unos unas mi mis su y e en al auto autos coche camioneta vehiculo modelo
    ano anio tengo es son seria serian nuevo nueva viejo vieja
""".split())


def _llano(texto) -> str:
    """Minúsculas y sin tildes; los signos quedan."""
    t = texto if isinstance(texto, str) else ""
    return _DIACRITICOS.sub("", unicodedata.normalize("NFD", t)).lower()


def _plano(texto) -> str:
    """Minúsculas, sin tildes ni signos: las palabras separadas por un espacio."""
    return " ".join(re.sub(r"[^a-z0-9]+", " ", _llano(texto)).split())


# Las dos frases de insistencia, como quedan en `_plano`: así se las reconoce en lo que dijo el agente.
_MARCAS_INSISTE = tuple(_plano(frase) for frase in (INSISTE_1, INSISTE_2))


def _producto(consulta) -> str:
    return _plano(consulta.get("producto")) if isinstance(consulta, dict) else ""


# -- Lo que el recorrido recuerda de la conversación --------------------------------------------

def estado_de(sesion) -> dict:
    """El último paso mostrado y el pedido que espera respuesta. Vacío si no hay, o si es de antes de «borrar»."""
    dato = sesion.registro("turno").get("fundas")
    return dato if isinstance(dato, dict) and dato.get("epoca") == sesion.epoca else {}


def anotar(sesion, paso: str, pedido) -> None:
    sesion.registro("turno")["fundas"] = {"epoca": sesion.epoca, "paso": paso, "pedido": pedido}


def faltan_las_dos(paso, modalidad) -> bool:
    """¿Vio solo las fundas a medida, con envío, y ahora lo coloca en el taller?

    En el taller van siempre las dos opciones (Mateo, 29/12): las medidas se pueden tomar ahí.
    """
    return paso in (PASO_SOLO, PASO_DISENOS) and modalidad == "caba"


def vio_el_comparativo(sesion) -> bool:
    return any(r.get("asset_id") == VIDEO_COMPARATIVO and r.get("aceptado") for r in sesion.multimedia_registrada)


def fundas_cotizadas(sesion) -> bool:
    """¿Ya recibió una cotización de fundas a medida o de tipo tapizado en esta conversación?"""
    return any(producto in ("fundas", "tipo tapizado") for producto, _, _ in precios.productos_cotizados(sesion))


# -- Qué dice el cliente -------------------------------------------------------------------------

def interes_en_fundas(textos) -> bool:
    """¿Lo que busca el cliente son fundas? Decide el último mensaje suyo que nombra un producto."""
    for texto in reversed(list(textos or ())):
        llano = _llano(texto)
        if _RX_FUNDAS.search(llano):
            return True
        if _RX_OTRO_PRODUCTO.search(llano):
            return False
    return False


def es_insistencia(texto) -> bool:
    """¿El texto del agente es una de las dos frases con que se le pide la modalidad a quien insiste?"""
    plano = _plano(texto)
    return any(marca in plano for marca in _MARCAS_INSISTE)


def sin_otra_pregunta(texto) -> bool:
    """El mensaje no pregunta otra cosa ni pide una persona: el paso que toca lo muestra el código."""
    return not _pregunto_otra_cosa(texto) and clasificar_fase(texto) not in ("candela", "objeciones")


def contesta_con_un_ordinal(texto) -> bool:
    """«La primera», «la segunda», «la última». En las frases de insistencia el orden de las dos
    opciones es otro que en la pregunta de envío o taller: después de una de ellas no se leen."""
    llano = _llano(texto)
    return bool(_RX_PRIMERA.search(llano) or _RX_SEGUNDA.search(llano))


def pide_el_precio(texto) -> bool:
    """¿El mensaje pide el precio sin decir si es con envío o en el taller?"""
    llano = _llano(texto)
    return (bool(_RX_PIDE_PRECIO.search(llano)) and not nombra_la_modalidad(texto)
            and clasificar_fase(texto) not in ("candela", "objeciones"))


def solo_pide_el_precio(texto) -> bool:
    """…y no pregunta ni pide nada más: lo contesta el código, sin el modelo."""
    return pide_el_precio(texto) and not _pregunto_otra_cosa(texto) and len(_plano(texto).split()) <= 12


def solo_nombra_el_vehiculo(texto, leer_hojas) -> bool:
    """«Hola, fundas para etios», «cuánto salen para una hilux 2018?»: las fundas y el vehículo, nada más.

    A eso le sigue siempre la pregunta de envío o taller (Mateo, 29/12). Lo contesta el código: con el
    mismo mensaje el modelo escribió texto de más dos veces y una lo pasó a Candela.
    """
    # Sin nada que pueda ser un vehículo, o con demasiado, ni se baja la planilla.
    if not 1 <= sum(t not in _DE_UN_PEDIDO for t in tokens(texto)) <= 8:
        return False
    hojas = leer_hojas([PRODUCTOS["fundas"], PRODUCTOS["tipo tapizado"]])
    return solo_nombra_vehiculos(texto, [fila for hoja in hojas for fila in leer_hoja(hoja)], _DE_UN_PEDIDO)


def no_se_decide(texto) -> bool:
    """A la pregunta de envío o taller: «me da igual», «no sé todavía», «cualquiera».

    Ronda corta del 29/12: el modelo repetía la pregunta, esa respuesta se descartaba por repetida y el
    cliente quedaba sin nada. Hace falta el dato, así que se le pide otra vez.
    """
    plano = _plano(texto)
    return (bool(_RX_NO_SE_DECIDE.search(plano)) and len(plano.split()) <= 8 and "?" not in texto
            and not nombra_la_modalidad(texto) and not _RX_MEDIO_DE_PAGO.search(plano)
            and not _RX_OTRO_DATO.search(plano) and not _RX_POSTERGA.search(plano)
            and not _pregunto_otra_cosa(texto) and clasificar_fase(texto) not in ("candela", "objeciones"))


def butacas_de_otro(texto) -> bool:
    """¿El cliente cuenta que sus butacas no son las originales? Eso lo ve Candela (guion)."""
    return bool(_RX_BUTACAS_DE_OTRO.search(_plano(texto)))


def frase_de_insistencia(memoria) -> str:
    """La frase que toca: la primera vez `INSISTE_1`, la segunda `INSISTE_2`, después otra vez `INSISTE_1`.

    `memoria` es la de la conversación: [("human" | "ai", texto)].
    """
    veces = sum(1 for rol, texto in memoria or () if rol == "ai" and es_insistencia(texto))
    return INSISTE_2 if veces == 1 else INSISTE_1


def _respuesta_corta(texto, tope: int = 14) -> bool:
    """Una respuesta a la pregunta del paso: corta, sin otro producto, sin medio de pago y sin cambiar el vehículo.

    Lo demás lo contesta el modelo, que sabe leer lo que el código no.
    """
    llano = _llano(texto)
    return (bool(_plano(texto)) and len(_plano(texto).split()) <= tope
            and clasificar_fase(texto) not in ("candela", "objeciones")
            and not _RX_OTRO_PRODUCTO.search(llano) and not _RX_MEDIO_DE_PAGO.search(llano)
            and not _RX_ANIO.search(llano) and not _RX_DICE_EL_VEHICULO.search(llano)
            and not _RX_POSTERGA.search(llano))


def eleccion_de_las_dos(texto, antes: str | None = None) -> str | None:
    """A «Cual de las dos opciones se adapta mas a lo que estas buscando?»: «fundas», «tipo tapizado»,
    «las dos» (pide el precio de las dos) o None si no se reconoce una elección.

    `antes`: la opción que ya había elegido y no se pudo cotizar (tipo tapizado, sin medidas). Ahí «las
    otras», o el precio sin decir cuál, son las fundas a medida (prueba del 29/12).
    """
    llano = _llano(texto)
    if not _respuesta_corta(texto) or _pregunto_otra_cosa(texto) or _RX_NIEGA.search(llano):
        return None
    tapizado = elige_tipo_tapizado(texto, True)
    a_medida = (elige_fundas_a_medida(texto, True) or bool(_RX_A_MEDIDA.search(llano))) and not nombra_tipo_tapizado(texto)
    las_dos = bool(_RX_LAS_DOS.search(llano))
    if las_dos and tapizado != a_medida:
        # Eligió una sola; «para los dos» habla de sus vehículos, no de las dos opciones.
        las_dos = bool(_RX_LAS_DOS.search(_RX_PARA_LOS_DOS.sub(" ", llano)))
    if (las_dos or (tapizado and (a_medida or _RX_A_MEDIDA.search(llano)))
            or (_RX_PRIMERA.search(llano) and _RX_SEGUNDA.search(llano))):
        return "las dos"
    if tapizado:
        return "tipo tapizado"
    if a_medida:
        return "fundas"
    if antes == "tipo tapizado" and (_RX_LA_OTRA.search(llano) or _RX_PIDE_PRECIO.search(llano)):
        return "fundas"
    # Pide el precio sin elegir: el de las dos.
    return "las dos" if _RX_PIDE_PRECIO.search(llano) else None


def solo_cambia_la_modalidad(texto) -> bool:
    """«Sabés qué, mejor las coloco ahí», «al final mandámelas»: además de eso no dice ni pide nada.

    Que el mensaje cambia entre envío y taller ya lo vio el turno. Si trae otra cosa (otro producto, el
    vehículo, un día, «te aviso»), lo contesta el modelo.
    """
    return _respuesta_corta(texto) and not _pregunto_otra_cosa(texto) and not promo.nombra_un_dia(texto)


def respuesta_diseno_o_valor(texto) -> str | None:
    """A «Quisieras elegir el diseño y color o simplemente saber su valor ?»: «diseno», «valor» o None.

    Si quiere las dos cosas, van primero los diseños. Lo que niega no cuenta («no quiero elegir,
    decime el precio» es el valor).
    """
    if (not _respuesta_corta(texto) or nombra_tipo_tapizado(texto) or nombra_funda_completa(texto)
            or _pregunto_otra_cosa(texto, _RX_QUIERE_ELEGIR)):
        return None
    elegir = valor = False
    for clausula in _RX_CLAUSULAS.split(_llano(texto)):
        if not clausula or not clausula.strip() or _RX_NIEGA.search(clausula):
            continue
        elegir = elegir or bool(_RX_QUIERE_ELEGIR.search(clausula))
        valor = valor or bool(_RX_PIDE_PRECIO.search(clausula))
    return "diseno" if elegir else "valor" if valor else None


def eligio_un_diseno(texto, recien: bool = True) -> bool:
    """A «Hay alguna de estas opciones que te haya gustado?»: ¿eligió una, o pide el precio?

    `recien`: esa pregunta fue lo último que dijo el agente. Un «sí» solo vale como respuesta a ella.
    """
    llano = _llano(texto)
    if (not _respuesta_corta(texto) or nombra_tipo_tapizado(texto) or nombra_funda_completa(texto)
            or _RX_NIEGA.search(llano) or _pregunto_otra_cosa(texto)):
        return False
    return bool(_RX_DISENO.search(llano) or _RX_COLOR.search(llano) or _RX_SENIALA.search(llano)
                or (recien and _RX_SI.search(llano)) or _RX_PIDE_PRECIO.search(llano))


# -- El pedido de precio que quedó esperando -----------------------------------------------------

def pedido_para(guardado, eleccion: str) -> dict:
    """El pedido guardado, con las fundas que eligió el cliente: «fundas», «tipo tapizado» o «las dos».

    Lo demás del pedido (otros productos, el año, las plazas, el medio de pago) queda igual.
    """
    guardado = guardado if isinstance(guardado, dict) else {}
    consultas = [dict(c) for c in guardado.get("consultas") or [] if isinstance(c, dict)]
    vehiculos, otras = [], []
    for consulta in consultas:
        if _producto(consulta) in ("fundas", "tipo tapizado"):
            sin_producto = {k: v for k, v in consulta.items() if k != "producto"}
            if sin_producto not in vehiculos:
                vehiculos.append(sin_producto)
        else:
            otras.append(consulta)
    productos = ("fundas", "tipo tapizado") if eleccion == "las dos" else (eleccion,)
    nuevas = [{"producto": producto, **vehiculo} for vehiculo in vehiculos for producto in productos]
    pedido = {**guardado, "consultas": [*nuevas, *otras]}
    if eleccion == "las dos" and not otras:
        pedido["tipo_solicitud"] = "comparacion"
    elif pedido.get("tipo_solicitud") == "comparacion":
        pedido["tipo_solicitud"] = "consulta"
    return pedido


def _solo(pedido: dict, producto: str) -> dict:
    """El pedido con las consultas de fundas (a medida o tipo tapizado) como `producto`, y nada más."""
    convertido = pedido_para(pedido, producto)
    return {**convertido, "consultas": [c for c in convertido["consultas"] if _producto(c) == producto],
            "tipo_solicitud": "consulta"}


# -- La compuerta de buscar_precio ---------------------------------------------------------------

def _cotiza(seco) -> bool:
    """¿La consulta en seco cotiza todo, sin nada que aclarar?"""
    items = seco.get("items") if isinstance(seco, dict) else None
    return (isinstance(items, list) and bool(items) and seco.get("estado") == "cotizado"
            and all(isinstance(i, dict) and i.get("estado") == "cotizado" for i in items))


def _figura(seco) -> tuple[str, str | None]:
    """Si los vehículos figuran en la hoja consultada: («si» | «no» | «anio», la pregunta del año)."""
    items = seco.get("items") if isinstance(seco, dict) else None
    if not isinstance(items, list) or not items or seco.get("estado") in ("error_consulta", "entrada_invalida"):
        return "no", None
    pregunta = None
    for item in items:
        if not isinstance(item, dict):
            return "no", None
        estado = item.get("estado")
        if estado == "cotizado":
            continue
        if estado == "requiere_aclaracion" and not item.get("requiere_derivacion"):
            if es_pregunta_de_anio(item.get("motivo")):
                pregunta = pregunta or item.get("motivo")
            continue  # otra aclaración: el vehículo está en la hoja
        return "no", None  # sin medidas, sin precio, o algo que el cliente no puede resolver
    return ("anio", pregunta) if pregunta else ("si", None)


def sin_medidas_para_enviar(pedido, ctx, leer_hojas=None) -> bool:
    """Con envío, ¿su vehículo no figura en TIPO TAPIZADO? Ahí van solo las fundas a medida (Mateo, 29/12)."""
    if ctx.modalidad_confirmada != "envio":
        return False
    return _figura(precios.en_seco(_solo(pedido, "tipo tapizado"), ctx, leer_hojas=leer_hojas))[0] == "no"


def _con_el_anio_del_cliente(pedido: dict, texto) -> dict | None:
    """El pedido con el año que el cliente escribió en este mensaje, si el modelo no lo pasó."""
    anios = set(_RX_ANIO.findall(texto if isinstance(texto, str) else ""))
    consultas = pedido.get("consultas") or []
    sin_anio = [c for c in consultas if _producto(c) in ("fundas", "tipo tapizado") and not c.get("anio")]
    if len(anios) != 1 or not sin_anio or len({_plano(c.get("modelo")) for c in sin_anio}) != 1:
        return None
    anio = int(anios.pop())
    return {**pedido, "consultas": [{**c, "anio": anio} if c in sin_anio else c for c in consultas]}


def _resultado(paso: str, continuacion: str) -> dict:
    return {
        "estado": "requiere_aclaracion", "items": [], "totales": None, "mensaje_cotizacion": None,
        "aclaraciones": [], "envio": {"estado": "no_corresponde"}, "cotizacion_enviada": False,
        "motivo": "falta_el_anio_para_las_opciones_de_fundas" if paso == PASO_ANIO else "opciones_de_fundas_pendientes",
        "continuacion_obligatoria": continuacion,
        "instrucciones": INSTRUCCIONES_DEL_ANIO if paso == PASO_ANIO else INSTRUCCIONES_DEL_PASO,
    }


def _dejar(ctx, paso: str, pedido: dict, continuacion: str | None = None) -> dict:
    """Deja el paso para que el turno lo muestre y devuelve lo que ve el modelo."""
    resultado = _resultado(paso, continuacion if continuacion is not None else PREGUNTA_DEL_PASO[paso])
    ctx.paso_de_fundas = {"paso": paso, "pedido": pedido, "resultado": resultado}
    return resultado


def _pase_a_candela() -> dict:
    """Con envío pide tipo tapizado y no hay medidas para su vehículo: no se le puede ofrecer nada más."""
    return {
        "estado": "no_disponible", "items": [], "totales": None, "mensaje_cotizacion": None, "aclaraciones": [],
        "envio": {"estado": "no_corresponde"}, "requiere_derivacion": "revision_especial",
        "cotizacion_enviada": False, "motivo": "tipo_tapizado_sin_medidas_con_envio", "continuacion_obligatoria": "",
        "instrucciones": "No hay medidas de tipo tapizado para ese vehículo y eligió envío. La conversación pasa a "
                         "una persona. No escribas nada.",
    }


def compuerta(pedido, ctx, leer_hojas=None):
    """Lo que el recorrido hace con un pedido de precio antes de cotizarlo.

    Devuelve (resultado, pedido). Con `resultado`, buscar_precio no cotiza y devuelve eso (el paso
    queda en `ctx.paso_de_fundas` para que el turno lo muestre). Sin `resultado`, se cotiza `pedido`,
    que puede venir cambiado.
    """
    if not getattr(ctx, "recorrido_de_fundas", False) or not isinstance(pedido, dict):
        return None, pedido
    consultas = pedido.get("consultas")
    if not isinstance(consultas, list) or not consultas or not all(isinstance(c, dict) for c in consultas):
        return None, pedido
    if getattr(ctx, "paso_de_fundas", None):
        return ctx.paso_de_fundas["resultado"], pedido  # otra llamada del mismo turno: lo mismo
    if getattr(ctx, "no_quiere_material", False):
        # «El video ya lo vi, no me lo mandes»: las opciones se muestran con su video. Sin el video
        # no hay nada que mostrarle: se cotiza lo que pidió, como hasta ahora.
        return None, pedido
    productos = [_producto(c) for c in consultas]
    con_fundas, con_tapizado = "fundas" in productos, "tipo tapizado" in productos
    if not (con_fundas or con_tapizado):
        return None, pedido
    precios.aceptar_modalidad_del_modelo(pedido, ctx)
    modalidad = ctx.modalidad_confirmada
    if modalidad not in ("caba", "envio"):
        return None, pedido  # falta la modalidad: buscar_precio la pregunta
    sesion = ctx.sesion
    paso = estado_de(sesion).get("paso")
    # Pidió «fundas tipo tapizado» y son esas (C02): las fundas que pide el modelo son las tipo tapizado.
    son_tapizado = con_tapizado or bool(getattr(ctx, "fundas_tipo_tapizado", False))
    solo_tapizado = (con_tapizado and not con_fundas) or (con_fundas and not con_tapizado and son_tapizado)

    def seco(otro: dict):
        return precios.en_seco(otro, ctx, leer_hojas=leer_hojas)

    if paso in (PASO_SOLO, PASO_DISENOS) and modalidad == "envio" and con_tapizado:
        # Ya se le mostraron solo las fundas a medida porque su vehículo no figura en tipo tapizado.
        texto = getattr(ctx, "texto_cliente", "") or ""
        lo_pide = nombra_tipo_tapizado(texto) or nombra_funda_completa(texto) or "tapizad" in _llano(texto)
        if _figura(seco(_solo(pedido, "tipo tapizado")))[0] != "no":
            return None, pedido  # ahora sí figura (dio el año, cambió el vehículo): se cotiza
        if lo_pide:
            return _pase_a_candela(), pedido
        # El modelo lo agregó por su cuenta: van las fundas a medida.
        return None, pedido_para(pedido, "fundas")

    if solo_tapizado:
        # Tipo tapizado pedido por su nombre. Con envío y sin medidas se le muestran las fundas a
        # medida, una vez. En el taller sigue como siempre: se lo invita a tomar las medidas.
        if modalidad != "envio" or paso in (PASO_SOLO, PASO_DISENOS):
            return None, pedido
        if _figura(seco(_solo(pedido, "tipo tapizado")))[0] != "no":
            return None, pedido
        a_medida = pedido_para(pedido, "fundas")
        if not _cotiza(seco(_solo(pedido, "fundas"))):
            return None, pedido  # tampoco hay fundas a medida: sigue el camino de siempre
        return _dejar(ctx, PASO_SOLO, a_medida), pedido

    # Pide fundas. Las opciones se muestran una vez, antes de la primera cotización.
    if ((paso in MOSTRADOS and not faltan_las_dos(paso, modalidad)) or vio_el_comparativo(sesion)
            or fundas_cotizadas(sesion)):
        return None, pedido
    if not _cotiza(seco(_solo(pedido, "fundas"))):
        return None, pedido  # falta un dato o no hay medidas: lo resuelve buscar_precio como siempre
    if modalidad == "caba":
        return _dejar(ctx, PASO_DOS, pedido), pedido
    figura, pregunta = _figura(seco(_solo(pedido, "tipo tapizado")))
    if figura == "anio" and paso == PASO_ANIO:
        # Ya se le preguntó el año. Si lo dijo y el modelo no lo pasó, se mira con ese año.
        con_anio = _con_el_anio_del_cliente(pedido, getattr(ctx, "texto_cliente", ""))
        figura = _figura(seco(_solo(con_anio, "tipo tapizado")))[0] if con_anio else "no"
        if figura == "anio":
            figura = "no"
        elif con_anio:
            pedido = con_anio
    if figura == "anio":
        return _dejar(ctx, PASO_ANIO, pedido, _para_las_fundas(pregunta)), pedido
    if figura == "si":
        return _dejar(ctx, PASO_DOS, pedido), pedido
    return _dejar(ctx, PASO_SOLO, pedido_para(pedido, "fundas")), pedido


def _para_las_fundas(pregunta: str) -> str:
    """La pregunta del año, que el motor arma para tipo tapizado, dicha para las fundas."""
    return pregunta.replace("las fundas tipo tapizado", "las fundas")


def sin_invitar_al_taller(resultado, ctx):
    """A quien eligió envío no se lo invita a pasar por el taller a tomar las medidas (Mateo, 29/12:
    «si es un cliente de Córdoba, no se lo puede invitar»). Sin medidas y con envío, pasa a Candela."""
    if (getattr(ctx, "recorrido_de_fundas", False) and ctx.modalidad_confirmada == "envio"
            and isinstance(resultado, dict) and resultado.get("continuacion_obligatoria") == TEXTO_SIN_MEDIDAS):
        return derivar_en_vez_de_repetir(resultado)
    return resultado


# -- El material que nadie pidió -----------------------------------------------------------------

def sin_material_no_pedido(solicitudes, ctx):
    """Las solicitudes de enviar_multimedia sin el video de fundas que el cliente no pidió ver.

    En el recorrido nuevo el video lo manda el flujo, con las opciones. Si el cliente pidió fotos o
    videos, o tiene un pedido de material pendiente, no se toca nada. Devuelve la lista que queda
    (vacía si no queda nada para mandar).
    """
    if not getattr(ctx, "recorrido_de_fundas", False) or not isinstance(solicitudes, list):
        return solicitudes
    if (ctx.pidio_multimedia or ctx.pidio_fotos or ctx.pidio_video or ctx.pidio_material
            or ctx.producto_pendiente or not interes_en_fundas(ctx.textos_cliente)):
        return solicitudes
    de = lambda s, clave: s.get(clave) if isinstance(s, dict) else None  # noqa: E731
    son_tapizado = bool(getattr(ctx, "fundas_tipo_tapizado", False))
    comparativo_visto = vio_el_comparativo(ctx.sesion)
    quedan = []
    for s in solicitudes:
        producto, contenido = de(s, "producto"), de(s, "contenido")
        if contenido == "comparacion" and not ctx.comparacion_permitida:
            continue
        if producto == "fundas" and contenido in ("presentacion", None) and (
                not son_tapizado or comparativo_visto):
            continue  # el video de fundas a medida lo muestra el recorrido
        if producto == "tipo tapizado" and contenido == "presentacion" and (
                comparativo_visto or not ctx.comparacion_permitida):
            continue  # después del comparativo no va otro video
        quedan.append(s)
    return quedan
