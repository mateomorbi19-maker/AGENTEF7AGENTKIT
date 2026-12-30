"""Correcciones de la ronda del 14/12, decididas por Mateo. Sin red y sin gastar tokens.

- A1: si el turno pasa a Candela y el cliente además preguntó algo que el guion contesta, la
  respuesta sale antes del aviso del pase. El aviso ya no dice «La conversación quedó asignada a
  Candela…».
- A2, E1, E5, B2: preguntar por las cuotas o por un medio de pago no es elegir cómo pagar: no pasa a
  Candela. Las 3 cuotas son con tarjeta de crédito. Si ya tiene la cotización y pide las cuotas, va
  la cotización en cuotas, sola.
- A3: la elección de envío o taller se reconoce como la diga el cliente («lo coloco ahí», «en el
  taller de ustedes»). Si el código no la reconoce y el modelo sí, vale la del modelo.
- B1, B2, B3: a la pregunta de retapizar, si pregunta la diferencia, duda o dice «fundas» sin decir
  cuáles, va el video comparativo y la pregunta de cuál de las dos. «La primera» es fundas a medida;
  «la segunda» o «la última», tipo tapizado.
- D1: durante la promo no se nombra el 10% por transferencia ni un «valor de lista».
- D2: siempre se define un modelo (alfombra del Polo) y al cliente no le llegan textos internos.
- D6: el mismo mensaje no sale dos veces y la pregunta del año dice por qué se pregunta.
- G1: «Sandero Stepway» no pregunta «SANDERO o STEPWEEY?».
"""

from __future__ import annotations

import copy
import sys
from pathlib import Path

import pytest
from langchain_core.messages import AIMessage

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from agente.f7 import modalidad as mod  # noqa: E402
from agente.f7.derivacion import motor as derivacion  # noqa: E402
from agente.f7.local import ContextoTurno, SesionLocal  # noqa: E402
from agente.f7.precios import herramienta, promo  # noqa: E402
from agente.f7.prompt import elige_fundas_a_medida, elige_tipo_tapizado, leer_bloques, responde_sin_elegir_funda  # noqa: E402
from agente.f7.salida import respuestas_antes_del_pase, sin_descuento_por_transferencia  # noqa: E402
from agente.f7.turno import AgenteF7  # noqa: E402
from test_f7_precios import pedido  # noqa: E402
from test_f7_promo_diciembre import EN_DICIEMBRE, PREGUNTA_ENVIO, PREGUNTA_TALLER  # noqa: E402
from test_f7_turno import (  # noqa: E402
    PREGUNTA_DE_COMPARACION,
    PREGUNTA_MODALIDAD,
    PREGUNTA_PASO_1BIS,
    ModeloFalso,
    _sistema,
    llamada,
    piezas,
)

_ENC = ["Marca y Modelo de vehículo", "Juego completo (5 plazas)", "", "", "2 ASIENTOS INDIVIDUALES", ""]
_MEDIOS = ["", "EFECTIVO", "TRANSFERENCIA", "CREDITO", "EFECTIVO", "TRANF"]
_JUEGO = [330000, 363000, 427351, 260000, 336622]
# Con la forma de la planilla de diciembre y los rótulos de la planilla real que fallaron en la ronda.
PLANILLA = [
    {"title": "Fundas a medida", "sheetId": 877828453, "values": [
        ["RENAULT"], _ENC, _MEDIOS,
        ["SANDERO", *_JUEGO],
        ["STEPWEEY", *_JUEGO],
        ["VOLKSWAGEN"], _ENC, _MEDIOS,
        ["GOL TREND", *_JUEGO],
        ["POLO", *_JUEGO]]},
    {"title": "TIPO TAPIZADO", "sheetId": 613213257, "values": [
        ["FUNDAS TIPO TAPIZADO - NUEVO SISTEMA"], ["VOLKSWAGEN"], _ENC,
        ["", "EFECTIVO", "TRANSFER", "CREDITO", "EFECTIVO", "TRANF"],
        ["Gol Trend", 490000, 539242, 634403, 370000, 479039]]},
    {"title": "Termoformadas", "sheetId": 0, "values": [
        ["Marca", "Vehículo/Modelo", "EFECTIVO", "TRANSFERENCIA"],
        ["Volkswagen", "Volkswagen Polo / Polo track +2018 (Hachback 5 puertas)", 369127, 406040],
        ["Toyota", "Toyota Hilux 2005 - 2015", 369127, 406040],
        ["Toyota", "Toyota Hilux 2016+", 369127, 416040]]},
    {"title": "Otros", "sheetId": 59879218, "values": [
        ["OTROS ACCESORIOS"],
        ["Producto/servicio", "Valor EFECTIVO", "TRANSFERENCIA + 21%", "POSNET o CUOTAS 21% + 9%"],
        [],
        ["CUBRE VOLANTE", 66000, 72600, 80000]]},
]
FUNDAS_GOL = {"consultas": [{"producto": "fundas", "modelo": "Gol Trend"}], "tipo_solicitud": "consulta"}
ACK = "Aguardame un momento y ya te respondo"


@pytest.fixture
def diciembre(monkeypatch):
    monkeypatch.setattr(promo, "ahora", lambda: EN_DICIEMBRE)


def lector(titulos):
    return [copy.deepcopy(h) for h in PLANILLA if h["title"] in titulos]


def agente(respuestas):
    modelo = ModeloFalso(respuestas)
    return AgenteF7(modelo, leer_hojas=lector), modelo


