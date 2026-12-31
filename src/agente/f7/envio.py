"""«Y el envío?»: si el envío tiene algún cargo.

Pedido de Mateo del 24/12 (conversación 10 de Chatwoot, Melanie por WhatsApp): después de la
cotización con envío preguntó «Y el envio?» y la charla pasó a Candela sin respuesta. Esa pregunta
es por el costo del envío, y la regla es de Mateo:

- fundas a medida y fundas tipo tapizado: el envío es gratis;
- los demás productos: el envío va a cargo del cliente.

Hasta el 31/12 decía «El envío está incluido dentro del precio». Mateo lo cambió: si el envío está
incluido, quien lo retira por su cuenta puede pedir que se lo descuenten.

Las frases las armó Claude con las palabras de Mateo; él las puede redactar de nuevo. Están también
en el guion (bloque de envíos), para cuando la pregunta la contesta el modelo.

El código contesta solo cuando no hay nada que interpretar: el cliente ya eligió envío, ya tiene
una cotización y el mensaje pregunta únicamente eso. Lo demás sigue por el modelo.
"""

from __future__ import annotations

import re

ENVIO_GRATIS = "El envío es gratis"
ENVIO_A_CARGO = "El envío va a cargo del cliente"
# Cuando en la conversación hay productos de los dos grupos, cada frase dice de cuál habla.
ENVIO_GRATIS_EN = "En {productos} el envío es gratis"
ENVIO_A_CARGO_EN = "En los demás productos el envío va a cargo del cliente"

CON_ENVIO_GRATIS = {"fundas": "las fundas a medida", "tipo tapizado": "las fundas tipo tapizado"}

_ENTRADA = r"(?:(?:y|pero|che|ah|ok|dale|bueno|listo|perfecto|genial|buenisimo|gracias|consulta|una consulta) )*"
# «Y el envío?», «el envío?», «y lo del envío?», «y con el envío cómo es?».
_RX_EL_ENVIO_SOLO = re.compile(
    "^" + _ENTRADA + r"(?:(?:que|como) (?:pasa|onda|seria|es|hacemos) con )?(?:el|lo del|del|con el|por el) envio"
    r"(?: (?:que|como) (?:es|seria|onda))?$")
_M_COSTO = (r"(?:cuanto|cuanta|costo|costos|cuesta|sale|precio|valor|cargo|cargos|cobra\w*|gratis|gratuito|"
            r"incluid\w*|incluye|incluyen|aparte|bonificad\w*|paga\w*|pago|abona\w*|adicional|extra)")
_M_EL_ENVIO = r"(?:el|del|de|lo del|por el|su|ese) envio"
_RX_COSTO_DEL_ENVIO = re.compile(
    r"\b" + _M_EL_ENVIO + r"\b.*\b" + _M_COSTO + r"\b|\b" + _M_COSTO + r"\b.*\b" + _M_EL_ENVIO + r"\b"
    r"|\benvio (?:incluido|gratis|gratuito|bonificado|aparte|a cargo)\b|\bincluyen? (?:el )?envio\b")
# Preguntas del envío que no son por su costo, u otro tema en el mismo mensaje: contesta el modelo.
_RX_OTRO_TEMA = re.compile(
    r"\b(?:tard\w*|demor\w*|lleg\w*|cuando|dias?|semanas?|hacen|hace|coloc\w*|taller|garantia|cuotas?|tarjeta|"
    r"transferencia|efectivo|descuento|promo\w*|correo|andreani|oca|sucursal|domicilio|seguimiento|fotos?|videos?)\b")


def _plano(texto) -> str:
    from .salida import _plano as plano

    return plano(texto if isinstance(texto, str) else "")


def pregunta_por_el_costo(texto) -> bool:
    """¿El mensaje pregunta únicamente si el envío tiene algún cargo?"""
    if not isinstance(texto, str) or texto.count("?") > 1:
        return False
    llano = _plano(texto)
    if not llano or len(llano.split()) > 14 or _RX_OTRO_TEMA.search(llano):
        return False
    if _RX_EL_ENVIO_SOLO.search(llano):
        return "?" in texto
    return bool(_RX_COSTO_DEL_ENVIO.search(llano))


def respuesta_al_costo(texto, cotizados, modalidad) -> str | None:
    """Lo que se le contesta a «Y el envío?», o None si no le toca contestar al código.

    `cotizados` es lo ya cotizado en la conversación: (producto, modelo, año), en orden.
    """
    productos = [c[0] for c in cotizados or () if c and c[0]]
    if modalidad != "envio" or not productos or not pregunta_por_el_costo(texto):
        return None
    gratis = [nombre for producto, nombre in CON_ENVIO_GRATIS.items() if producto in productos]
    otros = [p for p in productos if p not in CON_ENVIO_GRATIS]
    if not otros:
        return ENVIO_GRATIS
    if not gratis:
        return ENVIO_A_CARGO
    return ENVIO_GRATIS_EN.format(productos=" y ".join(gratis)) + ". " + ENVIO_A_CARGO_EN


# Lo mismo cuando contesta el modelo: que el envío está incluido no se dice de ninguna forma. No toca
# «el envío no está incluido» ni lo que se diga de la colocación.
_M_DEL_PRECIO = r"(?:\s+(?:dentro\s+)?(?:del|en\s+(?:el|ese|este))\s+(?:precio|valor|importe|total))?"
_RX_ENVIO_ESTA_INCLUIDO = re.compile(
    r"\b(env[ií]os?)\s+(?:ya\s+)?(est[aá]n?|vienen?|van?|es|son)\s+(?:ya\s+)?incluidos?\b" + _M_DEL_PRECIO, re.I)
_RX_EL_PRECIO_INCLUYE_EL_ENVIO = re.compile(
    r"\b(el)\s+(?:precio|valor|importe|total)\s+(?:ya\s+)?(?:te\s+)?incluye\s+(?:ya\s+|tambi[eé]n\s+)?el\s+(env[ií]o)\b", re.I)
_RX_ENVIO_INCLUIDO = re.compile(r"\b(env[ií]o)\s+incluido\b" + _M_DEL_PRECIO, re.I)


def envio_gratis_tal_cual(texto):
    """Cambia «el envío está incluido en el precio», dicho como sea, por «el envío es gratis»."""
    if not isinstance(texto, str) or not texto:
        return texto
    texto = _RX_ENVIO_ESTA_INCLUIDO.sub(
        lambda m: m.group(1) + (" son gratis" if m.group(2).lower().endswith("n") else " es gratis"), texto)
    texto = _RX_EL_PRECIO_INCLUYE_EL_ENVIO.sub(lambda m: f"{m.group(1)} {m.group(2)} es gratis", texto)
    return _RX_ENVIO_INCLUIDO.sub(lambda m: m.group(1) + " gratis", texto)
