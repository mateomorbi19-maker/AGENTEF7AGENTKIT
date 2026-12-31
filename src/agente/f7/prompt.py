"""El prompt de F7 que se arma en cada turno, como «Clasificar y Ensamblar» en n8n.

Port de clasificarFase, resumirMultimedia y ensamblarPrompt del nodo
«Clasificar y Ensamblar» de referencia-f7/n8n/agente-principal-unificado.json
(iguales a referencia-f7/logica/prompt-f7/ensamblar.mjs). Los bloques salen de
prompts/f7/SYSTEM_PROMPT_F7_V1.md y los metadatos de las piezas, del catálogo
de multimedia. El prompt sale idéntico byte a byte al de n8n.
"""

from __future__ import annotations

import json
import re
import unicodedata
from datetime import datetime, timedelta, timezone
from pathlib import Path

from .precios import planilla, promo
from .precios.motor import trabajo_sin_butacas
from .textos import MENSAJE_CATALOGO, PREGUNTA_DISENOS, PREGUNTA_DOS_OPCIONES, PREGUNTA_SOLO_FUNDAS

PROMPT_VERSION = "f7-brief-2026-11-05.v9.4-medios-pago-total"

RUTA_PROMPT = Path(__file__).resolve().parents[3] / "prompts" / "f7" / "SYSTEM_PROMPT_F7_V1.md"
RUTA_CATALOGO = Path(__file__).resolve().parent / "multimedia" / "catalogo.json"

FASE_A_BLOQUES: dict[str, list[str]] = {
    "inicio": ["base", "recorrido", "conocimiento", "inicio", "errores", "decision"],
    "multimedia": ["base", "recorrido", "conocimiento", "multimedia", "errores", "decision"],
    "cotizacion": ["base", "recorrido", "conocimiento", "cotizacion", "errores", "decision"],
    "candela": ["base", "recorrido", "conocimiento", "candela", "errores", "decision"],
    "objeciones": ["base", "recorrido", "conocimiento", "objeciones", "errores", "decision"],
    "seguimiento": ["base", "recorrido", "conocimiento", "seguimiento", "errores", "decision"],
}

_WS = "\t\n\x0b\x0c\r \xa0\u1680\u2000-\u200a\u2028\u2029\u202f\u205f\u3000\ufeff"
_WS_CHARS = frozenset(
    "\t\n\x0b\x0c\r \xa0\u1680\u2028\u2029\u202f\u205f\u3000\ufeff"
    + "".join(chr(c) for c in range(0x2000, 0x200B))
)
_DOT = r"[^\n\r\u2028\u2029]"
_A = re.ASCII
_DIACRITICOS = re.compile("[\u0300-\u036f]")

# Mismas regex y mismo orden que clasificarFase («.» de JS no cruza saltos de línea).
_F_CANDELA = re.compile(
    r"\b(alias|comprobante|sene|pagado|pague|reintegro|reclamo|candela|humano|persona|alguien|operador|turno)\b"
    r"|quiero (?:comprar|encargar|reservar)|(?:pagar|abonar) (?:ahora|ya)\b|quien" + _DOT
    + r"*(?:ver|revisar|confirmar|atender)|no llego|pedido" + _DOT + r"*(?:estado|seguimiento)"
    # Prueba del 21/11 (R20): pedir un día para ir es pedir turno, aunque no diga «turno».
    r"|\bpuedo (?:ir|pasar|llevar\w*)\b[^.?!\n]*\b(?:hoy|manana|lunes|martes|miercoles|jueves|viernes|sabado|domingo)\b"
    r"|\bcuando puedo (?:ir|pasar|llevar\w*)\b|\bque dias? puedo\b",
    _A,
)
_F_MEDIO = re.compile(r"\b(efectivo|transferencia|tarjeta|credito|debito|cuotas?)\b", _A)
_F_PREGUNTA_PRECIO = re.compile(r"\b(cuanto|precio\w*|valor|sale|salen|cuesta|cuestan|menos|descuento)\b", _A)
_F_ENTRE_MEDIOS = re.compile(r"\b(diferencia\w*|lo mismo|igual|conviene)\b", _A)
_F_FUNDAS_COMPARADAS = re.compile(r"\b(fundas?|tapizad\w*|tapiceria)\b", _A)
_F_DESCUENTO = re.compile(r"\bdescuento\b|quiero pagar", _A)
_F_OBJECIONES = re.compile(
    r"\b(caro|cara|costoso|desconfio)\b|sin senar|sin sena|antes de senar|ver" + _DOT + r"*persona"
    # Prueba del 21/11 (R14): «es carísimo, en Mercado Libre las consigo a…» no traía la respuesta
    # del guion. Precio alto, comparación con otro vendedor y dudas para señar.
    r"|\b(?:car[oa]s|carisim[oa]s?|costos[oa]s?|mucha plata|muy salad[oa]s?)\b"
    r"|\ben otros? (?:lados?|lugar(?:es)?|local(?:es)?|negocios?)\b|\bme cobran\b|\b(?:lo|la|los|las) consigo\b"
    r"|\bsin ver\b|\bconfiables?\b|\bestafa\w*|\btengo miedo\b",
    _A,
)
_F_MULTIMEDIA = re.compile(
    r"\b(foto\w*|video\w*|catalogo|disenos?|colores?|comparacion|diferencia\w*|mostra\w*|muestr\w*)\b", _A
)
_F_COTIZACION = re.compile(
    r"\b(precio\w*|valor|cuanto|cuotas?|transferencia|efectivo|tarjeta|credito|debito|pago\w*|total)\b", _A
)
_F_INICIO = re.compile(
    r"^(hola|buenas|buen(?:os)? dias?|buenas tardes|buenas noches|quiero (?:info|informacion))[!?." + _WS + r"]*\Z",
    _A,
)
_MARCADOR = re.compile(r"<!-- BLOQUE ([a-z_]+) -->")

# Corrección del 20/11 (campaña de pruebas): el paso 1 bis del recorrido (retapizar
# o «tipo tapizado»). Con «precio de fundas tipo tapizado para una Hilux» el modelo
# lo salteó: ahora el prompt del turno avisa cuando la pregunta está pendiente.
AVISO_PASO_1BIS = "PASO 1 BIS PENDIENTE"
# El trabajo pedido con su verbo o su nombre: retapizar, tapizar, tapizan, tapicería, «tipo tapizado».
_RX_PIDE_TAPIZAR = re.compile(
    r"\bretapi[zc]\w*|\btapi[zc](?:ar\w*|an|en|as|o|amos|eria|ero)\b|\btipo\s+tapizados?\b", _A
)
# «cambiar el tapizado», «renovar mi tapizado».
_RX_CAMBIAR_TAPIZADO = re.compile(r"\b(?:cambi|renov|rehac|restaur|arregl|repar|hac)\w*\s+(?:[a-z]+\s+)?tapizados?\b", _A)
# El sustantivo suelto («hacen tapizados?», «precio de tapizado») es un pedido, salvo que nombre
# el tapizado que ya tiene el auto («q no destruyan el tapizado», «cuidar mi tapizado»).
_RX_TAPIZADO_NOMBRE = re.compile(r"(?:\b([a-z]+)\s+)?\btapizados?\b", _A)
_RX_BUTACAS = re.compile(r"\b(?:butacas?|asientos?)\b", _A)
_TAPIZADO_QUE_YA_TIENE = frozenset(
    "el mi su tu del al los mis sus tus este ese tengo tiene tienen con sin nuestro".split()
)
# Prueba del 21/11 (R13): «quiero cambiarle el tapizado» ya contesta la pregunta del paso 1 bis.
_RX_ELIGE_TAPICERIA = re.compile(
    r"\b(?:cambi|renov|rehac)\w*\s+(?:(?:todo|completo)\s+)?(?:(?:el|los|mi|mis|su)\s+)?tapizados?\b"
    r"|\btapizados?\s+nuevos?\b",
    _A,
)
_RX_NO_QUIERE_FUNDAS = re.compile(r"\bno\s+(?:quiero|busco|me\s+interesan)\s+(?:(?:las?|unas?)\s+)?fundas?\b", _A)
_RX_FUNDAS = re.compile(r"\bfundas?\b", _A)


