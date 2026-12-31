"""Promo de diciembre de 2026 (pedido de Mateo del 1/12). No sale a internet ni gasta tokens.

La planilla de prueba copia la forma de la de diciembre: el juego completo trae EFECTIVO,
TRANSFERENCIA y CREDITO (el total en 3 cuotas). Los importes son los de esa planilla, para que
salgan tal cual los textos de Mateo ($330.000, $363.000, $142.451, $490.000 y $211.468). El
$539.000 de su texto de tipo tapizado con envío sale $539.242, que es lo que dice la planilla.
"""

from __future__ import annotations

import copy
import datetime as dt
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from agente.f7.precios import herramienta, planilla, promo  # noqa: E402
from agente.f7.precios.motor import (  # noqa: E402
    COTIZACION_FUNDAS_ENVIO,
    cotizar,
    cuota_de_diciembre,
    leer_hoja,
    normalizar_entrada,
)
from agente.f7.prompt import ensamblar_prompt, leer_bloques  # noqa: E402
from agente.f7.turno import AgenteF7  # noqa: E402
from langchain_core.messages import AIMessage  # noqa: E402
from test_f7_precios import contexto, globos, pedido, sin_importes  # noqa: E402
from test_f7_turno import ModeloFalso, llamada  # noqa: E402

EN_DICIEMBRE = dt.datetime(2026, 12, 15, 11, tzinfo=promo.ARGENTINA)
# 31/12 (Mateo): los dueños la extendieron un día. Antes terminaba el 31/12 a la medianoche.
ANIO_NUEVO = dt.datetime(2027, 1, 1, 0, 0, tzinfo=promo.ARGENTINA)
ULTIMO_SEGUNDO = dt.datetime(2027, 1, 1, 23, 59, 59, tzinfo=promo.ARGENTINA)
DOS_DE_ENERO = dt.datetime(2027, 1, 2, 0, 0, tzinfo=promo.ARGENTINA)

_ENC = ["Marca y Modelo de vehículo", "Juego completo (5 plazas)", "", "", "2 ASIENTOS INDIVIDUALES", ""]
_MEDIOS = ["", "EFECTIVO", "TRANSFERENCIA", "CREDITO", "EFECTIVO", "TRANF"]
PLANILLA_DICIEMBRE = [
    {"title": "Fundas a medida", "sheetId": 877828453, "values": [
        ["VOLKSWAGEN"], _ENC, _MEDIOS,
        ["GOL TREND", 330000, 363000, 427351, 260000, 336622],
        ["TOYOTA"], _ENC, _MEDIOS,
        ["HILUX", 390000, 429193, 504933, 260000, 336622],
        ["FIAT"], _ENC, _MEDIOS,
        ["CRONOS", 330000, 363000, 427351, 260000, 336622]]},
    {"title": "TIPO TAPIZADO", "sheetId": 613213257, "values": [
        ["FUNDAS TIPO TAPIZADO - NUEVO SISTEMA"], ["FIAT"], _ENC,
        ["", "EFECTIVO", "TRANSFER", "CREDITO", "EFECTIVO", "TRANF"],
        ["Cronos  ", 490000, 539242, 634403, 370000, 479039]]},
    {"title": "Termoformadas", "sheetId": 0, "values": [
        ["Marca", "Vehículo/Modelo", "EFECTIVO", "TRANSFERENCIA"],
        ["Volkswagen", "Volkswagen Gol Trend", 30000, 33000]]},
]

# Los textos de Mateo del 1/12, copiados de su mensaje, con los importes de la planilla.
PREGUNTA_TALLER = ("Quisieras visitarnos para conocer la calidad del trabajo que realizamos o preferís encargarlo "
                   "por transferencia?")
