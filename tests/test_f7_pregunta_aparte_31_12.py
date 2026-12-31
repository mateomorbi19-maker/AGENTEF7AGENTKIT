"""La pregunta con que cierra la cotización va en un mensaje aparte. Pedido de Mateo del 31/12/2026.

Melanie (conversación 10) recibió la cotización de una Hilux y «Quisieras aprovechar el valor en
transferencia o en 3 cuotas?» en un solo mensaje. Lo quiere en dos: «que ese mensaje llegue tal cual
está, pero que esa última pregunta esté en otro mensaje aparte (…) así parece más natural y no un
choclo enorme. (…) todas las veces que se envíe una cotización y se haga esa pregunta».

Vale para las dos preguntas de cierre: la del envío, que rige hasta el 31/12 con la promo, y la del
taller («Quisieras visitarnos…»), que sigue siempre. Lo que ya decían los textos está probado en
test_f7_promo_diciembre.py y test_f7_recorrido_de_fundas.py. No sale a internet ni gasta tokens.
"""

from __future__ import annotations

import sys
from pathlib import Path

import pytest
from langchain_core.messages import AIMessage

RAIZ = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(RAIZ / "src"))

from agente.f7.precios import promo  # noqa: E402
from agente.f7.precios.descripcion import DESCRIPCION_BUSCAR_PRECIO  # noqa: E402
from agente.f7.prompt import leer_bloques  # noqa: E402
from test_f7_promo_diciembre import (  # noqa: E402
    EN_DICIEMBRE, FUNDAS_TALLER, PREGUNTA_ENVIO, PREGUNTA_TALLER, TAPIZADO_ENVIO, para,
)
from test_f7_recorrido_de_fundas import (  # noqa: E402
    FUNDAS_GOL_TALLER, GOL, HILUX, PASE, TAPIZADO_GOL_TALLER, VIDEO_TIPO_TAPIZADO, agente, decir, hasta_las_opciones,
    precio, video,
)

GARANTIA = "Nuestros productos cuentan con 12 meses de garantía"
TAPIZADO_GOL = {"producto": "tipo tapizado", "modelo": "Gol Trend"}


@pytest.fixture
def diciembre(monkeypatch):
    monkeypatch.setattr(promo, "ahora", lambda: EN_DICIEMBRE)


def mensajes(r):
    """Lo que le llega al cliente, en orden: cada elemento es un mensaje de WhatsApp."""
    return [g.texto or f"[{g.datos['asset_id']}]" for g in r.globos if g.tipo != "saludo"]


# --- La cotización, tal cual, y después la pregunta -----------------------------------------------

def test_como_la_de_melanie_con_envio(diciembre):
    a, m, _ = hasta_las_opciones(GOL, "con envio", "hola, fundas para gol trend")
    r = decir(a, m, "la segunda")
    cotizacion, pregunta = mensajes(r)
    assert cotizacion == para(TAPIZADO_ENVIO, "Gol Trend")
    assert cotizacion.endswith("VALOR PROMOCIONAL HASTA 31 de DICIEMBRE")
    assert pregunta == "Quisieras aprovechar el valor en transferencia o en 3 cuotas?"


def test_para_el_taller_en_diciembre(diciembre):
    a, m, _ = hasta_las_opciones(GOL, "en el taller", "hola, fundas para gol trend")
    assert mensajes(decir(a, m, "la primera")) == [para(FUNDAS_TALLER, "Gol Trend"), PREGUNTA_TALLER]


def test_para_el_taller_fuera_de_la_promo():
    a, m, _ = hasta_las_opciones(GOL, "en el taller", "hola, fundas para gol trend")
    assert mensajes(decir(a, m, "la primera")) == [FUNDAS_GOL_TALLER, PREGUNTA_TALLER]


def test_si_la_pide_de_nuevo_vuelven_los_dos_mensajes():
    a, m, _ = hasta_las_opciones(GOL, "en el taller", "hola, fundas para gol trend")
    decir(a, m, "la primera")
    r = decir(a, m, "me repetis el precio?", precio(GOL), AIMessage(""))
    assert r.detalle.get("cotizacion_reenviada") is True
    assert mensajes(r) == [FUNDAS_GOL_TALLER, PREGUNTA_TALLER]


def test_la_respuesta_a_la_pregunta_se_entiende_igual(diciembre):
    a, m, _ = hasta_las_opciones(GOL, "con envio", "hola, fundas para gol trend")
    decir(a, m, "la segunda")
    assert mensajes(decir(a, m, "en 3 cuotas")) == [PASE]


