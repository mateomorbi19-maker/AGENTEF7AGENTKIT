"""Correcciones de la campaña del 6/12, decididas por Mateo el 8/12. Sin red y sin gastar tokens.

- C02: pidió «fundas tipo tapizado», a la pregunta de retapizar contestó que quiere fundas y el
  agente siguió con las fundas a medida. Sigue con tipo tapizado: su video y su precio.
- C03: con las dos fundas ya cotizadas, «me gustan más las completas» quedó sin respuesta. Se da
  por elegido el tipo tapizado y se avanza: va la pregunta de la cotización.
- C05: el vehículo se nombra como lo nombró el cliente, nunca con el nombre de la fila de la
  planilla («Etios Nuevo y Viejo», «Toyota Etios Hatch & Sedan (Todos)»). «Todo junto» dice que es
  el total de la compra.
- C07: cada cotización nombra su vehículo. A la Hilux le llegó el mismo mensaje que a la Ranger.
"""

from __future__ import annotations

import copy
import sys
from pathlib import Path

import pytest
from langchain_core.messages import AIMessage

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from agente.f7.local import ContextoTurno, SesionLocal  # noqa: E402
from agente.f7.precios import herramienta, promo  # noqa: E402
from agente.f7.precios.motor import COTIZACION_FUNDAS_ENVIO  # noqa: E402
from agente.f7.precios.vehiculos import nombre_natural, palabras_dichas  # noqa: E402
from agente.f7.prompt import leer_bloques  # noqa: E402
from agente.f7.turno import AgenteF7  # noqa: E402
from test_f7_precios import pedido  # noqa: E402
from test_f7_promo_diciembre import (  # noqa: E402
    EN_DICIEMBRE,
    PREGUNTA_ENVIO,
    PREGUNTA_TALLER,
    PRIMERO_DE_ENERO,
)
from test_f7_turno import (  # noqa: E402
    COMPARATIVO,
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
# Con la forma de la planilla de diciembre y nombres de fila como los de verdad.
PLANILLA = [
    {"title": "Fundas a medida", "sheetId": 877828453, "values": [
        ["TOYOTA"], _ENC, _MEDIOS,
        ["Etios Nuevo y Viejo", *_JUEGO],
        ["HILUX 2016+", *_JUEGO],
        ["FORD"], _ENC, _MEDIOS,
        ["RANGER", *_JUEGO],
        ["FIAT"], _ENC, _MEDIOS,
        ["CRONOS", *_JUEGO]]},
    {"title": "TIPO TAPIZADO", "sheetId": 613213257, "values": [
        ["FUNDAS TIPO TAPIZADO - NUEVO SISTEMA"], ["FIAT"], _ENC,
        ["", "EFECTIVO", "TRANSFER", "CREDITO", "EFECTIVO", "TRANF"],
        ["Cronos  ", 490000, 539242, 634403, 370000, 479039]]},
    {"title": "Termoformadas", "sheetId": 0, "values": [
        ["Marca", "Vehículo/Modelo", "EFECTIVO", "TRANSFERENCIA"],
        ["Toyota", "Toyota Etios Hatch & Sedan (Todos)", 351890, 387079],
        ["Fiat", "Fiat Argo - Cronos - Pulse (Todos)", 351890, 387079]]},
    {"title": "Otros", "sheetId": 59879218, "values": [
        ["OTROS ACCESORIOS"],
        ["Producto/servicio", "Valor EFECTIVO", "TRANSFERENCIA + 21%", "POSNET o CUOTAS 21% + 9%"],
        [],
        ["CUBRE VOLANTE", 66000, 72600, 80000]]},
]

# Los textos de Mateo del 1/12 con los importes de esa planilla. {v}: « para tu <vehículo>».
FUNDAS_ENVIO = (
    "El juego completo de fundas en cuero automotor y a medida tiene un valor de $363.000{v} en el diseño y color "
    "que elijas.\n\n"
    "Abonando EN TRANSFERENCIA con una seña en el encargo y el restante previo a su envio.(abonas en dos partes)\n\n"
    "También podes abonar en 3 cuotas por un valor de $142.451 cada una los días miércoles, viernes y sábado\n\n"
    "VALOR PROMOCIONAL HASTA 31 de DICIEMBRE")
TAPIZADO_ENVIO = (
    "El juego completo de fundas TIPO TAPIZADO en cuero automotor tiene un valor de $539.242{v} en el diseño y "
    "color que elijas.\n\n"
    "Abonando EN TRANSFERENCIA con una seña en el encargo y el restante previo a su envio.(abonas en dos partes)\n\n"
    "También podes abonar en 3 cuotas de $211.468 cada una los dias miércoles viernes y sábado\n\n"
    "VALOR PROMOCIONAL HASTA 31 de DICIEMBRE")
TAPIZADO_TALLER = (
    "El juego de fundas tipo tapizado a medida y en cuero automotor COMPLETO tiene un valor de $490.000{v} en el "
    "modelo que elijas\n\n"
    "Encargando tus fundas con una seña en transferencia y abonando el restante en su colocación EN EFECTIVO "
    "(se abona en dos partes)\n\n"
    "VALOR PROMOCIONAL HASTA 31 de DICIEMBRE\n\n"
    "También podes abonar en 3 cuotas de $211.468 cada una los dias miércoles viernes y sábado")


@pytest.fixture
def diciembre(monkeypatch):
    monkeypatch.setattr(promo, "ahora", lambda: EN_DICIEMBRE)


def lector(titulos):
    return [copy.deepcopy(h) for h in PLANILLA if h["title"] in titulos]


def contexto(sesion=None, modalidad="envio", textos_cliente=()):
    sesion = sesion or SesionLocal(conversation_id=7)
    return ContextoTurno(sesion=sesion, ultimo_message_id=sesion.nuevo_message_id(), modalidad_confirmada=modalidad,
                         textos_cliente=tuple(textos_cliente))


def cotizar(consultas, modalidad="envio", tipo="consulta", textos_cliente=(), sesion=None):
    ctx = contexto(sesion, modalidad, textos_cliente)
    r = herramienta.ejecutar(pedido(consultas, tipo=tipo), ctx, leer_hojas=lector)
    return r, [g.texto for g in ctx.sesion.salientes if g.tipo == "cotizacion"]


def agente(respuestas):
    modelo = ModeloFalso(respuestas)
    return AgenteF7(modelo, leer_hojas=lector), modelo


# --- C05: el vehículo como lo nombró el cliente -------------------------------------------------

@pytest.mark.parametrize("modelo, dichos, esperado", [
    ("Etios", [], "Etios"),
    ("etios", [], "Etios"),
    ("Etios Nuevo y Viejo", [], "Etios"),
    ("Hilux 2020", [], "Hilux"),
    ("RANGER 2015/6", ["cuanto salen las fundas para una ranger 2015?"], "Ranger"),
    ("PARTNER", ["buenas, necesito fundas para una partner"], "Partner"),
    ("Toyota Etios Hatch & Sedan (Todos)", ["hola precio de fundas y alfombras para un etios 2018"], "Etios"),
    ("Fiat Argo - Cronos - Pulse (Todos)", ["hola fundas para fiat cronos"], "Fiat Cronos"),
    ("Chevrolet Corsa Classic", ["el precio de las fundas para un chevrolet corsa classic"], "Chevrolet Corsa Classic"),
    ("Corsa Classic", ["fundas para un corsa clasic"], "Corsa Classic"),
    ("Toyota Corolla", ["fundas tipo tapizado para un corolla 2019?"], "Corolla"),
    ("ONIX GEN 2 (2020+)", ["fundas para onix 2021"], "Onix"),
    ("Peugeot 208 Generacion 1 (2014-2020) ALTERNATIVAS 13+", ["alfombras para un 208"], "Peugeot 208"),
    # Lo que el cliente nunca escribió (lo pasó por audio sin el modelo, o con otro nombre): sale el pedido limpio.
    ("Gol Trend", ["la camioneta de mi viejo"], "Gol Trend"),
])
def test_el_vehiculo_se_nombra_como_lo_nombro_el_cliente(modelo, dichos, esperado):
    assert nombre_natural(modelo, palabras_dichas(dichos)) == esperado


@pytest.mark.parametrize("modelo, dichos, esperado", [
    ("Hilux cabina simple", [], "Hilux Cabina Simple"),
    ("Saveiro doble cabina", ["fundas para saveiro doble cabina"], "Saveiro Doble Cabina"),
    # La cabina que el cliente no dijo (la de la fila) no se nombra.
    ("HILUX CABINA DOBLE - 2005/2015", ["fundas para hilux"], "Hilux"),
])
def test_la_cabina_que_nombro_el_cliente_se_conserva(modelo, dichos, esperado):
    assert nombre_natural(modelo, palabras_dichas(dichos)) == esperado


def test_la_cabina_pasada_como_configuracion_tambien_se_nombra(diciembre):
    termoformadas = PLANILLA[2]["values"]
    termoformadas.append(["Ford", "Ford Ranger Cabina Simple 2012 +", 40000, 44000])
    try:
        _, textos = cotizar([{"producto": "alfombra", "modelo": "Ranger", "anio": 2015,
                              "configuracion": "cabina simple"}], modalidad="caba")
    finally:
        termoformadas.pop()
    assert textos == ["La alfombra termoformada para Ranger Cabina Simple 2015 sale $44.000 por transferencia."]


def test_un_modelo_que_es_solo_un_numero_lleva_la_marca():
    assert nombre_natural("2008", frozenset(), "peugeot") == "Peugeot 2008"
    assert nombre_natural("208", frozenset()) == "208"  # sin marca conocida, como lo dijo


def test_la_alfombra_no_nombra_la_fila_de_la_planilla(diciembre):
    _, textos = cotizar([{"producto": "alfombra", "modelo": "Etios"}])
    assert textos == ["La alfombra termoformada para Etios sale $387.079 por transferencia."]


def test_si_dio_el_anio_el_vehiculo_se_nombra_con_su_anio(diciembre):
    # Regla del 25/11: con su año, no con el de la fila.
    _, textos = cotizar([{"producto": "alfombra", "modelo": "Etios", "anio": 2018}])
    assert textos == ["La alfombra termoformada para Etios 2018 sale $387.079 por transferencia."]


def test_si_el_modelo_copia_el_nombre_de_la_fila_sale_como_lo_escribio_el_cliente(diciembre):
    _, textos = cotizar([{"producto": "alfombra", "modelo": "Fiat Argo - Cronos - Pulse (Todos)"}],
                        textos_cliente=["hola fundas para fiat cronos", "tenes alfombras para el cronos tambien?"])
    assert textos == ["La alfombra termoformada para Fiat Cronos sale $387.079 por transferencia."]


def test_en_el_turno_el_nombre_sale_de_los_mensajes_del_cliente(diciembre):
    alfombra = {"consultas": [{"producto": "alfombra", "modelo": "Fiat Argo - Cronos - Pulse (Todos)"}],
                "modalidad": "envio", "tipo_solicitud": "consulta"}
    a, _ = agente([llamada("buscar_precio", "pedido", alfombra), AIMessage("")])
    r = a.responder("hola, precio de alfombras para mi fiat cronos con envio a rosario")
    assert [g.texto for g in r.globos if g.tipo == "cotizacion"] == [
        "La alfombra termoformada para Fiat Cronos sale $387.079 por transferencia."]


def test_todo_junto_dice_el_total_de_la_compra_y_nombra_el_vehiculo_una_vez(diciembre):
    consultas = [{"producto": "fundas", "modelo": "Etios", "anio": 2018},
                 {"producto": "alfombra", "modelo": "Etios", "anio": 2018}, {"producto": "cubrevolante"}]
    _, textos = cotizar(consultas, tipo="combo")
    # $363.000 + $387.079 + $72.600
    assert textos == ["Por el juego completo de fundas a medida (5 plazas), la alfombra termoformada y el "
                      "cubrevolante para tu Etios 2018, el total de la compra es de $822.679 por transferencia."]


def test_todo_junto_con_dos_vehiculos_nombra_cada_uno(diciembre):
    consultas = [{"producto": "fundas", "modelo": "Ranger", "anio": 2015},
                 {"producto": "fundas", "modelo": "Hilux", "anio": 2020}]
    _, textos = cotizar(consultas, tipo="combo")
    assert textos == ["Por el juego completo de fundas a medida para tu Ranger 2015 (5 plazas) y el juego completo "
                      "de fundas a medida para tu Hilux 2020 (5 plazas), el total de la compra es de $726.000 por "
                      "transferencia."]


def test_el_guion_pide_nombrar_el_vehiculo_como_el_cliente():
    base = leer_bloques()["base"]
    assert "Nombrá el vehículo como lo nombró el cliente" in base


# --- C07: cada cotización nombra su vehículo ---------------------------------------------------

def test_cada_cotizacion_nombra_su_vehiculo_aunque_valga_lo_mismo(diciembre):
    sesion = SesionLocal(conversation_id=7)
    _, ranger = cotizar([{"producto": "fundas", "modelo": "Ranger", "anio": 2015}], sesion=sesion)
    r, todas = cotizar([{"producto": "fundas", "modelo": "Hilux", "anio": 2020}], sesion=sesion)
    assert ranger == [FUNDAS_ENVIO.format(v=" para tu Ranger 2015") + "\n\n" + PREGUNTA_ENVIO]
    assert todas == ranger + [FUNDAS_ENVIO.format(v=" para tu Hilux 2020") + "\n\n" + PREGUNTA_ENVIO]
    assert r["envio"]["estado"] == "aceptado"  # no quedó omitida por repetida


def test_desde_enero_el_texto_de_envio_tambien_nombra_el_vehiculo(monkeypatch):
    monkeypatch.setattr(promo, "ahora", lambda: PRIMERO_DE_ENERO)
    _, textos = cotizar([{"producto": "fundas", "modelo": "Ranger"}])
    assert textos == [COTIZACION_FUNDAS_ENVIO.format(importe="$363.000", vehiculo=" para tu Ranger")]


# --- C02: pidió tipo tapizado y contestó que quiere fundas ---------------------------------------

FUNDAS_CRONOS_TALLER = {"consultas": [{"producto": "fundas", "modelo": "Cronos"}], "modalidad": "caba",
                        "tipo_solicitud": "consulta"}


def _hasta_la_respuesta(respuesta, *despues):
    """Pidió fundas tipo tapizado para el Cronos, se le hizo la pregunta de retapizar y contestó."""
    a, modelo = agente([AIMessage(PREGUNTA_PASO_1BIS), AIMessage(PREGUNTA_MODALIDAD), *despues])
    a.responder("Hola! cuanto salen las fundas tipo tapizado para un cronos?")
    return a, modelo, a.responder(respuesta)


def test_si_contesta_que_quiere_fundas_son_las_tipo_tapizado_que_pidio(diciembre):
    a, modelo, r = _hasta_la_respuesta("no no, fundas, no quiero retapizar")
    assert r.detalle["fundas_tipo_tapizado"] is True
    aviso = _sistema(modelo, 1).split("- FUNDAS TIPO TAPIZADO:")[1].split("\n")[0]
    assert "tipo tapizado" in aviso and "no cotices fundas a medida" in aviso


def test_el_modelo_cotiza_fundas_y_sale_tipo_tapizado_con_su_video(diciembre):
    a, modelo, _ = _hasta_la_respuesta("no no, fundas, no quiero retapizar",
                                       llamada("buscar_precio", "pedido", FUNDAS_CRONOS_TALLER), AIMessage(""))
    r = a.responder("las coloco en el taller")
    assert r.detalle["fundas_tipo_tapizado"] is True
    assert piezas(r) == ["TT01"]  # el video de tipo tapizado, no el de fundas a medida
    assert [g.texto for g in r.globos if g.tipo == "cotizacion"] == [
        TAPIZADO_TALLER.format(v=" para tu Cronos") + "\n\n" + PREGUNTA_TALLER]
    assert not any("cada funda se realiza a medida" in g.texto.lower() for g in r.globos)


def test_si_el_modelo_pide_el_video_de_fundas_sale_el_de_tipo_tapizado(diciembre):
    video_fundas = [{"producto": "fundas", "contenido": "presentacion", "formato": "video"}]
    a, modelo, _ = _hasta_la_respuesta("las que van por encima",
                                       llamada("enviar_multimedia", "solicitudes", video_fundas), AIMessage(""))
    r = a.responder("mandame un video")
    assert piezas(r) == ["TT01"]


@pytest.mark.parametrize("respuesta", ["fundas a medida", "quiero cambiar el tapizado", "no se, cual es la diferencia?"])
def test_si_no_contesta_fundas_o_elige_las_a_medida_no_se_cambia_nada(diciembre, respuesta):
    _, _, r = _hasta_la_respuesta(respuesta)
    assert r.detalle["fundas_tipo_tapizado"] is False


def test_si_despues_pide_las_fundas_a_medida_deja_de_ser_tipo_tapizado(diciembre):
    a, modelo, _ = _hasta_la_respuesta("fundas", AIMessage(""))
    r = a.responder("y las fundas a medida cuanto salen?")
    assert r.detalle["fundas_tipo_tapizado"] is False


def test_sin_haber_pedido_tipo_tapizado_las_fundas_siguen_siendo_a_medida(diciembre):
    a, modelo = agente([AIMessage(PREGUNTA_PASO_1BIS), AIMessage(PREGUNTA_MODALIDAD)])
    a.responder("hola quiero retapizar los asientos del cronos")
    r = a.responder("no, mejor fundas")
    assert r.detalle["fundas_tipo_tapizado"] is False


# --- C03: eligió «las completas» con las dos ya cotizadas -----------------------------------------

def _con_las_dos_cotizadas(modalidad, *despues):
    las_dos = {"consultas": [{"producto": "fundas", "modelo": "Cronos"}, {"producto": "tipo tapizado", "modelo": "Cronos"}],
               "modalidad": modalidad, "tipo_solicitud": "comparacion"}
    a, modelo = agente([llamada("enviar_multimedia", "solicitudes", COMPARATIVO), AIMessage(PREGUNTA_DE_COMPARACION),
                        llamada("buscar_precio", "pedido", las_dos), AIMessage(""), *despues])
    a.responder("hola, que diferencia hay entre las fundas a medida y las tipo tapizado?")
    donde = "con envio a cordoba" if modalidad == "envio" else "para colocar en el taller"
    r = a.responder(f"para un cronos {donde}, cuanto salen las dos?")
    assert any(g.tipo == "cotizacion" for g in r.globos)
    return a, modelo


@pytest.mark.parametrize("modalidad, pregunta", [("envio", PREGUNTA_ENVIO), ("caba", PREGUNTA_TALLER)])
def test_si_elige_las_completas_ya_cotizadas_va_la_pregunta_de_la_cotizacion(diciembre, modalidad, pregunta):
    a, modelo = _con_las_dos_cotizadas(modalidad)
    llamadas = len(modelo.entradas)
    r = a.responder("me gustan mas las completas")
    assert r.error is None and len(modelo.entradas) == llamadas, "no pasa por el modelo"
    assert [(g.tipo, g.texto) for g in r.globos] == [("texto", pregunta)]
    assert r.detalle["respuesta_a_la_promo"] == "repreguntar"
    assert a.memoria[-1] == ("ai", pregunta)


def test_despues_si_elige_como_pagar_pasa_a_candela(diciembre):
    a, _ = _con_las_dos_cotizadas("envio")
    a.responder("me gustan mas las completas")
    r = a.responder("en 3 cuotas")
    assert r.detalle["respuesta_a_la_promo"] == "pagar" and "humano" in a.sesion.etiquetas


def test_si_ademas_pregunta_algo_lo_contesta_el_modelo(diciembre):
    a, modelo = _con_las_dos_cotizadas("envio", AIMessage("La confección lleva 7 días hábiles desde la seña"))
    llamadas = len(modelo.entradas)
    r = a.responder("me gustan mas las completas, cuanto tardan?")
    assert len(modelo.entradas) == llamadas + 1 and "respuesta_a_la_promo" not in r.detalle


def test_sin_la_pregunta_de_la_promo_sigue_el_camino_de_siempre(monkeypatch):
    monkeypatch.setattr(promo, "ahora", lambda: PRIMERO_DE_ENERO)
    a, modelo = _con_las_dos_cotizadas("envio", AIMessage(""))
    llamadas = len(modelo.entradas)
    r = a.responder("me gustan mas las completas")
    assert len(modelo.entradas) == llamadas + 1 and "respuesta_a_la_promo" not in r.detalle