def cotizar(consultas, modalidad="envio", textos_cliente=(), metodo=None, sesion=None):
    sesion = sesion or SesionLocal(conversation_id=7)
    ctx = ContextoTurno(sesion=sesion, ultimo_message_id=sesion.nuevo_message_id(), modalidad_confirmada=modalidad,
                        textos_cliente=tuple(textos_cliente))
    p = pedido(consultas, metodo=metodo) if metodo else pedido(consultas)
    r = herramienta.ejecutar(p, ctx, leer_hojas=lector)
    return r, [g.texto for g in ctx.sesion.salientes if g.tipo == "cotizacion"]


def textos(r):
    return [g.texto for g in r.globos if g.tipo == "texto"]


def tipos(r):
    return [g.tipo for g in r.globos if g.tipo != "saludo"]


# --- A1: el aviso del pase y la respuesta que va antes ---------------------------------------------

def test_el_aviso_del_pase_no_nombra_a_candela():
    assert derivacion.ACK == ACK
    a, _ = agente([llamada("derivar_humano", "motivo", "turno"), AIMessage("")])
    r = a.responder("hola, puedo ir mañana a las 10?")
    assert [g.texto for g in r.globos if g.tipo == "derivacion"] == [ACK]
    assert not any("Candela" in g.texto or "asignada" in g.texto for g in r.globos)


def test_si_ademas_pregunto_algo_la_respuesta_sale_antes_del_pase():
    # A1: «dale, cuanto tardan en hacerlas? puedo ir el sabado?» pasó a Candela sin contestar el plazo.
    plazo = "La confección de las fundas a medida lleva 5 días hábiles desde la seña"
    a, _ = agente([llamada("derivar_humano", "motivo", "turno"), AIMessage(plazo)])
    r = a.responder("dale, cuanto tardan en hacerlas? puedo ir el sabado?")
    assert r.error is None and "humano" in a.sesion.etiquetas
    assert [(g.tipo, g.texto) for g in r.globos if g.tipo != "saludo"] == [("texto", plazo), ("derivacion", ACK)]
    assert a.memoria[-1][1].startswith(plazo)


@pytest.mark.parametrize("del_modelo", [
    "", "​", "(silencio)", "Te paso con Candela, que te va a contactar en breve",
    "Aguardame un momento que lo consulto", "Las fundas salen $330.000", "¿Para qué día querés el turno?",
])
def test_antes_del_pase_no_sale_relleno_ni_importes_ni_preguntas(del_modelo):
    a, _ = agente([llamada("derivar_humano", "motivo", "turno"), AIMessage(del_modelo)])
    r = a.responder("cuanto tardan? puedo ir el sabado?")
    assert tipos(r) == ["derivacion"]


def test_si_no_pregunto_nada_el_pase_va_solo():
    a, _ = agente([llamada("derivar_humano", "motivo", "avance_compra"),
                   AIMessage("La confección lleva 5 días hábiles desde la seña")])
    r = a.responder("dale, lo encargo")
    assert tipos(r) == ["derivacion"]


def test_los_parrafos_que_pueden_salir_antes_del_pase():
    assert respuestas_antes_del_pase("La garantía es de 90 días desde la colocación\n\nTe contacta Candela") == [
        "La garantía es de 90 días desde la colocación"]
    assert respuestas_antes_del_pase(None) == [] and respuestas_antes_del_pase("​") == []


def test_el_guion_pide_contestar_antes_del_pase():
    guion = "\n".join(leer_bloques().values())
    assert "esa respuesta le llega antes del aviso del pase" in guion
    assert "Las 3 cuotas son con tarjeta de crédito" in guion


# --- A2, E1, E5, B2: preguntar por las cuotas no es elegir cómo pagar -------------------------------

CON_PREGUNTA = {"resultado": {"pregunta_comercial_incluida": True}, "pedido": {"modalidad": "caba"}}


@pytest.mark.parametrize("texto", [
    "En cuotas es lo mismo?", "las 3 cuotas son con tarjeta de credito? tengo naranja",
    "que diferencia hay entre pagar por transferencia, efectivo o las cuotas?",
    "mantengo el envio. En cuotas es lo mismo?", "las cuotas son sin interes?", "como es lo de las cuotas",
])
def test_una_pregunta_por_el_medio_de_pago_no_pasa_a_candela(texto):
    assert promo.respuesta_a_la_pregunta(texto, CON_PREGUNTA) is None


@pytest.mark.parametrize("texto", ["en 3 cuotas", "dale, por transferencia", "prefiero las cuotas", "lo encargo"])
def test_elegir_como_pagar_sigue_pasando_a_candela(texto):
    assert promo.respuesta_a_la_pregunta(texto, CON_PREGUNTA) == "pagar"


def test_el_aviso_de_la_promo_dice_que_las_cuotas_son_con_tarjeta_y_que_preguntar_no_es_elegir():
    assert "Las 3 cuotas son con tarjeta de crédito" in promo.AVISO_PROMPT
    assert "no es elegir cómo pagar" in promo.AVISO_PROMPT


