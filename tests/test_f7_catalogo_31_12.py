"""El catálogo de WhatsApp en lugar de las fotos, pedido de Mateo del 31/12/2026. Sin red ni tokens.

Melanie (conversación 10) escribió «Cuales son los diseñosv» y el agente le mandó cinco fotos. Regla de
Mateo: «Cuando le pregunten sobre diseños, pasa directamente el catálogo. Las fotos no van más. Elimina
las fotos de donde sea. Siempre que pregunten sobre diseños o pregunten sobre qué color puedo elegir o
qué diseños tienen disponibles, catálogo, de una». El mensaje, tal cual, en dos renglones.

En las charlas reales casi nadie dice «diseños»: preguntan por los «modelos». Cuenta igual.
"""

from __future__ import annotations

import json
import re
from pathlib import Path

import pytest
from langchain_core.messages import AIMessage

from agente.f7 import catalogo, textos as fijos
from agente.f7.multimedia.descripcion import DESCRIPCION_ENVIAR_MULTIMEDIA, DESCRIPCION_SOLICITUDES
from agente.f7.prompt import catalogo_del_guion, leer_bloques, mensaje_del_catalogo
from test_f7_recorrido_de_fundas import (
    ALGUNA_TE_GUSTO, CATALOGO, FUNDAS_GOL_TALLER, GOL, MODALIDAD_EN_GLOBOS, NECESITARIA, PASE, POLO,
    PREGUNTA_MODALIDAD, PREGUNTA_TALLER, agente, cotizaciones, decir, hasta_la_pregunta_de_modalidad,
    hasta_las_opciones, piezas, precio, textos, video)
from test_f7_turno import _sistema

RAIZ = Path(__file__).resolve().parents[1]
MENSAJE = "Ingresa en este link para conocer nuestro catálogo 👇🏼\nhttps://wa.me/c/5491156013327"
GARANTIA = "Contas con garantía de fábrica por 90 días desde su colocación"
PREGUNTA_1BIS = "Quisieras cambiar tu tapizado o protegerlo con unas fundas que se colocan por encima?"


def test_el_mensaje_es_el_de_mateo_en_el_guion_y_en_el_codigo():
    assert fijos.MENSAJE_CATALOGO == MENSAJE
    guion = (RAIZ / "prompts" / "f7" / "SYSTEM_PROMPT_F7_V1.md").read_text(encoding="utf-8")
    assert "«" + MENSAJE + "»" in guion
    bloques = leer_bloques()
    assert mensaje_del_catalogo(bloques) == MENSAJE and catalogo_del_guion(bloques) == CATALOGO


# --- Cuándo pide el catálogo ----------------------------------------------------------------------
# Los marcados «real» son mensajes de clientes que entraron por Chatwoot, con sus faltas.

@pytest.mark.parametrize("texto", [
    "Cuales son los diseñosv",                                    # real, Melanie
    "Bueno ok manda catalogo",                                    # real
    "Tienen catálogo",                                            # real
    "¿Qué modelos tienen disponibles?",                           # real
    "Me podrías mandar los modelos que tienen",                   # real
    "Tenes algunos modelos para ver .",                           # real
    "Dónde puedo ver los modelos",                                # real
    "qué diseños tienen disponibles?", "qué color puedo elegir?",  # como lo dijo Mateo
    "Mostrame diseños y colores", "y que colores hay?", "qué colores hay?", "y los colores?", "colores?",
    "y diseños qué hay?", "y de los diseños de las fundas?", "quiero ver los diseños", "quisiera elegir el color",
    "quiero elegir color", "elegir el diseño", "puedo elegir el color?", "se puede elegir el diseño?",
    "hola, en qué colores vienen las fundas a medida?", "mandame todos los diseños que tengas",
    "Hola! me pasás fotos de los diseños de las fundas a medida?", "hola tenes fotos de los diseños de las fundas?",
    "los diseños digo, las fotos de los diseños", "pero los diseños y los colores no los tenés en foto?",
    "y del diseño diamante en negro con costura roja no tenés foto?",
    "Hola, tenés un catálogo para ver los productos?", "me pasas el catalogo de nuevo?", "dale. y qué colores hay?",
    "Buenas, las alfombras en qué colores vienen? tenés fotos de los modelos?", "lo tienen en rojo?",
    "vienen en otros colores?", "tenes otros diseños?", "q diceños tenes", "que color tienen", "catalago?",
    "de que colores las hacen?", "que opciones de colores hay", "modelos?", "me pasarias los modelos porfa",
    "me gustaria ver los diseños", "el color se puede elegir?", "el color lo elijo yo?", "que modelo de fundas tienen",
    "tenes algun diseño para mostrarme?", "los diseños cuales son", "q modelo de funda tienen", "en que colores?",
    "se puede en beige?", "que variedad de colores hay", "me mandas los colores asi elijo", "color?",
    "tenes mas fotos de los diseños", "como puedo ver los colores", "que tonos de marron tienen",
])
def test_solo_pide_el_catalogo(texto):
    assert catalogo.pedido(texto).tipo == "solo"