PREGUNTA_ENVIO = "Quisieras aprovechar el valor en transferencia o en 3 cuotas?"
FUNDAS_TALLER = (
    "El juego completo de fundas en cuero automotor y a medida tiene un valor de $330.000 encargando tu trabajo "
    "con una seña en transferencia y el restante en su colocación EN EFECTIVO (abonas en dos partes)\n\n"
    "VALOR PROMOCIONAL HASTA EL 1 de ENERO\n\n"
    "También podes abonar en 3 cuotas de $142.451 cada una los dias miércoles , viernes y sábado")
TAPIZADO_TALLER = (
    "El juego de fundas tipo tapizado a medida y en cuero automotor COMPLETO tiene un valor de $490.000 en el "
    "modelo que elijas\n\n"
    "Encargando tus fundas con una seña en transferencia y abonando el restante en su colocación EN EFECTIVO "
    "(se abona en dos partes)\n\n"
    "VALOR PROMOCIONAL HASTA EL 1 de ENERO\n\n"
    "También podes abonar en 3 cuotas de $211.468 cada una los dias miércoles viernes y sábado")
FUNDAS_ENVIO = (
    "El juego completo de fundas en cuero automotor y a medida tiene un valor de $363.000 en el diseño y color "
    "que elijas.\n\n"
    "Abonando EN TRANSFERENCIA con una seña en el encargo y el restante previo a su envio.(abonas en dos partes)\n\n"
    "También podes abonar en 3 cuotas por un valor de $142.451 cada una los días miércoles, viernes y sábado\n\n"
    "VALOR PROMOCIONAL HASTA EL 1 de ENERO")
TAPIZADO_ENVIO = (
    "El juego completo de fundas TIPO TAPIZADO en cuero automotor tiene un valor de $539.242 en el diseño y color "
    "que elijas.\n\n"
    "Abonando EN TRANSFERENCIA con una seña en el encargo y el restante previo a su envio.(abonas en dos partes)\n\n"
    "También podes abonar en 3 cuotas de $211.468 cada una los dias miércoles viernes y sábado\n\n"
    "VALOR PROMOCIONAL HASTA EL 1 de ENERO")


def para(texto: str, vehiculo: str) -> str:
    """El texto de Mateo con el vehículo después del importe (8/12, campaña del 6/12: C07)."""
    importe = texto.split("tiene un valor de ", 1)[1].split(" ", 1)[0]
    return texto.replace(importe, f"{importe} para tu {vehiculo}", 1)


@pytest.fixture
def diciembre(monkeypatch):
    monkeypatch.setattr(promo, "ahora", lambda: EN_DICIEMBRE)


def lector(titulos):
    return [copy.deepcopy(h) for h in PLANILLA_DICIEMBRE if h["title"] in titulos]


def cotizacion(consultas, modalidad, metodo=None, tipo="consulta"):
    """buscar_precio sobre la planilla de diciembre, como en producción (la fecha la pone el reloj)."""
    ctx = contexto(modalidad=modalidad)
    return herramienta.ejecutar(pedido(consultas, tipo=tipo, metodo=metodo), ctx, leer_hojas=lector), ctx


def motor(consultas, modalidad, tipo="consulta", metodo=None, promo_activa=True):
    """El motor solo, con la promo prendida o apagada."""
    n = normalizar_entrada({**pedido(consultas, tipo=tipo, metodo=metodo), "modalidad": modalidad})
    assert n["ok"], n["errores"]
    return cotizar(n["entrada"], lector(n["hojas"]), None, promo=promo_activa)


# --- Cuándo rige ------------------------------------------------------------------------------

@pytest.mark.parametrize("momento, rige", [(EN_DICIEMBRE, True), (ANIO_NUEVO, True), (ULTIMO_SEGUNDO, True),
                                           (DOS_DE_ENERO, False)])
def test_la_promo_rige_hasta_el_1_de_enero_inclusive_en_hora_argentina(monkeypatch, momento, rige):
    monkeypatch.setattr(promo, "ahora", lambda: momento)
    assert promo.vigente() is rige
    assert planilla.planilla_vigente() == (promo.SHEET_ID if rige else planilla.SHEET_ID)