@pytest.mark.parametrize("modalidad", ["caba", "envio"])
def test_si_ya_tiene_la_cotizacion_y_pide_las_cuotas_va_la_cotizacion_en_cuotas(diciembre, modalidad):
    sesion = SesionLocal(conversation_id=7)
    _, primera = cotizar([{"producto": "fundas", "modelo": "Gol Trend"}], modalidad, sesion=sesion)
    assert len(primera) == 1 and primera[0].endswith(PREGUNTA_TALLER if modalidad == "caba" else PREGUNTA_ENVIO)
    r, todas = cotizar([{"producto": "fundas", "modelo": "Gol Trend"}], modalidad, metodo="cuotas", sesion=sesion)
    assert r["estado"] == "cotizado" and todas[1:] == [
        "Para tu Gol Trend podes abonar en 3 cuotas de $142.451 cada una con tarjeta de crédito los días "
        "miércoles, viernes y sábado"]
    # La pregunta de la promo sigue pendiente: si ahora elige, pasa a Candela.
    ultima = herramienta.ultima_cotizacion_aceptada(sesion)
    assert promo.respuesta_a_la_pregunta("dale, en 3 cuotas", ultima) == "pagar"


def test_la_primera_cotizacion_pedida_en_cuotas_sigue_saliendo_entera(diciembre):
    _, salio = cotizar([{"producto": "fundas", "modelo": "Gol Trend"}], "envio", metodo="cuotas")
    assert len(salio) == 1 and salio[0].startswith("El juego completo de fundas") and salio[0].endswith(PREGUNTA_ENVIO)


def test_en_el_turno_la_pregunta_por_las_cuotas_la_contesta_el_modelo_con_la_cotizacion_en_cuotas(diciembre):
    en_cuotas = {**FUNDAS_GOL, "metodo_pago": "cuotas"}
    a, modelo = agente([llamada("buscar_precio", "pedido", FUNDAS_GOL), AIMessage(""),
                        llamada("buscar_precio", "pedido", en_cuotas), AIMessage("")])
    a.responder("hola, precio de fundas para un gol trend")
    a.responder("en el taller")  # 29/12: primero ve las dos fundas…
    assert any(g.tipo == "cotizacion" for g in a.responder("la primera").globos)  # …elige y sale la cotización
    llamadas = len(modelo.entradas)
    r = a.responder("En cuotas es lo mismo?")
    assert len(modelo.entradas) > llamadas and "humano" not in a.sesion.etiquetas
    assert [g.texto for g in r.globos if g.tipo == "cotizacion"] == [
        "Para tu Gol Trend podes abonar en 3 cuotas de $142.451 cada una con tarjeta de crédito los días "
        "miércoles, viernes y sábado"]


# --- A3: envío o taller, como lo diga ---------------------------------------------------------------

@pytest.mark.parametrize("texto, esperado", [
    ("lo coloco ahi, por donde estan?", "caba"), ("en el taller de ustedes", "caba"), ("ahi con ustedes", "caba"),
    ("prefiero ir", "caba"), ("voy yo", "caba"), ("lo llevo yo", "caba"), ("presencial", "caba"),
    ("con colocacion", "caba"), ("que me lo pongan ustedes", "caba"), ("la segunda", "caba"),
    ("mandamelo", "envio"), ("por correo", "envio"), ("a mi casa", "envio"), ("prefiero que me lo manden", "envio"),
    ("la primera", "envio"),
    # No eligió: pregunta, dice dónde vive o duda.
    ("cuanto sale el envio?", None), ("soy de lanus", None), ("no se, capaz envio", None), ("dale", None),
    ("me lo instalan ustedes?", None), ("mandame fotos", None),
])
def test_la_respuesta_a_la_pregunta_de_modalidad_se_lee_con_libertad(texto, esperado):
    assert mod.respuesta_a_la_pregunta(texto) == esperado


def _le_muestra_las_dos_fundas(r) -> bool:
    """El paso del recorrido de fundas (29/12) que sigue a elegir el taller: el comparativo y su pregunta."""
    return (piezas(r) == ["MP01"] and textos(r)[-1] == PREGUNTA_DE_COMPARACION
            and not any(g.tipo == "cotizacion" for g in r.globos))


def _hasta_la_pregunta_de_modalidad(*despues):
    a, modelo = agente(despues)  # esa pregunta la hace el código (29/12)
    r = a.responder("hola, precio de fundas para un gol trend")
    assert PREGUNTA_MODALIDAD.split(". ")[1] in textos(r)
    return a, modelo


@pytest.mark.parametrize("respuesta", ["lo coloco ahi, por donde estan?", "en el taller de ustedes"])
def test_lo_coloco_ahi_despues_de_la_pregunta_es_el_taller(diciembre, respuesta):
    a, _ = _hasta_la_pregunta_de_modalidad(llamada("buscar_precio", "pedido", FUNDAS_GOL), AIMessage(""))
    r = a.responder(respuesta)
    assert r.detalle["modalidad"] == "caba"
    # 29/12 (recorrido de fundas): con el taller elegido se le muestran las dos fundas; después se cotiza.
    assert _le_muestra_las_dos_fundas(r)
    assert PREGUNTA_MODALIDAD.split(". ")[1] not in textos(r), "no vuelve a preguntar"
    # Y sigue decidido en el turno siguiente, aunque el cliente pregunte otra cosa.
    siguiente = a.responder("y cuanto tardan?")
    assert siguiente.detalle["modalidad"] == "caba"


def test_fuera_de_la_respuesta_a_la_pregunta_esas_frases_no_eligen():
    a, _ = agente([AIMessage("Para qué modelo de vehículo sería?")])
    r = a.responder("hola, las fundas las ponen ustedes? prefiero ir")
    assert r.detalle["modalidad"] == "sin_confirmar"