def ya_eligio_tapiceria(texto: object) -> bool:
    """¿El lote ya dice que quiere cambiar el tapizado, y no fundas? «Retapizar» solo no alcanza."""
    t = "" if texto is None else (texto if isinstance(texto, str) else str(texto))
    t = _DIACRITICOS.sub("", unicodedata.normalize("NFD", t)).lower()
    if _RX_NO_QUIERE_FUNDAS.search(t):
        return True
    return bool(_RX_ELIGE_TAPICERIA.search(t)) and not _RX_FUNDAS.search(t)


_RX_PASO_1BIS = re.compile(r"^1 bis\.(.*?)^2\. ", re.S | re.M)
_RX_FRASE_EN_LINEA = re.compile(r"^«([^«»]+)»", re.M)


def nombra_tapizado(texto: object) -> bool:
    """¿El lote pide tapizar, retapizar, un tapizado o tapicería?

    Nombrar el tapizado que ya tiene el auto para cuidarlo con fundas no cuenta (re-prueba del
    20/11: el aviso saltó con «q no destruyan el tapizado»).
    """
    t = "" if texto is None else (texto if isinstance(texto, str) else str(texto))
    t = _DIACRITICOS.sub("", unicodedata.normalize("NFD", t)).lower()
    # Un techo, unos paneles de puerta o el volante no son tapicería de butacas (re-prueba, C19).
    if trabajo_sin_butacas({"producto": "tapiceria", "configuracion": t}) and not _RX_BUTACAS.search(t):
        return False
    # Campaña de multimedia del 21/11: decir que van por encima o que cubren ya lo aclara, y si
    # pregunta la diferencia entre las dos fundas va el video comparativo (decisión de Mateo).
    if _RX_YA_DIJO_FUNDAS.search(t):
        return False
    if _RX_COMPARA_FUNDAS.search(t) and not _RX_VERBO_TAPIZAR.search(t):
        return False
    if _RX_PIDE_TAPIZAR.search(t) or _RX_CAMBIAR_TAPIZADO.search(t):
        return True
    return any(m.group(1) not in _TAPIZADO_QUE_YA_TIENE for m in _RX_TAPIZADO_NOMBRE.finditer(t))


# Campaña de multimedia del 21/11.
_RX_COMPARA_FUNDAS = re.compile(
    r"\b(?:diferencia\w*|comparacion|compar[ae]\w*|cual\s+(?:me\s+)?conviene|cual\s+es\s+mejor|estoy\s+entre|"
    r"dudo\s+entre|no\s+se\s+cual)\b",
    _A,
)
# Cambio de guion del 21/11 (Mateo): «fundas» sin más son fundas a medida. Las dos fundas (el video
# comparativo, «cuál de las dos opciones», cotizar tipo tapizado) entran solo si el cliente nombró
# tapizado o tapicería, o si pregunta por la diferencia o por otras opciones.
_RX_INTERESA_COMPARAR = re.compile(
    r"\b(?:re)?tapi[zc]\w*"
    r"|\b(?:otra|otras|otro|otros)\s+(?:opcion\w*|tipos?|alternativas?|clases?|calidad\w*)\b"
    r"|\bque\s+(?:tipos?|opciones|clases|variantes|alternativas)\b"
    r"|\bmas\s+complet\w+|\bmejor\s+calidad\b|\balternativas?\b"
    # «Pásame el precio de las dos fundas» (conversación real del 21/11): pidió las dos.
    r"|\b(?:las|los)\s+dos\b|\bamb[ao]s\b|\bdos\s+(?:fundas|tipos|opciones|modelos|clases)\b"
    # Quien pide ver todo lo que hacen también ve el tipo tapizado.
    r"|\btodo\s+lo\s+que\b|\btod[oa]s\s+(?:los|las|sus)\b|\bproductos\b|\bcatalogos?\b|\bque\s+(?:hacen|venden|ofrecen)\b",
    _A,
)
_RX_NOMBRA_FUNDAS = re.compile(r"\b(?:fundas?|forros?|cubre\s?(?:asientos?|butacas?))\b", _A)


def interesa_comparar(textos) -> bool:
    """¿Algún mensaje del cliente nombra tapizado o tapicería, o pregunta por la diferencia u otras opciones?"""
    llanos = [_sin_tildes(t) for t in textos]
    return any(_RX_INTERESA_COMPARAR.search(t) or _RX_COMPARA_FUNDAS.search(t) for t in llanos)


def nombra_fundas(textos) -> bool:
    """¿Algún mensaje del cliente pide fundas?"""
    return any(_RX_NOMBRA_FUNDAS.search(_sin_tildes(t)) for t in textos)


_RX_YA_DIJO_FUNDAS = re.compile(r"\bpor\s+encima\b|\bque\s+cubr\w+|\bpara\s+cubrir\b|\bproteg\w+", _A)
_RX_VERBO_TAPIZAR = re.compile(r"\bretapi[zc]\w*|\btapi[zc](?:ar\w*|an|en|as|o|amos|eria|ero)\b", _A)
_RX_PIDE_FOTOS = re.compile(r"\b(?:fotos?|fotitos?|imagen(?:es)?)\b", _A)
_RX_PIDE_VIDEO = re.compile(r"\bvideos?\b", _A)
# «videos no puedo ver» vale para toda la charla; «no pude abrir el video» es un pedido de reenvío.
_RX_SIN_VIDEO = re.compile(
    r"\bvideos?\s+no\s+puedo\b|\bno\s+puedo\s+ver\s+videos\b|\bsin\s+videos?\b|\bsolo\s+fotos?\b"
    r"|\bfotos?\s+(?:nomas|solamente)\b|\bnada\s+de\s+videos?\b",
    _A,
)
_RX_PIDE_REENVIO = re.compile(
    r"\b(?:de\s+nuevo|otra\s+vez|nuevamente|reenvi\w+|volve\w*\s+a\s+(?:mandar|pasar|enviar)\w*)\b"
    r"|\bno\s+(?:me\s+)?(?:carg[oa]\w*|lleg[oa]\w*|abr[ei]\w*|anda\b|se\s+ve\b)"
    r"|\bno\s+(?:lo|la|los|las)\s+(?:pude|puedo|veo)\b|\bse\s+me\s+borr\w+",
    _A,
)
# «mandame el video» pide que se lo manden; «se ve en algún video?» solo lo nombra.
_RX_PIDE_ENVIO = re.compile(
    r"\b(?:mand|pas|envi|mostr|compart|reenvi)\w*\b[^.?!]*\b(?:videos?|fotos?|fotitos?|imagen(?:es)?|material)\b"
    r"|\bquiero\s+ver\b",
    _A,
)
# El mensaje del catálogo en el guion: una cita de dos renglones que termina con el link.
_RX_CATALOGO = re.compile(r"«([^«»\n]*catálogo[^«»\n]*\n(https?://[^\s«»]+))»", re.I)
_RX_PIDE_PRECIO = re.compile(r"\b(?:cuanto|precios?|valor|sale|salen|cuesta|cuestan|cotizacion|presupuesto)\b", _A)


def _sin_tildes(texto: object) -> str:
    t = "" if texto is None else (texto if isinstance(texto, str) else str(texto))
    return _DIACRITICOS.sub("", unicodedata.normalize("NFD", t)).lower()


# ---------------------------------------------------------------------------
# Conversación 14 de Chatwoot (pedido de Mateo del 24/11).
# - La lista de productos: si el cliente no nombró ningún producto y pide que le muestren o le
#   cuenten qué hay, se le nombran los productos. La pregunta del paso 1 y esa lista van una sola
#   vez cada una (el agente repitió la pregunta tres veces, reformulada y con productos adentro).
# - El tipo tapizado que el agente ya ofreció y el cliente elige no lleva la pregunta del paso 1 bis.
AVISO_LISTA_DE_PRODUCTOS = "LISTA DE PRODUCTOS"
AVISO_TIPO_TAPIZADO = "TIPO TAPIZADO ELEGIDO"