def test_la_planilla_se_baja_de_la_que_rige(monkeypatch):
    pedidas = []
    monkeypatch.setattr(planilla, "bajar_xlsx", lambda sheet_id: pedidas.append(sheet_id) or b"")
    monkeypatch.setattr(planilla, "hojas_desde_xlsx", lambda contenido, titulos: [])
    for momento in (EN_DICIEMBRE, DOS_DE_ENERO):
        monkeypatch.setattr(promo, "ahora", lambda m=momento: m)
        planilla.leer_hojas(["Fundas a medida"])
    assert pedidas == [promo.SHEET_ID, planilla.SHEET_ID]
    assert planilla.url_xlsx(promo.SHEET_ID) == (
        "https://docs.google.com/spreadsheets/d/1Dt6udq6u6O3mt4A7yj1CvkqYvcQkusWlqCn7P2Vn8gY/export?format=xlsx")


# --- La columna CREDITO -------------------------------------------------------------------------

def test_la_columna_credito_se_lee_con_su_grupo():
    filas = leer_hoja(copy.deepcopy(PLANILLA_DICIEMBRE[0]))
    gol = next(f for f in filas if f["modelo"] == "GOL TREND")
    assert gol["grupos"]["5 plazas"]["precios"] == {"efectivo": 330000, "transferencia": 363000, "credito": 427351}
    assert gol["grupos"]["2 plazas"]["precios"] == {"efectivo": 260000, "transferencia": 336622}


def test_las_cuotas_son_la_columna_credito_y_sin_ella_la_transferencia():
    res = motor([{"producto": "fundas", "modelo": "Gol Trend"}], "caba", promo_activa=False)
    assert res["items"][0]["precios"] == {"efectivo": 330000, "transferencia": 363000, "cuotas": 427351}
    res = motor([{"producto": "fundas", "modelo": "Gol Trend", "configuracion": "2 plazas"}], "caba",
                promo_activa=False)
    assert res["items"][0]["precios"] == {"efectivo": 260000, "transferencia": 336622, "cuotas": 336622}


@pytest.mark.parametrize("total, cuota", [(427351, 142451), (634403, 211468), (504933, 168311), (300000.5, 100001)])
def test_la_cuota_es_el_total_en_cuotas_dividido_3_y_para_arriba(total, cuota):
    assert cuota_de_diciembre({"precios": {"cuotas": total}}) == cuota


# --- Los textos de Mateo --------------------------------------------------------------------

# 31/12 (Mateo): la pregunta va en un mensaje aparte. Antes iba al final del mismo.
@pytest.mark.parametrize("producto, modelo, modalidad, texto, pregunta", [
    ("fundas", "Gol Trend", "caba", FUNDAS_TALLER, PREGUNTA_TALLER),
    ("tipo tapizado", "Cronos", "caba", TAPIZADO_TALLER, PREGUNTA_TALLER),
    ("fundas", "Gol Trend", "envio", FUNDAS_ENVIO, PREGUNTA_ENVIO),
    ("tipo tapizado", "Cronos", "envio", TAPIZADO_ENVIO, PREGUNTA_ENVIO),
])
def test_en_diciembre_el_juego_completo_sale_con_el_texto_de_mateo(diciembre, producto, modelo, modalidad, texto,
                                                                   pregunta):
    r, ctx = cotizacion([{"producto": producto, "modelo": modelo}], modalidad)
    assert globos(ctx) == [("cotizacion", para(texto, modelo)), ("cotizacion", pregunta)]
    assert r["estado"] == "cotizado" and r["cotizacion_enviada"] is True and r["continuacion_obligatoria"] == ""
    assert r["pregunta_comercial_incluida"] is True
    assert sin_importes(r)


