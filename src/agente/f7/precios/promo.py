"""Promoción de diciembre de 2026. Pedido de Mateo del 1/12/2026.

Los dueños de F7 armaron una copia de la lista de precios con los valores promocionales. Valía hasta
el 31 de diciembre; ese día pidieron extenderla hasta el 1 de enero (Mateo, 31/12). Hasta ese día
inclusive, en hora de Argentina:

- buscar_precio lee esa planilla en vez de la oficial (`planilla.planilla_vigente`);
- el juego completo de fundas a medida y de tipo tapizado se cotiza con los textos de Mateo que
  están abajo, tal cual, y después va la pregunta de su modalidad (`motor.mensajes`);
- el prompt del turno avisa la promo (`prompt.ensamblar_prompt`).

Desde el 2/1/2027 a las 0 h vuelve todo solo: la planilla oficial y los textos de siempre.

Los importes no están acá: salen de la planilla. En el taller el valor es el de la columna
EFECTIVO y con envío el de TRANSFERENCIA. La cuota de «3 cuotas de $X» es la columna CREDITO (el
total en 3 cuotas) dividida por 3 y redondeada para arriba: así dan los $142.451 y $211.468 de los
textos de Mateo.
"""

from __future__ import annotations

import datetime as dt
import re
import unicodedata

ARGENTINA = dt.timezone(dt.timedelta(hours=-3))
# El primer instante sin promo: el 2/1/2027 a las 0 h de Argentina. Si se corre, hay que cambiar también
# la fecha que dicen los cuatro textos («HASTA EL 1 de ENERO») y el aviso al modelo.
FIN = dt.datetime(2027, 1, 2, tzinfo=ARGENTINA)
# La copia de la lista con los valores de diciembre (misma forma que la oficial).
SHEET_ID = "1Dt6udq6u6O3mt4A7yj1CvkqYvcQkusWlqCn7P2Vn8gY"


def ahora() -> dt.datetime:
    """La hora actual. Las pruebas la reemplazan."""
    return dt.datetime.now(dt.timezone.utc)


def vigente() -> bool:
    """¿Rige la promoción de diciembre en este momento?"""
    return ahora() < FIN


# Los textos de Mateo del 1/12, tal cual (también «miércoles , viernes»), con la fecha del 31/12: decían
# «HASTA (EL) 31 de DICIEMBRE». {vehiculo} queda vacío con un solo vehículo; con varios es « para tu Hilux».
FUNDAS_TALLER = (
    "El juego completo de fundas en cuero automotor y a medida tiene un valor de {importe}{vehiculo} encargando tu "
    "trabajo con una seña en transferencia y el restante en su colocación EN EFECTIVO (abonas en dos partes)\n\n"
    "VALOR PROMOCIONAL HASTA EL 1 de ENERO\n\n"
    "También podes abonar en 3 cuotas de {cuota} cada una los dias miércoles , viernes y sábado"
)
TAPIZADO_TALLER = (
    "El juego de fundas tipo tapizado a medida y en cuero automotor COMPLETO tiene un valor de {importe}{vehiculo} "
    "en el modelo que elijas\n\n"
    "Encargando tus fundas con una seña en transferencia y abonando el restante en su colocación EN EFECTIVO "
    "(se abona en dos partes)\n\n"
    "VALOR PROMOCIONAL HASTA EL 1 de ENERO\n\n"
    "También podes abonar en 3 cuotas de {cuota} cada una los dias miércoles viernes y sábado"
)
FUNDAS_ENVIO = (
    "El juego completo de fundas en cuero automotor y a medida tiene un valor de {importe}{vehiculo} en el diseño y "
    "color que elijas.\n\n"
    "Abonando EN TRANSFERENCIA con una seña en el encargo y el restante previo a su envio.(abonas en dos partes)\n\n"
    "También podes abonar en 3 cuotas por un valor de {cuota} cada una los días miércoles, viernes y sábado\n\n"
    "VALOR PROMOCIONAL HASTA EL 1 de ENERO"
)
TAPIZADO_ENVIO = (
    "El juego completo de fundas TIPO TAPIZADO en cuero automotor tiene un valor de {importe}{vehiculo} en el "
    "diseño y color que elijas.\n\n"
    "Abonando EN TRANSFERENCIA con una seña en el encargo y el restante previo a su envio.(abonas en dos partes)\n\n"
    "También podes abonar en 3 cuotas de {cuota} cada una los dias miércoles viernes y sábado\n\n"
    "VALOR PROMOCIONAL HASTA EL 1 de ENERO"
)
# Ronda del 14/12 (E1, E5), decisión de Mateo: si el cliente pregunta por las cuotas después de
# recibir la cotización («En cuotas es lo mismo?»), se le contesta con la cotización en cuotas. Es la
# oración de las cuotas de los textos de arriba, sola, más «con tarjeta de crédito» (Mateo, 14/12:
# «Sí, es con tarjeta de crédito»). Con el vehículo nombrado empieza «Para tu Argo podes abonar…».
CUOTAS = "Podes abonar en 3 cuotas de {cuota} cada una con tarjeta de crédito los días miércoles, viernes y sábado"
CUOTAS_PARA = "Para tu {vehiculo} podes abonar en 3 cuotas de {cuota} cada una con tarjeta de crédito los días miércoles, viernes y sábado"
# La pregunta con que cierra la cotización, según la modalidad. Pedido de Mateo del 31/12 (Melanie,
# conversación 10): va en un mensaje aparte, después de la cotización. Antes iba al final del mismo.
PREGUNTA_TALLER = ("Quisieras visitarnos para conocer la calidad del trabajo que realizamos o preferís encargarlo "
                   "por transferencia?")
