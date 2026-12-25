"""«Hola! 👋 Quiero información ¿Puedo chatear con alguien?» (25/12, pedido de Mateo).

Es el mensaje con que llegan muchos clientes desde los anuncios. Por «alguien» se leía como pedido
de persona y la charla pasaba a Candela. No piden una persona: quieren información. El agente saluda
como siempre y hace la pregunta del paso 1.
"""

from pathlib import Path

import pytest
from langchain_core.messages import AIMessage

from agente.f7.prompt import clasificar_fase, ensamblar_prompt, leer_bloques, pide_informacion
from agente.f7.textos import SALUDO_INICIAL
from test_f7_ronda_14_12 import ACK, agente, llamada, textos

MENSAJE = "Hola! 👋 Quiero información ¿Puedo chatear con alguien?"
PREGUNTA = "Te gustaría recibir información de algun articulo en especial o quisieras conocer cuales son nuestros productos?"
LISTA = ("Ofrecemos fundas a medida, fundas tipo tapizado, alfombras y cubrevolantes. "
         "¿Te gustaría conocer más en detalle alguno de esos productos?")
GUION = Path(__file__).resolve().parents[1] / "prompts" / "f7" / "SYSTEM_PROMPT_F7_V1.md"


def todo(r):
    return " ".join(g.texto or "" for g in r.globos)


@pytest.mark.parametrize("texto", [
    MENSAJE, "¡Hola! Quiero más información. ¿Puedo chatear con alguien?", "hola quiero info, puedo hablar con alguien?",
    "Hola! 👋 Quiero información\n¿Puedo chatear con alguien?", "Buenas tardes, quisiera información. ¿Podría hablar con alguien?",
])
def test_es_un_pedido_de_informacion(texto):
    assert pide_informacion(texto) == "sola"
    assert clasificar_fase(texto) == "candela"  # así se leía antes
    assert clasificar_fase(texto, sin_chatear_con_alguien=True) != "candela"


def test_con_un_producto_o_una_pregunta_trae_algo_mas():
    assert pide_informacion("Hola! Quiero información de fundas para un Gol ¿Puedo chatear con alguien?") == "con_mas"
    assert pide_informacion("Quiero información ¿Puedo chatear con alguien? Hacen envíos a Salta?") == "con_mas"


def test_la_frase_sola_vale_solo_como_primer_mensaje():
    assert pide_informacion("¿Puedo chatear con alguien?", primer_mensaje=True) == "sola"
    assert pide_informacion("¿Puedo chatear con alguien?") is None
    assert pide_informacion("puedo hablar con alguien?") is None


@pytest.mark.parametrize("texto", [
    "Quiero información, quiero hablar con una persona", "quiero info, me pasás con un asesor?",
    "Hola quiero información ¿Puedo chatear con alguien? Tengo un reclamo",
    "Quiero información ¿puedo chatear con alguien? ya pagué la seña", "Hola, quiero información", "", None,
])
def test_lo_que_si_es_para_candela_o_no_trae_la_frase(texto):
    assert pide_informacion(texto, primer_mensaje=True) is None


def test_el_guion_lo_dice():
    guion = GUION.read_text(encoding="utf-8")
    assert "«Quiero información ¿Puedo chatear con alguien?»" in guion and PREGUNTA in guion


def test_el_primer_mensaje_recibe_el_saludo_y_la_pregunta_sin_el_modelo():
    a, modelo = agente([llamada("derivar_humano", "motivo", "persona"), AIMessage("")])
    r = a.responder(MENSAJE)
    assert [g.texto for g in r.globos] == [SALUDO_INICIAL, PREGUNTA]
    assert "humano" not in a.sesion.etiquetas and modelo.entradas == []
    assert a.memoria == [("human", MENSAJE), ("ai", PREGUNTA)]
    assert r.detalle["respuesta_al_pedido_de_informacion"] == PREGUNTA


def test_la_frase_sola_de_entrada_tambien():
    a, modelo = agente([AIMessage("no debería salir")])
    r = a.responder("¿Puedo chatear con alguien?")
    assert [g.texto for g in r.globos] == [SALUDO_INICIAL, PREGUNTA] and modelo.entradas == []


def test_si_la_pregunta_ya_se_hizo_va_la_lista_de_productos():
    a, modelo = agente([AIMessage("no debería salir")])
    a.responder(MENSAJE)
    r = a.responder(MENSAJE)  # vuelve a entrar por el anuncio
    # La lista sale partida en sus dos mensajes, como siempre.
    assert textos(r) == ["Ofrecemos fundas a medida, fundas tipo tapizado, alfombras y cubrevolantes",
                         "Te gustaría conocer más en detalle alguno de esos productos?"]
    assert a.memoria[-1] == ("ai", LISTA) and modelo.entradas == [] and "humano" not in a.sesion.etiquetas


def test_con_un_producto_sigue_el_modelo_sin_fase_candela_y_con_el_aviso():
    a, modelo = agente([AIMessage("Qué modelo de vehículo buscas proteger y renovar?")])
    r = a.responder("Hola! Quiero información de fundas ¿Puedo chatear con alguien?")
    assert r.detalle["fase"] != "candela" and r.detalle["pide_informacion"] == "con_mas"
    assert "PIDE INFORMACIÓN" in str(modelo.entradas[0][0].content)
    assert textos(r) == ["Qué modelo de vehículo buscas proteger y renovar?"]
    assert "humano" not in a.sesion.etiquetas


def test_si_el_modelo_igual_pide_una_persona_no_hay_pase():
    a, _ = agente([llamada("derivar_humano", "motivo", "persona"),
                   AIMessage("Qué modelo de vehículo buscas proteger y renovar?")])
    r = a.responder("Hola! Quiero información de fundas ¿Puedo chatear con alguien?")
    assert "humano" not in a.sesion.etiquetas and ACK not in todo(r)
    assert textos(r) == ["Qué modelo de vehículo buscas proteger y renovar?"]


def test_otro_motivo_de_pase_sigue_andando():
    a, _ = agente([llamada("derivar_humano", "motivo", "revision_especial"), AIMessage("")])
    r = a.responder("Hola! Quiero información de fundas ¿Puedo chatear con alguien? Las butacas son de Amarok adaptadas")
    assert "humano" in a.sesion.etiquetas and ACK in todo(r)


def test_pedir_una_persona_sigue_pasando():
    a, _ = agente([llamada("derivar_humano", "motivo", "persona"), AIMessage("")])
    r = a.responder("Hola, quiero hablar con una persona")
    assert "humano" in a.sesion.etiquetas and ACK in todo(r)


def test_en_medio_de_la_charla_puedo_hablar_con_alguien_sigue_pasando():
    a, _ = agente([AIMessage("Qué modelo de vehículo buscas proteger y renovar?"),
                   llamada("derivar_humano", "motivo", "persona"), AIMessage("")])
    a.responder("hola, fundas")
    r = a.responder("puedo hablar con alguien?")
    assert r.detalle["fase"] == "candela" and "humano" in a.sesion.etiquetas


def test_el_prompt_del_turno_sin_el_pedido_queda_igual():
    bloques = leer_bloques(GUION)
    armado = ensamblar_prompt({"texto": "hola", "modalidad_confirmada": "sin_confirmar"}, bloques, "25/12/2026")
    assert "PIDE INFORMACIÓN" not in armado["prompt_ensamblado"]
