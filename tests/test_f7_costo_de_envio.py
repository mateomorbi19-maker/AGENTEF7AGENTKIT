"""«Y el envío?»: si el envío tiene algún cargo (24/12, conversación 10 de Chatwoot).

Melanie, después de la cotización de fundas con envío, preguntó «Y el envio?» y la charla pasó a
Candela sin respuesta. Regla de Mateo: en fundas a medida y tipo tapizado el envío está incluido
dentro del precio; en los demás productos va a cargo del cliente.
"""

from pathlib import Path

import pytest
from langchain_core.messages import AIMessage

from agente.f7 import envio
from test_f7_duenos_17_12 import con_fundas_cotizadas, cotizaciones, precio
from test_f7_ronda_14_12 import agente, diciembre, textos  # noqa: F401

INCLUIDO = "El envío está incluido dentro del precio"
A_CARGO = "El envío va a cargo del cliente"
GUION = Path(__file__).resolve().parents[1] / "prompts" / "f7" / "SYSTEM_PROMPT_F7_V1.md"


def test_las_frases_estan_en_el_codigo_y_en_el_guion():
    assert (envio.ENVIO_INCLUIDO, envio.ENVIO_A_CARGO) == (INCLUIDO, A_CARGO)
    guion = GUION.read_text(encoding="utf-8")
    assert "«" + INCLUIDO + "»" in guion and "«" + A_CARGO + "»" in guion
    assert "costo de envío, medidas o compatibilidad" not in guion  # ya no pasa a Candela por eso


@pytest.mark.parametrize("texto", [
    "Y el envio?", "y el envío?", "El envío?", "Dale, y el envío?", "cuánto sale el envío?",
    "El envío tiene algún costo?", "el envio es aparte?", "el envío está incluido?", "Incluye envío?",
    "el envio lo pago yo?", "Cuanto sale el envio a Cordoba?", "tiene costo adicional el envío?",
])
def test_preguntas_por_el_costo_del_envio(texto):
    assert envio.pregunta_por_el_costo(texto) is True


@pytest.mark.parametrize("texto", [
    "Envio", "el envío", "y con envío?", "cuánto sale con envío?", "hacen envíos a Salta?",
    "cuánto tarda el envío?", "y el envío cuándo llega?", "cuánto sale el envío y la colocación?",
    "y el envío? y las cuotas?", "quiero el envío", "dale por transferencia", "el envío es por correo?",
    "precio de fundas para hilux con envio", "", None,
])
def test_lo_que_no_es_esa_pregunta_sigue_como_siempre(texto):
    assert envio.pregunta_por_el_costo(texto) is False


def test_segun_el_producto_cotizado():
    fundas, tapizado, alfombra = ("fundas", "Hilux", None), ("tipo tapizado", "Hilux", None), ("alfombra", "Hilux", None)
    assert envio.respuesta_al_costo("Y el envio?", [fundas], "envio") == INCLUIDO
    assert envio.respuesta_al_costo("Y el envio?", [tapizado], "envio") == INCLUIDO
    assert envio.respuesta_al_costo("Y el envio?", [fundas, tapizado], "envio") == INCLUIDO
    assert envio.respuesta_al_costo("Y el envio?", [alfombra, ("cubrevolante", None, None)], "envio") == A_CARGO
    assert envio.respuesta_al_costo("Y el envio?", [fundas, alfombra], "envio") == (
        "En las fundas a medida el envío está incluido dentro del precio. "
        "En los demás productos el envío va a cargo del cliente")


def test_sin_envio_elegido_o_sin_cotizacion_no_contesta_el_codigo():
    fundas = ("fundas", "Hilux", None)
    assert envio.respuesta_al_costo("Y el envio?", [fundas], "caba") is None
    assert envio.respuesta_al_costo("Y el envio?", [fundas], "sin_confirmar") is None
    assert envio.respuesta_al_costo("Y el envio?", [], "envio") is None


def test_la_conversacion_de_melanie_en_diciembre(diciembre):
    # La cotización termina con la pregunta de la promo. «Y el envio?» no es elegir cómo pagar.
    a, modelo = con_fundas_cotizadas(AIMessage("no debería salir"))
    antes = len(modelo.entradas)
    r = a.responder("Y el envio?")
    assert textos(r) == [INCLUIDO] and cotizaciones(r) == []
    assert "humano" not in a.sesion.etiquetas and len(modelo.entradas) == antes  # sin pase y sin el modelo
    assert a.memoria[-2:] == [("human", "Y el envio?"), ("ai", INCLUIDO)]
    assert r.detalle["respuesta_al_costo_de_envio"] == INCLUIDO


def test_fuera_de_la_promo_tambien():
    a, _ = con_fundas_cotizadas(AIMessage("no debería salir"))
    assert textos(a.responder("cuánto sale el envío?")) == [INCLUIDO]


def test_con_fundas_y_cubrevolante_dice_de_cual_es_cada_frase(diciembre):
    a, _ = con_fundas_cotizadas(precio({"producto": "cubrevolante"}), AIMessage(""), AIMessage("no debería salir"))
    a.responder("Y el volante que precio tiene ?")
    r = a.responder("y el envío?")
    # Cada frase sale en su mensaje.
    assert textos(r) == ["En las fundas a medida el envío está incluido dentro del precio",
                         "En los demás productos el envío va a cargo del cliente"]


def test_otra_pregunta_del_envio_la_sigue_contestando_el_modelo(diciembre):
    a, modelo = con_fundas_cotizadas(AIMessage("La confección lleva 5 días hábiles desde la seña."))
    antes = len(modelo.entradas)
    r = a.responder("cuánto tarda el envío?")
    assert len(modelo.entradas) > antes and INCLUIDO not in textos(r)