PREGUNTA_ENVIO = "Quisieras aprovechar el valor en transferencia o en 3 cuotas?"


def es_la_pregunta(texto) -> bool:
    """¿Ese mensaje es la pregunta con que cierra una cotización?"""
    return texto in (PREGUNTA_TALLER, PREGUNTA_ENVIO)


# Lo que el prompt del turno le dice al modelo mientras rige la promo. El modelo no ve el texto de
# la cotización (solo la nota interna), así que acá van las dos preguntas tal cual.
AVISO_PROMPT = (
    "- PROMO VIGENTE (hasta el 1 de enero inclusive): buscar_precio cotiza el juego completo de fundas a "
    "medida y de tipo tapizado con el valor promocional y después ya manda, en un mensaje aparte, una pregunta: "
    f"en el taller, «{PREGUNTA_TALLER}»; con envío, «{PREGUNTA_ENVIO}». No agregues otra pregunta ni repitas valores. "
    "En esta promo las 3 cuotas de esos dos productos son los miércoles, viernes y sábado, con el valor por cuota de la "
    "cotización, y no se menciona el 10% de descuento por transferencia ni un «valor de lista»: si preguntan por un "
    "descuento, o por qué un medio sale más caro que otro, no lo expliques: invocá derivar_humano/revision_especial. "
    "Las 3 cuotas son con tarjeta de crédito: si lo preguntan, decilo. Preguntar por las cuotas o por otro medio de "
    "pago («en cuotas es lo mismo?», «cuánto queda en efectivo?», «qué diferencia hay entre transferencia y cuotas?») "
    "no es elegir cómo pagar ni decidir la compra, y tampoco es preguntar por qué cambia el valor: no derives; llamá "
    "buscar_precio una sola vez con ese metodo_pago (si nombra las cuotas, metodo_pago cuotas: la herramienta manda el "
    "valor de las 3 cuotas) y contestá lo que preguntó."
)