_RX_PASO_1 = re.compile(r"^1\. (.*?)^(?:1 bis|2)\. ", re.S | re.M)
# Cualquier producto o trabajo de F7 que el cliente pueda nombrar. Ante la duda cuenta como
# nombrado: la lista de productos es solo para quien todavía no dijo qué busca.
_RX_NOMBRA_PRODUCTO = re.compile(
    r"\b(?:fundas?|forros?|cubre\s?(?:asientos?|butacas?|volantes?)|(?:re)?tapi[zc]\w*|alfombras?|volantes?"
    r"|cobertor(?:es)?|baul|techo|paneles|espuma|relleno|butacas?|asientos?)\b",
    _A,
)
# «mostrame», «cuáles son», «qué tienen», «los productos».
_RX_PIDE_VER_PRODUCTOS = re.compile(
    r"\bmostr[ae]\w*|\bmuestr[ae]\w*|\bcuales\s+son\b|\bque\s+(?:tienen|tenes|ofrecen|venden)\b"
    r"|\bque\s+hacen\s*(?:\?|\Z)|\b(?:que|cuales|los|sus|tus)\s+(?:productos|articulos)\b|\bquiero\s+ver\b",
    _A,
)
# Lo que solo se entiende como respuesta a la pregunta del paso 1: «sí», «dale», «por favor», «todas».
_RX_ACEPTA = re.compile(
    r"(?:si+|sip|dale|ok|okey|oka|bueno|claro|obvio|porfa|por\s+favor|de\s+una|listo|perfecto|genial|joya"
    r"|tod[oa]s?)\b",
    _A,
)
_RX_CATALOGO_O_MOTOS = re.compile(r"\bcatalogos?\b|\bmotos?\b", _A)
# «Tipo tapizado» nombrado como producto, y las maneras de elegirlo sin nombrarlo: es la funda
# completa de cuero, la segunda de las dos fundas.
_RX_TIPO_TAPIZADO = re.compile(r"\btipo\s+tapizados?\b", _A)
_RX_FUNDA_COMPLETA = re.compile(
    r"\bsegunda(?:\s+opcion)?\s+de\s+(?:las\s+)?fundas\b|\b(?:las?|unas?|fundas?)\s+(?:completas?|enteras?)\b"
    r"|(?:\A|\n)\s*(?:completas?|enteras?)\b|\b(?:completas?|enteras?)\s+(?:en|de)\s+cuero\b"
    r"|\btodo\s+(?:(?:de|en)\s+)?cuero\b|\bcuero\s+(?:entero|completo)\b",
    _A,
)
# Ronda del 14/12 (B3), decisión de Mateo: en el video comparativo van primero las fundas a medida y
# después las tipo tapizado. «La primera» es fundas a medida; «la segunda» o «la última», tipo tapizado.
_RX_LA_SEGUNDA = re.compile(
    r"\b(?:la|las)\s+segundas?\b|\bsegunda\s+opcion\b|\b(?:la|las)\s+ultimas?\b|\bultima\s+opcion\b", _A)
_RX_LA_PRIMERA = re.compile(r"\b(?:la|las)\s+primeras?\b|\bprimera\s+opcion\b", _A)
# «no sé», «cuáles tenés?», «qué fundas hay?», «cómo son?»: no eligió.
_RX_NO_SABE_CUAL = re.compile(
    r"\bno\s+(?:se|entiendo|estoy\s+segur[oa])\b|\bcuales?\s+(?:tenes|tienen|hay|son|serian)\b"
    r"|\bque\s+(?:fundas|opciones|tipos|modelos)\b|\bcomo\s+son\b", _A)
_RX_NIEGA_FUNDAS = re.compile(r"\bno\s+(?:[a-z]+\s+){0,3}fundas?\b", _A)
_RX_OTRO_PRODUCTO = re.compile(r"\balfombras?\b|\bvolantes?\b|\bbaul\b|\bcobertor(?:es)?\b|\btecho\b", _A)


def frases_paso_1(bloques: dict[str, str]) -> list[str]:
    """Las frases literales del paso 1, en orden: la pregunta por el producto y la lista de productos.

    Salen del guion, como las del paso 1 bis, para que sigan valiendo si Mateo las vuelve a redactar.
    """
    parrafo = _RX_PASO_1.search(bloques.get("recorrido") or "")
    if not parrafo:
        return []
    return [_js_trim(f) for f in _RX_FRASE_EN_LINEA.findall(parrafo.group(1))]


def nombra_producto(textos) -> bool:
    """¿Algún mensaje del cliente nombra un producto o un trabajo de F7?"""
    return any(_RX_NOMBRA_PRODUCTO.search(_sin_tildes(t)) for t in textos)


def pide_ver_productos(texto: object, respondiendo_la_pregunta: bool = False) -> bool:
    """¿El lote pide que le muestren o le cuenten qué productos hay?

    `respondiendo_la_pregunta`: lo último que dijo el agente fue la pregunta del paso 1; ahí «sí»,
    «dale» o «todas» también lo piden. Un pedido expreso de fotos o videos no cuenta (ese material
    se manda directo), ni el catálogo, ni las motos, ni quien pide hablar con una persona.
    """
    t = _sin_tildes(texto)
    if not t.strip() or _RX_PIDE_FOTOS.search(t) or _RX_PIDE_VIDEO.search(t) or _RX_CATALOGO_O_MOTOS.search(t):
        return False
    if clasificar_fase(texto) == "candela":
        return False
    if _RX_PIDE_VER_PRODUCTOS.search(t):
        return True
    if not respondiendo_la_pregunta:
        return False
    renglones = [" ".join(re.sub(r"[^a-z0-9]+", " ", r).split()) for r in t.split("\n")]
    return any(_RX_ACEPTA.match(r) and len(r.split()) <= 4 for r in renglones if r)


def pide_tapizar(texto: object) -> bool:
    """¿El texto pide el trabajo con su verbo («retapizar», «tapizan») o cambiar el tapizado?"""
    t = _sin_tildes(texto)
    return bool(_RX_VERBO_TAPIZAR.search(t) or _RX_CAMBIAR_TAPIZADO.search(t))


def ya_dijo_que_son_fundas(texto: object) -> bool:
    """¿El texto ya contesta la pregunta del paso 1 bis? («por encima», «que cubran», «proteger»)."""
    return bool(_RX_YA_DIJO_FUNDAS.search(_sin_tildes(texto)))


def elige_tipo_tapizado(texto: object, las_dos_recien_ofrecidas: bool = False) -> bool:
    """¿El lote elige las fundas tipo tapizado? Vale solo si el agente ya se las ofreció.

    Por su nombre («fundas tipo tapizado», sin pedir retapizar) o por lo que son: «las completas»,
    «completas en cuero», «todo cuero», «cuero entero», «la segunda opción de fundas». «La segunda»
    sola cuenta solo si lo último que se le ofreció fueron las dos fundas.
    """
    t = _sin_tildes(texto)
    if pide_tapizar(t):
        return False
    if _RX_COMPARA_FUNDAS.search(t):
        return False  # 17/12 (E2): «cuál es la diferencia de tipo tapizado y fundas a medida» pregunta, no elige
    if _RX_TIPO_TAPIZADO.search(t):
        return True
    if _RX_OTRO_PRODUCTO.search(t):
        return False
    return bool(_RX_FUNDA_COMPLETA.search(t)) or (las_dos_recien_ofrecidas and bool(_RX_LA_SEGUNDA.search(t)))


def nombra_funda_completa(texto: object) -> bool:
    """¿Nombra la funda completa de cuero («tenés fundas completas en cuero?»)? Es la tipo tapizado."""
    return bool(_RX_FUNDA_COMPLETA.search(_sin_tildes(texto)))


def elige_fundas_a_medida(texto: object, las_dos_recien_ofrecidas: bool = False) -> bool:
    """¿El lote elige «la primera» de las dos fundas recién ofrecidas? Son las fundas a medida."""
    t = _sin_tildes(texto)
    if not las_dos_recien_ofrecidas or _RX_OTRO_PRODUCTO.search(t) or _RX_TIPO_TAPIZADO.search(t):
        return False
    return bool(_RX_LA_PRIMERA.search(t)) and not _RX_LA_SEGUNDA.search(t)


def responde_sin_elegir_funda(texto: object) -> bool:
    """A la pregunta del paso 1 bis: ¿pregunta la diferencia, duda, o dice «fundas» sin decir cuáles?

    Ronda del 14/12 (B1, B2, B3), decisión de Mateo: ahí va siempre el video comparativo y la
    pregunta «Cual de las dos opciones se adapta mas a lo que estas buscando?». No cuenta quien
    elige cambiar el tapizado ni quien nombra «a medida» o «tipo tapizado».
    """
    t = _sin_tildes(texto)
    if (ya_eligio_tapiceria(texto) or _RX_ELIGE_TAPICERIA.search(t) or _RX_NIEGA_FUNDAS.search(t)
            or _RX_A_MEDIDA.search(t) or _RX_TIPO_TAPIZADO.search(t) or _RX_OTRO_PRODUCTO.search(t)):
        return False
    return bool(_RX_COMPARA_FUNDAS.search(t) or _RX_NO_SABE_CUAL.search(t) or _RX_FUNDAS.search(t)
                or _RX_YA_DIJO_FUNDAS.search(t))


