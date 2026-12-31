"""«Y el envío?»: si el envío tiene algún cargo (24/12, conversación 10 de Chatwoot).

Melanie, después de la cotización de fundas con envío, preguntó «Y el envio?» y la charla pasó a
Candela sin respuesta. Regla de Mateo: en fundas a medida y tipo tapizado el envío es gratis; en los
demás productos va a cargo del cliente. Hasta el 31/12 decía «está incluido dentro del precio»: Mateo
lo cambió para que nadie pida que le descuenten un envío que no usa.
"""

from pathlib import Path

import pytest
from langchain_core.messages import AIMessage

from agente.f7 import envio
from test_f7_duenos_17_12 import con_fundas_cotizadas, cotizaciones, precio
from test_f7_ronda_14_12 import agente, diciembre, textos  # noqa: F401

GRATIS = "El envío es gratis"
A_CARGO = "El envío va a cargo del cliente"
GUION = Path(__file__).resolve().parents[1] / "prompts" / "f7" / "SYSTEM_PROMPT_F7_V1.md"


def test_las_frases_estan_en_el_codigo_y_en_el_guion():
    assert (envio.ENVIO_GRATIS, envio.ENVIO_A_CARGO) == (GRATIS, A_CARGO)
    guion = GUION.read_text(encoding="utf-8")
    assert "«" + GRATIS + "»" in guion and "«" + A_CARGO + "»" in guion
    assert "costo de envío, medidas o compatibilidad" not in guion  # ya no pasa a Candela por eso
    assert "«El envío está incluido dentro del precio»" not in guion  # 31/12
    assert "Nunca digas que el envío está incluido en el precio" in guion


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
    assert envio.respuesta_al_costo("Y el envio?", [fundas], "envio") == GRATIS
    assert envio.respuesta_al_costo("Y el envio?", [tapizado], "envio") == GRATIS
    assert envio.respuesta_al_costo("Y el envio?", [fundas, tapizado], "envio") == GRATIS
    assert envio.respuesta_al_costo("Y el envio?", [alfombra, ("cubrevolante", None, None)], "envio") == A_CARGO
    assert envio.respuesta_al_costo("Y el envio?", [fundas, alfombra], "envio") == (
        "En las fundas a medida el envío es gratis. "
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
    assert textos(r) == [GRATIS] and cotizaciones(r) == []
    assert "humano" not in a.sesion.etiquetas and len(modelo.entradas) == antes  # sin pase y sin el modelo
    assert a.memoria[-2:] == [("human", "Y el envio?"), ("ai", GRATIS)]
    assert r.detalle["respuesta_al_costo_de_envio"] == GRATIS


def test_fuera_de_la_promo_tambien():
    a, _ = con_fundas_cotizadas(AIMessage("no debería salir"))
    assert textos(a.responder("cuánto sale el envío?")) == [GRATIS]


def test_con_fundas_y_cubrevolante_dice_de_cual_es_cada_frase(diciembre):
    a, _ = con_fundas_cotizadas(precio({"producto": "cubrevolante"}), AIMessage(""), AIMessage("no debería salir"))
    a.responder("Y el volante que precio tiene ?")
    r = a.responder("y el envío?")
    # Cada frase sale en su mensaje.
    assert textos(r) == ["En las fundas a medida el envío es gratis",
                         "En los demás productos el envío va a cargo del cliente"]


def test_otra_pregunta_del_envio_la_sigue_contestando_el_modelo(diciembre):
    a, modelo = con_fundas_cotizadas(AIMessage("La confección lleva 5 días hábiles desde la seña."))
    antes = len(modelo.entradas)
    r = a.responder("cuánto tarda el envío?")
    assert len(modelo.entradas) > antes and GRATIS not in textos(r)


# --- 31/12: el modelo tampoco lo dice con sus palabras ---------------------------------------------

@pytest.mark.parametrize("escrito, sale", [
    ("El envío está incluido dentro del precio", GRATIS),
    ("Sí, el envío está incluido en el precio.", "Sí, el envío es gratis."),
    ("El envio ya esta incluido en el valor", "El envio es gratis"),
    ("Si, hacemos envios a Salta y el envío va incluido", "Si, hacemos envios a Salta y el envío es gratis"),
    ("El precio incluye el envío.", "El envío es gratis."),
    ("Sí, el valor ya incluye el envío a todo el país.", "Sí, el envío es gratis a todo el país."),
    ("La colocación y el envío están incluidos en el precio", "La colocación y el envío son gratis"),
    ("Es con envío incluido", "Es con envío gratis"),
])
def test_el_modelo_no_dice_que_el_envio_esta_incluido(escrito, sale):
    assert envio.envio_gratis_tal_cual(escrito) == sale


@pytest.mark.parametrize("texto", [
    GRATIS, A_CARGO, "El envío no está incluido, va a cargo del cliente", "El precio no incluye el envío",
    "La colocación está incluida y el envío va a cargo del cliente", "La colocación en nuestro taller está incluida",
    "El valor no cambia; la colocación y el envio es GRATIS", "Si, hacemos envios a Neuquen y a todo el pais", "", None,
])
def test_lo_demas_no_se_toca(texto):
    assert envio.envio_gratis_tal_cual(texto) == texto


def test_si_lo_escribe_el_modelo_le_llega_gratis_al_cliente(diciembre):
    a, modelo = con_fundas_cotizadas(AIMessage("Sí, el envío está incluido dentro del precio."))
    antes = len(modelo.entradas)
    r = a.responder("y si lo voy a buscar yo, el envío me lo descontás?")
    assert len(modelo.entradas) > antes  # contesta el modelo, no el código
    assert not any("incluid" in t for t in textos(r)) and any("el envío es gratis" in t for t in textos(r))