# Decisión de Mateo del 1/12, después de probar con el modelo real (a «En 3 cuotas» se le volvía a
# mandar la misma cotización y a «Dale, por transferencia» no se le contestaba nada). La respuesta a
# la pregunta de la cotización la resuelve el código, sin el modelo:
# - si elige cómo pagar o dice que quiere encargarlo, pasa a Candela (avance_compra), sin volver a
#   cotizar: es la decisión de comprar;
# - si en el taller dice que quiere ir a verlos, salen la dirección, el horario y el link del guion,
#   tal cual y cada uno en su mensaje. Si nombra un día o una hora, sigue el camino de siempre (turno).
# Una pregunta de precio («cuánto sale en cuotas?») tampoco entra: sigue el camino de siempre.
# Vale aunque la promo ya haya terminado: depende de que esa pregunta se haya hecho.
_RX_MEDIO_ELEGIDO = re.compile(r"\b(?:transf\w*|cuotas?|credito)\b")
_RX_QUIERE_ENCARGAR = re.compile(r"\b(?:encarg\w*|compr\w*|senar|seno|senamos|reserv\w*|aprovech\w*)\b")
# «valor» solo cuando lo pregunta: «quiero aprovechar el valor en transferencia» elige.
_RX_PREGUNTA_DE_PRECIO = re.compile(
    r"\b(?:cuanto|cuanta|cuantos|cuantas|precios?|sale|salen|cuesta|cuestan|total|descuentos?)\b"
    r"|\b(?:cual|que) (?:es |seria |sería )?(?:el )?valor\b")
# Ronda del 14/12 (A2, A3, B2, E1, E5), decisión de Mateo: una pregunta que nombra las cuotas, la
# transferencia o el efectivo («En cuotas es lo mismo?», «las 3 cuotas son con tarjeta de crédito?»,
# «qué diferencia hay entre transferencia, efectivo y cuotas?») no elige cómo pagar: la contesta el
# modelo. Antes pasaba a Candela sin respuesta.
_RX_PREGUNTA_POR_EL_MEDIO = re.compile(
    r"\b(?:lo mismo|igual|diferencias?|como (?:es|seria|son|funciona\w*|hago|se)|que tarjetas?|cual(?:es)?|se puede"
    r"|puedo|podria|aceptan|toman|tienen|hay|interes(?:es)?|recargos?|sirve|son con|es con|vale)\b")
_RX_NO_AVANZA = re.compile(r"\bno\b|\bmas adelante\b|\blo (?:pienso|voy a pensar)\b|\bpensarlo\b|\bte aviso\b")
_RX_QUIERE_VISITAR = re.compile(
    r"\b(?:visit\w*|conocer\w*|ir a ver\w*|pasar a ver\w*|ir al taller|pasar por el taller|acercar\w*|me acerco"
    r"|nos acercamos|quiero ir|quisiera ir|me gustaria ir|vamos a ir|voy a ir|paso por ahi"
    # Re-prueba del 15/12 (VE3): «listo, voy a verlas». Con «las» son las fundas: va a ir a verlas.
    r"|(?:voy|vamos|paso|pasamos|ire|iria) a verl[ao]s)\b")
_RX_DIA_U_HORA = re.compile(
    r"\b(?:hoy|manana|pasado|lunes|martes|miercoles|jueves|viernes|sabados?|domingos?|semana|finde|a las"
    r"|\d{1,2} ?(?:hs|h)|\d{1,2} \d{2})\b")


def _plano(texto) -> str:
    """Minúsculas, sin tildes ni signos."""
    sin = "".join(c for c in unicodedata.normalize("NFD", texto if isinstance(texto, str) else "")
                  if unicodedata.category(c) != "Mn").lower()
    return " ".join("".join(c if c.isalnum() else " " for c in sin).split())


def nombra_un_dia(texto) -> bool:
    """¿Nombra un día o una hora? «Paso el sábado», «voy a las 10»."""
    return bool(_RX_DIA_U_HORA.search(_plano(texto)))


def con_la_pregunta(cotizacion) -> bool:
    """¿La última cotización dejó hecha la pregunta de la promo?

    Vale también después de la cotización en cuotas que se manda sola (14/12): la pregunta salió con
    la cotización anterior y sigue sin contestar.
    """
    resultado = (cotizacion.get("resultado") or {}) if isinstance(cotizacion, dict) else {}
    return resultado.get("pregunta_comercial_incluida") is True or resultado.get("pregunta_de_la_promo_pendiente") is True


# Prueba del 17/12 (M3, pregunta de Alan): a «Cómo se abona en 2 veces» pasaba a Candela sin contestar. Es
# lo que ya dicen los textos de Mateo («abonas en dos partes»), con sus mismas palabras.
DOS_PARTES_TALLER = ("Abonas una seña en transferencia al encargar tu trabajo y el restante en su colocación "
                     "EN EFECTIVO")