# Campaña del 6/12 (C02), decisión de Mateo del 8/12: pidió «fundas tipo tapizado», se le hizo la
# pregunta del paso 1 bis y contestó que quiere fundas («no no, fundas, no quiero retapizar»). Son
# las tipo tapizado que pidió: el agente había seguido con las fundas a medida (video y precio).
AVISO_FUNDAS_TIPO_TAPIZADO = "FUNDAS TIPO TAPIZADO"
_RX_A_MEDIDA = re.compile(r"\ba\s+medida\b", _A)
_RX_LAS_DOS = re.compile(r"\b(?:las|los)\s+dos\b|\bamb[ao]s\b", _A)


def nombra_tipo_tapizado(texto: object) -> bool:
    """¿El texto nombra las fundas tipo tapizado?"""
    return bool(_RX_TIPO_TAPIZADO.search(_sin_tildes(texto)))


def contesta_que_son_fundas(texto: object) -> bool:
    """¿La respuesta a la pregunta del paso 1 bis elige fundas? No, si elige cambiar el tapizado, las
    fundas a medida o pregunta la diferencia."""
    t = _sin_tildes(texto)
    if ya_eligio_tapiceria(texto) or _RX_A_MEDIDA.search(t) or _RX_COMPARA_FUNDAS.search(t):
        return False
    return bool(_RX_FUNDAS.search(t) or _RX_YA_DIJO_FUNDAS.search(t))


def vuelve_a_las_fundas_a_medida(texto: object) -> bool:
    """¿Nombra las fundas a medida o pide comparar las dos? Ahí las fundas ya no son solo las tipo tapizado."""
    t = _sin_tildes(texto)
    return bool(_RX_A_MEDIDA.search(t) or _RX_COMPARA_FUNDAS.search(t) or _RX_LAS_DOS.search(t))


def pedido_de_material(texto: object, historial_humano=()) -> dict:
    """Qué pide el cliente en este lote: fotos, video o que le reenvíen lo que ya tiene.

    `sin_video` mira también los mensajes anteriores: si avisó que no puede ver videos, vale
    para toda la conversación. Pedir de nuevo el precio no es pedir de nuevo el material.
    """
    t = _sin_tildes(texto)
    previos = [_sin_tildes(m) for m in historial_humano if isinstance(m, str)]
    return {
        "fotos": bool(_RX_PIDE_FOTOS.search(t)),
        "video": bool(_RX_PIDE_VIDEO.search(t)),
        "reenvio": bool(_RX_PIDE_REENVIO.search(t)) and not _RX_PIDE_PRECIO.search(t),
        "pide_envio": bool(_RX_PIDE_ENVIO.search(t)),
        "sin_video": any(_RX_SIN_VIDEO.search(m) for m in [*previos, t]),
    }


_RX_FRASE_CITADA = re.compile(r"«([^«»\n]+)»")


_RX_UBICACION_HORARIO = re.compile(r"Ubicación/horario al consultarlo:\n((?:«[^«»\n]+»\n?)+)")


def frases_de_ubicacion_y_horario(bloques: dict[str, str]) -> list[tuple[str, str]]:
    """Las frases fijas del guion para la dirección y el horario, en su orden: (tipo, frase)."""
    for texto in bloques.values():
        m = _RX_UBICACION_HORARIO.search(texto or "")
        if m:
            return [("horario" if " hs" in f else "ubicacion", f) for f in _RX_FRASE_EN_LINEA.findall(m.group(1))]
    return []


def mensaje_del_catalogo(bloques: dict[str, str]) -> str:
    """El mensaje del catálogo, tal como está en el guion: la frase y, abajo, el link (Mateo, 31/12)."""
    for texto in bloques.values():
        m = _RX_CATALOGO.search(texto or "")
        if m:
            return m.group(1)
    return MENSAJE_CATALOGO


def catalogo_del_guion(bloques: dict[str, str]) -> str:
    """El link del catálogo, que es el segundo renglón de ese mensaje."""
    return mensaje_del_catalogo(bloques).split("\n")[-1].strip()


def frases_del_guion(bloques: dict[str, str]) -> list[str]:
    """Las frases citadas del guion, de una línea y de cuatro palabras o más.

    Re-prueba de multimedia del 21/11: sirven para que una frase copiada con tildes o signos
    agregados salga como está escrita en el guion.
    """
    frases = []
    for texto in bloques.values():
        for frase in _RX_FRASE_CITADA.findall(texto or ""):
            frase = _js_trim(frase)
            if len(frase.split()) >= 4 and frase not in frases:
                frases.append(frase)
    return frases


def frases_paso_1bis(bloques: dict[str, str]) -> list[str]:
    """Las frases literales del paso 1 bis, en orden: la pregunta, el taller y las fundas.

    Salen del prompt y no están copiadas acá, para que sigan valiendo si Mateo las
    vuelve a redactar. Son las líneas que arrancan con «» dentro del párrafo «1 bis.».
    """
    parrafo = _RX_PASO_1BIS.search(bloques.get("recorrido") or "")
    if not parrafo:
        return []
    return [_js_trim(f).lstrip("¿") for f in _RX_FRASE_EN_LINEA.findall(parrafo.group(1))]


def _js_trim(s: str) -> str:
    inicio, fin = 0, len(s)
    while inicio < fin and s[inicio] in _WS_CHARS:
        inicio += 1
    while fin > inicio and s[fin - 1] in _WS_CHARS:
        fin -= 1
    return s[inicio:fin]


# ---------------------------------------------------------------------------
# 25/12 (pedido de Mateo): «Hola! 👋 Quiero información ¿Puedo chatear con alguien?» es el mensaje
# con que entran muchos clientes (viene escrito en los anuncios). Por «alguien» se leía como pedido
# de persona y la charla pasaba a Candela. No piden una persona: quieren información. El agente
# saluda como siempre y sigue con la pregunta del paso 1.
# ---------------------------------------------------------------------------
AVISO_PIDE_INFORMACION = "PIDE INFORMACIÓN"
_RX_CHATEAR_CON_ALGUIEN = re.compile(
    r"\b(?:puedo|podria|podemos|se puede|es posible)\s+(?:chatear|chatiar|hablar|conversar)\s+con\s+alguien\b",
    _A,
)
_RX_QUIERE_INFORMACION = re.compile(r"\b(?:info|informacion)\b", _A)
# Lo que puede acompañar a esa frase sin ser otro pedido: el saludo y «quiero (más) información».
_RX_SALUDO_O_INFORMACION = re.compile(
    r"\b(?:hola+|buenas|buen(?:os)? dias?|tardes|noches|que tal|como (?:estas|estan|va|andan|andas)"
    r"|quiero|quisiera|necesito|me gustaria|busco|deseo|recibir|tener|obtener|saber|mas|info|informacion"
    r"|por favor|porfa|gracias)\b",
    _A,
)


def pide_informacion(texto: object, primer_mensaje: bool = False) -> str | None:
    """¿«¿Puedo chatear con alguien?» viene como pedido de información y no de una persona?

    Vale si el mensaje además dice que quiere información, o si es el primer mensaje de la charla.
    Devuelve "sola" (el mensaje no trae nada más que el saludo y ese pedido), "con_mas" (trae otra
    cosa: un producto, una pregunta) o None. Si el resto del mensaje sí es para Candela (un reclamo,
    un pago, un turno, «con una persona»), devuelve None: sigue pasando.
    """
    t = _sin_tildes(texto)
    if not _RX_CHATEAR_CON_ALGUIEN.search(t):
        return None
    resto = _RX_CHATEAR_CON_ALGUIEN.sub(" ", t)
    if not (primer_mensaje or _RX_QUIERE_INFORMACION.search(resto)):
        return None
    if clasificar_fase(resto) == "candela":
        return None
    suelto = re.sub(r"[^a-z0-9]+", " ", _RX_SALUDO_O_INFORMACION.sub(" ", resto)).strip()
    return "con_mas" if suelto else "sola"