@pytest.mark.parametrize("modalidad, metodo, texto, pregunta", [
    ("caba", "transferencia", FUNDAS_TALLER, PREGUNTA_TALLER),
    ("caba", "efectivo", FUNDAS_TALLER, PREGUNTA_TALLER),
    ("caba", "cuotas", FUNDAS_TALLER, PREGUNTA_TALLER),
    ("envio", "cuotas", FUNDAS_ENVIO, PREGUNTA_ENVIO),
])
def test_el_texto_de_diciembre_ya_dice_como_se_paga_con_cualquier_medio(diciembre, modalidad, metodo, texto, pregunta):
    r, ctx = cotizacion([{"producto": "fundas", "modelo": "Gol Trend"}], modalidad, metodo=metodo)
    assert globos(ctx) == [("cotizacion", para(texto, "Gol Trend")), ("cotizacion", pregunta)]


def test_efectivo_con_envio_sigue_siendo_solo_para_el_taller(diciembre):
    r, ctx = cotizacion([{"producto": "fundas", "modelo": "Gol Trend"}], "envio", metodo="efectivo")
    assert globos(ctx) == []
    assert r["estado"] == "metodo_no_disponible"


def test_dos_vehiculos_el_primero_completo_el_otro_aparte_y_la_pregunta_al_final(diciembre):
    r, ctx = cotizacion([{"producto": "fundas", "modelo": "Hilux"}, {"producto": "fundas", "modelo": "Gol Trend"}],
                        "envio")
    hilux = FUNDAS_ENVIO.replace("$363.000", "$429.193 para tu Hilux").replace("$142.451", "$168.311")
    assert globos(ctx) == [("cotizacion", hilux),
                           ("cotizacion", "Para tu Gol Trend tiene un valor de $363.000"),
                           ("cotizacion", PREGUNTA_ENVIO)]
    assert r["pregunta_comercial_incluida"] is True


def test_dos_vehiculos_en_el_taller_el_otro_con_el_valor_en_efectivo(diciembre):
    r, ctx = cotizacion([{"producto": "fundas", "modelo": "Hilux"}, {"producto": "fundas", "modelo": "Gol Trend"}],
                        "caba")
    hilux = FUNDAS_TALLER.replace("$330.000", "$390.000 para tu Hilux").replace("$142.451", "$168.311")
    assert globos(ctx) == [("cotizacion", hilux),
                           ("cotizacion", "Para tu Gol Trend tiene un valor de $330.000"),
                           ("cotizacion", PREGUNTA_TALLER)]


def test_la_comparacion_lleva_los_dos_textos_y_una_sola_pregunta():
    res = motor([{"producto": "fundas", "modelo": "Cronos"}, {"producto": "tipo tapizado", "modelo": "Cronos"}],
                "caba", tipo="comparacion")
    assert res["mensajes_cotizacion"] == [para(FUNDAS_TALLER, "Cronos"), para(TAPIZADO_TALLER, "Cronos"),
                                          PREGUNTA_TALLER]


def test_otro_producto_va_en_su_mensaje_despues_del_texto_de_diciembre():
    res = motor([{"producto": "fundas", "modelo": "Gol Trend"}, {"producto": "alfombra", "modelo": "Gol Trend"}],
                "envio")
    fundas, alfombra, pregunta = res["mensajes_cotizacion"]
    assert fundas == para(FUNDAS_ENVIO, "Gol Trend") and pregunta == PREGUNTA_ENVIO
    assert "alfombra" in alfombra and "VALOR PROMOCIONAL" not in alfombra and "?" not in alfombra


def test_un_combo_de_un_solo_juego_tambien_lleva_el_texto_de_diciembre():
    res = motor([{"producto": "fundas", "modelo": "Gol Trend"}], "envio", tipo="combo")
    assert res["mensajes_cotizacion"] == [para(FUNDAS_ENVIO, "Gol Trend"), PREGUNTA_ENVIO]