def test_si_el_codigo_no_la_reconoce_vale_la_modalidad_que_leyo_el_modelo(diciembre):
    con_taller = {**FUNDAS_GOL, "modalidad": "caba"}
    a, modelo = _hasta_la_pregunta_de_modalidad(llamada("buscar_precio", "pedido", con_taller), AIMessage(""))
    r = a.responder("prefiero pasar por el local")
    assert mod.respuesta_a_la_pregunta("prefiero pasar por el local") is None
    assert "RESPUESTA A ENVÍO O TALLER" in _sistema(modelo, 0)
    assert r.detalle["modalidad_leida_por_el_modelo"] == "caba"
    assert _le_muestra_las_dos_fundas(r)  # 29/12: con el taller, las dos fundas; después se cotiza
    # Queda anotada para los turnos siguientes…
    assert a.responder("y cuanto tardan?").detalle["modalidad"] == "caba"
    # …hasta que el cliente vuelve a nombrar el envío o el taller.
    assert a.responder("mejor con envio").detalle["modalidad"] == "envio"


def test_el_modelo_no_puede_elegir_la_modalidad_si_el_cliente_solo_pregunto(diciembre):
    con_taller = {**FUNDAS_GOL, "modalidad": "caba"}
    a, _ = _hasta_la_pregunta_de_modalidad(llamada("buscar_precio", "pedido", con_taller), AIMessage(""))
    r = a.responder("cuanto sale el envio?")
    assert r.detalle["modalidad"] == "sin_confirmar" and not any(g.tipo == "cotizacion" for g in r.globos)


# --- B1, B2, B3: el video comparativo después de la pregunta de retapizar ---------------------------

@pytest.mark.parametrize("texto, esperado", [
    ("cual es la diferencia?", True), ("y que diferencia hay? no entiendo", True),
    ("con fundas creo, cuales tenes?", True), ("fundas", True), ("no se", True), ("que opciones hay?", True),
    ("quiero cambiar el tapizado", False), ("por encima, las a medida", False), ("las tipo tapizado", False),
    ("no quiero fundas", False), ("mejor alfombras", False), ("un gol trend", False),
])
def test_cuando_a_la_pregunta_de_retapizar_no_elige_funda(texto, esperado):
    assert responde_sin_elegir_funda(texto) is esperado


@pytest.mark.parametrize("respuesta", [
    "cual es la diferencia?", "y que diferencia hay? no entiendo", "con fundas creo, cuales tenes?"])
def test_va_el_video_comparativo_y_la_pregunta_sin_el_modelo(respuesta):
    a, modelo = agente([AIMessage(PREGUNTA_PASO_1BIS)])
    a.responder("hola, quiero retapizar las butacas")
    llamadas = len(modelo.entradas)
    r = a.responder(respuesta)
    assert r.error is None and len(modelo.entradas) == llamadas, "no pasa por el modelo"
    assert piezas(r) == ["MP01"] and textos(r) == [PREGUNTA_DE_COMPARACION]
    assert tipos(r) == ["multimedia", "texto"] and "humano" not in a.sesion.etiquetas
    assert a.memoria[-1] == ("ai", PREGUNTA_DE_COMPARACION)


def test_si_elige_cambiar_el_tapizado_sigue_el_camino_de_siempre():
    a, modelo = agente([AIMessage(PREGUNTA_PASO_1BIS), AIMessage("Pudieras acercarte a nuestro taller?")])
    a.responder("hola, quiero retapizar las butacas")
    llamadas = len(modelo.entradas)
    r = a.responder("quiero cambiar el tapizado")
    assert len(modelo.entradas) == llamadas + 1 and piezas(r) == []


def test_si_habia_pedido_fundas_tipo_tapizado_siguen_siendo_esas():
    # C02 (8/12) no cambia: pidió «fundas tipo tapizado» y contesta «fundas».
    a, modelo = agente([AIMessage(PREGUNTA_PASO_1BIS), AIMessage(PREGUNTA_MODALIDAD)])
    a.responder("Hola! cuanto salen las fundas tipo tapizado para un gol trend?")
    r = a.responder("no no, fundas, no quiero retapizar")
    assert r.detalle["fundas_tipo_tapizado"] is True and piezas(r) != ["MP01"]


@pytest.mark.parametrize("texto, a_medida, tapizado", [
    ("la primera", True, False), ("las primeras", True, False), ("la primera opcion", True, False),
    ("la segunda", False, True), ("la ultima", False, True), ("las últimas", False, True),
    ("la segunda, las que cubren todo", False, True), ("dale", False, False),
])
def test_la_primera_es_a_medida_y_la_segunda_o_la_ultima_tipo_tapizado(texto, a_medida, tapizado):
    assert elige_fundas_a_medida(texto, True) is a_medida
    assert elige_tipo_tapizado(texto, True) is tapizado
    assert elige_fundas_a_medida(texto, False) is False


@pytest.mark.parametrize("respuesta, clave, aviso", [
    ("la primera", "fundas_a_medida_elegidas", "FUNDAS A MEDIDA ELEGIDAS"),
    ("la ultima", "tipo_tapizado_elegido", "TIPO TAPIZADO"),
])
def test_despues_del_comparativo_la_eleccion_le_llega_al_modelo(respuesta, clave, aviso):
    a, modelo = agente([AIMessage(PREGUNTA_PASO_1BIS), AIMessage("Para qué modelo de vehículo sería?")])
    a.responder("hola, quiero retapizar las butacas")
    a.responder("cual es la diferencia?")
    r = a.responder(respuesta)
    assert r.detalle[clave] is True
    assert aviso in _sistema(modelo, len(modelo.entradas) - 1)
    assert PREGUNTA_PASO_1BIS not in textos(r) and PREGUNTA_DE_COMPARACION not in textos(r)