@pytest.mark.parametrize("texto, resto", [
    ("Me mostras modelos y precios???gracias", "precios"),                                          # real
    ("modelos, precio y entrega para un Cronos", "precio y entrega para un Cronos"),                # real
    ("Me podras pasar modelos y precio por favor", "precio por favor"),                             # real
    ("Hola precio de funda para Renault Logan privilegie? precio y modelos por favor?", "Renault Logan"),  # real
    ("Hola fundas para una Fiat Toro Volcano 2025... Precio y modelos", "Fiat Toro Volcano 2025"),  # real
    ("quiero saber cuánto me sale y si tienen alguna foto para ver algunos modelos", "cuánto me sale"),    # real
    ("Me interesaría saber precio por las de cuero con diseño de Cronos o Fiat y los colores que tienen",
     "precio por las de cuero"),                                                                    # real
    ("Que modelos tenés para una Saveiro 97 similar senda", "Saveiro 97"),                          # real
    ("Mostrame modelos para el palio", "para el palio"),                                            # real
    ("Hola, tengo un Chevrolet Prisma joy 1.4 2017. Necesito ver modelos, colores y precio", "precio"),    # real
    ("hola! tienen fundas para spin? que colores hay?", "tienen fundas para spin?"),
    ("la primera, tenes en color marron?", "la primera"),
    ("todavia no se. pasame fotos de los colores de las fundas a medida", "todavia no se"),
    ("me gusta ese diseño, tienen otros colores?", "me gusta ese diseño"),
    ("mandame el video y los colores", "mandame el video"),
    ("son de cuero? que colores hay?", "son de cuero?"),
    ("hola quiero fundas, que colores hay?", "hola quiero fundas"),
    ("que color me recomendas?", "que color me recomendas?"),   # pide consejo: además se le contesta
    ("para ranger que diseños tienen?", "para ranger"), ("con envio, y los colores?", "con envio"),
    ("los diseños valen lo mismo? que colores hay?", "los diseños valen lo mismo?"),
])
def test_pide_el_catalogo_y_algo_mas(texto, resto):
    pedido = catalogo.pedido(texto)
    assert pedido.tipo == "con_mas" and resto in pedido.resto


@pytest.mark.parametrize("texto", [
    "Me interesaria saber precio de Fiat Cronos en color negro con gris y colocación y cuánto tardan aprox",  # real
    "La semana que viene paso así veo los modelos que tenes grasias",                                       # real
    "Me podés pasar fotos de las fundas que tenés?", "Fotos?",                                              # reales
    "negro algun diseño clasico, es para un uber no me interesa mucho el diseño sino q no destruyan el tapizado",
    # Elige, o da el color como dato.
    "Me gusta el modelo bastón todo negro", "el baston en negro", "me gusta el negro con costura roja",
    "quiero el diseño bastón, negro con costura roja", "quiero los colores negro y gris", "el diseño vip en negro",
    "me gustan los colores", "me gustan los diseños y los colores que tienen", "las quiero en color negro",
    # «Modelos» de autos.
    "para qué modelos hacen?", "hacen para todos los modelos?", "qué modelos de autos trabajan?",
    "modelos 2015 en adelante", "qué modelos de hilux hacen?", "Y alfombras tenes para ese modelo ?",
    "tengo un gol modelo 2015", "Es el mismo modelo de suran que el del video", "trabajan todos los modelos?",
    "que modelo es?", "todos los modelos valen lo mismo?", "tienen para modelos viejos?",
    # El precio, el cuidado o el video.
    "cuánto sale el diseño vip?", "el diseño cambia el precio?", "el color se destiñe?",
    "de qué color es el del video?", "qué diseño es el de la foto?",
    # No lo quiere, ya lo vio o no se le abre; o va a pasar a verlos.
    "no quiero ver los diseños, decime el precio", "no me mandes el catalogo", "ya vi el catálogo",
    "vi en el catálogo uno que me gusta", "no me carga el catálogo", "no me abre el link, no tenes fotos?",
    "puedo ir a ver los diseños?", "quiero pasar a ver los colores", "mis asientos tienen cuero negro",
    "despues veo los diseños", "elegí el diseño hexagonal", "tapizado en dos colores", "el auto es color gris",
    "hola", "cuanto sale para un gol?", "", None,
])
def test_lo_que_no_es_pedir_el_catalogo_sigue_como_siempre(texto):
    pedido = catalogo.pedido(texto)
    assert pedido.tipo is None and pedido.resto is texto