@pytest.mark.parametrize("consultas, modalidad", [
    ([{"producto": "fundas", "modelo": "Gol Trend", "configuracion": "2 plazas"}], "caba"),
    ([{"producto": "fundas", "modelo": "Gol Trend", "cantidad": 2}], "envio"),
    ([{"producto": "alfombra", "modelo": "Gol Trend"}], "envio"),
])
def test_lo_que_no_es_un_juego_completo_sale_como_siempre(consultas, modalidad):
    con, sin = motor(consultas, modalidad), motor(consultas, modalidad, promo_activa=False)
    assert con["mensajes_cotizacion"] == sin["mensajes_cotizacion"] and con["mensajes_cotizacion"]
    assert "VALOR PROMOCIONAL" not in con["mensaje_cotizacion"]
    # 29/12 (Mateo): las fundas para el taller cierran siempre con la pregunta del taller, con promo o sin ella.
    assert con["pregunta_comercial_incluida"] is (modalidad == "caba")


def test_el_1_de_enero_sigue_el_valor_promocional_con_su_pregunta(monkeypatch):
    # Pedido de Mateo del 31/12: «que los valores promocionales son hasta el 1 de enero».
    monkeypatch.setattr(promo, "ahora", lambda: ULTIMO_SEGUNDO)
    r, ctx = cotizacion([{"producto": "tipo tapizado", "modelo": "Cronos"}], "envio")
    assert globos(ctx) == [("cotizacion", para(TAPIZADO_ENVIO, "Cronos")), ("cotizacion", PREGUNTA_ENVIO)]


def test_ningun_texto_de_la_promo_nombra_el_31_de_diciembre():
    textos = (promo.FUNDAS_TALLER, promo.TAPIZADO_TALLER, promo.FUNDAS_ENVIO, promo.TAPIZADO_ENVIO)
    assert all(t.count("VALOR PROMOCIONAL HASTA EL 1 de ENERO") == 1 for t in textos)
    # Tampoco lo que lee el modelo: si le preguntan hasta cuándo es, tiene que decir la fecha nueva.
    assert "hasta el 1 de enero inclusive" in promo.AVISO_PROMPT
    assert not any("diciembre" in t.lower() or "31" in t for t in (*textos, promo.AVISO_PROMPT))


def test_desde_el_2_de_enero_vuelve_el_texto_de_siempre(monkeypatch):
    monkeypatch.setattr(promo, "ahora", lambda: DOS_DE_ENERO)
    r, ctx = cotizacion([{"producto": "fundas", "modelo": "Gol Trend"}], "envio")
    assert globos(ctx) == [("cotizacion", COTIZACION_FUNDAS_ENVIO.format(importe="$363.000",
                                                                         vehiculo=" para tu Gol Trend"))]
    assert r["pregunta_comercial_incluida"] is False


# --- El prompt del turno ----------------------------------------------------------------------

def test_el_prompt_avisa_la_promo_y_su_planilla_solo_mientras_rige(monkeypatch):
    bloques, entrada = leer_bloques(), {"texto": "cuanto salen las fundas?", "modalidad_confirmada": "envio"}
    monkeypatch.setattr(promo, "ahora", lambda: EN_DICIEMBRE)
    p = ensamblar_prompt(entrada, bloques, "2026-12-15T11:00:00.000-03:00", {})["prompt_ensamblado"]
    assert promo.AVISO_PROMPT in p and promo.SHEET_ID in p and planilla.SHEET_ID not in p
    assert PREGUNTA_TALLER in p and PREGUNTA_ENVIO in p
    monkeypatch.setattr(promo, "ahora", lambda: DOS_DE_ENERO)
    p = ensamblar_prompt(entrada, bloques, "2027-01-02T00:00:00.000-03:00", {})["prompt_ensamblado"]
    assert "PROMO VIGENTE" not in p and "promocional" not in p.lower()
    assert promo.SHEET_ID not in p and planilla.SHEET_ID in p


# --- La respuesta a la pregunta de la cotización (decisión de Mateo del 1/12) ------------------

def _fila(modalidad, con_pregunta=True):
    return {"pedido": {"modalidad": modalidad}, "resultado": {"pregunta_comercial_incluida": con_pregunta}}


