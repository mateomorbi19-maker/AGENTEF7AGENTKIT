"""La pregunta por el vehículo es siempre la que dictó Mateo (24/12, conversación 10 de Chatwoot).

El agente preguntó «Qué modelo de vehículo tenés?». La frase es «Qué modelo de vehículo buscas
proteger y renovar?»: está en el guion (pasos 2 y 3), es la que deja buscar_precio cuando falta el
vehículo, y el control de salida cambia por ella cualquier otra forma de preguntarlo.
"""

from pathlib import Path

import pytest

from agente.f7.precios.herramienta import PREGUNTA_MODELO as DE_LA_HERRAMIENTA
from agente.f7.precios.motor import PREGUNTA_MODELO
from agente.f7.salida import pregunta_del_modelo_tal_cual

FRASE = "Qué modelo de vehículo buscas proteger y renovar?"
GUION = Path(__file__).resolve().parents[1] / "prompts" / "f7" / "SYSTEM_PROMPT_F7_V1.md"


def test_la_frase_es_la_de_mateo_en_el_codigo_y_en_el_guion():
    assert PREGUNTA_MODELO == DE_LA_HERRAMIENTA == FRASE
    guion = GUION.read_text(encoding="utf-8")
    assert guion.count("«" + FRASE + "»") == 2  # pasos 2 y 3
    assert "preguntá solo el modelo" not in guion


@pytest.mark.parametrize("escrito, esperado", [
    ("Qué modelo de vehículo tenés?", FRASE),                                   # la de la conversación 10
    ("¿Qué modelo de vehículo tenés?", FRASE),
    ("Que modelo de vehiculo buscas proteger y renovar?", FRASE),               # sin tildes
    ("¿Qué modelo de vehículo buscas proteger y renovar?", FRASE),              # con signo de apertura
    ("¿Para qué vehículo serían las fundas?", FRASE),
    ("Qué modelo tenés?", FRASE),
    ("¿Para qué modelo las necesitás?", FRASE),
    ("Genial.\n\n¿Cuál es el modelo de tu camioneta?", "Genial.\n\n" + FRASE),
    ("Dale. Decime el modelo de tu auto así te paso el precio.", "Dale. " + FRASE),
    ("¿Qué auto tenés? ¿Qué modelo es?", FRASE),                                # una sola vez
    ("Así avanzo con tu consulta: confirmá la marca y el modelo del vehículo y seguimos por acá.", FRASE),
])
def test_cualquier_forma_de_preguntar_el_vehiculo_sale_con_la_frase(escrito, esperado):
    assert pregunta_del_modelo_tal_cual(escrito) == esperado


@pytest.mark.parametrize("escrito", [
    FRASE,
    "De qué año es tu vehículo?",
    "De qué año es tu Hilux? Pregunto para confirmar que contemos con las medidas para las fundas",
    "¿Cuál de estas opciones corresponde a tu vehículo: Partner o Berlingo?",
    "Tu vehículo es cabina simple o doble?",
    "¿Qué modelo te gusta más?",                                                # el diseño de la funda
    "¿Qué modelo de funda preferís?",
    "Qué diseño y color te gustaría para tu auto?",
    "¿Qué producto buscás para tu auto?",
    "Hacemos envios a todo el pais y nuestro taller esta situado en CABA. "
    "Quisieras la opción de envio o colocarlo en nuestro taller?",
    "Te gustaría recibir información de algun articulo en especial o quisieras conocer cuales son nuestros productos?",
    "Creo que tuviste una confusion, repetime tu modelo de vehiculo asi veo si contamos con las medidas",
    "",
])
def test_las_demas_preguntas_no_se_tocan(escrito):
    assert pregunta_del_modelo_tal_cual(escrito) == escrito