# --- La pregunta queda última ---------------------------------------------------------------------

def test_si_ademas_pregunto_otra_cosa_se_le_contesta_antes_de_la_pregunta(diciembre):
    a, m, _ = hasta_las_opciones(GOL, "con envio", "hola, fundas para gol trend")
    r = decir(a, m, "la segunda, que garantia tienen?", precio(TAPIZADO_GOL), AIMessage(GARANTIA))
    assert mensajes(r) == [para(TAPIZADO_ENVIO, "Gol Trend"), GARANTIA, PREGUNTA_ENVIO]


def test_si_pregunto_donde_estan_la_direccion_va_antes_de_la_pregunta():
    a, m, _ = hasta_las_opciones(GOL, "en el taller", "hola, fundas para gol trend")
    dichos = mensajes(decir(a, m, "la primera, donde queda el taller?", precio(GOL), AIMessage("")))
    assert dichos[0] == FUNDAS_GOL_TALLER and dichos[-1] == PREGUNTA_TALLER
    assert "Av. Olivera 1265" in dichos[1] and dichos.count(PREGUNTA_TALLER) == 1


def test_el_video_que_mande_el_modelo_despues_de_cotizar_va_antes_de_la_pregunta():
    a, m, _ = hasta_las_opciones(GOL, "en el taller", "hola, fundas para gol trend")
    r = decir(a, m, "la segunda, y mandame el video", precio(TAPIZADO_GOL),
              video({"producto": "tipo tapizado", "contenido": "presentacion", "formato": "video"}), AIMessage(""))
    assert mensajes(r) == [TAPIZADO_GOL_TALLER, f"[{VIDEO_TIPO_TAPIZADO}]", PREGUNTA_TALLER]


def test_con_dos_cotizaciones_en_el_mismo_turno_la_pregunta_va_una_sola_vez():
    # «Qué diferencia hay entre pagar por transferencia o en efectivo?»: el modelo consulta dos veces.
    a, m, _ = hasta_las_opciones(GOL, "en el taller", "hola, fundas para gol trend")
    decir(a, m, "la primera")
    r = decir(a, m, "que diferencia hay entre pagar en efectivo o en cuotas?", precio(GOL, metodo="efectivo"),
              precio(GOL, metodo="cuotas"), AIMessage(""))
    dichos = mensajes(r)
    assert len(dichos) == 3 and dichos[-1] == PREGUNTA_TALLER
    assert "$330.000 en efectivo" in dichos[0] and "3 cuotas" in dichos[1]


def test_una_aclaracion_que_falta_sigue_yendo_despues():
    # Cotiza las fundas del Gol y le falta el año de la Hilux: esa pregunta hay que contestarla para seguir.
    a, m, _ = hasta_las_opciones(GOL, "en el taller", "hola, fundas para gol trend")
    r = decir(a, m, "la primera, y tipo tapizado para una hilux",
              precio(GOL, {"producto": "tipo tapizado", "modelo": "Hilux"}), AIMessage(""))
    cotizacion, pregunta, anio = mensajes(r)
    assert cotizacion == FUNDAS_GOL_TALLER and pregunta == PREGUNTA_TALLER
    assert anio.startswith("De qué año es tu Hilux?")


def test_si_la_charla_pasa_a_candela_el_aviso_sigue_siendo_lo_ultimo():
    a, m, _ = hasta_las_opciones(GOL, "en el taller", "hola, fundas para gol trend")
    r = decir(a, m, "la primera, y alfombra para una hilux", precio(GOL, {**HILUX, "producto": "alfombra"}),
              AIMessage(""))
    assert mensajes(r) == [FUNDAS_GOL_TALLER, PREGUNTA_TALLER, PASE]


# --- Lo que sabe el modelo ------------------------------------------------------------------------

def test_el_guion_y_la_herramienta_dicen_que_la_pregunta_va_en_otro_mensaje():
    for texto in (leer_bloques()["recorrido"], DESCRIPCION_BUSCAR_PRECIO, promo.AVISO_PROMPT):
        antes = texto.split(f"«{PREGUNTA_TALLER}»")[0]
        assert "en un mensaje aparte" in antes[-260:], antes[-260:]
    assert "termina con esta pregunta" not in DESCRIPCION_BUSCAR_PRECIO + leer_bloques()["recorrido"]