def test_el_guion_dice_cual_es_la_primera_y_cual_la_segunda():
    recorrido = leer_bloques()["recorrido"]
    assert "Si contesta la primera, son las fundas a medida" in recorrido
    assert "la segunda o la última, " in recorrido and "con «fundas» sin decir cuáles" in recorrido


# --- D1: durante la promo no se nombra el 10% ni el valor de lista -----------------------------------

def test_se_sacan_las_oraciones_del_10_por_ciento_y_del_valor_de_lista():
    texto = ("Las 3 cuotas no tienen interés, pero se calculan sobre el valor de lista. El 10% de descuento es un "
             "beneficio exclusivo para quienes abonan por transferencia. Las cuotas son con tarjeta de crédito.")
    assert sin_descuento_por_transferencia(texto) == "Las cuotas son con tarjeta de crédito."
    assert sin_descuento_por_transferencia("Contas con garantía de fábrica por 90 días") == (
        "Contas con garantía de fábrica por 90 días")


def test_en_la_promo_el_modelo_no_puede_nombrar_el_10_por_ciento(diciembre):
    a, _ = agente([AIMessage("Las 3 cuotas son con tarjeta de crédito. El 10% de descuento es exclusivo por "
                             "transferencia, por eso sale más económico.")])
    r = a.responder("hola, las cuotas de las fundas son con tarjeta?")
    assert textos(r) == ["Las 3 cuotas son con tarjeta de crédito"]


def test_fuera_de_la_promo_el_10_por_ciento_del_guion_sigue_saliendo():
    a, _ = agente([AIMessage("Con transferencia tenés un 10% de descuento.")])
    r = a.responder("hola, las fundas tienen descuento por transferencia?")
    assert any("10%" in t for t in textos(r))


# --- D2: siempre se define un modelo y no salen textos internos --------------------------------------

@pytest.mark.parametrize("consulta, nombre", [
    ({"producto": "alfombra", "modelo": "Polo", "anio": 2021}, "Polo 2021"),
    ({"producto": "alfombra", "modelo": "Polo Track", "anio": 2019}, "Polo Track 2019"),
])
def test_la_alfombra_del_polo_se_cotiza(consulta, nombre):
    r, salio = cotizar([consulta], "caba", textos_cliente=[f"alfombras para un {consulta['modelo'].lower()} {consulta['anio']}"])
    assert r["estado"] == "cotizado" and "requiere_derivacion" not in r
    assert salio == [f"La alfombra termoformada para {nombre} sale $406.040 por transferencia."]


def test_sin_el_anio_el_polo_pregunta_el_anio_en_lenguaje_natural():
    r, salio = cotizar([{"producto": "alfombra", "modelo": "Polo"}], "caba")
    assert salio == [] and r["continuacion_obligatoria"] == (
        "De qué año es tu vehículo? Pregunto para confirmar que contemos con las medidas para la alfombra")


def test_ninguna_aclaracion_lleva_opcion_publicada():
    from agente.f7.precios.salida_agente import _aclaracion

    texto, _ = _aclaracion({"producto": "alfombra", "motivo": "Confirmá el nombre del producto o servicio que querés consultar.",
                            "opciones": [{"modelo": "Volkswagen Polo / Polo track +2018 (Hachback 5 puertas)"}]})
    assert texto == "Confirmá el nombre del producto o servicio que querés consultar."


def test_en_el_turno_al_cliente_no_le_llegan_textos_internos(diciembre):
    todo = {"consultas": [{"producto": "cubrevolante"}, {"producto": "alfombra", "modelo": "Polo", "anio": 2021},
                          {"producto": "fundas", "modelo": "Polo"}], "tipo_solicitud": "consulta"}
    a, _ = agente([AIMessage(PREGUNTA_MODALIDAD), llamada("buscar_precio", "pedido", todo), AIMessage("")])
    a.responder("buenas, cuanto me sale el cubrevolante y las alfombras para un polo 2021? y las fundas tambien")
    # 29/12 (recorrido de fundas): en el taller primero ve las dos fundas; cuando elige, sale la
    # cotización de todo lo que había pedido, sin pasar por el modelo.
    opciones = a.responder("voy al taller")
    r = a.responder("las fundas a medida")
    # (antes de la cotización va, como siempre, el material de la alfombra y del cubrevolante)
    assert r.error is None and r.globos[-1].tipo == "cotizacion" and "texto" not in [g.tipo for g in r.globos]
    dicho = " ".join(g.texto for g in [*opciones.globos, *r.globos])
    assert "$406.040" in dicho and "humano" not in a.sesion.etiquetas
    for interno in ("Opción publicada", "ambigua", "variante", "Hachback", "Polo track +2018"):
        assert interno not in dicho


# --- D6: sin mensajes repetidos, y la pregunta del año dice por qué ----------------------------------