# --- «Catálogo, de una» ---------------------------------------------------------------------------

def con_la_cotizacion():
    """Eligió el taller y las fundas a medida: ya tiene el precio, como Melanie."""
    a, m, _ = hasta_las_opciones(GOL, "en el taller", "hola, fundas para gol trend")
    r = decir(a, m, "la primera")
    assert cotizaciones(r)
    return a, m


def test_melanie_pregunta_por_los_disenos_y_recibe_solo_el_catalogo():
    a, m = con_la_cotizacion()
    r = decir(a, m, "Cuales son los diseñosv")
    # Un solo mensaje, con sus dos renglones; ninguna foto y nada más.
    assert [(g.tipo, g.texto) for g in r.globos] == [("texto", MENSAJE)]
    assert a.memoria[-2:] == [("human", "Cuales son los diseñosv"), ("ai", MENSAJE)]


def test_en_el_primer_mensaje_va_despues_del_saludo():
    a, m = agente()
    r = decir(a, m, "Hola! que colores tienen?")
    assert [g.tipo for g in r.globos] == ["saludo", "texto"] and textos(r) == [MENSAJE]


def test_si_lo_vuelve_a_pedir_lo_recibe_otra_vez():
    a, m = con_la_cotizacion()
    decir(a, m, "que diseños hay?")
    assert textos(decir(a, m, "y que colores hay")) == [MENSAJE]


def test_vale_para_cualquier_producto():
    a, m = agente()
    assert textos(decir(a, m, "hola, el cubrevolante en que colores viene?")) == [MENSAJE]


def test_si_mateo_cambia_el_mensaje_en_el_guion_sale_el_nuevo(tmp_path):
    from agente.f7.turno import AgenteF7
    from test_f7_recorrido_de_fundas import lector
    from test_f7_turno import ModeloFalso

    nuevo = "Mira nuestro catálogo acá\nhttps://wa.me/c/5490000000000"
    guion = tmp_path / "guion.md"
    guion.write_bytes((RAIZ / "prompts/f7/SYSTEM_PROMPT_F7_V1.md").read_bytes().replace(MENSAJE.encode(), nuevo.encode()))
    m = ModeloFalso([])
    a = AgenteF7(m, leer_hojas=lector, ruta_prompt=guion)
    assert textos(decir(a, m, "que diseños tienen?")) == [nuevo]


# --- Si además pide otra cosa: primero el catálogo y después sigue el recorrido -------------------

def test_modelos_y_precio_para_un_auto_recibe_el_catalogo_y_la_pregunta_que_sigue():
    a, m = agente()
    r = decir(a, m, "Hola, modelos y precio de fundas para gol trend")
    assert textos(r) == [MENSAJE, *MODALIDAD_EN_GLOBOS] and piezas(r) == []
    assert a.memoria[-1] == ("ai", MENSAJE + "\n\n" + PREGUNTA_MODALIDAD)


def test_modelos_y_precio_sin_elegir_envio_o_taller():
    a, m, _ = hasta_la_pregunta_de_modalidad()
    assert textos(decir(a, m, "Me podras pasar modelos y precio por favor")) == [MENSAJE, NECESITARIA]