def sin_chatear_con_alguien(texto: object) -> str:
    """El lote sin «¿Puedo chatear con alguien?», para leer qué más pide."""
    return _RX_CHATEAR_CON_ALGUIEN.sub(" ", _sin_tildes(texto))


def clasificar_fase(texto: object, sin_chatear_con_alguien: bool = False) -> str:
    """La fase orientativa del lote: candela, cotizacion, objeciones, multimedia, inicio o seguimiento.

    `sin_chatear_con_alguien`: el lote trae «¿Puedo chatear con alguien?» como pedido de información
    (ver `pide_informacion`); esa frase no cuenta para la fase.
    """
    t = "" if texto is None else (texto if isinstance(texto, str) else str(texto))
    t = _DIACRITICOS.sub("", unicodedata.normalize("NFD", t)).lower()
    if sin_chatear_con_alguien:
        t = _RX_CHATEAR_CON_ALGUIEN.sub(" ", t)
    if _F_CANDELA.search(t):
        return "candela"
    if _F_MEDIO.search(t) and _F_PREGUNTA_PRECIO.search(t):
        return "cotizacion"
    # Re-prueba del 15/12 (B2): «que diferencia hay entre pagar por transferencia, efectivo o las
    # cuotas?» entraba como multimedia por «diferencia», sin el bloque de cotización, y el modelo
    # pasaba la charla a Candela. La diferencia entre medios de pago es una pregunta de precio.
    if _F_MEDIO.search(t) and _F_ENTRE_MEDIOS.search(t) and not _F_FUNDAS_COMPARADAS.search(t):
        return "cotizacion"
    if _F_DESCUENTO.search(t):
        return "candela"
    if _F_OBJECIONES.search(t):
        return "objeciones"
    if _F_MULTIMEDIA.search(t):
        return "multimedia"
    if _F_COTIZACION.search(t):
        return "cotizacion"
    if _F_INICIO.search(_js_trim(t)):
        return "inicio"
    return "seguimiento"


def leer_bloques(ruta: Path | str = RUTA_PROMPT) -> dict[str, str]:
    """Lee los bloques del prompt, partidos por <!-- BLOQUE nombre --> y con trim.

    Falla (ValueError) si un bloque está repetido o si falta uno que usa alguna fase.
    """
    documento = Path(ruta).read_bytes().decode("utf-8")
    partes = _MARCADOR.split(documento)
    bloques: dict[str, str] = {}
    for i in range(1, len(partes), 2):
        if partes[i] in bloques:
            raise ValueError(f"Bloque duplicado: {partes[i]}")
        bloques[partes[i]] = _js_trim(partes[i + 1])
    for clave in dict.fromkeys(k for usados in FASE_A_BLOQUES.values() for k in usados):
        if not bloques.get(clave):
            raise ValueError(f"Falta bloque de prompt: {clave}")
    return bloques


def leer_metadatos_catalogo(ruta: Path | str = RUTA_CATALOGO) -> dict[str, dict]:
    """Las piezas habilitadas del catálogo: id → version, titulo, productos, formato y contenidos."""
    catalogo = json.loads(Path(ruta).read_bytes().decode("utf-8"))
    metadatos: dict[str, dict] = {}
    for a in catalogo["assets"]:
        if not a.get("habilitado"):
            continue
        contenidos = [
            r["contenido"]
            for r in catalogo["rutas"]
            if any(a["id"] in o["asset_ids"] for o in r["opciones"])
        ]
        metadatos[a["id"]] = {
            "version": a.get("version"),
            "titulo": a.get("titulo"),
            "productos": a.get("productos_visibles"),
            "formato": a.get("formato"),
            "contenidos": list(dict.fromkeys(contenidos)),
        }
    return metadatos


def _igual_js(a: object, b: object) -> bool:
    """=== de JS para los valores de un JSON (sin confundir 1, 1.0 y true)."""
    if isinstance(a, bool) or isinstance(b, bool):
        return isinstance(a, bool) and isinstance(b, bool) and a == b
    if isinstance(a, (int, float)) and isinstance(b, (int, float)):
        return a == b
    return type(a) is type(b) and isinstance(a, (str, type(None))) and a == b


def ultimo_material(registros: object, metadatos: dict) -> list[dict]:
    """Las piezas del último envío de fotos o videos, en el orden en que salieron.

    Las filas vienen de la más reciente a la más vieja; las que salieron juntas comparten `lote`.
    """
    if not isinstance(registros, list):
        return []
    filas = [r for r in registros
             if isinstance(r, dict) and r.get("aceptado") is True and r.get("asset_id") in metadatos]
    if not filas:
        return []
    lote = filas[0].get("lote")
    juntas = [filas[0]]
    for fila in filas[1:]:
        if lote is None or fila.get("lote") != lote:
            break
        juntas.append(fila)
    return [metadatos[f["asset_id"]] for f in reversed(juntas)]


def _aviso_de_reenvio(registros: object, metadatos: dict) -> str:
    """El renglón del contexto para cuando el cliente pide que le manden algo otra vez."""
    aviso = ("- PEDIDO DE REENVÍO: el cliente dice que no pudo ver o abrir algo que ya recibió, o lo pide otra "
             "vez. Lo que no carga o no se abre es un video, no un mensaje de texto. ")
    ultimo = ultimo_material(registros, metadatos)
    if ultimo:
        titulos = ", ".join(f"«{p['titulo']}»" for p in ultimo)
        productos = ", ".join(dict.fromkeys(x for p in ultimo for x in p["productos"]))
        aviso += (f"Lo último que se le mandó fue {titulos} (material de {productos}; los títulos son internos). "
                  "Si no nombra otra cosa, reenviale eso en este turno con enviar_multimedia y "
                  "reenvio_solicitado true. ")
    else:
        aviso += "Si fue un video, reenviáselo con enviar_multimedia y reenvio_solicitado true. "
    return aviso + "No lo derives por esto ni le digas que busque más arriba."


def resumir_multimedia(registros: object, metadatos: dict) -> list[dict]:
    """Las piezas ya mandadas o inciertas, una por pieza, con la versión vigente del catálogo."""
    if not isinstance(registros, list):
        return []
    usados: set[str] = set()
    salida: list[dict] = []
    for r in registros[:60]:
        if not isinstance(r, dict) or not isinstance(r.get("asset_id"), str) or r["asset_id"] not in metadatos:
            continue
        meta = metadatos[r["asset_id"]]
        if "version" not in r or not _igual_js(r["version"], meta["version"]) or r["asset_id"] in usados:
            continue
        aceptado = r.get("aceptado") is True
        incierto = r.get("hay_envio_incierto") is True
        if not aceptado and not incierto:
            continue
        usados.add(r["asset_id"])
        salida.append({
            "pieza": r["asset_id"],
            "titulo": meta["titulo"],
            "productos": meta["productos"],
            "contenidos": meta["contenidos"],
            "formato": meta["formato"],
            "aceptado_por_chatwoot": aceptado,
            "hay_envio_incierto": incierto,
        })
    return salida


_FECHA_ISO = re.compile(
    r"^(?:[0-9]{4}|[+-][0-9]{6})(?:-[0-9]{2}(?:-[0-9]{2})?)?"
    r"(?:T[0-9]{2}:[0-9]{2}(?::[0-9]{2}(?:\.[0-9]+)?)?(?:Z|[+-][0-9]{2}:[0-9]{2})?)?\Z"
)


def _dias_desde_1970(anio: int, mes: int, dia: int) -> int:
    """Días del calendario gregoriano proléptico desde 1970-01-01 (como Date de JS)."""
    anio -= mes <= 2
    era = (anio if anio >= 0 else anio - 399) // 400
    yoe = anio - era * 400
    doy = (153 * (mes + (-3 if mes > 2 else 9)) + 2) // 5 + dia - 1
    doe = yoe * 365 + yoe // 4 - yoe // 100 + doy
    return era * 146097 + doe - 719468