def test_la_misma_frase_con_y_sin_tildes_sale_una_sola_vez():
    # Tal como la escribió el modelo en D6: salieron «Hacemos envíos a todo el país…» y, enseguida,
    # «Hacemos envios a todo el pais…».
    a, _ = agente([AIMessage("¿Hacemos envíos a todo el país y nuestro taller está situado en CABA. "
                             "Quisieras la opción de envío o colocarlo en nuestro taller?")])
    r = a.responder("hola precio de las alfombras para una hilux")
    assert textos(r) == PREGUNTA_MODALIDAD.split(". ")


def test_un_texto_igual_a_otro_del_mismo_turno_no_se_manda():
    sesion = SesionLocal(conversation_id=7)
    assert AgenteF7._mandar_texto(sesion, "Hacemos envios a todo el pais") is True
    assert AgenteF7._mandar_texto(sesion, "Hacemos envíos a todo el país.") is False
    assert AgenteF7._mandar_texto(sesion, "Otra cosa") is True
    assert [g.texto for g in sesion.salientes] == ["Hacemos envios a todo el pais", "Otra cosa"]


@pytest.mark.parametrize("consulta, de_que", [
    ({"producto": "alfombra", "modelo": "Hilux"}, "la alfombra"),
])
def test_la_pregunta_del_anio_dice_por_que_se_pregunta(consulta, de_que):
    r, _ = cotizar([consulta], "caba")
    assert r["continuacion_obligatoria"] == (
        f"De qué año es tu vehículo? Pregunto para confirmar que contemos con las medidas para {de_que}")


def test_la_pregunta_del_anio_con_su_motivo_sale_en_un_solo_mensaje_y_con_el_anio_cotiza():
    sin_anio = {"consultas": [{"producto": "alfombra", "modelo": "Hilux"}], "tipo_solicitud": "consulta"}
    con_anio = {"consultas": [{"producto": "alfombra", "modelo": "Hilux", "anio": 2017}], "tipo_solicitud": "consulta"}
    a, _ = agente([llamada("buscar_precio", "pedido", sin_anio), AIMessage(""),
                   llamada("buscar_precio", "pedido", con_anio), AIMessage("")])
    r = a.responder("hola precio de las alfombras para una hilux, la coloco en el taller")
    assert textos(r) == ["De qué año es tu vehículo? Pregunto para confirmar que contemos con las medidas para la alfombra"]
    r = a.responder("2017")
    assert [g.texto for g in r.globos if g.tipo == "cotizacion"] == [
        "La alfombra termoformada para Hilux 2017 sale $416.040 por transferencia."]


# --- G1: Sandero Stepway ------------------------------------------------------------------------------

@pytest.mark.parametrize("modelo, dicho, nombre", [
    ("Sandero Stepway", "fundas para un renol sandero stepway 2017", "Sandero Stepway 2017"),
    ("Renault Sandero Stepway", "fundas para un renault sandero stepway 2017", "Renault Sandero Stepway 2017"),
    ("stepway", "fundas para una stepway 2017", "Stepway 2017"),
])
def test_sandero_stepway_se_cotiza_sin_ofrecer_la_lista(modelo, dicho, nombre):
    r, salio = cotizar([{"producto": "fundas", "modelo": modelo, "anio": 2017}], "envio", textos_cliente=[dicho])
    assert r["estado"] == "cotizado" and r["items"][0]["modelo"] == "STEPWEEY"
    assert len(salio) == 1 and f"para tu {nombre} " in salio[0]
    assert "STEPWEEY" not in salio[0] and "Stepweey" not in salio[0]


def test_sandero_solo_sigue_siendo_el_sandero():
    r, _ = cotizar([{"producto": "fundas", "modelo": "Sandero"}], "envio")
    assert r["estado"] == "cotizado" and r["items"][0]["modelo"] == "SANDERO"


# --- G1 y D2, lo que se vio al revisar contra la planilla real ---------------------------------------

def test_duster_oroch_es_la_oroch_y_fox_suran_la_suran():
    from agente.f7.precios.vehiculos import buscar

    renault = [{"modelo": "DUSTER", "marca": "renault"}, {"modelo": "DUSTER 2017+", "marca": "renault"},
               {"modelo": "OROCH", "marca": "renault"}]
    assert buscar("duster oroch", renault) == {"estado": "candidatas", "indices": [2]}
    vw = [{"modelo": "SURAN 2017-2019", "marca": "volkswagen"}, {"modelo": "SURAN 2009", "marca": "volkswagen"},
          {"modelo": "FOX", "marca": "volkswagen"}]
    assert buscar("fox suran", vw) == {"estado": "candidatas", "indices": [0, 1]}
    # Un solo modelo nombrado no cambia.
    assert buscar("duster", renault)["indices"] == [0, 1]


def test_la_lista_que_queda_nombra_los_vehiculos_sin_mayusculas_de_planilla():
    from agente.f7.precios.salida_agente import _aclaracion

    texto, modelos = _aclaracion({"producto": "fundas", "motivo": "Encontré más de una variante.",
                                  "opciones": [{"modelo": "PARTNER"}, {"modelo": "BERLINGO"}]})
    assert texto == "Para fundas, ¿cuál de estas opciones corresponde a tu vehículo: Partner o Berlingo?"
    assert modelos == ["PARTNER", "BERLINGO"]