def test_elige_una_de_las_dos_y_pregunta_por_los_colores():
    a, m, _ = hasta_las_opciones(GOL, "en el taller", "hola, fundas para gol trend")
    r = decir(a, m, "la primera, que colores hay?")
    assert [g.tipo for g in r.globos] == ["texto", "cotizacion", "cotizacion"] and textos(r) == [MENSAJE]
    assert cotizaciones(r) == [FUNDAS_GOL_TALLER, PREGUNTA_TALLER]


def test_quiere_encargarlo_y_pregunta_por_los_colores():
    a, m = con_la_cotizacion()
    r = decir(a, m, "dale, por transferencia. que colores hay?")
    assert [(g.tipo, g.texto) for g in r.globos] == [("texto", MENSAJE), ("derivacion", PASE)]


def test_si_pregunto_otra_cosa_contesta_el_modelo_despues_del_catalogo():
    a, m = con_la_cotizacion()
    r = decir(a, m, "que colores hay? y que garantia tienen?", AIMessage(GARANTIA))
    assert textos(r) == [MENSAJE, GARANTIA]
    assert a.memoria[-1] == ("ai", MENSAJE + "\n\n" + GARANTIA)
    # El modelo lee el mensaje entero y sabe que el catálogo ya sale.
    prompt = _sistema(m, -1)
    assert "- CATÁLOGO:" in prompt and "no lo escribas" in prompt.split("- CATÁLOGO:")[1]
    assert "que colores hay? y que garantia tienen?" == m.entradas[-1][-1].content


@pytest.mark.parametrize("escribe", [
    MENSAJE + "\n\n" + GARANTIA,
    GARANTIA + "\n\nTe paso el catálogo: " + CATALOGO,
    "Ahí te mandé los diseños disponibles.\n\n" + GARANTIA,
    GARANTIA + "\n\nTe dejo el catálogo para que veas los colores.",
])
def test_aunque_el_modelo_tambien_lo_escriba_sale_una_sola_vez(escribe):
    a, m = con_la_cotizacion()
    r = decir(a, m, "que colores hay? y que garantia tienen?", AIMessage(escribe))
    assert textos(r) == [MENSAJE, GARANTIA]
    assert a.memoria[-1] == ("ai", MENSAJE + "\n\n" + GARANTIA)


def test_una_pregunta_que_el_modelo_no_contesta_sigue_pasando_a_candela():
    a, m = con_la_cotizacion()
    r = decir(a, m, "que colores hay? hacen factura A?", AIMessage(""))
    assert [(g.tipo, g.texto) for g in r.globos] == [("texto", MENSAJE), ("derivacion", PASE)]


def test_con_retapizar_pendiente_va_el_catalogo_y_esa_pregunta():
    a, m = agente()
    r = decir(a, m, "hola, que colores tienen las fundas tipo tapizado?", AIMessage(PREGUNTA_1BIS))
    assert textos(r) == [MENSAJE, PREGUNTA_1BIS]


# --- La pregunta que estaba pendiente sigue pendiente ---------------------------------------------

def test_despues_del_catalogo_se_entiende_la_respuesta_a_envio_o_taller():
    a, m, _ = hasta_la_pregunta_de_modalidad()
    assert textos(decir(a, m, "que colores hay?")) == [MENSAJE]
    r = decir(a, m, "lo coloco ahi", precio(GOL), AIMessage(""))
    assert r.detalle["modalidad"] == "caba" and piezas(r)


@pytest.mark.parametrize("pide", ["Me podrías mandar los modelos que tienen", "mandame los colores", "me las mandas las fotos de los diseños?"])
def test_pedir_que_le_manden_los_modelos_no_es_elegir_envio(pide):
    a, m, _ = hasta_la_pregunta_de_modalidad()
    r = decir(a, m, pide)
    assert textos(r) == [MENSAJE] and r.detalle["modalidad"] == "sin_confirmar"
    r = decir(a, m, "ok", AIMessage(PREGUNTA_MODALIDAD))
    assert r.detalle["modalidad"] == "sin_confirmar" and textos(r) == MODALIDAD_EN_GLOBOS


# --- El paso de elegir el diseño y el color -------------------------------------------------------