@pytest.mark.parametrize("texto", [
    "En 3 cuotas", "en cuotas", "Dale, por transferencia", "Transferencia", "por transf", "con tarjeta de crédito",
    "Prefiero encargarlo por transferencia", "Si, quiero aprovechar el valor en transferencia", "quiero encargarlas",
    "Bueno, las compro", "como hago para señar?", "No, prefiero en cuotas",
])
def test_elegir_como_pagar_o_encargar_es_pagar(texto):
    assert promo.respuesta_a_la_pregunta(texto, _fila("envio")) == "pagar"
    assert promo.respuesta_a_la_pregunta(texto, _fila("caba")) == "pagar"


@pytest.mark.parametrize("texto", [
    "Me gustaría ir a verlos", "quiero ir al taller a conocer", "Si, visitarlos", "me acerco a verlas",
    "Quisiera pasar por el taller",
])
def test_querer_visitar_el_taller_es_visitar(texto):
    assert promo.respuesta_a_la_pregunta(texto, _fila("caba")) == "visitar"
    assert promo.respuesta_a_la_pregunta(texto, _fila("envio")) is None  # con envío no se preguntó eso


@pytest.mark.parametrize("texto", [
    "Cuánto sale en cuotas?", "y cuál es el valor en transferencia?", "tiene descuento por transferencia?",
    "Puedo ir el sábado?", "voy mañana a las 10", "no puedo ir", "no, por ahora no lo voy a encargar",
    "dale", "sí", "gracias", "y la garantía?", "en efectivo", "",
])
def test_lo_que_no_es_una_eleccion_sigue_el_camino_de_siempre(texto):
    assert promo.respuesta_a_la_pregunta(texto, _fila("caba")) is None


def test_sin_la_pregunta_de_la_promo_no_hay_respuesta_que_resolver():
    assert promo.respuesta_a_la_pregunta("En 3 cuotas", _fila("envio", con_pregunta=False)) is None
    assert promo.respuesta_a_la_pregunta("En 3 cuotas", None) is None


def _agente_cotizado(modalidad, primer_mensaje, siguientes=()):
    """Un agente que ya mandó la cotización de diciembre de fundas para el Gol Trend."""
    pedido_gol = {"consultas": [{"producto": "fundas", "modelo": "Gol Trend"}], "modalidad": modalidad,
                  "tipo_solicitud": "consulta"}
    modelo = ModeloFalso([llamada("buscar_precio", "pedido", pedido_gol), AIMessage(""), *siguientes])
    a = AgenteF7(modelo, leer_hojas=lector)
    r = a.responder(primer_mensaje)
    assert r.error is None and "cotizacion" not in [g.tipo for g in r.globos]
    # 29/12 (recorrido de fundas de Mateo): antes de cotizar se le muestran las opciones para su vehículo.
    # Pide el valor de las fundas a medida y la cotización sale sin pasar por el modelo.
    r = a.responder("el valor de las fundas a medida")
    assert r.error is None
    cotizaciones = [g.texto for g in r.globos if g.tipo == "cotizacion"]
    assert len(cotizaciones) == 2 and cotizaciones[1] == (PREGUNTA_TALLER if modalidad == "caba" else PREGUNTA_ENVIO)
    return a, modelo


@pytest.mark.parametrize("respuesta", ["En 3 cuotas", "Dale, por transferencia"])
def test_si_elige_como_pagar_pasa_a_candela_sin_volver_a_cotizar(diciembre, respuesta):
    a, modelo = _agente_cotizado("envio", "Hola, fundas para un Gol Trend con envío a Córdoba")
    llamadas = len(modelo.entradas)
    r = a.responder(respuesta)
    assert r.error is None
    assert len(modelo.entradas) == llamadas, "no pasa por el modelo"
    assert "cotizacion" not in [g.tipo for g in r.globos]
    assert r.detalle["respuesta_a_la_promo"] == "pagar"
    assert r.detalle["derivacion_por_promo"]["motivo"] == "avance_compra"
    assert r.detalle["derivacion_por_promo"]["resultado"]["estado"] == "derivado"
    assert "humano" in a.sesion.etiquetas