def test_una_lista_de_una_sola_opcion_pasa_a_una_persona_sin_texto_de_sistema():
    # Alfombra de Saveiro: la planilla solo tiene la cabina simple y el cliente no la nombró. Antes
    # salía «No encontré una coincidencia exacta. Confirmá cuál de estas opciones corresponde.
    # Opción publicada: …».
    global PLANILLA
    hoja = {"title": "Termoformadas", "sheetId": 0, "values": [
        ["Marca", "Vehículo/Modelo", "EFECTIVO", "TRANSFERENCIA"],
        ["Volkswagen", "Volkswagen Saveiro Cabina Simple", 369127, 406040]]}
    original, PLANILLA = PLANILLA, [hoja]
    try:
        r, salio = cotizar([{"producto": "alfombra", "modelo": "Saveiro"}], "caba")
    finally:
        PLANILLA = original
    assert salio == [] and r["continuacion_obligatoria"] == "" and r["requiere_derivacion"] == "revision_especial"


# --- Re-prueba del 15/12 con el modelo real (B2) ------------------------------------------------------

def test_un_anio_que_el_cliente_no_dijo_no_se_nombra(diciembre):
    # El modelo copió el rótulo de la fila («AMAROK 2026») y salió «para tu Amarok 2026».
    _, salio = cotizar([{"producto": "fundas", "modelo": "GOL TREND 2026"}], "caba",
                       textos_cliente=["es para un gol trend", "las llevo al taller"])
    assert "para tu Gol Trend encargando" in salio[0]
    _, salio = cotizar([{"producto": "fundas", "modelo": "Gol Trend", "anio": 2015}], "caba",
                       textos_cliente=["es para un gol trend del 15"])
    assert "para tu Gol Trend 2015 " in salio[0]


def test_dos_consultas_distintas_en_el_mismo_turno_no_dan_texto_de_sistema(diciembre):
    # «que diferencia hay entre pagar por transferencia, efectivo o las cuotas?»: el modelo consultó
    # efectivo y cuotas en el mismo turno y salió «No pude confirmar el envío de la cotización…».
    en_efectivo = {**FUNDAS_GOL, "metodo_pago": "efectivo"}
    en_cuotas = {**FUNDAS_GOL, "metodo_pago": "cuotas"}
    a, _ = agente([llamada("buscar_precio", "pedido", FUNDAS_GOL), AIMessage(""),
                   llamada("buscar_precio", "pedido", en_efectivo), llamada("buscar_precio", "pedido", en_cuotas, "t2"),
                   AIMessage("")])
    a.responder("hola, precio de fundas para un gol trend")
    a.responder("en el taller")  # 29/12: primero ve las dos fundas…
    assert any(g.tipo == "cotizacion" for g in a.responder("la primera").globos)  # …elige y sale la cotización
    r = a.responder("que diferencia hay entre pagar por transferencia, efectivo o las cuotas?")
    assert r.error is None and "humano" not in a.sesion.etiquetas
    assert [(g.tipo, g.texto) for g in r.globos] == [("cotizacion", (
        "Para tu Gol Trend podes abonar en 3 cuotas de $142.451 cada una con tarjeta de crédito los días "
        "miércoles, viernes y sábado"))]


# Re-prueba del 15/12 (B2): la diferencia entre medios de pago es una pregunta de precio.
@pytest.mark.parametrize("texto", [
    "que diferencia hay entre pagar por transferencia, efectivo o las cuotas?",
    "En cuotas es lo mismo?",
    "es igual con tarjeta?",
])
def test_la_diferencia_entre_medios_de_pago_es_fase_de_cotizacion(texto):
    from agente.f7.prompt import clasificar_fase
    assert clasificar_fase(texto) == "cotizacion"


def test_la_diferencia_entre_las_fundas_sigue_siendo_multimedia():
    from agente.f7.prompt import clasificar_fase
    assert clasificar_fase("que diferencia hay entre las fundas? se puede pagar con tarjeta?") == "multimedia"


# --- Re-prueba del 15/12 contra el modelo real -------------------------------------------------------

def _eligio_la_segunda(*despues):
    a, modelo = agente([AIMessage(PREGUNTA_PASO_1BIS), AIMessage(PREGUNTA_MODALIDAD), *despues])
    a.responder("hola, quiero retapizar los asientos de un gol trend")
    a.responder("y que diferencia hay? no entiendo")
    r = a.responder("la segunda, las que cubren todo")
    assert r.detalle["tipo_tapizado_elegido"] is True
    return a, modelo


def test_quien_eligio_tipo_tapizado_no_recibe_la_cotizacion_de_fundas_a_medida(diciembre):
    # B2 (tercera corrida): al elegir el taller, el modelo cotizó también las fundas a medida.
    a, _ = _eligio_la_segunda(llamada("buscar_precio", "pedido", FUNDAS_GOL), AIMessage(""))
    r = a.responder("las llevo al taller")
    assert r.detalle["fundas_tipo_tapizado"] is True
    cotizaciones = [g.texto for g in r.globos if g.tipo == "cotizacion"]
    assert cotizaciones and all("tipo tapizado" in c and "$490.000" in c for c in cotizaciones[:1])
    assert not any("$330.000" in c for c in cotizaciones)


def test_la_eleccion_de_tipo_tapizado_aguanta_una_pregunta_de_medios_de_pago(diciembre):
    a, _ = _eligio_la_segunda(AIMessage("Las 3 cuotas son con tarjeta de crédito"), AIMessage(""))
    a.responder("las llevo al taller. que diferencia hay entre pagar por transferencia o en cuotas?")
    assert a.responder("ok").detalle["fundas_tipo_tapizado"] is True