DOS_PARTES_ENVIO = "Abonas EN TRANSFERENCIA una seña en el encargo y el restante previo a su envio"
_RX_DOS_PARTES = re.compile(r"\b(?:en|las|los|son) (?:2|dos) (?:veces|partes)\b")
_RX_PREGUNTA_ALGO_MAS = re.compile(r"\b(?:cuanto|cuanta|cuando|donde|cual|tard\w*|demora\w*|garantia|envian)\b")


def dos_partes(cotizacion) -> str:
    pedido = (cotizacion or {}).get("pedido") or {}
    return DOS_PARTES_TALLER if pedido.get("modalidad") == "caba" else DOS_PARTES_ENVIO


def respuesta_a_la_pregunta(texto, cotizacion) -> str | None:
    """«pagar», «visitar», «dos_partes» o None: qué contestó el cliente a la pregunta de la última cotización.

    `cotizacion` es la última cotización aceptada de la conversación (la fila del registro de
    buscar_precio). Si no terminó con la pregunta de la promo, None.
    """
    if not con_la_pregunta(cotizacion):
        return None
    plano = _plano(texto)
    if not plano or _RX_PREGUNTA_DE_PRECIO.search(plano):
        return None
    # 29/12: la cotización para el taller sigue cerrando con su pregunta después de la promo, pero
    # «el restante en su colocación EN EFECTIVO» es de los textos de diciembre: fuera de la promo
    # esa pregunta la contesta el modelo con el guion.
    if (vigente() and _RX_DOS_PARTES.search(plano)
            and ("?" in texto or re.search(r"\b(?:como|se puede|puedo)\b", plano))
            and not _RX_PREGUNTA_ALGO_MAS.search(plano)):
        return "dos_partes"
    if _RX_QUIERE_ENCARGAR.search(plano) and not _RX_NO_AVANZA.search(plano):
        return "pagar"
    pregunta = "?" in texto or "¿" in texto or bool(_RX_PREGUNTA_POR_EL_MEDIO.search(plano))
    if _RX_MEDIO_ELEGIDO.search(plano) and not pregunta:
        return "pagar"
    taller = (cotizacion.get("pedido") or {}).get("modalidad") == "caba"
    if (taller and _RX_QUIERE_VISITAR.search(plano) and not _RX_DIA_U_HORA.search(plano)
            and not _RX_NO_AVANZA.search(plano)):
        return "visitar"
    return None


# Campaña del 6/12 (C03), decisión de Mateo del 8/12: con las dos fundas cotizadas y la pregunta de
# la promo al final, el cliente elige una («me gustan más las completas»). No se cotiza de nuevo: va
# la pregunta con que terminó la cotización. Si además pregunta algo, lo contesta el modelo.
_RX_OTRA_PREGUNTA = re.compile(r"\b(?:cuando|donde|como|cual|cuales|que tal|tardan?|demora\w*|hay)\b")


def pregunta_de(cotizacion) -> str:
    """La pregunta con que terminó la cotización: la del taller o la del envío."""
    pedido = (cotizacion or {}).get("pedido") if isinstance(cotizacion, dict) else None
    return PREGUNTA_TALLER if (pedido or {}).get("modalidad") == "caba" else PREGUNTA_ENVIO


def eligio_lo_cotizado(texto, cotizacion, producto: str) -> bool:
    """¿El cliente eligió `producto`, ya cotizado con la pregunta de la promo, sin preguntar nada más?"""
    if not isinstance(cotizacion, dict):
        return False
    resultado = cotizacion.get("resultado") or {}
    if not con_la_pregunta(cotizacion):
        return False
    cotizado = any(isinstance(item, dict) and item.get("producto") == producto and item.get("estado") == "cotizado"
                   for item in resultado.get("items") or [])
    plano = _plano(texto)
    return (cotizado and bool(plano) and "?" not in (texto or "")
            and not _RX_PREGUNTA_DE_PRECIO.search(plano) and not _RX_OTRA_PREGUNTA.search(plano))