def test_si_en_el_taller_quiere_ir_a_verlos_salen_direccion_horario_y_link(diciembre):
    a, modelo = _agente_cotizado("caba", "Hola, fundas para el Gol Trend, las coloco en el taller")
    llamadas = len(modelo.entradas)
    r = a.responder("Me gustaría ir a verlos")
    assert r.error is None and len(modelo.entradas) == llamadas
    # Sin el punto final, como sale siempre que preguntan la dirección (partir_respuesta_f7).
    assert [(g.tipo, g.texto) for g in r.globos] == [
        ("texto", "📍La dirección es Av. Olivera 1265 , CABA"),
        ("texto", "Te esperamos de lunes a viernes de 9 a 18 hs y sábado de 9 a 14 hs"),
        ("texto", "Nuestra ubicación exacta la podes ver ingresando a este link "
                  "https://maps.app.goo.gl/Nsyib1THu4WCN2L8A?g_st=ipc"),
    ]
    assert "humano" not in a.sesion.etiquetas
    assert a.memoria[-2][0] == "human" and "Olivera" in a.memoria[-1][1]


def test_en_produccion_elegir_como_pagar_pasa_a_candela_en_chatwoot(diciembre, tmp_path):
    from agente.f7.derivacion import motor as motor_derivacion
    from agente.f7.estado import AlmacenEnMemoria
    from agente.f7.multimedia.seleccion import cargar_catalogo
    from agente.f7.produccion import AtencionF7
    from test_f7_produccion import CanalDeMentira

    for pieza in cargar_catalogo()["assets"]:  # un archivo de mentira por pieza, como en test_f7_produccion
        (tmp_path / pieza["nombre_archivo"]).write_bytes(pieza["id"].encode())
    pedido_gol = {"consultas": [{"producto": "fundas", "modelo": "Gol Trend"}], "tipo_solicitud": "consulta"}
    modelo = ModeloFalso([llamada("buscar_precio", "pedido", pedido_gol), AIMessage("")])
    canal = CanalDeMentira()
    servicio = AtencionF7(canal, AlmacenEnMemoria(), modelo=modelo, leer_hojas=lector, carpeta_media=tmp_path,
                          pausa=0.0, dormir=lambda s: None)
    servicio.atender("27", "Hola, fundas para un Gol Trend con envío a Córdoba")
    # 29/12: primero ve las fundas que se le pueden ofrecer; cuando pide el valor sale la cotización.
    assert canal.mandado()[-1] == ("texto", "Quisieras elegir el diseño y color o simplemente saber su valor ?")
    servicio.atender("27", "el valor")
    # 31/12 (Mateo): por WhatsApp llegan dos mensajes, la cotización y enseguida la pregunta.
    assert canal.mandado()[-2:] == [("texto", para(FUNDAS_ENVIO, "Gol Trend")), ("texto", PREGUNTA_ENVIO)]

    servicio.atender("27", "En 3 cuotas")

    assert canal.mandado()[-1] == ("texto", motor_derivacion.ACK)
    assert canal.etiquetas_de["27"] == ["humano"] and canal.asignado["27"] == 3
    assert len(modelo.entradas) == 2, "la respuesta no pasa por el modelo"


def test_pedir_dia_para_ir_sigue_pasando_por_el_modelo(diciembre):
    a, modelo = _agente_cotizado("caba", "Hola, fundas para el Gol Trend, las coloco en el taller",
                                 siguientes=[AIMessage("Te lo confirma Candela")])
    llamadas = len(modelo.entradas)
    r = a.responder("Puedo ir el sábado?")
    assert len(modelo.entradas) == llamadas + 1
    assert "respuesta_a_la_promo" not in r.detalle