def _fecha_valida(fecha: object) -> bool:
    """Number.isFinite(Date.parse(fecha)) para fechas ISO (el formato que arma fecha_buenos_aires).

    Otros formatos que V8 también entiende cuentan como inválidos: acá solo
    llega la fecha que arma fecha_buenos_aires.
    """
    if not isinstance(fecha, str) or not _FECHA_ISO.match(fecha) or fecha.startswith("-000000"):
        return False
    m = re.match(
        r"^([+-]?[0-9]+)(?:-([0-9]{2})(?:-([0-9]{2}))?)?"
        r"(?:T([0-9]{2}):([0-9]{2})(?::([0-9]{2})(?:\.([0-9]+))?)?(?:Z|([+-])([0-9]{2}):([0-9]{2}))?)?\Z",
        fecha,
    )
    anio, mes, dia = int(m.group(1)), int(m.group(2) or 1), int(m.group(3) or 1)
    hora, minuto, seg = int(m.group(4) or 0), int(m.group(5) or 0), int(m.group(6) or 0)
    ms = int((m.group(7) or "0")[:3].ljust(3, "0"))
    if not (1 <= mes <= 12 and 1 <= dia <= 31 and minuto <= 59 and seg <= 59):
        return False
    if hora > 24 or (hora == 24 and (minuto or seg or ms)):
        return False
    desfase = 0
    if m.group(8):
        if int(m.group(9)) > 23 or int(m.group(10)) > 59:
            return False
        desfase = (int(m.group(9)) * 60 + int(m.group(10))) * (1 if m.group(8) == "+" else -1)
    total = ((_dias_desde_1970(anio, mes, dia) * 24 + hora) * 60 + minuto - desfase) * 60000 + seg * 1000 + ms
    return abs(total) <= 8_640_000_000_000_000


# ---------------------------------------------------------------------------
# 29/12 (pedido de Mateo): el recorrido de fundas (ver fundas.py). El flujo muestra las opciones
# para el vehículo cuando el modelo llama buscar_precio; acá se le avisa al modelo en qué punto
# está el cliente, para que no presente, no mande videos por su cuenta y no repita lo ya mostrado.
# ---------------------------------------------------------------------------
AVISO_RECORRIDO_DE_FUNDAS = "RECORRIDO DE FUNDAS"
AVISO_DOS_OPCIONES_MOSTRADAS = "OPCIONES DE FUNDAS YA MOSTRADAS"
AVISO_SOLO_FUNDAS_MOSTRADAS = "FUNDAS A MEDIDA YA MOSTRADAS"
AVISO_DISENOS_MOSTRADOS = "DISEÑOS YA MOSTRADOS"
AVISO_ANIO_PARA_LAS_FUNDAS = "AÑO PARA LAS FUNDAS"
AVISO_INSISTE_CON_EL_PRECIO = "INSISTE CON EL PRECIO"
# 31/12 (Mateo): el cliente pidió diseños, colores o modelos y además otra cosa. El mensaje del catálogo
# lo manda el flujo, primero; el modelo contesta lo demás.
AVISO_CATALOGO = "CATÁLOGO"
_SIN_TAPIZADO_CON_ENVIO = (
    " Por la lista de precios, con envío no hay fundas tipo tapizado para su vehículo: no las ofrezcas por tu "
    "cuenta. Si las pide él, llamá buscar_precio con producto tipo tapizado y seguí su resultado."
)


ACCION_FINAL_FUNDAS_SIN_MODALIDAD = (
    "Busca fundas y todavía no eligió envío o taller. Si en este mensaje lo eligió con sus palabras, buscar_precio "
    "con producto fundas y esa modalidad. Si no lo eligió: sin herramientas (pedir el precio sin ese dato no es "
    "motivo para derivar_humano), respondé solo la pregunta de modalidad del paso 3, tal cual, si ya dijo su "
    "vehículo en este mensaje o antes; si nunca lo dijo, solo la pregunta del modelo del paso 3. Si además "
    "preguntó otra cosa que el guion responde, respondela antes, en un párrafo aparte."
)


# …y con envío o taller ya elegido el modelo contestó solo «Si, hacemos envios a Salta y a todo el pais» y
# después la frase de insistencia: la charla quedó trabada sin mostrarle las opciones.
ACCION_FINAL_FUNDAS_CON_MODALIDAD = (
    "Busca fundas y ya eligió {modalidad} (lo confirmó el flujo, aunque lo haya dicho como pregunta: no se lo "
    "vuelvas a preguntar ni uses la frase de insistencia). Si ya dijo su vehículo, en este mensaje o antes, "
    "buscar_precio AHORA con producto fundas y esa modalidad, omitiendo anio si falta: las opciones se las muestra "
    "el flujo. Si nunca dijo su vehículo, respondé solo la pregunta del modelo del paso 3. Si además preguntó otra "
    "cosa que el guion responde, respondela en un párrafo aparte."
)


def avisos_del_recorrido_de_fundas(entrada: dict, mensaje: str | None = None) -> list[str]:
    """Los avisos del recorrido de fundas para este turno, sin el guion inicial.

    entrada: fundas_sin_mostrar (busca fundas y todavía no se le mostraron las opciones),
    paso_de_fundas (el último paso mostrado: dos, solo, disenos o anio), fundas_insiste (la frase
    que toca si pide el precio sin haber elegido envío o taller) y modalidad_confirmada.
    mensaje: el del catálogo de WhatsApp, como está en el guion. Va cuando el cliente quiere elegir
    el diseño y el color (Mateo, 29/12 y 31/12).
    """
    avisos = []
    mensaje = mensaje or MENSAJE_CATALOGO
    con_envio = entrada.get("modalidad_confirmada") == "envio"
    paso = entrada.get("paso_de_fundas")
    if entrada.get("fundas_sin_mostrar") is True:
        avisos.append(
            f"{AVISO_RECORRIDO_DE_FUNDAS}: el cliente busca fundas y todavía no se le mostraron las opciones para su "
            "vehículo. El orden es, de a un dato por mensaje: el modelo del vehículo si falta, con la pregunta del "
            "modelo del paso 3; después, si falta, envío o taller, con la pregunta de modalidad del paso 3; y con los "
            "dos datos, buscar_precio con producto fundas. Las opciones para su vehículo, con su video y su pregunta, "
            "las muestra el flujo cuando llamás buscar_precio: no hagas ninguna presentación, no mandes videos que el "
            "cliente no pidió y no preguntes vos cuál de las dos fundas quiere. Si el cliente ya dijo su vehículo, en "
            "este mensaje o en uno anterior, no se lo vuelvas a preguntar."
        )
    elif paso == "dos":
        avisos.append(
            f"{AVISO_DOS_OPCIONES_MOSTRADAS}: al cliente ya se le mostraron las dos opciones (fundas a medida y fundas "
            f"tipo tapizado) con el video comparativo y la pregunta «{PREGUNTA_DOS_OPCIONES}». No las muestres de "
            "nuevo. Si elige una, llamá buscar_precio con ese producto (la primera es fundas; la segunda o la última, "
            "tipo tapizado), sin mandar otro video; si pide el precio de las dos, buscar_precio con los dos productos "
            "como comparacion. Si pregunta otra cosa, respondé eso."
        )
    elif paso == "solo":
        avisos.append(
            f"{AVISO_SOLO_FUNDAS_MOSTRADAS}: al cliente ya se le mostraron las fundas a medida con su video y la "
            f"pregunta «{PREGUNTA_SOLO_FUNDAS}». No mandes otro video. Si quiere saber el valor, llamá buscar_precio "
            "con producto fundas. Si quiere elegir el diseño y el color va el catálogo de WhatsApp: escribí solo este "
            f"mensaje, tal cual, «{mensaje}», y en otro párrafo solo esta pregunta, tal cual: «{PREGUNTA_DISENOS}»"
            + (_SIN_TAPIZADO_CON_ENVIO if con_envio else "")
        )
    elif paso == "disenos":
        avisos.append(
            f"{AVISO_DISENOS_MOSTRADOS}: al cliente ya se le pasó el mensaje del catálogo de WhatsApp para elegir el "
            f"diseño y el color de las fundas a medida, con la pregunta «{PREGUNTA_DISENOS}». No lo repitas si no lo "
            "pide. Si elige una opción o pide el valor, llamá buscar_precio con producto fundas: el diseño y el "
            "color no cambian el precio." + (_SIN_TAPIZADO_CON_ENVIO if con_envio else "")
        )
    elif paso == "anio":
        avisos.append(
            f"{AVISO_ANIO_PARA_LAS_FUNDAS}: al cliente se le preguntó el año de su vehículo para saber qué fundas se le "
            "pueden ofrecer con envío. Llamá buscar_precio con producto fundas, con el año si lo dijo y sin anio si no "
            "lo sabe: las opciones para su vehículo las muestra el flujo. No mandes videos por tu cuenta ni le "
            "preguntes otra cosa antes."
        )
    frase = entrada.get("fundas_insiste")
    if isinstance(frase, str) and frase:
        avisos.append(
            f"{AVISO_INSISTE_CON_EL_PRECIO}: el cliente pide el precio de las fundas y todavía no dijo si es con envío "
            "o para colocar en el taller. Sin ese dato no se cotiza, y no es motivo para pasar la conversación a una "
            "persona. Si además preguntó otra cosa que el guion responde, respondela; y cerrá con esta frase, tal "
            f"cual, en lugar de la pregunta de modalidad: «{frase}» Si en este mismo mensaje sí eligió envío o taller "
            "con sus palabras, no uses la frase: llamá buscar_precio con esa modalidad."
        )
    return avisos