@pytest.mark.parametrize("texto", ["y las fundas a medida cuanto salen?", "y las otras cuanto salen?", "mejor la primera"])
def test_la_eleccion_de_tipo_tapizado_se_suelta_si_vuelve_a_las_otras_fundas(diciembre, texto):
    a, _ = _eligio_la_segunda(AIMessage(""), AIMessage(""))
    assert a.responder(texto).detalle["fundas_tipo_tapizado"] is False
    assert "tipo_tapizado_elegido" not in a.sesion.registro("turno")


def test_el_taller_dicho_en_el_primer_mensaje_vale_si_el_modelo_lee_lo_mismo(diciembre):
    # VE2: «hola fundas para clio mio, las coloco ahi» recibía la pregunta de envío o taller.
    a, _ = agente([llamada("buscar_precio", "pedido", {**FUNDAS_GOL, "modalidad": "caba"}), AIMessage("")])
    r = a.responder("hola fundas para gol trend, las coloco ahi")
    assert r.detalle["modalidad_leida_por_el_modelo"] == "caba"
    assert _le_muestra_las_dos_fundas(r)  # 29/12: con el taller, las dos fundas; después se cotiza
    assert a.responder("y cuanto tardan?").detalle["modalidad"] == "caba"


def test_si_el_modelo_lee_otra_modalidad_que_el_codigo_no_vale(diciembre):
    a, _ = agente([llamada("buscar_precio", "pedido", {**FUNDAS_GOL, "modalidad": "envio"}), AIMessage("")])
    r = a.responder("hola fundas para gol trend, las coloco ahi")
    assert r.detalle["modalidad"] == "sin_confirmar" and "modalidad_leida_por_el_modelo" not in r.detalle
    assert not any(g.tipo == "cotizacion" for g in r.globos)


def test_un_primer_mensaje_que_no_dice_donde_no_acepta_la_modalidad_del_modelo(diciembre):
    a, _ = agente([llamada("buscar_precio", "pedido", {**FUNDAS_GOL, "modalidad": "caba"}), AIMessage("")])
    r = a.responder("hola precio de fundas para un gol trend")
    assert not any(g.tipo == "cotizacion" for g in r.globos)


def test_quien_ya_tenia_las_fundas_a_medida_cotizadas_y_elige_las_primeras_recibe_la_pregunta(diciembre):
    # VB3: cotizadas las fundas a medida, pidió comparar y contestó «me quedo con las primeras»: silencio.
    from test_f7_turno import COMPARATIVO
    comparar = llamada("enviar_multimedia", "solicitudes", COMPARATIVO)
    a, modelo = agente([llamada("buscar_precio", "pedido", FUNDAS_GOL), AIMessage(""),
                        comparar, AIMessage(PREGUNTA_DE_COMPARACION)])
    a.responder("hola fundas para un gol trend")
    # 29/12 (recorrido de fundas): con envío y un vehículo que figura en tipo tapizado, primero ve las
    # dos fundas con el video comparativo. Elige la primera y sale la cotización, sin el modelo.
    assert piezas(a.responder("envio a salta")) == ["MP01"]
    assert any(g.tipo == "cotizacion" for g in a.responder("la primera").globos)
    r = a.responder("y las tipo tapizado como son? que diferencia hay con estas?")
    assert PREGUNTA_DE_COMPARACION in textos(r)
    llamadas = len(modelo.entradas)
    r = a.responder("me quedo con las primeras")
    assert r.error is None and len(modelo.entradas) == llamadas, "no pasa por el modelo"
    assert textos(r) == [PREGUNTA_ENVIO]


# VE3 (re-prueba del 15/12): «Ford Fiesta Kinetic» ofrecía «Eco Kinectic o Fiesta o Fiesta Kinect o
# Fiesta Max / Xl?». La versión se busca dentro del modelo que el cliente nombró.
_FILAS_FORD = [{"marca": "FORD", "modelo": m} for m in
               ("ECO SPORT", "ECO KINECTIC", "FIESTA", "FIESTA KINECT", "FIESTA MAX / Xl", "KA", "FOCUS", "RANGER")]


@pytest.mark.parametrize("dicho, filas", [
    ("fiesta kinetic", ["FIESTA KINECT"]),
    ("ka kinetic", ["KA"]), ("focus kinetic", ["FOCUS"]),
    ("ecosport kinetic", ["ECO KINECTIC"]), ("fiesta", ["FIESTA"]), ("fiesta max", ["FIESTA MAX / Xl"]),
])
def test_la_version_se_busca_dentro_del_modelo_que_nombro_el_cliente(dicho, filas):
    from agente.f7.precios import vehiculos
    r = vehiculos.buscar(dicho, _FILAS_FORD)
    assert r["estado"] == "candidatas" and [_FILAS_FORD[i]["modelo"] for i in r["indices"]] == filas


@pytest.mark.parametrize("texto, esperado", [
    ("listo, voy a verlas", "visitar"), ("vamos a verlas", "visitar"),
    ("voy a ver y te aviso", None), ("voy a verlo con mi mujer", None),
])
def test_voy_a_verlas_en_el_taller_es_querer_visitar(texto, esperado):
    # VE3 (re-prueba del 15/12): salía un texto del modelo en vez de la dirección, el horario y el link.
    cotizacion = {"pedido": {"modalidad": "caba"}, "resultado": {"pregunta_comercial_incluida": True}}
    assert promo.respuesta_a_la_pregunta(texto, cotizacion) == esperado