@pytest.mark.parametrize("pide", ["que diseños tienen?", "elegir", "los colores", "Cuales son los diseñosv"])
def test_en_ese_paso_va_con_su_pregunta(pide):
    a, m, _ = hasta_las_opciones(POLO, "con envio", "hola, fundas para polo")
    r = decir(a, m, pide)
    assert textos(r) == [MENSAJE, ALGUNA_TE_GUSTO]
    assert a.memoria[-1] == ("ai", MENSAJE + "\n\n" + ALGUNA_TE_GUSTO)
    (cotizacion,) = cotizaciones(decir(a, m, "el baston en negro"))
    assert "$363.000 para tu Polo" in cotizacion


# --- Las fotos no van más -------------------------------------------------------------------------

def test_no_queda_ninguna_foto():
    piezas_del_catalogo = json.loads(
        (RAIZ / "src/agente/f7/multimedia/catalogo.json").read_text(encoding="utf-8"))
    assert {p["formato"] for p in piezas_del_catalogo["assets"]} == {"video"}
    assert not {r["contenido"] for r in piezas_del_catalogo["rutas"]} & {"disenos", "colores"}
    assert not [p.name for p in (RAIZ / "recursos/f7-media").iterdir() if p.suffix.lower() in (".jpg", ".jpeg", ".png")]


def test_al_modelo_no_se_le_ofrecen_fotos_ni_disenos():
    visto = DESCRIPCION_ENVIAR_MULTIMEDIA + DESCRIPCION_SOLICITUDES
    assert not re.search(r"disenos|`colores`|baston|carta de colores|fotos de (?:los )?diseños", visto, re.I)
    assert "catálogo" in DESCRIPCION_ENVIAR_MULTIMEDIA


@pytest.mark.parametrize("pide", [
    [{"producto": "fundas", "contenido": "disenos", "formato": "foto"}, {"producto": "fundas", "contenido": "colores"}],
    [{"producto": "tipo tapizado", "contenido": "colores"}],
    [{"producto": "alfombra", "contenido": "colores"}],
])
def test_si_el_modelo_pide_las_fotos_sale_el_catalogo(pide):
    a, m = con_la_cotizacion()
    r = decir(a, m, "no me decido", video(*pide), AIMessage("Ahí te mandé los diseños disponibles."))
    assert textos(r) == [MENSAJE] and piezas(r) == []
    assert r.detalle["herramientas"][0]["resultado"]["estado"] == "sin_envio"
    assert a.memoria[-1] == ("ai", MENSAJE)


def test_si_el_modelo_escribe_el_link_por_su_cuenta_sale_el_mensaje_exacto():
    a, m = con_la_cotizacion()
    r = decir(a, m, "no me decido", AIMessage("Mirá, te dejo el catálogo: " + CATALOGO))
    assert textos(r) == [MENSAJE] and a.memoria[-1] == ("ai", MENSAJE)


def test_fotos_de_un_producto_sale_su_video_y_si_ya_lo_tiene_el_catalogo():
    pide = {"producto": "alfombra", "contenido": "presentacion", "formato": "foto"}
    a, m = agente()
    r = decir(a, m, "hola, tenes fotos de las alfombras?", video(pide), AIMessage(""))
    assert piezas(r) and textos(r) == []
    r = decir(a, m, "eso es un video, fotos no tenes?", video(pide), AIMessage(""))
    assert piezas(r) == [] and textos(r) == [MENSAJE]
    # Con las fundas, lo mismo: ya no hay fotos de diseños para mandar.
    pide = {"producto": "fundas", "contenido": "presentacion", "formato": "foto"}
    r = decir(a, m, "y fotos de las fundas?", video(pide), AIMessage(""))
    assert piezas(r) == ["MP02"]
    r = decir(a, m, "fotos, no video", video(pide), AIMessage(""))
    assert piezas(r) == [] and textos(r) == [MENSAJE]


@pytest.mark.parametrize("avisa", ["no me abre el link", "no me carga el catálogo", "no me abre, no tenes fotos?"])
def test_si_el_catalogo_no_se_le_abre_pasa_a_candela(avisa):
    a, m = con_la_cotizacion()
    decir(a, m, "que diseños hay?")
    r = decir(a, m, avisa)
    assert [(g.tipo, g.texto) for g in r.globos] == [("derivacion", PASE)]
    assert "humano" in a.sesion.etiquetas