def ensamblar_prompt(entrada: dict, bloques: dict[str, str], fecha_actual: object, metadatos: dict | None = None) -> dict:
    """Arma el prompt del turno.

    entrada: texto (el lote), modalidad_confirmada, multimedia_registrada y
    saludo_inicial_enviado (lo que devuelve preparar_estado).
    Devuelve prompt_version, fase_detectada, bloques_usados y prompt_ensamblado.
    """
    metadatos = {} if metadatos is None else metadatos
    # 25/12 (Mateo): «Quiero información ¿Puedo chatear con alguien?» no es pedir una persona.
    informacion = entrada.get("pide_informacion") in ("sola", "con_mas")
    fase = clasificar_fase(entrada.get("texto"), sin_chatear_con_alguien=informacion)
    usados = FASE_A_BLOQUES[fase]
    fecha = fecha_actual if _fecha_valida(fecha_actual) else "fecha no disponible"
    modalidad = entrada.get("modalidad_confirmada")
    modalidad = modalidad if isinstance(modalidad, str) and modalidad in ("caba", "envio") else "sin_confirmar"
    multimedia = json.dumps(
        resumir_multimedia(entrada.get("multimedia_registrada"), metadatos),
        ensure_ascii=False,
        separators=(",", ":"),
    )
    contexto = "\n".join([
        "CONTEXTO OPERATIVO SUMINISTRADO POR EL WORKFLOW",
        f"Fecha actual en America/Argentina/Buenos_Aires: {fecha}",
        "CAPACIDADES OPERATIVAS",
        "- herramienta_disponible: enviar_multimedia",
        "- herramienta_precio_disponible: buscar_precio",
        "- derivacion_efectiva_disponible: true (derivar_humano; solo el resultado confirma pausa, asignación y aviso)",
        "- medidas_por_vehiculo_verificadas_disponibles: false",
        f"Modalidad humana: {modalidad}.",
        # 1/12: mientras rige la promo de diciembre, la planilla de diciembre.
        f"- fuente_oficial_de_precios: https://docs.google.com/spreadsheets/d/{planilla.planilla_vigente()}/edit (solo buscar_precio ejecuta la consulta)",
        "MULTIMEDIA REGISTRADA (datos internos, no copiar):",
        multimedia,
        "Aceptado no significa visto. No repitas sin pedido; no reintentes inciertos. Registro vacío no borra el historial.",
        "- El flujo ya envió su saludo inicial en este turno. No agregues otro saludo."
        if entrada.get("saludo_inicial_enviado") is True
        else "- No reinicies el saludo: continuá según el historial y el mensaje actual.",
        f"Fase orientativa: {fase}; manda el pedido actual y los datos del historial.",
    ])
    # Pedido de Mateo del 1/12: la promo de diciembre (textos y preguntas de la cotización).
    if promo.vigente():
        contexto += "\n" + promo.AVISO_PROMPT
    if fase == "candela":
        accion_final = "Gestión de compra/pago o persona: derivar_humano AHORA; consulta de precio por medio: buscar_precio."
    elif fase == "cotizacion":
        accion_final = "Precio pendiente + modelo/modalidad conocidos: buscar_precio AHORA, omitiendo anio si falta."
    else:
        accion_final = "Conservá lo respondido y no agregues requisitos; la última pregunta del bot no obliga al cliente."
    if informacion:
        contexto += (
            f"\n- {AVISO_PIDE_INFORMACION}: «¿Puedo chatear con alguien?» junto a un pedido de información es el "
            "mensaje con que llegan desde los anuncios. El cliente quiere información, no pidió una persona: no "
            "invoques derivar_humano por esa frase. Seguí el recorrido con lo que pidió; si todavía no nombró "
            "ningún producto, va la pregunta del paso 1."
        )
    # Corrección del 20/11: el paso 1 bis pendiente va antes que cualquier otra acción.
    frases = frases_paso_1bis(bloques) if entrada.get("pregunta_tapizado_pendiente") is True else []
    if frases and ya_eligio_tapiceria(entrada.get("texto")):
        # Prueba del 21/11 (R13): se le preguntaba «cambiar tu tapizado o protegerlo con fundas?» a quien
        # acababa de escribir «quiero cambiarle el tapizado».
        contexto += (
            f"\n- {AVISO_PASO_1BIS}: el cliente ya dijo que quiere cambiar el tapizado y no fundas. No hagas "
            "la pregunta de retapizar: es tapicería. Si todavía no dijo que puede acercarse, hacé solo la "
            "pregunta del taller del paso 1 bis, tal cual."
        )
        accion_final = "Tapicería ya elegida: pregunta del taller del paso 1 bis, sin la pregunta de retapizar."
    elif frases:
        contexto += (
            f"\n- {AVISO_PASO_1BIS}: el cliente nombró tapizar o tapizado y la pregunta del paso 1 bis "
            f"todavía no se hizo en esta conversación. Hacela ahora, sola y tal cual: «{frases[0]}» "
            "Va antes de pedir el modelo, presentar, cotizar o llamar herramientas. Pedir «fundas tipo "
            "tapizado» no cuenta como aclaración. Única excepción: si ya dijo con claridad que quiere "
            "cambiar el tapizado y no fundas, seguí con la pregunta del taller del paso 1 bis."
        )
        accion_final = "Paso 1 bis pendiente: hacé solo la pregunta de tapizado, sin herramientas en este turno."
    # Campaña de multimedia del 21/11: el cliente pidió ver material y recibió la pregunta del paso
    # 1 bis. Cuando la contesta, ese pedido sigue en pie (se había perdido y salió otro producto).
    # Re-prueba del 21/11: ante «no me cargó, me lo pasás de nuevo?» el modelo pasaba a Candela.
    if entrada.get("fundas_son_a_medida") is True:
        contexto += (
            "\n- FUNDAS A MEDIDA: el cliente pidió fundas y no nombró tapizado ni tapicería. Son fundas a "
            "medida: seguí su recorrido (paso 2 y después el 3). No mandes el video comparativo, no "
            "preguntes cuál de las dos opciones y no cotices tipo tapizado."
        )
    # Conversación 14 (24/11): la lista de productos. El guion sin esa frase (el original de n8n)
    # no lleva estos avisos.
    del_paso_1 = frases_paso_1(bloques)
    lista = del_paso_1[1] if len(del_paso_1) > 1 else None
    productos = entrada.get("lista_de_productos") if lista else None
    if productos == "listar":
        contexto += (
            f"\n- {AVISO_LISTA_DE_PRODUCTOS}: el cliente todavía no nombró ningún producto y pide que le muestren "
            "o le cuenten qué hay. Respondé solo esto, tal cual, sin herramientas y sin la pregunta del paso 1: "
            f"«{lista}»"
        )
        accion_final = "Lista de productos: respondé solo esa frase, tal cual, sin herramientas en este turno."
    elif productos == "preguntar":
        contexto += (
            "\n- PREGUNTA DEL PASO 1: el cliente pide precio y todavía no nombró ningún producto. No cotices ni "
            f"asumas un producto. Respondé solo esto, tal cual y sin herramientas: «{del_paso_1[0]}»"
        )
        accion_final = "Falta el producto: respondé solo la pregunta del paso 1, tal cual, sin herramientas."
    elif productos == "ya_preguntada":
        contexto += (
            "\n- PREGUNTA DEL PASO 1 YA HECHA: va una sola vez en la conversación. No la repitas ni la reformules, "
            "tampoco con productos adentro. Si el cliente sigue sin nombrar un producto y hay que preguntarle, "
            f"respondé solo con la lista de productos, tal cual: «{lista}»"
        )
    elif productos == "ya_enviada":
        contexto += (
            f"\n- {AVISO_LISTA_DE_PRODUCTOS} YA ENVIADA: la pregunta del paso 1 y la lista de productos ya salieron "
            "en esta conversación: no las repitas ni las reformules, y no cierres preguntando cuál le interesó. Si "
            "dice todos, todas las opciones o acepta sin nombrar ninguno, mandale con enviar_multimedia la "
            "presentación de los cuatro productos (fundas, tipo tapizado, alfombra y cubrevolante), sin texto."
        )
    # Conversación 14 (24/11): eligió «Fundas tipo tapizado» después de ver el video comparativo y
    # se le preguntó si quería retapizar. También «la segunda» o «las completas» son tipo tapizado.
    if entrada.get("tipo_tapizado_elegido") is True:
        contexto += (
            f"\n- {AVISO_TIPO_TAPIZADO}: al cliente ya se le ofrecieron las fundas tipo tapizado (la funda completa "
            "de cuero, la segunda de las dos fundas) y las eligió. No hagas la pregunta del paso 1 bis ni vuelvas a "
            "preguntar cuál quiere: seguí el recorrido de fundas tipo tapizado (el modelo del vehículo si falta, la "
            "modalidad si falta y buscar_precio con producto tipo tapizado). Si ya recibió el video comparativo, "
            "no le mandes otro video: va directo la cotización. Si todavía no vio ningún video de estas fundas, "
            "antes va su material."
        )
    # Ronda del 14/12 (B3): después del video comparativo eligió «la primera».
    if entrada.get("fundas_a_medida_elegidas") is True:
        contexto += (
            "\n- FUNDAS A MEDIDA ELEGIDAS: al cliente se le mostraron las dos fundas y eligió la primera: son las "
            "fundas a medida. No hagas la pregunta del paso 1 bis ni vuelvas a preguntar cuál quiere: seguí el "
            "recorrido de fundas a medida (el modelo del vehículo si falta, la modalidad si falta y buscar_precio "
            "con producto fundas). Ya vio el video comparativo: no hagas ninguna presentación y no le mandes otro "
            "video. No cotices tipo tapizado."
        )
    # Ronda del 14/12 (A3): el cliente contesta la pregunta de envío o taller y el código no reconoció cuál.
    if entrada.get("responde_modalidad") is True:
        contexto += (
            "\n- RESPUESTA A ENVÍO O TALLER: el cliente está contestando la pregunta de modalidad con sus palabras. "
            "Si eligió una de las dos de cualquier forma («lo coloco ahí», «lo pongo con ustedes», «me lo traen»), "
            "ya está decidido: no vuelvas a preguntar; llamá buscar_precio con esa modalidad (caba o envio) y "
            "contestá además lo que haya preguntado en ese mensaje. Si no eligió (solo preguntó algo o dijo dónde "
            "vive), no la inventes."
        )
    # Campaña del 6/12 (C02): pidió tipo tapizado y a la pregunta de retapizar contestó «fundas».
    if entrada.get("fundas_tipo_tapizado") is True:
        contexto += (
            f"\n- {AVISO_FUNDAS_TIPO_TAPIZADO}: el cliente pidió fundas tipo tapizado y, a la pregunta del paso 1 bis, "
            "contestó que quiere fundas, no cambiar el tapizado. Son las fundas tipo tapizado que pidió: seguí su "
            "recorrido (su material si todavía no lo vio, el modelo del vehículo si falta, la modalidad si falta y "
            "buscar_precio con producto tipo tapizado). Lo que pregunte de estas fundas (plazos, garantía) es de "
            "tipo tapizado. No hagas la presentación de fundas a medida ni mandes su video, y no cotices fundas a medida."
        )
    # 29/12 (Mateo): el recorrido de fundas. En qué punto está el cliente y qué sigue.
    contexto += "".join(
        "\n- " + aviso for aviso in avisos_del_recorrido_de_fundas(entrada, mensaje_del_catalogo(bloques)))
    # 31/12 (Mateo): el catálogo ya sale en este turno, delante de lo que conteste el modelo.
    if entrada.get("va_el_catalogo") is True:
        contexto += (
            f"\n- {AVISO_CATALOGO}: el cliente preguntó por los diseños, los colores o los modelos y el mensaje del "
            "catálogo ya sale solo, antes de tu respuesta: no lo escribas ni lo anuncies, no prometas fotos y no uses "
            "enviar_multimedia por eso. Respondé lo demás que pide el mensaje y seguí el recorrido donde estaba. Si no "
            "pide nada más y no falta ningún dato, respondé vacío."
        )
    # Prueba como cliente real del 29/12: a «cuanto salen las fundas para onix?» el modelo volvía a preguntar
    # el vehículo, hacía las dos preguntas juntas o pasaba a Candela. La acción final decía «buscar_precio
    # AHORA» aunque faltara la modalidad: ahora dice qué pregunta toca.
    if (entrada.get("fundas_sin_mostrar") is True and not entrada.get("fundas_insiste")
            and fase in ("cotizacion", "seguimiento") and not frases and productos not in ("listar", "preguntar")):
        elegida = {"envio": "envío", "caba": "colocación en el taller de CABA"}.get(entrada.get("modalidad_confirmada"))
        accion_final = (ACCION_FINAL_FUNDAS_CON_MODALIDAD.format(modalidad=elegida) if elegida
                        else ACCION_FINAL_FUNDAS_SIN_MODALIDAD)
    # Prueba del 17/12 (V2): con varios productos cotizados, «pasame los dos precios en efectivo y en
    # cuotas» recibió solo el último.
    if entrada.get("ya_cotizados"):
        contexto += (
            f"\n- YA COTIZADO EN ESTA CONVERSACIÓN: {entrada['ya_cotizados']}. El cliente habla de varios a la vez: "
            "llamá buscar_precio con todos los productos a los que se refiere en la misma consulta (si dice «los dos» "
            "y hay más, los últimos dos), y una vez por cada medio de pago que nombre."
        )
    if entrada.get("reenvio_pedido") is True:
        contexto += "\n" + _aviso_de_reenvio(entrada.get("multimedia_registrada"), metadatos)
    pendiente = entrada.get("material_pendiente")
    if isinstance(pendiente, str) and _js_trim(pendiente):
        contexto += (
            f"\n- PEDIDO DE MATERIAL PENDIENTE: antes de la pregunta del paso 1 bis el cliente pidió ver material: "
            f"«{_js_trim(pendiente)}». Si ahora aclaró que son fundas, mandáselo en este turno con "
            "enviar_multimedia, del producto que nombró en ese mensaje (si dijo «tipo tapizado», producto "
            "tipo tapizado, no fundas)."
        )
    cuerpo = "\n\n".join(bloques.get(k) or "" for k in usados if k != "decision")
    decision = bloques.get("decision", "undefined")
    return {
        "prompt_version": PROMPT_VERSION,
        "fase_detectada": fase,
        "bloques_usados": list(usados),
        "prompt_ensamblado": cuerpo + "\n\n" + contexto + "\n\n" + decision + "\nACCIÓN FINAL: " + accion_final,
    }


def fecha_buenos_aires(ahora: datetime | None = None) -> str:
    """La hora de Buenos Aires como la da Luxon: 2026-11-15T14:03:07.123-03:00."""
    try:
        from zoneinfo import ZoneInfo

        zona = ZoneInfo("America/Argentina/Buenos_Aires")
    except Exception:  # sin datos de zonas (Windows sin tzdata): Argentina es UTC-3 fijo
        zona = timezone(timedelta(hours=-3))
    ahora = ahora or datetime.now(timezone.utc)
    return ahora.astimezone(zona).isoformat(timespec="milliseconds")


def armar_prompt_turno(entrada: dict, fecha_actual: str | None = None) -> dict:
    """Atajo: lee bloques y catálogo y ensambla con la hora actual de Buenos Aires."""
    return ensamblar_prompt(
        entrada,
        leer_bloques(),
        fecha_actual if fecha_actual is not None else fecha_buenos_aires(),
        leer_metadatos_catalogo(),
    )
