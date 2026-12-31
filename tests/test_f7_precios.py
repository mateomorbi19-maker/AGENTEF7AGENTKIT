"""Pruebas de buscar_precio de F7. No salen a internet ni gastan tokens.

La planilla es una inventada, chiquita y con importes inventados, con la misma
forma que la oficial. Los textos esperados salen de correr el motor original
de n8n (motor.mjs y salida-agente.mjs) sobre esta misma planilla.
"""

from __future__ import annotations

import copy
import datetime as dt
import io
import re
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from agente.f7.local import ContextoTurno, SesionLocal  # noqa: E402
from agente.f7.precios import herramienta, planilla  # noqa: E402
from agente.f7.precios.descripcion import (  # noqa: E402
    DESCRIPCION_BUSCAR_PRECIO,
    DESCRIPCION_PEDIDO_BUSCAR_PRECIO,
)
from agente.f7.precios.motor import cotizar, dinero, js_numero, normalizar_entrada  # noqa: E402
from agente.f7.precios.salida_agente import ERROR_ENVIO, INSTRUCCIONES  # noqa: E402

CIERRE = "Quisieras aprovechar el valor en transferencia o en 3 cuotas sin interes?"
# Pedido de Mateo del 29/12: toda cotización de fundas a medida o de tipo tapizado para colocar en el
# taller cierra con esta pregunta (también fuera de la promo de diciembre). Con envío, no.
PREGUNTA_TALLER = ("Quisieras visitarnos para conocer la calidad del trabajo que realizamos o preferís encargarlo "
                   "por transferencia?")


def en_el_taller(texto):
    """Lo que recibe el cliente por unas fundas para el taller: la cotización y, en otro mensaje, la pregunta.

    31/12 (Mateo): antes era un solo mensaje, con la pregunta al final.
    """
    return [texto, PREGUNTA_TALLER]


# Desde el 16/11 (textos de Mateo): si se confundió o no es un vehículo, que lo repita;
# si es un vehículo que no está en la lista, que pase por el taller.
CONFUSION = "Creo que tuviste una confusion, repetime tu modelo de vehiculo asi veo si contamos con las medidas"
SIN_MEDIDAS = ("No contamos con las medidas de tu vehiculo, te invito a pasar por nuestro taller en CABA para "
               "tomarlas y asi poder confeccionar las fundas")
# Pedido de Mateo del 24/11: lo que se le agregó a la descripción del argumento de buscar_precio.
AVISO_VARIOS_VEHICULOS = (" Si pide el mismo producto para varios vehículos, va un elemento por vehículo en la misma "
                          "llamada.")

# Importes inventados. La forma copia la de la planilla oficial.
PLANILLA = [
    {"title": "Fundas a medida", "sheetId": 877828453, "values": [
        ["RENAULT"],
        ["Marca y Modelo de vehículo", "Juego completo (5 plazas)", "", "2 ASIENTOS INDIVIDUALES", ""],
        ["", "EFECTIVO", "TRANF", "EFECTIVO", "TRANF"],
        ["CLIO", 140000, 150000, 80000, 90000],
        ["DUSTER", 160000, 170000, 90000, 95000],
        ["DUSTER 2017+", 165000, 175000, 92000, 97000],
        ["FORD"],
        ["RANGER", 200000, 210000, 110000, 120000.5]]},
    {"title": "TIPO TAPIZADO", "sheetId": 613213257, "values": [
        ["Marca y Modelo de vehículo", "Juego completo (5 plazas)", "", "2 ASIENTOS INDIVIDUALES", ""],
        ["", "EFECTIVO", "TRANF", "EFECTIVO", "TRANF"],
        ["CLIO", 120000, 130000, 70000, 75000]]},
    {"title": "TAPICERIA", "sheetId": 972378170, "values": [
        ["TOYOTA"],
        ["Marca y Modelo de vehículo", "Juego completo (5 plazas)", "", "2 ASIENTOS INDIVIDUALES", ""],
        ["", "EFECTIVO", "TRANF", "EFECTIVO", "TRANF"],
        ["ETIOS", 300000, 330000, 160000, 175000]]},
    {"title": "Termoformadas", "sheetId": 0, "values": [
        ["Marca", "Vehículo/Modelo", "EFECTIVO", "TRANSFERENCIA"],
        ["Ford", "Ford Ranger 2016 - 2022", 50000, 55000],
        ["Ford", "Ford Ranger 2023+", 60000, 65000],
        ["Renault", "Renault Clio", 30000, 33000]]},
    {"title": "ESPUMAS", "sheetId": 1953604758, "values": [
        ["RECAMBIO DE GOMA ESPUMA"],
        ["Vehiculos", "RESPALDO", "", "ASIENTO"],
        ["", "EFECTIVO", "TRANSFERENCIA", "EFECTIVO", "TRANSFERENCIA"],
        ["CLIO S R", 10000, 11000, 12000, 13000]]},
    {"title": "Otros", "sheetId": 59879218, "values": [
        ["OTROS ACCESORIOS"],
        ["Producto/servicio", "Valor EFECTIVO", "TRANSFERENCIA + 21%", "POSNET o CUOTAS 21% + 9%"],
        [],
        ["CUBRE VOLANTE", 20000, 22000, 25000],
        ["TAPIZADO DE TECHO", 90000, 99000, 110000]]},
]


class LectorFalso:
    """Hace de la planilla: devuelve las hojas pedidas y anota cada lectura."""

    def __init__(self, falla: Exception | None = None):
        self.pedidas: list[list[str]] = []
        self.falla = falla

    def __call__(self, titulos):
        self.pedidas.append(list(titulos))
        if self.falla:
            raise self.falla
        return [copy.deepcopy(h) for h in PLANILLA if h["title"] in titulos]


def pedido(consultas, tipo="consulta", metodo=None, **extra):
    p = {"consultas": consultas, "tipo_solicitud": tipo, **extra}
    if metodo:
        p["metodo_pago"] = metodo
    return p


def contexto(sesion=None, modalidad="caba", ultimo=None):
    sesion = sesion or SesionLocal(conversation_id=7)
    if ultimo is None:
        ultimo = sesion.nuevo_message_id()
    return ContextoTurno(sesion=sesion, ultimo_message_id=ultimo, modalidad_confirmada=modalidad)


def correr(p, ctx=None, lector=None, **kw):
    ctx = ctx or contexto(**kw)
    lector = lector or LectorFalso()
    return herramienta.ejecutar(p, ctx, leer_hojas=lector), ctx, lector


def cotizacion_local(p, modalidad="caba"):
    """El motor solo, sin herramienta: lo que en n8n sale de «Resolver cotizacion»."""
    n = normalizar_entrada({**p, "modalidad": modalidad})
    assert n["ok"], n["errores"]
    hojas = [h for h in PLANILLA if h["title"] in n["hojas"]]
    return cotizar(n["entrada"], hojas, "2026-11-15T00:00:00.000Z")


# --- Contrato -------------------------------------------------------------

def test_contrato_de_la_herramienta():
    assert herramienta.NOMBRE == "buscar_precio"
    assert herramienta.ARGUMENTO == "pedido"
    assert herramienta.DESCRIPCION is DESCRIPCION_BUSCAR_PRECIO
    assert herramienta.DESCRIPCION_ARGUMENTO is DESCRIPCION_PEDIDO_BUSCAR_PRECIO
    # La descripción de buscar_precio cambió el 16/11 (sin pregunta final, pedido
    # de Mateo). La del argumento sigue igual a la de n8n.
    # 4530 de n8n más la aclaración del 20/11: un techo no es tapicería de butacas.
    # Pedido de Mateo del 24/11: se suma el aviso de que varios vehículos van en la misma llamada
    # (antes esta prueba fijaba 4530 + 136).
    assert len(DESCRIPCION_PEDIDO_BUSCAR_PRECIO) == 4530 + 136 + len(AVISO_VARIOS_VEHICULOS)
    assert CIERRE not in DESCRIPCION_BUSCAR_PRECIO


# --- Envío de la cotización (camino feliz) ----------------------------------

def test_cotiza_por_transferencia_y_manda_la_cotizacion_y_su_pregunta():
    r, ctx, lector = correr(pedido([{"producto": "fundas", "modelo": "Clio"}]))
    assert lector.pedidas == [["Fundas a medida"]]
    globo, pregunta = ctx.sesion.salientes
    assert globo.tipo == pregunta.tipo == "cotizacion"
    assert [globo.texto, pregunta.texto] == en_el_taller(
        "El juego completo de fundas a medida para Clio (5 plazas) sale $150.000 por transferencia.")
    assert r["estado"] == "cotizado"
    assert r["envio"] == {"estado": "aceptado", "motivo": None, "chatwoot_message_id": globo.chatwoot_message_id,
                          "registro_confirmado": True}
    assert r["cotizacion_enviada"] is True
    assert r["continuacion_obligatoria"] == ""
    assert r["pregunta_comercial_incluida"] is True  # 29/12: es para el taller, lleva la pregunta de cierre
    assert r["metodo_pago"] == "transferencia"
    assert r["items"] == [{"producto": "fundas", "modelo": "CLIO", "estado": "cotizado", "cantidad": 1,
                           "configuracion": "Juego completo (5 plazas)",
                           "medios_disponibles": ["efectivo", "transferencia", "cuotas"]}]
    assert r["instrucciones"] == INSTRUCCIONES
    assert list(r) == ["estado", "items", "envio", "consultado_en", "metodo_pago", "pregunta_comercial_incluida",
                       "cotizacion_enviada", "continuacion_obligatoria", "instrucciones"]
    # Al modelo no le llega ningún importe.
    assert "150" not in str(r)
    fila = ctx.sesion.registro("precios")[ctx.solicitud_id("precios-v1")]
    assert fila["estado"] == "aceptado" and fila["chatwoot_message_id"] == globo.chatwoot_message_id


@pytest.mark.parametrize("p, modalidad, mensajes", [
    (pedido([{"producto": "fundas", "modelo": "Clio"}], metodo="efectivo"), "caba",
     en_el_taller("El juego completo de fundas a medida para Clio (5 plazas) sale $140.000 en efectivo.")),
    (pedido([{"producto": "fundas", "modelo": "Clio"}], metodo="cuotas"), "caba",
     en_el_taller("El juego completo de fundas a medida para Clio (5 plazas) sale $150.000 en total, en 3 cuotas sin "
                  "interés.")),
    (pedido([{"producto": "fundas", "modelo": "Clio"}, {"producto": "alfombra", "modelo": "Ranger", "anio": 2024}],
            tipo="combo"), "caba",
     en_el_taller("Por el juego completo de fundas a medida para tu Clio (5 plazas) y la alfombra termoformada para "
                  "tu Ranger 2024, el total de la compra es de $215.000 por transferencia.")),
    (pedido([{"producto": "fundas", "modelo": "Clio"}, {"producto": "tipo tapizado", "modelo": "Clio"}],
            tipo="comparacion"), "caba",
     en_el_taller("El juego completo de fundas a medida para Clio (5 plazas) sale $150.000 por transferencia. El juego "
                  "completo de fundas tipo tapizado para Clio (5 plazas) sale $130.000 por transferencia.")),
    (pedido([{"producto": "fundas", "modelo": "Clio", "configuracion": "2 plazas"}]), "caba",
     en_el_taller("El juego de fundas a medida para Clio (2 plazas) sale $90.000 por transferencia.")),
    (pedido([{"producto": "fundas", "modelo": "Ranger", "configuracion": "dos asientos"}]), "caba",
     en_el_taller("El juego de fundas a medida para Ranger (2 plazas) sale $120.000,50 por transferencia.")),
    (pedido([{"producto": "cubrevolante"}]), "envio",
     ["El cubrevolante sale $22.000 por transferencia."]),
    (pedido([{"producto": "fundas", "modelo": "Clio", "cantidad": 2}]), "caba",
     en_el_taller("Los 2 juegos completos de fundas a medida para Clio (5 plazas cada uno) salen $300.000 por "
                  "transferencia en total ($150.000 por juego).")),
    (pedido([{"producto": "cubrevolante", "cantidad": 3}], metodo="cuotas"), "caba",
     ["Los 3 cubrevolantes salen $66.000 en total, en 3 cuotas sin interés ($22.000 por unidad)."]),
    (pedido([{"producto": "fundas", "modelo": "Clio", "cantidad": 2}, {"producto": "cubrevolante"}], tipo="combo",
            metodo="efectivo"), "caba",
     en_el_taller("Por los 2 juegos completos de fundas a medida (5 plazas cada uno) y el cubrevolante para Clio, el "
                  "total de la compra es de $300.000 en efectivo.")),
    (pedido([{"producto": "fundas", "modelo": "Duster", "anio": 2019}]), "caba",
     en_el_taller("El juego completo de fundas a medida para Duster 2019 (5 plazas) sale $175.000 por transferencia.")),
    # Pedido de Mateo del 24/11: antes seguía «\n\nFundas a medida para Batimovil: pendiente de confirmación.».
    # La cotización trae solo lo que se pudo cotizar; lo que falta va en la continuación.
    (pedido([{"producto": "fundas", "modelo": "Clio"}, {"producto": "fundas", "modelo": "Batimovil"}]), "caba",
     en_el_taller("El juego completo de fundas a medida para Clio (5 plazas) sale $150.000 por transferencia.")),
])
def test_textos_de_la_cotizacion(p, modalidad, mensajes):
    r, ctx, _ = correr(p, modalidad=modalidad)
    assert [g.texto for g in ctx.sesion.salientes] == mensajes
    assert r["envio"]["estado"] == "aceptado"
    assert CIERRE not in "".join(mensajes)


# --- Pedido de Mateo del 16/11: juego completo de fundas con envío -----------

ENVIO_FUNDAS = (
    "El juego completo de fundas en cuero automotor y a medida tiene un valor de $150.000 para tu Clio en el diseño y "
    "color que elijas.\n\nAbonando en transferencia tenes un 10% de descuento realizando una seña en el encargo y el restante "
    "previo a su envio.(abonas en dos partes)\n\nTambién podes abonar en 3 cuotas sin interés los días miércoles y "
    "sábado en el precio indicado"
)


@pytest.mark.parametrize("metodo", [None, "cuotas"])
def test_con_envio_el_juego_completo_de_fundas_sale_con_el_texto_de_mateo(metodo):
    # El importe es el de la columna de transferencia del juego completo (inventado: 150.000).
    r, ctx, _ = correr(pedido([{"producto": "fundas", "modelo": "Clio"}], metodo=metodo), modalidad="envio")
    assert [g.texto for g in ctx.sesion.salientes] == [ENVIO_FUNDAS]
    assert r["estado"] == "cotizado" and r["cotizacion_enviada"] is True
    assert r["continuacion_obligatoria"] == ""
    assert r["pregunta_comercial_incluida"] is False
    assert "150" not in str(r)


def test_en_el_taller_el_juego_completo_sigue_con_el_texto_de_siempre():
    # 29/12 (Mateo): y cierra con la pregunta del taller.
    _, ctx, _ = correr(pedido([{"producto": "fundas", "modelo": "Clio"}]), modalidad="caba")
    assert [g.texto for g in ctx.sesion.salientes] == en_el_taller(
        "El juego completo de fundas a medida para Clio (5 plazas) sale $150.000 por transferencia.")


@pytest.mark.parametrize("consultas, tipo, texto", [
    ([{"producto": "fundas", "modelo": "Clio", "configuracion": "2 plazas"}], "consulta",
     "El juego de fundas a medida para Clio (2 plazas) sale $90.000 por transferencia."),
    ([{"producto": "fundas", "modelo": "Clio", "cantidad": 2}], "consulta",
     "Los 2 juegos completos de fundas a medida para Clio (5 plazas cada uno) salen $300.000 por transferencia en "
     "total ($150.000 por juego)."),
    ([{"producto": "fundas", "modelo": "Clio"}, {"producto": "cubrevolante"}], "combo",
     "Por el juego completo de fundas a medida (5 plazas) y el cubrevolante para tu Clio, el total de la compra es de "
     "$172.000 por transferencia."),
    ([{"producto": "tipo tapizado", "modelo": "Clio"}], "consulta",
     "El juego completo de fundas tipo tapizado para Clio (5 plazas) sale $130.000 por transferencia."),
])
def test_con_envio_lo_demas_sigue_igual_y_sin_pregunta_final(consultas, tipo, texto):
    _, ctx, _ = correr(pedido(consultas, tipo=tipo), modalidad="envio")
    assert [g.texto for g in ctx.sesion.salientes] == [texto]


def test_efectivo_con_envio_se_borra_y_cuotas_copia_transferencia():
    res = cotizacion_local(pedido([{"producto": "fundas", "modelo": "Clio"}]), modalidad="envio")
    assert res["items"][0]["precios"] == {"transferencia": 150000, "cuotas": 150000}
    combo = cotizacion_local(pedido([{"producto": "fundas", "modelo": "Clio", "cantidad": 2},
                                     {"producto": "cubrevolante"}], tipo="combo", metodo="efectivo"))
    assert combo["totales"] == {"efectivo": 300000, "transferencia": 322000, "cuotas": 322000}
    assert combo["items"][0]["subtotales"] == {"efectivo": 280000, "transferencia": 300000, "cuotas": 300000}


def test_parcial_devuelve_el_motivo_del_que_falta():
    r, _, _ = correr(pedido([{"producto": "fundas", "modelo": "Clio"}, {"producto": "fundas", "modelo": "Batimovil"}]))
    assert r["estado"] == "parcial"
    assert r["cotizacion_enviada"] is True
    assert r["continuacion_obligatoria"] == CONFUSION  # «Batimovil» no es un vehículo de la lista


# --- Sin envío: aclaraciones, medios y faltantes ----------------------------

@pytest.mark.parametrize("p, modalidad, estado, continuacion", [
    (pedido([{"producto": "fundas", "modelo": "Clio"}], metodo="efectivo"), "envio", "metodo_no_disponible",
     "El efectivo es solo para el taller de CABA. ¿Preferís venir al taller o mantener el envío?"),
    (pedido([{"producto": "fundas", "modelo": "Batimovil"}]), "caba", "no_disponible", CONFUSION),
    (pedido([{"producto": "fundas", "modelo": "Renault Batimovil"}]), "caba", "no_disponible", SIN_MEDIDAS),
    # Pedido de Mateo del 1/12: con varias variantes del modelo se pregunta solo el año (antes,
    # «…¿cuál de estas opciones corresponde a tu vehículo: Ford Ranger 2016 - 2022 o Ford Ranger 2023+?»).
    (pedido([{"producto": "alfombra", "modelo": "Ranger"}]), "caba", "requiere_aclaracion",
     "De qué año es tu vehículo? Pregunto para confirmar que contemos con las medidas para la alfombra"),
    (pedido([{"producto": "espuma", "modelo": "Clio"}]), "caba", "requiere_aclaracion",
     "Para espuma, ¿cuál de estas opciones corresponde a tu vehículo: asiento o respaldo?"),
    (pedido([{"producto": "fundas", "modelo": "Duster"}]), "caba", "requiere_aclaracion",
     "De qué año es tu vehículo? Pregunto para confirmar que contemos con las medidas para las fundas"),
    (pedido([{"producto": "fundas", "modelo": "Clia"}]), "caba", "no_disponible", CONFUSION),
    (pedido([{"producto": "otros", "modelo": "techo"}]), "envio", "no_disponible",
     "Este servicio se realiza de forma presencial en CABA y no está disponible para envío."),
    (pedido([{"producto": "fundas"}]), "caba", "requiere_aclaracion", "Qué modelo de vehículo buscas proteger y renovar?"),
])
def test_sin_cotizacion_no_manda_nada(p, modalidad, estado, continuacion):
    r, ctx, _ = correr(p, modalidad=modalidad)
    assert ctx.sesion.salientes == []
    assert ctx.sesion.registro("precios") == {}
    assert r["estado"] == estado
    assert r["envio"] == {"estado": "no_corresponde"}
    assert r["cotizacion_enviada"] is False
    assert r["continuacion_obligatoria"] == continuacion


def test_debito_pide_revision_especial():
    r, ctx, _ = correr(pedido([{"producto": "fundas", "modelo": "Clio"}], metodo="debito"))
    assert ctx.sesion.salientes == []
    assert r["estado"] == "metodo_no_confirmado"
    assert r["requiere_derivacion"] == "revision_especial"
    assert r["continuacion_obligatoria"] == "Ese medio de pago necesita confirmación de Candela."


# --- Validación de entrada y modalidad ----------------------------------------

ENTRADA_INVALIDA = {"estado": "entrada_invalida", "items": [], "totales": None, "mensaje_cotizacion": None,
                    "aclaraciones": [], "envio": {"estado": "no_corresponde"}, "motivo": "pedido_o_contexto_invalido"}


@pytest.mark.parametrize("p", [
    pedido([{"producto": "fundas", "modelo": "Clio"}], extra=1),
    pedido([{"producto": "motos", "modelo": "Gilera"}]),
    pedido([{"producto": "fundas", "modelo": "Clio", "cantidad": 0}]),
    pedido([{"producto": "fundas", "modelo": "Clio", "cantidad": "2"}]),
    pedido([{"producto": "fundas", "modelo": "Clio", "anio": "09"}]),
    pedido([{"producto": "fundas", "modelo": "x" * 161}]),
    pedido([]),
    pedido([{"producto": "cubrevolante"}] * 11),
    pedido(["fundas"]),
    pedido([{"producto": "fundas", "modelo": "Clio"}], tipo="todo"),
    {"consultas": [{"producto": "fundas", "modelo": "Clio"}], "tipo_solicitud": "consulta", "metodo_pago": None},
    "fundas clio",
    None,
])
def test_entrada_invalida_no_lee_ni_manda(p):
    r, ctx, lector = correr(p)
    assert r == ENTRADA_INVALIDA
    assert lector.pedidas == [] and ctx.sesion.salientes == []


def test_contexto_invalido_es_entrada_invalida():
    r, ctx, lector = correr(pedido([{"producto": "fundas", "modelo": "Clio"}]), ultimo=0)
    assert r == ENTRADA_INVALIDA and lector.pedidas == []


def test_normaliza_anio_texto_y_cantidad_con_punto():
    n = normalizar_entrada({"consultas": [{"producto": "Tapicería", "modelo": " Clio  2 ", "anio": " 2012 ",
                                           "cantidad": 2.0}], "modalidad": "CABA", "tipo_solicitud": "Consulta"})
    assert n["ok"]
    assert n["entrada"] == {"consultas": [{"producto": "tapiceria", "cantidad": 2, "modelo": "Clio 2", "anio": 2012}],
                            "modalidad": "caba", "tipo_solicitud": "consulta", "metodo_pago": "transferencia"}
    assert isinstance(n["entrada"]["consultas"][0]["cantidad"], int)


def test_sin_modalidad_confirmada_pregunta_sin_leer():
    r, ctx, lector = correr(pedido([{"producto": "fundas", "modelo": "Clio"}], modalidad="caba"),
                            modalidad="sin_confirmar")
    assert lector.pedidas == [] and ctx.sesion.salientes == []
    assert r["estado"] == "requiere_modalidad"
    assert r["motivo"] == "modalidad_no_confirmada_por_cliente"
    assert r["continuacion_obligatoria"] == ("Hacemos envios a todo el pais y nuestro taller esta situado en CABA. "
                                             "Quisieras la opción de envio o colocarlo en nuestro taller?")
    assert r["instrucciones"] == ("Copiá continuacion_obligatoria literalmente. No se consultó ni envió una "
                                  "cotización. No inventes modalidad ni reintentes en este turno.")


def test_la_modalidad_del_principal_pisa_la_del_modelo():
    r, ctx, _ = correr(pedido([{"producto": "fundas", "modelo": "Clio"}], metodo="efectivo", modalidad="caba"),
                       modalidad="envio")
    assert r["estado"] == "metodo_no_disponible" and ctx.sesion.salientes == []


# --- Idempotencia, control humano, «borrar» y fallas ---------------------------

def test_mismo_pedido_en_el_mismo_turno_no_se_repite():
    p = pedido([{"producto": "fundas", "modelo": "Clio"}])
    r1, ctx, _ = correr(p)
    r2 = herramienta.ejecutar(p, ctx, leer_hojas=LectorFalso())
    assert len(ctx.sesion.salientes) == 2  # la cotización y su pregunta, una sola vez
    assert r2["envio"] == {"estado": "omitido", "chatwoot_message_id": str(r1["envio"]["chatwoot_message_id"]),
                           "motivo": "solicitud_ya_registrada"}
    assert r2["cotizacion_enviada"] is True and r2["continuacion_obligatoria"] == ""
    # Lo guardado vuelve como de Postgres (jsonb ordena las claves).
    assert r2["items"][0]["medios_disponibles"] == ["cuotas", "efectivo", "transferencia"]


def test_otro_pedido_con_la_misma_solicitud_queda_desconocido():
    import dataclasses

    r1, ctx, _ = correr(pedido([{"producto": "fundas", "modelo": "Clio"}]))
    # Otro turno con el mismo mensaje (un reintento): el pedido distinto no se manda.
    otro_turno = dataclasses.replace(ctx, precios_del_turno=set(), precios_anteriores=[])
    r2 = herramienta.ejecutar(pedido([{"producto": "cubrevolante"}]), otro_turno, leer_hojas=LectorFalso())
    assert not any("cubrevolante" in g.texto for g in ctx.sesion.salientes) and len(ctx.sesion.salientes) == 2
    assert r2["envio"]["estado"] == "desconocido"
    assert r2["envio"]["motivo"] == "solicitud_ocupada_o_incompatible"
    assert r2["continuacion_obligatoria"] == ERROR_ENVIO
    assert r2["items"][0]["producto"] == "cubrevolante"


def test_otro_pedido_en_el_mismo_turno_es_otra_consulta_y_sale():
    # Re-prueba del 15/12 (B2): el modelo consultó dos medios de pago en el mismo turno. No es un
    # reintento: la segunda cotización sale. Antes, «No pude confirmar el envío de la cotización…».
    r1, ctx, _ = correr(pedido([{"producto": "fundas", "modelo": "Clio"}]))
    r2 = herramienta.ejecutar(pedido([{"producto": "cubrevolante"}]), ctx, leer_hojas=LectorFalso())
    assert [g.texto for g in ctx.sesion.salientes] == [
        *en_el_taller("El juego completo de fundas a medida para Clio (5 plazas) sale $150.000 por transferencia."),
        "El cubrevolante sale $22.000 por transferencia."]
    assert r2["envio"]["estado"] == "aceptado" and r2["continuacion_obligatoria"] == ""
    # La misma, repetida en el turno, no sale otra vez.
    r3 = herramienta.ejecutar(pedido([{"producto": "fundas", "modelo": "Clio"}]), ctx, leer_hojas=LectorFalso())
    assert len(ctx.sesion.salientes) == 5 or r3["envio"]["estado"] == "omitido"


def test_un_turno_nuevo_no_repite_la_misma_cotizacion():
    # Corrección del 20/11 (campaña de pruebas), punto 7. Esta prueba se llamaba
    # «test_un_turno_nuevo_vuelve_a_cotizar» y esperaba 2 mensajes: un turno nuevo volvía a
    # mandar la misma cotización. Ahora, si el texto es igual al de la última aceptada, se omite.
    r1, ctx, _ = correr(pedido([{"producto": "fundas", "modelo": "Clio"}]))
    ctx2 = contexto(sesion=ctx.sesion)
    r2 = herramienta.ejecutar(pedido([{"producto": "fundas", "modelo": "Clio"}]), ctx2, leer_hojas=LectorFalso())
    assert len(ctx.sesion.salientes) == 2  # la cotización y su pregunta, una sola vez
    assert (r2["envio"]["estado"], r2["envio"]["motivo"]) == ("omitido", "cotizacion_ya_enviada")


@pytest.mark.parametrize("etiquetas", [["humano"], [" Humano "], ["vip", "HUMANO"]])
def test_con_humano_no_manda_y_calla(etiquetas):
    sesion = SesionLocal(conversation_id=7, etiquetas=etiquetas)
    r, ctx, _ = correr(pedido([{"producto": "fundas", "modelo": "Clio"}]), ctx=contexto(sesion))
    assert sesion.salientes == []
    assert r["envio"] == {"estado": "control_humano", "motivo": "conversacion_con_humano",
                          "chatwoot_message_id": None, "registro_confirmado": True}
    assert r["continuacion_obligatoria"] == "" and r["cotizacion_enviada"] is False
    assert sesion.registro("precios")[ctx.solicitud_id("precios-v1")]["estado"] == "control_humano"


def test_etiquetas_no_verificables_bloquean():
    sesion = SesionLocal(conversation_id=7, etiquetas=["vip", 3])
    r, _, _ = correr(pedido([{"producto": "fundas", "modelo": "Clio"}]), ctx=contexto(sesion))
    assert sesion.salientes == []
    assert r["envio"]["estado"] == "fallido" and r["envio"]["motivo"] == "control_humano_no_verificable"
    assert r["continuacion_obligatoria"] == ERROR_ENVIO


def test_lote_anterior_a_borrar_no_manda():
    sesion = SesionLocal(conversation_id=7)
    ctx = contexto(sesion)
    sesion.epoca = sesion.nuevo_message_id()  # llegó un «borrar» después del lote
    r, _, _ = correr(pedido([{"producto": "fundas", "modelo": "Clio"}]), ctx=ctx)
    assert sesion.salientes == []
    assert r == {"estado": "control_humano", "motivo": "conversacion_reiniciada", "pausa_tecnica": True,
                 "bot_pausado": None, "asignacion_confirmada": False, "destino": None,
                 "envio": {"estado": "control_humano", "motivo": "conversacion_reiniciada", "chatwoot_message_id": None},
                 "continuacion_obligatoria": "", "registro_confirmado": True, "requiere_revision": False}


def test_si_no_se_puede_leer_la_planilla_es_error_de_consulta():
    r, ctx, _ = correr(pedido([{"producto": "fundas", "modelo": "Clio"}]),
                       lector=LectorFalso(planilla.ErrorPlanilla("no_se_pudo_bajar")))
    assert r == {"estado": "error_consulta", "items": [], "totales": None, "mensaje_cotizacion": None,
                 "aclaraciones": [], "envio": {"estado": "no_corresponde"},
                 "motivo": "no_se_pudo_leer_o_interpretar_planilla"}
    assert ctx.sesion.salientes == []


def test_hoja_que_no_se_entiende_es_error_del_motor():
    def lector(titulos):
        return [{"title": "Fundas a medida", "sheetId": 1, "values": [["nada"], ["CLIO", 1]]}]
    r, ctx, _ = correr(pedido([{"producto": "fundas", "modelo": "Clio"}]), lector=lector)
    assert r["estado"] == "error_consulta"
    assert r["continuacion_obligatoria"] == "Ahora no pude consultar el precio. Esa parte necesita revisión del equipo."
    assert ctx.sesion.salientes == []


def test_si_falla_el_envio_queda_desconocido():
    sesion = SesionLocal(conversation_id=7)

    def mandar_roto(*a, **k):
        raise RuntimeError("se cortó")
    sesion.mandar = mandar_roto
    r, _, _ = correr(pedido([{"producto": "fundas", "modelo": "Clio"}]), ctx=contexto(sesion))
    assert r["envio"] == {"estado": "desconocido", "motivo": "envio_no_confirmado", "chatwoot_message_id": None,
                          "registro_confirmado": True}
    assert r["continuacion_obligatoria"] == ERROR_ENVIO


# --- Formato y lectura de la planilla ------------------------------------------

@pytest.mark.parametrize("valor, texto", [
    (999, "$999"), (1234, "$1.234"), (150000, "$150.000"), (120000.5, "$120.000,50"),
    (1234567.25, "$1.234.567,25"), (0.5, "$0,50"),
])
def test_dinero_como_es_ar(valor, texto):
    assert dinero(valor) == texto


@pytest.mark.parametrize("valor, texto", [(5.0, "5"), (1e21, "1e+21"), (0.000001, "0.000001"), (1e-7, "1e-7"),
                                          (1.5, "1.5"), (2009, "2009")])
def test_numeros_como_string_de_js(valor, texto):
    assert js_numero(valor) == texto


def _xlsx(hojas: dict[str, list[list]]) -> bytes:
    from openpyxl import Workbook
    libro = Workbook()
    libro.remove(libro.active)
    for titulo, filas in hojas.items():
        hoja = libro.create_sheet(titulo)
        for fila in filas:
            hoja.append(fila)
    salida = io.BytesIO()
    libro.save(salida)
    return salida.getvalue()


def test_xlsx_queda_como_batchget():
    contenido = _xlsx({
        "Otros": [["OTROS"], [None, None], ["CUBRE VOLANTE", 20000, 22000.0, None, None],
                  ["FECHA", dt.datetime(2026, 11, 15, 12)], [None]],
        "Cobertores de caja ": [["x"]],
    })
    [hoja] = planilla.hojas_desde_xlsx(contenido, ["Otros", "Otros"])
    assert hoja["title"] == "Otros" and hoja["sheetId"] == 59879218
    assert hoja["values"] == [["OTROS"], [], ["CUBRE VOLANTE", 20000, 22000], ["FECHA", 46341.5]]
    assert isinstance(hoja["values"][2][2], int)
    assert hoja["range"] == "'Otros'!A1:C4"
    [caja] = planilla.hojas_desde_xlsx(contenido, ["Cobertores de caja "])
    assert caja["values"] == [["x"]]


@pytest.mark.parametrize("titulos, motivo", [
    (["ESPUMAS"], "estructura_de_hojas_cambio"),
    (["Hoja rara"], "hoja_no_permitida"),
    ([], "hojas_invalidas"),
])
def test_xlsx_controla_las_hojas(titulos, motivo):
    contenido = _xlsx({"Otros": [["OTROS"]]})
    with pytest.raises(planilla.ErrorPlanilla, match=motivo):
        planilla.hojas_desde_xlsx(contenido, titulos)


def test_xlsx_respeta_el_tope_de_columnas():
    contenido = _xlsx({"Otros": [["x"] * 61]})
    with pytest.raises(planilla.ErrorPlanilla, match="dimensiones_fuera_de_limite"):
        planilla.hojas_desde_xlsx(contenido, ["Otros"])


def test_solo_sigue_redirecciones_de_google():
    import httpx
    assert planilla._host_permitido(httpx.URL("https://docs.google.com/x"))
    assert planilla._host_permitido(httpx.URL("https://doc-0c-ak-sheets.googleusercontent.com/x"))
    assert not planilla._host_permitido(httpx.URL("http://docs.google.com/x"))
    assert not planilla._host_permitido(httpx.URL("https://evil.com/googleusercontent.com"))
    assert not planilla._host_permitido(httpx.URL("https://googleusercontent.com.evil.com/x"))


# --- Pedido de Mateo del 17/11: de a una pregunta, primero el modelo ----------

def test_sin_modelo_ni_modalidad_pregunta_primero_el_modelo():
    r, ctx, lector = correr(pedido([{"producto": "fundas"}]), modalidad="sin_confirmar")
    assert r["estado"] == "requiere_aclaracion"
    assert r["continuacion_obligatoria"] == "Qué modelo de vehículo buscas proteger y renovar?"
    assert ctx.sesion.salientes == [] and lector.pedidas == []


def test_con_modelo_y_sin_modalidad_pregunta_solo_la_modalidad():
    r, _, _ = correr(pedido([{"producto": "fundas", "modelo": "Clio"}]), modalidad="sin_confirmar")
    assert r["estado"] == "requiere_modalidad"
    assert r["continuacion_obligatoria"] == ("Hacemos envios a todo el pais y nuestro taller esta situado en CABA. "
                                             "Quisieras la opción de envio o colocarlo en nuestro taller?")


# --- Pedido de Mateo del 20/11: la tapicería es solo en el taller de CABA -----
# No se ofrece envío: buscar_precio no pregunta «envío o taller» y cotiza para el taller.

def _modalidad_cotizada(ctx):
    """La modalidad con la que quedó anotado el único pedido del turno."""
    (fila,) = ctx.sesion.registro("precios").values()
    return fila["pedido"]["modalidad"]


def test_tapiceria_sin_modalidad_cotiza_para_el_taller_sin_preguntar():
    r, ctx, _ = correr(pedido([{"producto": "tapiceria", "modelo": "Etios"}]), modalidad="sin_confirmar")
    assert r["estado"] == "cotizado" and r["cotizacion_enviada"] is True
    assert [g.tipo for g in ctx.sesion.salientes] == ["cotizacion"]
    assert _modalidad_cotizada(ctx) == "caba"


def test_tapiceria_no_arrastra_un_envio_elegido_antes():
    """Si antes eligió envío para otro producto, la tapicería igual se cotiza para el taller."""
    r, ctx, _ = correr(pedido([{"producto": "Tapicería", "modelo": "Etios"}]), modalidad="envio")
    assert r["estado"] == "cotizado" and r["cotizacion_enviada"] is True
    assert _modalidad_cotizada(ctx) == "caba"


def test_tapiceria_sin_modelo_pide_el_modelo_y_no_la_modalidad():
    r, ctx, _ = correr(pedido([{"producto": "tapiceria"}]), modalidad="sin_confirmar")
    assert r["estado"] == "requiere_aclaracion"
    assert r["continuacion_obligatoria"] == "Qué modelo de vehículo buscas proteger y renovar?"
    assert ctx.sesion.salientes == []


def test_tapiceria_junto_con_fundas_sigue_preguntando_la_modalidad():
    """La regla vale para pedidos de tapicería sola: las fundas sí pueden ir por envío."""
    consultas = [{"producto": "tapiceria", "modelo": "Etios"}, {"producto": "fundas", "modelo": "Clio"}]
    r, ctx, _ = correr(pedido(consultas, tipo="comparacion"), modalidad="sin_confirmar")
    assert r["estado"] == "requiere_modalidad" and ctx.sesion.salientes == []


# =============================================================================
# Corrección del 20/11 (campaña de pruebas)
# =============================================================================
# Filas con la forma y los nombres de la planilla oficial que dieron problemas en la
# campaña de pruebas. Los importes son inventados.

_ENC = ["Marca y Modelo de vehículo", "Juego completo (5 plazas)", "", "2 ASIENTOS INDIVIDUALES", "",
        "BUTACA Y BUTACON", "", "7 ASIENTOS", ""]
_MEDIOS = ["", "EFECTIVO", "TRANF", "EFECTIVO", "TRANF", "EFECTIVO", "TRANF", "EFECTIVO", "TRANF"]
_ENC_TAPICERIA = ["Marca y Modelo de vehículo", "5 PLAZAS", "", "2 PLAZAS", "", "1 BUTACA Y BUTACON", "",
                  "7 PLAZAS", ""]
PLANILLA_CAMPANA = [
    {"title": "Fundas a medida", "sheetId": 877828453, "values": [
        ["RENAULT"], _ENC, _MEDIOS,
        ["DUSTER ", 160000, 170000, 90000, 95000],
        ["DUSTER 2017+", 165000, 175000, 92000, 97000],
        ["CHEVROLET"], _ENC, _MEDIOS,
        ["ONIX GEN 1 ", 141000, 151000, 81000, 91000],
        ["ONIX GEN 2 (2020+)", 142000, 152000, 82000, 92000],
        ["VOLKSWAGEN"], _ENC, _MEDIOS,
        ["SURAN 2017-2019", 143000, 153000, 83000, 93000],
        ["SURAN 2009", 144000, 154000, 84000, 94000],
        ["Saveiro DOBLE CABINA", 145000, 155000, 85000, 95000],
        ["Saveiro cross", 146000, 156000, 86000, 96000],
        ["PEUGEOT"], _ENC, _MEDIOS,
        ["208 GT ", 147000, 157000, 87000, 97000],
        [208, 148000, 158000, 88000, 98000],  # en la planilla esta celda es un número
        ["PARTNER", 149000, 159000, 89000, 99000],
        ["TOYOTA"], _ENC, _MEDIOS,
        ["HILUX CABINA DOBLE - 2005/2015", 200000, 210000, 100000, 110000],
        ["HILUX 2026", 201000, 211000, 101000, 111000],
        ["HILUX CABINA SIMPLE ", "-", "-", 102000, 112000, 62000, 72000],  # sin juego de 5 plazas
        ["SW4 2010", 203000, 213000, 103000, 113000],
    ]},
    {"title": "TIPO TAPIZADO", "sheetId": 613213257, "values": [
        ["TOYOTA"], _ENC[:5], _MEDIOS[:5],
        ["HILUX 2017", 300000, 310000, 150000, 160000],
        ["HILUX 2013", 301000, 311000, 151000, 161000],
    ]},
    {"title": "TAPICERIA", "sheetId": 972378170, "values": [
        ["VOLKSWAGEN"], _ENC_TAPICERIA, _MEDIOS,
        ["GOL TREND", 400000, 440000, 200000, 220000, 250000, 275000],
        ["PEUGEOT"], _ENC_TAPICERIA, _MEDIOS,
        ["BOXER", "", "", 210000, 230000, 260000, 285000],
    ]},
    {"title": "Termoformadas", "sheetId": 0, "values": [
        ["Marca", "Vehículo/Modelo", "EFECTIVO", "TRANSFERENCIA"],
        ["Fiat", "Fiat Argo - Cronos - Pulse (Todos) ", 30000, 33000],
        ["Ford", "Ford Ranger 2023+", 60000, 65000],
        ["Ford", "Ford Ranger Cabina Simple 2012 +", 40000, 44000],
        ["Ford", "Ford Ranger 2012 hasta 2022", 50000, 55000],
    ]},
    {"title": "ESPUMAS", "sheetId": 1953604758, "values": [
        ["RECAMBIO DE GOMA ESPUMA"],
        ["Vehiculos", "RESPALDO", "", "ASIENTO"],
        ["", "EFECTIVO", "TRANSFERENCIA", "EFECTIVO", "TRANSFERENCIA"],
        ["KANGOO Viejo y Nuevo ( Que años? ", 10000, 11000, 12000, 13000],  # nota interna sin cerrar
    ]},
    {"title": "Otros", "sheetId": 59879218, "values": [
        ["OTROS ACCESORIOS"],
        ["Producto/servicio", "Valor EFECTIVO", "TRANSFERENCIA + 21%", "POSNET o CUOTAS 21% + 9%"],
        [],
        ["CUBRE VOLANTE", 20000, 22000, 25000],
        ["PANELES DE PUERTA", 70000, 77000, 85000],
        ["RELLENO", 50000, 55000, 60000],
        ["ESPUMA DE ASIENTOS", 80000, 88000, 96000],  # no hay tapizado de techo
    ]},
]
SIN_PRECIO_DE_LISTA = "La lista no tiene un precio numérico disponible para esta configuración y modalidad."
ANIO_NO_CUBIERTO = "El año indicado no está cubierto por las variantes publicadas."
CONFIGURACION_SIN_CONFIRMAR = "La configuración indicada necesita confirmación para este producto."


def lector_campana(titulos):
    return [copy.deepcopy(h) for h in PLANILLA_CAMPANA if h["title"] in titulos]


def campana(consultas, sesion=None, modalidad="caba", ctx=None, **extra):
    """buscar_precio sobre la planilla de la campaña.

    Cada llamada es un turno nuevo de la conversación de `sesion`, salvo que se pase el `ctx`
    de una llamada anterior (otra llamada dentro del mismo turno).
    """
    ctx = ctx or contexto(sesion, modalidad=modalidad)
    return herramienta.ejecutar(pedido(consultas, **extra), ctx, leer_hojas=lector_campana), ctx


def item_campana(consulta, modalidad="caba", **kw):
    """El motor solo sobre la planilla de la campaña: el ítem resuelto de una consulta."""
    n = normalizar_entrada({"consultas": [consulta], "modalidad": modalidad, "tipo_solicitud": "consulta"})
    assert n["ok"], n["errores"]
    hojas = [h for h in PLANILLA_CAMPANA if h["title"] in n["hojas"]]
    return cotizar(n["entrada"], hojas, None, **kw)["items"][0]


def textos(ctx):
    return [g.texto for g in ctx.sesion.salientes]


# --- Punto 8: el nombre que ve el cliente va sin la nota interna de la planilla ---------------

from agente.f7.precios.motor import modelo_legible  # noqa: E402
from agente.f7.precios.salida_agente import resumir_para_agente  # noqa: E402


def test_la_cotizacion_no_muestra_la_nota_interna_de_la_planilla():
    r, ctx = campana([{"producto": "espuma", "modelo": "Kangoo", "configuracion": "asiento"}])
    assert textos(ctx) == ["La espuma de asiento para Kangoo sale $13.000 por transferencia."]
    assert r["estado"] == "cotizado"
    # Al modelo le sigue llegando el nombre tal cual está en la planilla.
    assert r["items"][0]["modelo"] == "KANGOO Viejo y Nuevo ( Que años?"


@pytest.mark.parametrize("fila, legible", [
    ("KANGOO Viejo y Nuevo ( Que años? ", "Kangoo Viejo y Nuevo"),  # paréntesis sin cerrar
    ("KANGOO (Que años?) Viejo", "Kangoo Viejo"),                   # nota con pregunta
    ("ONIX GEN 2 (2020+)", "Onix Gen 2 (2020+)"),                   # como hoy
    ("Fiat Argo - Cronos - Pulse (Todos) ", "Fiat Argo - Cronos - Pulse (Todos)"),
    ("S-10 ( CABINA SIMPLE )", "S-10 ( Cabina Simple )"),
    ("Juego completo (5 plazas)", "Juego Completo (5 Plazas)"),     # los paréntesis cerrados no se tocan
])
def test_el_nombre_legible_corta_solo_la_nota_interna(fila, legible):
    assert modelo_legible(fila) == legible


def test_las_opciones_ofrecidas_tampoco_muestran_la_nota_interna():
    resultado = {"estado": "requiere_aclaracion", "items": [{
        "producto": "espuma", "modelo": "Kangoo", "estado": "requiere_aclaracion", "cantidad": 1, "precios": {},
        "motivo": "Encontré más de una variante. Confirmá cuál corresponde a tu vehículo.",
        "opciones": [{"modelo": "KANGOO Viejo y Nuevo ( Que años?"}, {"modelo": "KANGOO 2020"}]}]}
    r = resumir_para_agente(resultado, {"estado": "no_corresponde"})
    assert r["continuacion_obligatoria"] == ("Para espuma, ¿cuál de estas opciones corresponde a tu vehículo: "
                                             "Kangoo Viejo y Nuevo o Kangoo 2020?")  # 14/12: como un nombre


# --- Punto 10: en alfombra, «habitáculo» o «completa» no eligen una fila -----------------------

ALFOMBRA_CRONOS = "La alfombra termoformada para Cronos sale $33.000 por transferencia."


@pytest.mark.parametrize("configuracion", ["habitaculo", "Habitáculo", "completa", "completo", "juego", "todas",
                                           "juego completo", "juego de habitáculo"])
def test_alfombra_ignora_la_configuracion_que_repite_el_producto(configuracion):
    r, ctx = campana([{"producto": "alfombra", "modelo": "Cronos", "configuracion": configuracion}])
    assert textos(ctx) == [ALFOMBRA_CRONOS]
    assert r["estado"] == "cotizado"


def test_alfombra_sigue_filtrando_por_una_variante_de_verdad():
    _, ctx = campana([{"producto": "alfombra", "modelo": "Ranger", "anio": 2015, "configuracion": "cabina simple"}])
    assert textos(ctx) == ["La alfombra termoformada para Ranger Cabina Simple 2015 sale $44.000 por "
                           "transferencia."]


def test_alfombra_con_una_variante_que_no_esta_no_se_cotiza():
    # «trasera» no está en ninguna fila de Cronos y no se ignora (cómo sigue, en el punto 5).
    item = item_campana({"producto": "alfombra", "modelo": "Cronos", "configuracion": "trasera"})
    assert item["estado"] == "requiere_aclaracion" and item["motivo"] == CONFIGURACION_SIN_CONFIRMAR


def test_la_configuracion_que_repite_el_producto_solo_se_ignora_en_alfombra():
    item = item_campana({"producto": "otros", "modelo": "paneles de puerta", "configuracion": "completo"})
    assert item["estado"] == "requiere_aclaracion" and item["motivo"] == CONFIGURACION_SIN_CONFIRMAR


# --- Punto 9: techo, paneles o relleno pedidos como «tapiceria» van por «Otros» ---------------

NO_ESTA_EN_LA_LISTA = "No encontré ese modelo o producto en la lista consultada."
SOLO_EN_EL_TALLER = "Este servicio se realiza de forma presencial en CABA y no está disponible para envío."
TECHO = [{"producto": "tapiceria", "modelo": "Gol Trend", "configuracion": "techo"}]


@pytest.mark.parametrize("consulta, trabajo", [
    ({"producto": "tapiceria", "modelo": "Gol Trend", "configuracion": "techo"}, "tapizado de techo"),
    ({"producto": "Tapicería", "modelo": "techo de Gol Trend"}, "tapizado de techo"),
    ({"producto": "tapiceria", "configuracion": "paneles"}, "paneles de puerta"),
    ({"producto": "tapiceria", "modelo": "Gol Trend", "configuracion": "panel de puerta"}, "paneles de puerta"),
    ({"producto": "tapiceria", "modelo": "Gol Trend", "configuracion": "puertas"}, "paneles de puerta"),
    ({"producto": "tapiceria", "modelo": "Gol Trend", "configuracion": "relleno"}, "relleno"),
    ({"producto": "tapiceria", "modelo": "Gol Trend", "configuracion": "volante"}, "tapizado de volante"),
])
def test_un_trabajo_que_no_es_de_butacas_pedido_como_tapiceria_pasa_a_otros(consulta, trabajo):
    n = normalizar_entrada({"consultas": [{**consulta, "anio": 2015, "cantidad": 2}], "modalidad": "caba",
                            "tipo_solicitud": "consulta"})
    assert n["ok"] and n["hojas"] == ["Otros"]
    assert n["entrada"]["consultas"] == [{"producto": "otros", "cantidad": 2, "modelo": trabajo}]


@pytest.mark.parametrize("consulta", [
    {"producto": "tapiceria", "modelo": "Gol Trend"},
    {"producto": "tapiceria", "modelo": "Gol Trend", "configuracion": "2 plazas"},
    {"producto": "tapiceria", "modelo": "Gol Trend 5 puertas"},   # las puertas del auto no son paneles
    {"producto": "tapiceria", "modelo": "208 techo panorámico"},  # ni el techo del auto es un trabajo
    {"producto": "fundas", "modelo": "Gol Trend", "configuracion": "techo"},  # vale solo para tapicería
])
def test_lo_demas_sigue_con_su_producto(consulta):
    n = normalizar_entrada({"consultas": [consulta], "modalidad": "caba", "tipo_solicitud": "consulta"})
    assert n["ok"] and n["entrada"]["consultas"][0]["producto"] == consulta["producto"]


def test_tapizar_el_techo_no_pregunta_por_plazas_y_sale_por_el_camino_de_otros():
    pedidas = []

    def lector(titulos):
        pedidas.append(list(titulos))
        return lector_campana(titulos)
    ctx = contexto()
    r = herramienta.ejecutar(pedido(TECHO), ctx, leer_hojas=lector)
    assert pedidas == [["Otros"]]
    assert r["estado"] == "no_disponible" and ctx.sesion.salientes == []
    # La hoja real no tiene tapizado de techo. Desde el 21/11 no va el texto de sistema («No encontré
    # ese modelo o producto en la lista consultada»): pasa a una persona.
    assert r["continuacion_obligatoria"] == "" and r["requiere_derivacion"] == "revision_especial"
    assert (r["items"][0]["producto"], r["items"][0]["modelo"]) == ("otros", "tapizado de techo")


def test_si_el_techo_esta_en_la_hoja_se_cotiza_como_cualquier_otro():
    _, ctx, lector = correr(pedido([{"producto": "tapiceria", "modelo": "Etios", "configuracion": "techo"}]))
    assert lector.pedidas == [["Otros"]]
    assert [g.texto for g in ctx.sesion.salientes] == ["Tapizado de Techo sale $99.000 por transferencia."]


def test_paneles_pedidos_como_tapiceria_se_cotizan_desde_otros():
    _, ctx = campana([{"producto": "tapiceria", "modelo": "Gol Trend", "configuracion": "paneles de puerta"}])
    assert textos(ctx) == ["Paneles de Puerta sale $77.000 por transferencia."]


def test_un_pedido_de_techo_no_cuenta_como_tapiceria_de_butacas():
    # El techo sigue el camino de «otros». Desde el 21/11, sin modalidad elegida no pregunta «envío o
    # taller» (es un trabajo solo de taller); si el cliente eligió envío, le avisa que es presencial.
    r, _ = campana(TECHO, modalidad="sin_confirmar")
    assert r["estado"] != "requiere_modalidad"
    assert r["continuacion_obligatoria"] != herramienta.PREGUNTA_MODALIDAD
    r, _ = campana(TECHO, modalidad="envio")
    assert r["estado"] == "no_disponible" and r["continuacion_obligatoria"] == SOLO_EN_EL_TALLER


def test_un_pedido_de_techo_sin_vehiculo_no_pide_el_modelo():
    r, _ = campana([{"producto": "tapiceria", "configuracion": "techo"}], modalidad="sin_confirmar")
    # Como en «otros», no hace falta el vehículo; y desde el 21/11 tampoco la modalidad.
    assert r.get("motivo") != "modelo_no_informado" and r["estado"] != "requiere_modalidad"


def test_la_tapiceria_de_butacas_se_sigue_cotizando_para_el_taller():
    r, ctx = campana([{"producto": "tapiceria", "modelo": "Gol Trend"}], modalidad="envio")
    assert textos(ctx) == ["El trabajo de tapicería para Gol Trend (5 plazas) sale $440.000 por transferencia."]
    assert _modalidad_cotizada(ctx) == "caba"


# --- Punto 5: lo que el cliente no puede resolver pasa a una persona --------------------------
# El resumen para el modelo ya no trae el texto de sistema: pide la derivación y la
# continuación va vacía (el control de salida pasa la conversación a una persona).

def pasa_a_una_persona(r):
    return r.get("requiere_derivacion") == "revision_especial" and r["continuacion_obligatoria"] == ""


@pytest.mark.parametrize("consulta", [
    # Regla de Mateo (25/11 en tipo tapizado, 1/12 en todas las hojas): una fila con un año vale de
    # ese año en adelante. Lo que queda sin cubrir es lo anterior al primer año publicado.
    {"producto": "fundas", "modelo": "SW4", "anio": 2005},             # una sola variante: SW4 2010
    {"producto": "fundas", "modelo": "SW4 2005"},                      # el año escrito junto al modelo
    {"producto": "fundas", "modelo": "Suran", "anio": 2008},           # SURAN 2017-2019 y SURAN 2009
])
def test_anio_no_cubierto_pasa_a_una_persona(consulta):
    r, ctx = campana([consulta])
    assert pasa_a_una_persona(r)
    assert r["estado"] == "requiere_aclaracion" and r["envio"] == {"estado": "no_corresponde"}
    assert r["cotizacion_enviada"] is False and ctx.sesion.salientes == []
    assert r["items"][0]["motivo"] == ANIO_NO_CUBIERTO  # queda como dato para el modelo
    assert list(r) == ["estado", "items", "envio", "consultado_en", "metodo_pago", "pregunta_comercial_incluida",
                       "requiere_derivacion", "cotizacion_enviada", "continuacion_obligatoria", "instrucciones"]


def invita_al_taller(r):
    return r["continuacion_obligatoria"] == SIN_MEDIDAS and "requiere_derivacion" not in r


def test_en_tipo_tapizado_un_anio_sin_medidas_invita_al_taller():
    # 29/12 (Mateo): si «sus medidas no están, hay que invitarlo a pasar por el taller». HILUX 2017 y
    # HILUX 2013: un 2020 cotiza, y lo que queda sin medidas es lo anterior a 2013. Antes pasaba a una
    # persona. (Con envío no se lo invita: ver fundas.sin_invitar_al_taller.)
    r, ctx = campana([{"producto": "tipo tapizado", "modelo": "Hilux", "anio": 2010}])
    assert invita_al_taller(r) and r["cotizacion_enviada"] is False and ctx.sesion.salientes == []


def test_sin_el_anio_se_sigue_pidiendo_como_antes():
    r, _ = campana([{"producto": "fundas", "modelo": "SW4"}])
    assert "requiere_derivacion" not in r
    # texto del 21/11; desde el 14/12 dice por qué se pregunta
    assert r["continuacion_obligatoria"] == "De qué año es tu vehículo? Pregunto para confirmar que contemos con las medidas para las fundas"


def test_configuracion_que_no_coincide_con_nada_pasa_a_una_persona():
    r, ctx = campana([{"producto": "alfombra", "modelo": "Cronos", "configuracion": "trasera"}])
    assert pasa_a_una_persona(r) and ctx.sesion.salientes == []
    assert r["estado"] == "requiere_aclaracion" and r["items"][0]["motivo"] == CONFIGURACION_SIN_CONFIRMAR


def test_sin_precio_numerico_pasa_a_una_persona():
    # HILUX CABINA SIMPLE no tiene juego de 5 plazas: esas celdas dicen «-».
    r, ctx = campana([{"producto": "fundas", "modelo": "Hilux cabina simple"}])
    assert pasa_a_una_persona(r) and ctx.sesion.salientes == []
    assert r["estado"] == "no_disponible"
    assert (r["items"][0]["modelo"], r["items"][0]["motivo"]) == ("HILUX CABINA SIMPLE", SIN_PRECIO_DE_LISTA)


PARTNER_Y_SW4 = [{"producto": "fundas", "modelo": "Partner"}, {"producto": "fundas", "modelo": "SW4", "anio": 2005}]


def test_si_otro_item_se_cotizo_la_cotizacion_parcial_se_manda_igual():
    r, ctx = campana(PARTNER_Y_SW4)
    # Pedido de Mateo del 24/11: sin «\n\nFundas a medida para SW4: pendiente de confirmación.».
    assert textos(ctx) == en_el_taller("El juego completo de fundas a medida para Partner (5 plazas) sale $159.000 "
                                       "por transferencia.")
    assert r["estado"] == "parcial" and r["envio"]["estado"] == "aceptado" and r["cotizacion_enviada"] is True
    assert pasa_a_una_persona(r)


def test_si_el_envio_de_la_parcial_no_se_confirma_va_el_aviso_de_siempre():
    sesion = SesionLocal(conversation_id=7)

    def mandar_roto(*a, **k):
        raise RuntimeError("se cortó")
    sesion.mandar = mandar_roto
    r, _ = campana(PARTNER_Y_SW4, sesion=sesion)
    assert r["envio"]["estado"] == "desconocido" and r["continuacion_obligatoria"] == ERROR_ENVIO
    assert "requiere_derivacion" not in r


@pytest.mark.parametrize("consultas, modalidad, continuacion", [
    ([{"producto": "fundas", "modelo": "Batimovil"}], "caba", CONFUSION),
    ([{"producto": "fundas", "modelo": "Renault Batimovil"}], "caba", SIN_MEDIDAS),
    ([{"producto": "otros", "modelo": "tapizado de techo"}], "envio", SOLO_EN_EL_TALLER),
    ([{"producto": "espuma", "modelo": "Kangoo"}], "caba",
     "Para espuma, ¿cuál de estas opciones corresponde a tu vehículo: asiento o respaldo?"),
    # Pedido de Mateo del 1/12: antes, «…¿cuál de estas opciones…: SURAN 2017-2019 o SURAN 2009?».
    ([{"producto": "fundas", "modelo": "Suran"}], "caba", "De qué año es tu vehículo? Pregunto para confirmar que contemos con las medidas para las fundas"),
])
def test_los_demas_textos_le_siguen_llegando_al_cliente(consultas, modalidad, continuacion):
    r, _ = campana(consultas, modalidad=modalidad)
    assert "requiere_derivacion" not in r
    assert r["continuacion_obligatoria"] == continuacion


# --- Punto 2: si el cliente dio el año, el año decide entre las opciones ----------------------

@pytest.mark.parametrize("anio, texto", [
    (2021, "El juego completo de fundas a medida para Onix 2021 (5 plazas) sale $152.000 por transferencia."),
    (2015, "El juego completo de fundas a medida para Onix 2015 (5 plazas) sale $151.000 por transferencia."),
])
def test_el_anio_decide_la_generacion(anio, texto):
    r, ctx = campana([{"producto": "fundas", "modelo": "Onix", "anio": anio}])
    assert textos(ctx) == en_el_taller(texto) and r["estado"] == "cotizado"


def test_sin_el_anio_se_pregunta_el_anio_y_no_las_generaciones():
    # Pedido de Mateo del 1/12: antes se ofrecían «ONIX GEN 1 o ONIX GEN 2 (2020+)».
    r, ctx = campana([{"producto": "fundas", "modelo": "Onix"}])
    assert ctx.sesion.salientes == [] and "requiere_derivacion" not in r
    assert r["continuacion_obligatoria"] == "De qué año es tu vehículo?" + " Pregunto para confirmar que contemos con las medidas para las fundas"
    assert "opciones" not in r["items"][0]


@pytest.mark.parametrize("anio, fila", [(2010, "DUSTER"), (2019, "DUSTER 2017+")])
def test_la_fila_sin_anios_sigue_siendo_la_base_frente_a_la_que_tiene_anios(anio, fila):
    item = item_campana({"producto": "fundas", "modelo": "Duster", "anio": anio})
    assert (item["estado"], item["modelo"]) == ("cotizado", fila)


# «ecosport kinetic» no cierra con una sola fila: el buscador ofrece las tres.
HOJA_ECO = {"title": "Fundas a medida", "sheetId": 877828453, "values": [
    ["FORD"], _ENC[:3], _MEDIOS[:3],
    ["ECO SPORT 2003-2013", 100000, 110000],
    ["ECO KINECTIC 2013+", 200000, 220000],
    ["ECO KINECTIC 2000-2002", 300000, 330000],
]}


def item_eco(anio=None):
    consulta = {"producto": "fundas", "modelo": "ecosport kinetic", **({"anio": anio} if anio else {})}
    n = normalizar_entrada({"consultas": [consulta], "modalidad": "caba", "tipo_solicitud": "consulta"})
    assert n["ok"], n["errores"]
    return cotizar(n["entrada"], [HOJA_ECO], None)["items"][0]


def test_con_opciones_y_sin_anio_se_ofrecen_todas():
    item = item_eco()
    assert item["estado"] == "requiere_aclaracion"
    assert item["opciones"] == [{"modelo": "ECO SPORT 2003-2013"}, {"modelo": "ECO KINECTIC 2013+"},
                                {"modelo": "ECO KINECTIC 2000-2002"}]


@pytest.mark.parametrize("anio, fila", [(2008, "ECO SPORT 2003-2013"), (2015, "ECO KINECTIC 2013+"),
                                        (2001, "ECO KINECTIC 2000-2002")])
def test_con_opciones_el_anio_descarta_y_si_queda_una_sola_se_elige(anio, fila):
    item = item_eco(anio)
    assert (item["estado"], item["modelo"]) == ("cotizado", fila)


def test_con_opciones_si_el_anio_deja_mas_de_una_se_ofrecen_solo_esas():
    item = item_eco(2013)
    assert item["estado"] == "requiere_aclaracion" and "requiere_derivacion" not in item
    assert item["opciones"] == [{"modelo": "ECO SPORT 2003-2013"}, {"modelo": "ECO KINECTIC 2013+"}]


def test_con_opciones_si_el_anio_las_descarta_todas_es_anio_no_cubierto():
    item = item_eco(1990)
    assert item["motivo"] == ANIO_NO_CUBIERTO and item["requiere_derivacion"] == "revision_especial"


# --- Punto 3: no elegir una variante que contradice lo que dijo el cliente --------------------

def test_saveiro_cabina_simple_no_cotiza_la_doble_cabina():
    r, ctx = campana([{"producto": "fundas", "modelo": "Saveiro CABINA SIMPLE"}])
    assert ctx.sesion.salientes == [] and "requiere_derivacion" not in r
    assert r["estado"] == "no_disponible" and r["continuacion_obligatoria"] == SIN_MEDIDAS


@pytest.mark.parametrize("consulta, nombre", [
    ({"producto": "fundas", "modelo": "Saveiro"}, "Saveiro"),
    ({"producto": "fundas", "modelo": "Saveiro", "anio": 1997}, "Saveiro 1997"),
])
def test_saveiro_a_secas_se_cotiza_como_doble_cabina(consulta, nombre):
    # Pedido de Mateo del 30/11: sin «cabina simple», se cotiza la doble cabina (antes se
    # ofrecían «Saveiro DOBLE CABINA o Saveiro cross»). 8/12: se la nombra como la nombró el cliente.
    r, ctx = campana([consulta])
    assert "requiere_derivacion" not in r
    assert textos(ctx) == en_el_taller(f"El juego completo de fundas a medida para {nombre} (5 plazas) sale $155.000 "
                                       "por transferencia.")


@pytest.mark.parametrize("modelo, texto", [
    ("Saveiro doble cabina", "El juego completo de fundas a medida para Saveiro Doble Cabina (5 plazas) sale "
                             "$155.000 por transferencia."),
    ("Saveiro cross", "El juego completo de fundas a medida para Saveiro Cross (5 plazas) sale $156.000 por "
                      "transferencia."),
])
def test_saveiro_con_la_variante_nombrada_se_cotiza(modelo, texto):
    _, ctx = campana([{"producto": "fundas", "modelo": modelo}])
    assert textos(ctx) == en_el_taller(texto)


def item_de(hoja, consulta):
    """El motor solo sobre una hoja armada para la prueba."""
    n = normalizar_entrada({"consultas": [consulta], "modalidad": "caba", "tipo_solicitud": "consulta"})
    assert n["ok"], n["errores"]
    return cotizar(n["entrada"], [hoja], None)["items"][0]


def test_en_alfombra_la_cabina_llega_en_la_configuracion():
    hoja = {"title": "Termoformadas", "sheetId": 0, "values": [
        ["Marca", "Vehículo/Modelo", "EFECTIVO", "TRANSFERENCIA"],
        ["Toyota", "Toyota Hilux Cabina Simple", 40000, 44000],
        ["Toyota", "Toyota Hilux Cabina Doble", 50000, 55000]]}
    item = item_de(hoja, {"producto": "alfombra", "modelo": "Hilux", "configuracion": "cabina simple"})
    assert (item["estado"], item["modelo"]) == ("cotizado", "Toyota Hilux Cabina Simple")
    # Sin nombrar la cabina, es la doble cabina (pedido de Mateo del 30/11).
    item = item_de(hoja, {"producto": "alfombra", "modelo": "Hilux"})
    assert (item["estado"], item["modelo"]) == ("cotizado", "Toyota Hilux Cabina Doble")


def test_en_alfombra_la_cabina_coincide_aunque_la_planilla_la_escriba_al_reves():
    # La planilla escribe «DOBLE CABINA» y «CABINA SIMPLE»; el modelo manda «cabina doble».
    hoja = {"title": "Termoformadas", "sheetId": 0, "values": [
        ["Marca", "Vehículo/Modelo", "EFECTIVO", "TRANSFERENCIA"],
        ["Volkswagen", "Volkswagen Saveiro Doble Cabina", 40000, 44000],
        ["Volkswagen", "Volkswagen Saveiro Cabina Simple", 50000, 55000]]}
    item = item_de(hoja, {"producto": "alfombra", "modelo": "Saveiro", "configuracion": "cabina doble"})
    assert (item["estado"], item["modelo"]) == ("cotizado", "Volkswagen Saveiro Doble Cabina")
    # Con algo más que la cabina, la configuración sigue siendo un filtro por el nombre.
    item = item_de(hoja, {"producto": "alfombra", "modelo": "Saveiro", "configuracion": "cabina doble trasera"})
    assert item["motivo"] == CONFIGURACION_SIN_CONFIRMAR


def test_alfombra_con_una_cabina_que_la_fila_no_nombra_pasa_a_una_persona():
    # Cronos no tiene filas por cabina: «cabina simple» es una configuración que no coincide con nada.
    r, _ = campana([{"producto": "alfombra", "modelo": "Cronos", "configuracion": "cabina simple"}])
    assert pasa_a_una_persona(r) and r["items"][0]["motivo"] == CONFIGURACION_SIN_CONFIRMAR


def test_en_fundas_la_cabina_en_la_configuracion_tambien_elige_la_fila():
    # «cabina simple» no es una cobertura: se pregunta cuál, entre las de esa fila.
    r, _ = campana([{"producto": "fundas", "modelo": "Hilux", "configuracion": "cabina simple"}])
    assert r["continuacion_obligatoria"] == ("Para fundas, ¿cuál de estas opciones corresponde a tu vehículo: "
                                             "2 plazas o butaca y butacón?")


# --- Punto 4: no elegir por descarte una variante que el cliente no pidió ---------------------

@pytest.mark.parametrize("consulta", [
    {"producto": "fundas", "modelo": "Hilux", "anio": 2020},
    {"producto": "fundas", "modelo": "HILUX 2017"},                # copió la variante de otra hoja
    {"producto": "fundas", "modelo": "HILUX 2017", "anio": 2020},  # vale el año que dio el cliente
])
def test_hilux_de_un_anio_intermedio_es_la_doble_cabina_y_no_la_cabina_simple(consulta):
    # HILUX CABINA SIMPLE no tiene años en el nombre, pero el cliente no pidió cabina simple.
    # Regla de Mateo del 1/12: «2005/2015» vale de esos años en adelante, hasta la HILUX 2026.
    r, ctx = campana([consulta])
    assert r["estado"] == "cotizado" and r["items"][0]["modelo"] == "HILUX CABINA DOBLE - 2005/2015"
    assert "$210.000" in textos(ctx)[0] and "2005" not in textos(ctx)[0]  # no se le nombra otro año


def test_hilux_anterior_al_primer_anio_publicado_pasa_a_una_persona():
    r, ctx = campana([{"producto": "fundas", "modelo": "Hilux", "anio": 2000}])
    assert pasa_a_una_persona(r) and ctx.sesion.salientes == []
    assert r["items"][0]["motivo"] == ANIO_NO_CUBIERTO


def test_si_el_anio_del_cliente_no_es_el_escrito_en_el_modelo_vale_el_del_cliente():
    item = item_campana({"producto": "fundas", "modelo": "Duster 2017", "anio": 2010})
    assert (item["estado"], item["modelo"]) == ("cotizado", "DUSTER")


def test_hilux_cabina_simple_es_esa_fila():
    _, ctx = campana([{"producto": "fundas", "modelo": "Hilux cabina simple", "configuracion": "2 plazas"}])
    assert textos(ctx) == en_el_taller("El juego de fundas a medida para Hilux Cabina Simple (2 plazas) sale $112.000 "
                                       "por transferencia.")


def test_hilux_del_anio_de_la_fila_general_es_esa_fila():
    _, ctx = campana([{"producto": "fundas", "modelo": "Hilux", "anio": 2026}])
    assert textos(ctx) == en_el_taller("El juego completo de fundas a medida para Hilux 2026 (5 plazas) sale $211.000 "
                                       "por transferencia.")


def test_hilux_sin_nombrar_la_cabina_es_la_doble_cabina():
    # Pedido de Mateo del 30/11 (conversación 27): antes se ofrecían «HILUX CABINA DOBLE -
    # 2005/2015 o HILUX 2026 o HILUX CABINA SIMPLE». La cabina simple ya no se ofrece.
    # Acá la doble cabina vieja y la 2026 valen distinto: se pregunta el año, sin la lista.
    r, ctx = campana([{"producto": "fundas", "modelo": "Hilux"}])
    assert "requiere_derivacion" not in r and textos(ctx) == []
    assert r["continuacion_obligatoria"] == "De qué año es tu vehículo?" + " Pregunto para confirmar que contemos con las medidas para las fundas"
    # Con el año, es la doble cabina de ese año.
    r, ctx = campana([{"producto": "fundas", "modelo": "Hilux", "anio": 2015}])
    assert r["estado"] == "cotizado" and r["items"][0]["modelo"] == "HILUX CABINA DOBLE - 2005/2015"


def test_variantes_de_doble_cabina_que_valen_lo_mismo_se_cotizan_sin_preguntar():
    # Como en la planilla real: «HILUX CABINA DOBLE - 2005/2015» y «HILUX 2026» con el mismo precio.
    hoja = {"title": "Fundas a medida", "sheetId": 877828453, "values": [
        ["TOYOTA"], _ENC[:3], _MEDIOS[:3],
        ["HILUX CABINA DOBLE - 2005/2015", 100000, 110000],
        ["HILUX 2026", 100000, 110000],
        ["HILUX CABINA SIMPLE", 90000, 95000]]}
    item = item_de(hoja, {"producto": "fundas", "modelo": "Hilux"})
    assert (item["estado"], item["modelo"]) == ("cotizado", "HILUX CABINA DOBLE - 2005/2015")
    assert item["modelo_visible"] == "hilux cabina doble"  # sin los años de la fila
    item = item_de(hoja, {"producto": "fundas", "modelo": "Hilux cabina simple"})
    assert (item["estado"], item["modelo"]) == ("cotizado", "HILUX CABINA SIMPLE")


HOJA_HILUX = {"title": "Fundas a medida", "sheetId": 877828453, "values": [
    ["TOYOTA"], _ENC[:3], _MEDIOS[:3],
    ["HILUX CABINA DOBLE 2016+", 100000, 110000],
    ["HILUX 2005-2015", 200000, 220000]]}


def test_sin_nombrar_la_cabina_se_cotiza_la_doble_cabina_del_anio():
    # Pedido de Mateo del 30/11: sin «cabina simple», la fila de doble cabina se cotiza.
    item = item_de(HOJA_HILUX, {"producto": "fundas", "modelo": "Hilux", "anio": 2020})
    assert (item["estado"], item["modelo"]) == ("cotizado", "HILUX CABINA DOBLE 2016+")
    item = item_de(HOJA_HILUX, {"producto": "fundas", "modelo": "Hilux doble cabina", "anio": 2020})
    assert (item["estado"], item["modelo"]) == ("cotizado", "HILUX CABINA DOBLE 2016+")
    item = item_de(HOJA_HILUX, {"producto": "fundas", "modelo": "Hilux", "anio": 2010})
    assert (item["estado"], item["modelo"]) == ("cotizado", "HILUX 2005-2015")


HOJA_S10 = {"title": "Fundas a medida", "sheetId": 877828453, "values": [
    ["CHEVROLET"], _ENC[:3], _MEDIOS[:3],
    ["S-10 ( CABINA SIMPLE )", 100000, 110000],
    ["S-10 ( CABINA DOBLE ) 2012+", 200000, 220000]]}


def test_la_cabina_sin_anios_no_absorbe_el_anio_que_la_otra_no_cubre():
    item = item_de(HOJA_S10, {"producto": "fundas", "modelo": "S10", "anio": 2008})
    assert item["motivo"] == ANIO_NO_CUBIERTO and item["requiere_derivacion"] == "revision_especial"
    # Sin nombrar la cabina es la doble cabina (pedido de Mateo del 30/11); si la nombra, es esa.
    item = item_de(HOJA_S10, {"producto": "fundas", "modelo": "S10", "anio": 2015})
    assert (item["estado"], item["modelo"]) == ("cotizado", "S-10 ( CABINA DOBLE ) 2012+")
    item = item_de(HOJA_S10, {"producto": "fundas", "modelo": "S10 cabina simple", "anio": 2008})
    assert (item["estado"], item["modelo"]) == ("cotizado", "S-10 ( CABINA SIMPLE )")


# --- Punto 1: elegir una opción cuyo nombre está contenido en otra ----------------------------
# La herramienta recuerda qué opciones ofreció en la conversación. Si en un turno posterior
# llega el nombre exacto de una, es esa.

from agente.f7.precios.motor import clave_opcion  # noqa: E402

EL_208 = [{"producto": "fundas", "modelo": "208"}]
# Dos filas con distinto importe según el año: acá sí hay que preguntarlo.
UNA_DUSTER = [{"producto": "fundas", "modelo": "Duster"}]
# Pedido de Mateo del 1/12 (conversación 14): antes, «Para fundas, ¿cuál de estas opciones
# corresponde a tu vehículo: 208 GT o 208?» y «…: DUSTER o DUSTER 2017+?».
ANIO_DE_TU_VEHICULO = "De qué año es tu vehículo?"
# 8/12 (campaña del 6/12): el vehículo como lo nombró el cliente, con el año que dio (no el de la fila).
# 29/12: estas cotizaciones son para el taller, así que cierran con la pregunta del taller.
COTIZACION_208 = en_el_taller("El juego completo de fundas a medida para Peugeot 208 2019 (5 plazas) sale $158.000 por "
                              "transferencia.")
COTIZACION_DUSTER = en_el_taller(
    "El juego completo de fundas a medida para Duster 2012 (5 plazas) sale $170.000 por transferencia.")
COTIZACION_DUSTER_2019 = en_el_taller("El juego completo de fundas a medida para Duster 2019 (5 plazas) sale $175.000 "
                                      "por transferencia.")
# La fila «DUSTER 2017+» copiada por el modelo: el rango es de la planilla, no un año del cliente.
COTIZACION_DUSTER_2017 = en_el_taller("El juego completo de fundas a medida para Duster (5 plazas) sale $175.000 por "
                                      "transferencia.")


def test_el_208_se_cotiza_sin_preguntar_el_anio():
    # 17/12: con cualquier año se cotiza la fila «208» (la planilla no trae años para el 208 ni el
    # 208 GT). Preguntarlo no cambiaba nada; el 1/12 se preguntaba igual. El GT, solo si lo nombra.
    r, ctx = campana(EL_208)
    assert textos(ctx) == en_el_taller(COTIZACION_208[0].replace(" 2019", "")) and r["estado"] == "cotizado"
    r, ctx = campana([{"producto": "fundas", "modelo": "208", "anio": 2019}])
    assert textos(ctx) == COTIZACION_208 and r["items"][0]["modelo"] == "208"
    _, ctx = campana([{"producto": "fundas", "modelo": "208 GT"}])
    assert "$157.000" in textos(ctx)[0]


@pytest.mark.parametrize("respuesta, mensajes", [
    ({"modelo": "Duster", "anio": 2012}, COTIZACION_DUSTER),
    ({"modelo": "Duster", "anio": 2019}, COTIZACION_DUSTER_2019),
    ({"modelo": "DUSTER 2017+"}, COTIZACION_DUSTER_2017),  # el año llegó junto al modelo: no se vuelve a pedir
    ({"modelo": "duster 2017 +"}, COTIZACION_DUSTER_2017),
    ({"modelo": "Duster 2019"}, COTIZACION_DUSTER_2019),
])
def test_duster_pregunta_el_anio_y_con_el_anio_cotiza_la_fila_que_corresponde(respuesta, mensajes):
    sesion = SesionLocal(conversation_id=7)
    r, _ = campana([{"producto": "fundas", "modelo": "Duster"}], sesion)
    assert r["continuacion_obligatoria"] == ANIO_DE_TU_VEHICULO + " Pregunto para confirmar que contemos con las medidas para las fundas"
    _, ctx = campana([{"producto": "fundas", **respuesta}], sesion)
    assert textos(ctx) == mensajes


@pytest.mark.parametrize("primero, despues, cotizacion", [
    ("Renault Duster", {"modelo": "Renault Duster", "anio": 2019}, COTIZACION_DUSTER_2019),  # la marca no cambia el nombre
    ("Duster", {"modelo": "renault duster", "anio": 2012}, COTIZACION_DUSTER),
    ("Renault Duster", {"modelo": "Renault DUSTER 2017+"}, COTIZACION_DUSTER_2017),
])
def test_la_respuesta_del_anio_vale_con_o_sin_la_marca(primero, despues, cotizacion):
    sesion = SesionLocal(conversation_id=7)
    r, ctx = campana([{"producto": "fundas", "modelo": primero}], sesion)
    assert r["continuacion_obligatoria"] == ANIO_DE_TU_VEHICULO + " Pregunto para confirmar que contemos con las medidas para las fundas" and textos(ctx) == []
    _, ctx = campana([{"producto": "fundas", **despues}], sesion)
    assert textos(ctx) == en_el_taller(cotizacion[0].replace("para Duster", "para Renault Duster"))


def test_en_alfombra_ranger_sin_cabina_es_la_de_doble_cabina():
    # Pedido de Mateo del 30/11: antes se ofrecía «Ford Ranger Cabina Simple 2012 + o Ford Ranger
    # 2012 hasta 2022». La fila que no nombra la cabina es la de doble cabina: se cotiza.
    _, ctx = campana([{"producto": "alfombra", "modelo": "Ranger", "anio": 2015}])
    assert textos(ctx) == ["La alfombra termoformada para Ranger 2015 sale $55.000 por "
                           "transferencia."]


def test_el_rango_escrito_junto_al_modelo_alcanza_para_cotizar():
    # «Duster 2017+» ya dice el año: es la fila que arranca en 2017 (antes se ofrecían las dos).
    r, ctx = campana([{"producto": "fundas", "modelo": "DUSTER 2017+"}])
    assert r["estado"] == "cotizado" and textos(ctx) == COTIZACION_DUSTER_2017


def test_otra_llamada_en_el_mismo_turno_no_es_la_respuesta_del_cliente():
    _, ctx = campana(UNA_DUSTER)
    r, _ = campana(UNA_DUSTER, ctx=ctx)  # el modelo reintenta sin que el cliente haya visto la pregunta
    assert r["continuacion_obligatoria"] == ANIO_DE_TU_VEHICULO + " Pregunto para confirmar que contemos con las medidas para las fundas" and textos(ctx) == []
    assert "requiere_derivacion" not in r


def test_si_no_contesta_el_anio_la_pregunta_no_se_repite_y_pasa_a_una_persona():
    sesion = SesionLocal(conversation_id=7)
    campana(UNA_DUSTER, sesion)
    r, ctx = campana(UNA_DUSTER, sesion)  # el cliente contestó otra cosa y el modelo manda lo mismo
    assert pasa_a_una_persona(r) and textos(ctx) == []


def test_las_opciones_ofrecidas_antes_de_borrar_no_cuentan():
    sesion = SesionLocal(conversation_id=7)
    campana(UNA_DUSTER, sesion)
    sesion.epoca = sesion.nuevo_message_id()  # el cliente escribió «borrar»
    r, ctx = campana(UNA_DUSTER, sesion)
    assert r["continuacion_obligatoria"] == ANIO_DE_TU_VEHICULO + " Pregunto para confirmar que contemos con las medidas para las fundas" and textos(ctx) == []
    assert "requiere_derivacion" not in r


def test_si_despues_de_las_opciones_llega_el_anio_decide_el_anio():
    sesion = SesionLocal(conversation_id=7)
    campana([{"producto": "fundas", "modelo": "Duster"}], sesion)
    _, ctx = campana([{"producto": "fundas", "modelo": "Duster", "anio": 2019}], sesion)
    assert textos(ctx) == COTIZACION_DUSTER_2019


def test_las_opciones_ofrecidas_quedan_en_un_registro_de_la_sesion():
    # Las opciones se siguen ofreciendo cuando son dos vehículos distintos («Corolla Cross»).
    sesion = SesionLocal(conversation_id=7)
    r, _ = el_2111([{"producto": "funda baul", "modelo": "Corolla Cross"}], sesion)
    assert r["continuacion_obligatoria"].endswith("Corolla G12 o T-Cross?")
    memoria = sesion.registro("precios_aclaraciones")["0"]  # una entrada por época («borrar»)
    assert set(memoria["ofrecidas"]) == {clave_opcion("Corolla G12"), clave_opcion("T-Cross")}


def test_la_pregunta_del_anio_no_deja_opciones_anotadas():
    sesion = SesionLocal(conversation_id=7)
    campana(UNA_DUSTER, sesion)
    assert sesion.registro("precios_aclaraciones")["0"]["ofrecidas"] == {}


def test_el_motor_elige_por_nombre_solo_entre_las_ofrecidas():
    consulta = {"producto": "fundas", "modelo": "Duster"}
    assert item_campana(consulta)["estado"] == "requiere_aclaracion"
    assert item_campana(consulta, ofrecidas={"208"})["estado"] == "requiere_aclaracion"
    item = item_campana(consulta, ofrecidas={"duster", "duster 2017+"})
    assert (item["estado"], item["modelo"]) == ("cotizado", "DUSTER")


HOJA_2008 = {"title": "Fundas a medida", "sheetId": 877828453, "values": [
    ["PEUGEOT"], _ENC[:3], _MEDIOS[:3],
    ["2008 (Hasta Junio 2024)", 100000, 110000],
    ["2008 (Desde Julio 2024)", 200000, 220000]]}


def test_la_variante_elegida_no_se_vuelve_a_confirmar():
    # 2024 es el año de corte de las dos filas. Ronda del 14/12 (D2), decisión de Mateo: siempre se
    # define un modelo; antes, sin elegir, se pedía «el mes o la versión del vehículo».
    consulta = {"producto": "fundas", "modelo": "2008 (Desde Julio 2024)", "anio": 2024}
    ofrecidas = {clave_opcion("2008 (Hasta Junio 2024)"), clave_opcion("2008 (Desde Julio 2024)")}
    assert item_de(HOJA_2008, consulta)["estado"] == "cotizado"
    n = normalizar_entrada({"consultas": [consulta], "modalidad": "caba", "tipo_solicitud": "consulta"})
    item = cotizar(n["entrada"], [HOJA_2008], None, ofrecidas=ofrecidas)["items"][0]
    assert (item["estado"], item["modelo"]) == ("cotizado", "2008 (Desde Julio 2024)")


# --- Punto 6: no repetir la misma aclaración ---------------------------------------------------
# Si la herramienta está por devolver lo mismo que devolvió en el turno anterior en que se usó,
# no lo repite: la conversación pasa a una persona.

PARTNER_3_PLAZAS = [{"producto": "fundas", "modelo": "Partner", "configuracion": "3 plazas"}]
OPCIONES_PARTNER = "Para fundas, ¿cuál de estas opciones corresponde a tu vehículo: 5 plazas o 2 plazas?"


def test_la_misma_aclaracion_no_se_repite_y_pasa_a_una_persona():
    sesion = SesionLocal(conversation_id=7)
    r, _ = campana(PARTNER_3_PLAZAS, sesion)
    assert r["continuacion_obligatoria"] == OPCIONES_PARTNER and "requiere_derivacion" not in r  # primero pregunta
    # El cliente explica que son 3 asientos y el modelo manda lo mismo.
    r, ctx = campana(PARTNER_3_PLAZAS, sesion)
    assert pasa_a_una_persona(r) and textos(ctx) == []
    assert r["estado"] == "requiere_aclaracion" and r["envio"] == {"estado": "no_corresponde"}
    assert list(r) == ["estado", "items", "envio", "consultado_en", "metodo_pago", "pregunta_comercial_incluida",
                       "requiere_derivacion", "cotizacion_enviada", "continuacion_obligatoria", "instrucciones"]
    # Y si vuelve a salir, sigue sin repetirse.
    r, _ = campana(PARTNER_3_PLAZAS, sesion)
    assert pasa_a_una_persona(r)


def test_cuenta_la_aclaracion_aunque_el_pedido_venga_escrito_distinto():
    sesion = SesionLocal(conversation_id=7)
    campana(PARTNER_3_PLAZAS, sesion)
    r, _ = campana([{"producto": "fundas", "modelo": "Partner", "configuracion": "3 asientos"}], sesion)
    assert pasa_a_una_persona(r)


def test_otra_llamada_en_el_mismo_turno_no_cuenta_como_repeticion():
    # El cliente todavía no vio la pregunta: se le hace. Si en el turno siguiente vuelve a salir, no.
    _, ctx = campana(PARTNER_3_PLAZAS)
    r, _ = campana(PARTNER_3_PLAZAS, ctx=ctx)
    assert r["continuacion_obligatoria"] == OPCIONES_PARTNER and "requiere_derivacion" not in r
    r, _ = campana(PARTNER_3_PLAZAS, ctx.sesion)
    assert pasa_a_una_persona(r)


def test_si_en_el_medio_devolvio_otra_cosa_se_vuelve_a_preguntar():
    sesion = SesionLocal(conversation_id=7)
    campana(PARTNER_3_PLAZAS, sesion)
    r, _ = campana(UNA_DUSTER, sesion)
    assert r["continuacion_obligatoria"] == ANIO_DE_TU_VEHICULO + " Pregunto para confirmar que contemos con las medidas para las fundas"
    r, _ = campana(PARTNER_3_PLAZAS, sesion)
    assert r["continuacion_obligatoria"] == OPCIONES_PARTNER and "requiere_derivacion" not in r


def test_despues_de_borrar_la_aclaracion_se_vuelve_a_hacer():
    sesion = SesionLocal(conversation_id=7)
    campana(PARTNER_3_PLAZAS, sesion)
    sesion.epoca = sesion.nuevo_message_id()  # el cliente escribió «borrar»
    r, _ = campana(PARTNER_3_PLAZAS, sesion)
    assert r["continuacion_obligatoria"] == OPCIONES_PARTNER and "requiere_derivacion" not in r


def test_tampoco_se_le_pide_dos_veces_seguidas_que_repita_el_modelo():
    sesion = SesionLocal(conversation_id=7)
    r, _ = campana([{"producto": "fundas", "modelo": "Batimovil"}], sesion)
    assert r["continuacion_obligatoria"] == CONFUSION
    r, _ = campana([{"producto": "fundas", "modelo": "Batimobil"}], sesion)
    assert pasa_a_una_persona(r) and r["estado"] == "no_disponible"


def test_las_dos_preguntas_del_recorrido_se_siguen_haciendo():
    # El modelo y la modalidad se piden en el recorrido de venta: no cuentan como aclaración repetida.
    sesion = SesionLocal(conversation_id=7)
    for _ in range(2):
        r, _ = campana([{"producto": "fundas", "modelo": "Partner"}], sesion, modalidad="sin_confirmar")
        assert r["continuacion_obligatoria"] == herramienta.PREGUNTA_MODALIDAD and "requiere_derivacion" not in r
    for _ in range(2):
        r, _ = campana([{"producto": "fundas"}], sesion)
        assert r["continuacion_obligatoria"] == herramienta.PREGUNTA_MODELO and "requiere_derivacion" not in r


def test_una_cotizacion_en_el_medio_tampoco_es_repeticion():
    sesion = SesionLocal(conversation_id=7)
    campana(PARTNER_3_PLAZAS, sesion)
    r, _ = campana([{"producto": "fundas", "modelo": "Partner"}], sesion)
    assert r["estado"] == "cotizado" and r["continuacion_obligatoria"] == ""
    r, _ = campana(PARTNER_3_PLAZAS, sesion)
    assert r["continuacion_obligatoria"] == OPCIONES_PARTNER


# --- Punto 7: no volver a mandar la misma cotización ------------------------------------------
# Si el texto es idéntico al de la última cotización aceptada desde el último «borrar», no sale.

PARTNER = [{"producto": "fundas", "modelo": "Partner"}]
# 29/12: para el taller, con su pregunta de cierre.
COTIZACION_PARTNER = en_el_taller(
    "El juego completo de fundas a medida para Partner (5 plazas) sale $159.000 por transferencia.")


def test_la_misma_cotizacion_no_se_manda_dos_veces_en_la_conversacion():
    sesion = SesionLocal(conversation_id=7)
    r1, _ = campana(PARTNER, sesion)
    r2, ctx2 = campana(PARTNER, sesion)  # otro turno
    assert textos(ctx2) == COTIZACION_PARTNER  # salió una sola vez
    assert r2["estado"] == "cotizado" and "requiere_derivacion" not in r2
    assert r2["envio"] == {"estado": "omitido", "motivo": "cotizacion_ya_enviada",
                           "chatwoot_message_id": r1["envio"]["chatwoot_message_id"], "registro_confirmado": True}
    assert r2["cotizacion_enviada"] is True and r2["continuacion_obligatoria"] == ""
    assert sesion.registro("precios")[ctx2.solicitud_id("precios-v1")]["estado"] == "omitido"
    # Otra llamada dentro de ese turno y un tercer turno tampoco la mandan.
    r3, _ = campana(PARTNER, ctx=ctx2)
    assert r3["envio"]["estado"] == "omitido" and r3["continuacion_obligatoria"] == ""
    r4, _ = campana(PARTNER, sesion)
    assert r4["envio"]["motivo"] == "cotizacion_ya_enviada" and textos(ctx2) == COTIZACION_PARTNER


def test_si_la_cotizacion_cambia_se_manda():
    sesion = SesionLocal(conversation_id=7)
    campana(PARTNER, sesion)
    _, ctx = campana(PARTNER, sesion, metodo="efectivo")  # otro medio de pago: otro texto
    assert textos(ctx) == COTIZACION_PARTNER + en_el_taller(
        "El juego completo de fundas a medida para Partner (5 plazas) sale $149.000 en efectivo.")
    # Volver a la primera también se manda: la última aceptada es la de efectivo.
    r, ctx = campana(PARTNER, sesion)
    assert r["envio"]["estado"] == "aceptado" and textos(ctx)[4:] == COTIZACION_PARTNER


def test_despues_de_borrar_la_cotizacion_se_vuelve_a_mandar():
    sesion = SesionLocal(conversation_id=7)
    campana(PARTNER, sesion)
    sesion.epoca = sesion.nuevo_message_id()  # el cliente escribió «borrar»
    r, ctx = campana(PARTNER, sesion)
    assert r["envio"]["estado"] == "aceptado" and textos(ctx) == COTIZACION_PARTNER * 2


def test_una_cotizacion_que_no_llego_a_salir_se_manda_despues():
    sesion = SesionLocal(conversation_id=7, etiquetas=["humano"])
    r, _ = campana(PARTNER, sesion)
    assert r["envio"]["estado"] == "control_humano" and sesion.salientes == []
    sesion.etiquetas.clear()
    r, ctx = campana(PARTNER, sesion)
    assert r["envio"]["estado"] == "aceptado" and textos(ctx) == COTIZACION_PARTNER


def test_con_humano_la_cotizacion_repetida_sigue_siendo_silencio():
    sesion = SesionLocal(conversation_id=7)
    campana(PARTNER, sesion)
    sesion.etiquetas.append("humano")
    r, ctx = campana(PARTNER, sesion)
    assert r["envio"]["estado"] == "control_humano" and textos(ctx) == COTIZACION_PARTNER


def test_la_parcial_repetida_no_sale_y_su_aclaracion_pasa_a_una_persona():
    sesion = SesionLocal(conversation_id=7)
    consultas = PARTNER + PARTNER_3_PLAZAS  # una se cotiza; la otra pregunta «5 plazas o 2 plazas»
    r, _ = campana(consultas, sesion)
    assert r["estado"] == "parcial" and r["continuacion_obligatoria"] == OPCIONES_PARTNER
    r, ctx = campana(consultas, sesion)
    assert textos(ctx) == COTIZACION_PARTNER and r["envio"]["motivo"] == "cotizacion_ya_enviada"
    assert pasa_a_una_persona(r)


# --- Puntos 1, 6 y 7: bordes de la memoria de la conversación ---------------------------------

def test_lo_que_no_se_le_mostro_al_cliente_no_queda_como_ofrecido():
    sesion = SesionLocal(conversation_id=7)
    r, _ = campana([{"producto": "fundas", "modelo": "Suran", "anio": 2008}], sesion)
    assert pasa_a_una_persona(r) and r["items"][0]["opciones"]  # las variantes quedan como dato para el modelo
    assert sesion.registro("precios_aclaraciones")["0"]["ofrecidas"] == {}


def test_un_lote_anterior_a_borrar_no_toca_la_memoria():
    sesion = SesionLocal(conversation_id=7)
    ctx = contexto(sesion)
    sesion.epoca = sesion.nuevo_message_id()  # llegó «borrar» después del lote
    herramienta.ejecutar(pedido(UNA_DUSTER), ctx, leer_hojas=lector_campana)
    assert sesion.registro("precios_aclaraciones") == {}


def test_si_la_memoria_no_se_puede_leer_la_herramienta_contesta_igual():
    sesion = SesionLocal(conversation_id=7)
    sesion.registro("precios_aclaraciones")["0"] = {"otra": "cosa"}
    r, _ = campana(UNA_DUSTER, sesion)
    assert r["continuacion_obligatoria"] == ANIO_DE_TU_VEHICULO + " Pregunto para confirmar que contemos con las medidas para las fundas"
    r, ctx = campana(PARTNER, sesion)
    assert r["envio"]["estado"] == "aceptado" and textos(ctx) == COTIZACION_PARTNER


def test_el_medio_de_pago_sin_confirmar_repetido_sigue_pidiendo_la_derivacion():
    sesion = SesionLocal(conversation_id=7)
    r, _ = campana(PARTNER, sesion, metodo="debito")
    assert r["requiere_derivacion"] == "revision_especial"
    assert r["continuacion_obligatoria"] == "Ese medio de pago necesita confirmación de Candela."
    r, _ = campana(PARTNER, sesion, metodo="debito")
    assert pasa_a_una_persona(r) and r["estado"] == "metodo_no_confirmado"
    assert list(r).index("requiere_derivacion") < list(r).index("cotizacion_enviada")


# --- Corrección del 20/11: la cotización repetida vuelve a salir si el turno iba a quedar mudo ---
# No repetir la cotización está bien cuando el turno tiene otra cosa para decir. Si el cliente
# pide de nuevo el mismo precio y no hay nada más para mandarle, el turno la reenvía con esto.


def test_la_cotizacion_omitida_por_repetida_se_puede_volver_a_mandar():
    sesion = SesionLocal(conversation_id=7)
    campana(PARTNER, sesion)
    r2, ctx2 = campana(PARTNER, sesion)  # otro turno: se omite por repetida
    assert r2["envio"]["motivo"] == "cotizacion_ya_enviada" and textos(ctx2) == COTIZACION_PARTNER

    assert herramienta.reenviar_repetida(ctx2) is True

    assert textos(ctx2) == COTIZACION_PARTNER * 2  # la cotización y su pregunta, las dos otra vez
    assert {g.tipo for g in sesion.salientes} == {"cotizacion"}
    fila = sesion.registro("precios")[ctx2.solicitud_id("precios-v1")]
    assert fila["estado"] == "aceptado"
    assert fila["chatwoot_message_id"] == sesion.salientes[2].chatwoot_message_id
    # Una sola vez por turno.
    assert herramienta.reenviar_repetida(ctx2) is False and len(sesion.salientes) == 4
    # Y en el turno siguiente sigue sin repetirse sola.
    r3, _ = campana(PARTNER, sesion)
    assert r3["envio"]["motivo"] == "cotizacion_ya_enviada" and len(sesion.salientes) == 4


def test_sin_una_cotizacion_omitida_por_repetida_no_se_reenvia_nada():
    sesion = SesionLocal(conversation_id=7)
    _, ctx = campana(PARTNER, sesion)  # salió normalmente
    assert herramienta.reenviar_repetida(ctx) is False
    assert herramienta.reenviar_repetida(contexto(sesion)) is False  # un turno sin buscar_precio
    assert textos(ctx) == COTIZACION_PARTNER


def test_con_humano_la_cotizacion_repetida_no_se_reenvia():
    sesion = SesionLocal(conversation_id=7)
    campana(PARTNER, sesion)
    _, ctx2 = campana(PARTNER, sesion)
    sesion.etiquetas.append("humano")
    assert herramienta.reenviar_repetida(ctx2) is False and textos(ctx2) == COTIZACION_PARTNER


# --- Re-prueba del 20/11: la variante que ya se cotizó se reconoce por su nombre ---------------
# Onix 2021 se cotizó como «ONIX GEN 2 (2020+)». En el turno siguiente el modelo copió ese
# nombre sin repetir el año y la herramienta le pidió al cliente que confirmara el año.


def test_la_variante_ya_cotizada_se_reconoce_por_su_nombre_sin_repetir_el_anio():
    sesion = SesionLocal(conversation_id=7)
    r1, _ = campana([{"producto": "fundas", "modelo": "Onix", "anio": 2021}], sesion, modalidad="envio")
    assert r1["estado"] == "cotizado" and r1["items"][0]["modelo"] == "ONIX GEN 2 (2020+)"

    r2, _ = campana([{"producto": "fundas", "modelo": "ONIX GEN 2 (2020+)"}], sesion, metodo="efectivo")

    assert r2["estado"] == "cotizado", r2.get("continuacion_obligatoria")
    assert r2["envio"]["estado"] == "aceptado" and r2["continuacion_obligatoria"] == ""


def test_sin_haberla_cotizado_antes_la_variante_con_anios_se_cotiza_por_su_rango():
    # Desde el 1/12 el rango escrito junto al modelo («2020+») vale como el año (antes se pedía).
    r, _ = campana([{"producto": "fundas", "modelo": "ONIX GEN 2 (2020+)"}])
    assert r["estado"] == "cotizado" and r["items"][0]["modelo"] == "ONIX GEN 2 (2020+)"


# --- Re-prueba del 20/11 (C04): si algo no se puede resolver, pasa a una persona ya ------------
# Fundas para Suran (hay que elegir la variante), cubrevolante y una alfombra que la planilla no
# resuelve. Se probó preguntar primero la variante y derivar después: el modelo reintentó sin la
# configuración pedida («trasera») y cotizó una alfombra completa. Queda la regla simple.

ALFOMBRA_SIN_RESOLVER = {"producto": "alfombra", "modelo": "Cronos", "configuracion": "trasera"}


def test_si_un_item_no_se_puede_resolver_pasa_a_una_persona_aunque_otro_tenga_una_aclaracion():
    r, ctx = campana([{"producto": "fundas", "modelo": "Suran"}, {"producto": "cubrevolante"}, ALFOMBRA_SIN_RESOLVER],
                     tipo="combo")
    assert r["estado"] == "parcial" and pasa_a_una_persona(r)
    # Lo que sí se pudo cotizar le llega igual.
    assert "El cubrevolante sale $22.000 por transferencia." in textos(ctx)[0]


# --- Prueba de «romper el flujo» del 21/11: trabajos que son solo de taller -------------------
# Techo, paneles, relleno y espuma se hacen solo en el taller (guion). El agente preguntaba
# «envío o taller», en un caso justo después de que el cliente dijera que podía ir (R32, R44).

@pytest.mark.parametrize("consultas", [
    [{"producto": "otros", "modelo": "tapizado de techo"}],
    [{"producto": "tapiceria", "modelo": "Clio", "configuracion": "techo"}],
    [{"producto": "espuma", "modelo": "Clio", "configuracion": "asiento"}],
])
def test_los_trabajos_de_taller_se_cotizan_sin_preguntar_envio_o_taller(consultas):
    r, ctx, _ = correr(pedido(consultas), modalidad="sin_confirmar")
    assert r["estado"] == "cotizado", r
    assert _modalidad_cotizada(ctx) == "caba"


@pytest.mark.parametrize("consultas", [
    [{"producto": "otros", "modelo": "paneles de puerta"}],
    [{"producto": "espuma", "modelo": "Clio", "configuracion": "asiento"}],
])
def test_paneles_y_espuma_con_envio_avisan_que_son_solo_de_taller(consultas):
    r, ctx, _ = correr(pedido(consultas), modalidad="envio")
    assert r["continuacion_obligatoria"] == SOLO_EN_EL_TALLER and ctx.sesion.salientes == []


def test_un_trabajo_de_taller_junto_con_fundas_sigue_preguntando_la_modalidad():
    consultas = [{"producto": "otros", "modelo": "tapizado de techo"}, {"producto": "fundas", "modelo": "Clio"}]
    r, ctx, _ = correr(pedido(consultas), modalidad="sin_confirmar")
    assert r["estado"] == "requiere_modalidad" and ctx.sesion.salientes == []


# --- Prueba de «romper el flujo» del 21/11: aclaraciones de modelo ----------------------------
# Las filas están copiadas de la planilla real, con otros importes.

PLANILLA_2111 = [
    {"title": "Fundas a medida", "sheetId": 877828453, "values": [
        ["FORD"], _ENC, _MEDIOS,
        ["ECO SPORT", 140000, 150000, 80000, 90000],
        ["ECO KINECTIC", 141000, 151000, 81000, 91000],
        ["ECO TITANIUM", 142000, 152000, 82000, 92000],
        ["VOLKSWAGEN"], _ENC, _MEDIOS,
        ["Saveiro DOBLE CABINA", 145000, 155000, 85000, 95000],
        ["Saveiro cross", 146000, 156000, 86000, 96000],
        ["RENAULT"], _ENC, _MEDIOS,
        ["STEPWEEY", 147000, 157000, 87000, 97000],
        ["SANDERO ", 148000, 158000, 88000, 98000],
    ]},
    {"title": "TIPO TAPIZADO", "sheetId": 613213257, "values": [
        ["FIAT"], _ENC[:5], _MEDIOS[:5],
        ["Cronos  ", 300000, 310000, 150000, 160000],
    ]},
    {"title": "Termoformadas", "sheetId": 0, "values": [
        ["  Marca", "Vehículo/Modelo ", "EFECTIVO", "TRANSFERENCIA"],
        ["TOYOTA", "Toyota Hilux 05-15", 30000, 33000],
        ["Toyota ", "Toyota Hilux 2016+", 31000, 34000],
        ["Toyota ", "Toyota Hilux con Overmat 2016 +", 32000, 35000],
        ["Toyota ", "Toyota Hilux Cabina Simple 2016 +", 29000, 32000],
        ["Volkswagen", "Volkswagen Gol - Gol Trend 2007 - 2022 (sin posa vasos trasero)", 28000, 31000],
    ]},
    {"title": "Funda Baúl - Antiderrame", "sheetId": 941782890, "values": [
        ["FUNDA ANTIDERRAME BAÚL"],
        ["Marca", "Vehículo/Modelo ", "", "EFECTIVO", "TRANSFERENCIA"],
        ["TOYOTA", "Corolla G12", "", 17000, 21000],
        ["TOYOTA", "T-Cross", "", 17000, 21000],
        ["TOYOTA", "Taos", "", 17000, 21000],
    ]},
    {"title": "Otros", "sheetId": 59879218, "values": [
        ["OTROS ACCESORIOS"],
        ["Producto/servicio", "Valor EFECTIVO", "TRANSFERENCIA + 21%", "POSNET o CUOTAS 21% + 9%"],
        [],
        ["CUBRE VOLANTE", 20000, 22000, 25000],
        ["PANELES DE PUERTA", 70000, 77000, 85000],
    ]},
]


from agente.f7.precios.vehiculos import TEXTO_SIN_MEDIDAS, buscar  # noqa: E402


def lector_2111(titulos):
    return [copy.deepcopy(h) for h in PLANILLA_2111 if h["title"] in titulos]


def el_2111(consultas, sesion=None, modalidad="caba", texto="", **extra):
    """buscar_precio sobre esa planilla; `texto` es lo que escribió el cliente en este turno."""
    ctx = contexto(sesion, modalidad=modalidad)
    ctx.texto_cliente = texto
    return herramienta.ejecutar(pedido(consultas, **extra), ctx, leer_hojas=lector_2111), ctx


def test_ecosport_kinetic_es_la_fila_eco_kinectic():
    # R09: había dicho «kinetik» y le preguntaron «ECO SPORT o ECO KINECTIC?».
    r, ctx = el_2111([{"producto": "fundas", "modelo": "EcoSport Kinetic", "anio": 2014}])
    assert r["estado"] == "cotizado", r
    assert "KINECTIC" in r["items"][0]["modelo"].upper() and "para EcoSport Kinetic 2014 " in textos(ctx)[0]
    r, ctx = el_2111([{"producto": "fundas", "modelo": "ecosport"}])
    assert r["estado"] == "cotizado" and "KINECTIC" not in r["items"][0]["modelo"].upper()
    assert "para Ecosport (5 plazas)" in textos(ctx)[0]


def test_gol_saveiro_es_la_saveiro_y_con_marcas_distintas_se_sigue_preguntando():
    # Ronda del 14/12 (G1), decisión de Mateo: con dos modelos de la misma marca nombrados juntos
    # («Sandero Stepway», «Gol Saveiro») no se pregunta cuál: es el de la última palabra. Antes,
    # «dos modelos distintos en el mismo pedido: ahí sí se pregunta».
    filas = [{"modelo": "GOL", "marca": "volkswagen"}, {"modelo": "SAVEIRO", "marca": "volkswagen"}]
    assert buscar("gol saveiro", filas) == {"estado": "candidatas", "indices": [1]}
    assert buscar("saveiro gol", filas) == {"estado": "candidatas", "indices": [0]}
    # De marcas distintas son dos vehículos: ahí sí se pregunta.
    filas = [{"modelo": "PARTNER", "marca": "peugeot"}, {"modelo": "BERLINGO", "marca": "citroen"}]
    assert buscar("partner berlingo", filas)["indices"] == [0, 1]  # las dos: el motor ofrece la lista
    # Y otro vehículo que solo comparte una palabra no es el nombrado.
    filas = [{"modelo": "RANGER", "marca": "ford"}, {"modelo": "F-150 RAPTOR", "marca": "ford"}]
    assert buscar("ranger raptor", filas)["indices"] != [1]


def test_la_configuracion_unidad_no_es_una_configuracion():
    # R06: el modelo copió «Unidad» de la cotización anterior y la alfombra quedó «pendiente».
    sesion = SesionLocal(conversation_id=7)
    r, _ = el_2111([{"producto": "alfombra", "modelo": "Hilux", "anio": 2020, "configuracion": "cabina doble"}], sesion)
    assert r["estado"] == "cotizado", r
    r, ctx = el_2111([{"producto": "alfombra", "modelo": "Toyota Hilux 2016+", "configuracion": "Unidad", "cantidad": 1},
                      {"producto": "cubrevolante"}], sesion, tipo="combo")
    assert r["estado"] == "cotizado", r


def test_la_cabina_que_escribio_el_cliente_cuenta_aunque_el_modelo_no_la_pase():
    # R06: «es 2020 doble cabina» y volvió a preguntar si era la común o la cabina simple.
    r, ctx = el_2111([{"producto": "alfombra", "modelo": "Hilux", "anio": 2020}], texto="es 2020 doble cabina")
    assert r["estado"] == "cotizado", r
    assert "hilux 2016" in r["items"][0]["modelo"].lower() and "para Hilux 2020 " in textos(ctx)[0]
    # R40: dijo «Saveiro cabina simple» y le ofrecieron «DOBLE CABINA o Saveiro cross».
    r, ctx = el_2111([{"producto": "fundas", "modelo": "Saveiro", "configuracion": "2 plazas"}],
                     texto="necesito fundas solo para las dos butacas de adelante de una Saveiro cabina simple")
    assert r["estado"] == "no_disponible" and r["continuacion_obligatoria"] == TEXTO_SIN_MEDIDAS
    # Si nombra las dos cabinas (dos vehículos), no se adivina a cuál corresponde.
    r, _ = el_2111([{"producto": "alfombra", "modelo": "Hilux", "anio": 2020}],
                   texto="una hilux doble cabina y una ranger cabina simple")
    assert r["estado"] == "requiere_aclaracion"


def test_dos_palabras_que_son_dos_filas_distintas_se_siguen_preguntando():
    # R43 (funda de baúl para Corolla Cross: «Corolla G12 o T-Cross?») queda como estaba: no hay
    # manera segura de saber si la segunda palabra es otro auto o una versión (Corsa Classic).
    r, ctx = el_2111([{"producto": "funda baul", "modelo": "Corolla Cross"}])
    assert r["estado"] == "requiere_aclaracion" and textos(ctx) == []


def test_lo_que_no_esta_en_la_lista_pasa_a_una_persona_sin_texto_de_sistema():
    # R32: «No encontré ese modelo o producto en la lista consultada».
    r, ctx = el_2111([{"producto": "otros", "modelo": "tapizado de techo"}])
    assert r["continuacion_obligatoria"] == "" and r["requiere_derivacion"] == "revision_especial", r


def test_tipo_tapizado_sin_tarifa_para_ese_auto_no_le_dice_al_cliente_que_se_confundio():
    # R46: Sandero Stepway existe; lo que no hay es tipo tapizado para ese auto.
    r, _ = el_2111([{"producto": "tipo tapizado", "modelo": "Sandero Stepway"}], modalidad="envio")
    assert r["continuacion_obligatoria"] == TEXTO_SIN_MEDIDAS


def test_la_pregunta_por_el_anio_no_tiene_tono_de_sistema():
    # R26: «Confirmá el año del vehículo para esta variante publicada. Opción publicada: …».
    r, _ = el_2111([{"producto": "alfombra", "modelo": "Gol"}])
    assert r["estado"] == "requiere_aclaracion"
    assert r["continuacion_obligatoria"] == "De qué año es tu vehículo? Pregunto para confirmar que contemos con las medidas para la alfombra"


def test_un_servicio_que_no_esta_en_la_lista_no_aparece_en_la_cotizacion():
    # R32: «Producto o servicio para Tapizado de Techo: pendiente de confirmación». El 21/11 quedó
    # «Tapizado de Techo: pendiente de confirmación.» y esta prueba se llamaba
    # «test_un_servicio_pendiente_se_nombra_sin_producto_o_servicio_para». Pedido de Mateo del 24/11:
    # esa frase no sale nunca. Va solo lo cotizado y la conversación pasa a una persona.
    r, ctx = el_2111([{"producto": "otros", "modelo": "tapizado de techo"}, {"producto": "otros", "modelo": "paneles de puerta"}])
    assert textos(ctx) == ["Paneles de Puerta sale $77.000 por transferencia."]
    assert r["requiere_derivacion"] == "revision_especial"


def test_ecosport_kinetik_con_k_tambien_es_la_fila_eco_kinectic():
    # R09: el cliente escribió «ecoesport kinetik» y el modelo pasó «Ecosport Kinetik».
    r, ctx = el_2111([{"producto": "fundas", "modelo": "Ecosport Kinetik", "anio": 2014}])
    assert r["estado"] == "cotizado", r
    assert "KINECTIC" in r["items"][0]["modelo"].upper()


@pytest.mark.parametrize("producto", ["funda baul", "alfombra"])
def test_un_auto_que_no_esta_en_una_lista_corta_no_es_una_confusion_del_cliente(producto):
    # R41: funda de baúl para un Gol Power. La hoja no lo tiene; no es que el cliente escribió mal.
    r, ctx = el_2111([{"producto": producto, "modelo": "Gol Power" if producto == "funda baul" else "Duna"}])
    assert r["continuacion_obligatoria"] == "" and r["requiere_derivacion"] == "revision_especial", r
    assert textos(ctx) == []


def test_en_fundas_a_medida_lo_que_no_se_parece_a_nada_sigue_pidiendo_que_lo_repita():
    from agente.f7.precios.vehiculos import TEXTO_CONFUSION

    r, _ = el_2111([{"producto": "fundas", "modelo": "asdasd"}])
    assert r["continuacion_obligatoria"] == TEXTO_CONFUSION


# =============================================================================
# Pedido de Mateo del 24/11 (conversación 14 de Chatwoot)
# =============================================================================
# - «pendiente de confirmación» no sale nunca: la cotización trae solo lo que se pudo cotizar.
# - El mismo producto para varios vehículos: el primero completo y los demás en una línea corta.
# - El texto fijo de envío de las fundas a medida no se pierde por pedir además otro producto.
# - Con más de un vehículo en el pedido, la pregunta por el año dice de cuál.
# Las filas llevan los nombres de la planilla oficial; los importes son inventados.

PLANILLA_CONV14 = [
    {"title": "Fundas a medida", "sheetId": 877828453, "values": [
        ["TOYOTA"], _ENC, _MEDIOS,
        ["HILUX CABINA DOBLE - 2005/2015", 200000, 210000, 100000, 110000],
        ["HILUX 2026", 201000, 211000, 101000, 111000],
        ["HILUX CABINA SIMPLE ", "-", "-", 102000, 112000, 62000, 72000],
        ["JEEP"], _ENC, _MEDIOS,
        ["RENEGADE", 190000, 199000, 95000, 99000],
        ["FORD"], _ENC, _MEDIOS,
        ["ECO SPORT", 140000, 150000, 80000, 90000],
        ["PEUGEOT"], _ENC, _MEDIOS,
        ["PARTNER", 149000, 159000, 89000, 99000],
    ]},
    {"title": "TIPO TAPIZADO", "sheetId": 613213257, "values": [
        ["TOYOTA"], _ENC[:5], _MEDIOS[:5],
        ["HILUX 2017", 300000, 310000, 150000, 160000],
        ["HILUX 2013", 301000, 311000, 151000, 161000],
        ["JEEP"], _ENC[:5], _MEDIOS[:5],
        ["Renegade 2013", 302000, 312000, 152000, 162000],
        ["PEUGEOT"], _ENC[:5], _MEDIOS[:5],
        ["PARTNER 2018"],  # en la planilla esta fila no tiene importes
    ]},
    {"title": "Termoformadas", "sheetId": 0, "values": [
        ["Marca", "Vehículo/Modelo", "EFECTIVO", "TRANSFERENCIA"],
        ["Ford", "Ford EcoSport 2013 +", 30000, 33000],
        ["Dodge-Ram-Jeep ", "Jeep Renegade 2015 +", 31000, 34000],
        ["Toyota ", "Toyota Hilux 2016+", 32000, 35000],
    ]},
    {"title": "Otros", "sheetId": 59879218, "values": [
        ["OTROS ACCESORIOS"],
        ["Producto/servicio", "Valor EFECTIVO", "TRANSFERENCIA + 21%", "POSNET o CUOTAS 21% + 9%"],
        [],
        ["CUBRE VOLANTE", 20000, 22000, 25000],
    ]},
]
PENDIENTE = "pendiente de confirmaci"
ABONOS_ENVIO = ("Abonando en transferencia tenes un 10% de descuento realizando una seña en el encargo y el restante "
                "previo a su envio.(abonas en dos partes)\n\nTambién podes abonar en 3 cuotas sin interés los días "
                "miércoles y sábado en el precio indicado")
ANIO_DEL_VEHICULO = "De qué año es tu vehículo?"


def lector_conv14(titulos):
    return [copy.deepcopy(h) for h in PLANILLA_CONV14 if h["title"] in titulos]


def conv14(consultas, sesion=None, modalidad="envio", ctx=None, **extra):
    """buscar_precio sobre esa planilla. Cada llamada es un turno nuevo, salvo que se pase `ctx`."""
    ctx = ctx or contexto(sesion, modalidad=modalidad)
    return herramienta.ejecutar(pedido(consultas, **extra), ctx, leer_hojas=lector_conv14), ctx


def motor_conv14(consultas, modalidad="envio", tipo="consulta", **extra):
    """El motor solo sobre esa planilla: el resultado completo, con sus mensajes."""
    n = normalizar_entrada({**pedido(consultas, tipo=tipo, **extra), "modalidad": modalidad})
    assert n["ok"], n["errores"]
    return cotizar(n["entrada"], lector_conv14(n["hojas"]), None)


def globos(ctx):
    return [(g.tipo, g.texto) for g in ctx.sesion.salientes]


def como_cotizacion(mensajes):
    return [("cotizacion", texto) for texto in mensajes]


def sin_importes(r):
    """Lo que ve el modelo no trae importes (se saca la fecha de la consulta, que tiene números)."""
    visto = str({**r, "consultado_en": None})
    return "$" not in visto and not re.search(r"\d{3}\.\d{3}|\d{6}", visto)


# --- «pendiente de confirmación» no sale nunca -------------------------------------------------

@pytest.mark.parametrize("consultas, tipo, modalidad", [
    # conversación 14: uno cotiza y al otro le falta el año
    ([{"producto": "tipo tapizado", "modelo": "Hilux", "anio": 2017}, {"producto": "tipo tapizado", "modelo": "Renegade"}],
     "consulta", "caba"),
    ([{"producto": "cubrevolante"}, {"producto": "alfombra", "modelo": "Eco Sport"}], "consulta", "envio"),
    # uno cotiza y el otro tiene que elegir la variante
    ([{"producto": "fundas", "modelo": "Hilux"}, {"producto": "fundas", "modelo": "Renegade"}], "consulta", "envio"),
    # uno cotiza y el otro no está en la lista, no tiene precio o no cubre el año
    ([{"producto": "fundas", "modelo": "Renegade"}, {"producto": "fundas", "modelo": "Batimovil"}], "consulta", "caba"),
    ([{"producto": "fundas", "modelo": "Partner"}, {"producto": "tipo tapizado", "modelo": "Partner"}], "comparacion",
     "envio"),
    ([{"producto": "fundas", "modelo": "Partner"}, {"producto": "tipo tapizado", "modelo": "Partner", "anio": 2018}],
     "comparacion", "caba"),
    ([{"producto": "tipo tapizado", "modelo": "Hilux", "anio": 2017},
      {"producto": "tipo tapizado", "modelo": "Renegade", "anio": 2017}], "consulta", "caba"),
    ([{"producto": "cubrevolante"}, {"producto": "otros", "modelo": "tapizado de techo"}], "consulta", "caba"),
    ([{"producto": "cubrevolante"}, {"producto": "otros", "modelo": "tapizado de techo"}], "consulta", "envio"),
    # un combo que no se puede completar
    ([{"producto": "fundas", "modelo": "Renegade"}, {"producto": "alfombra", "modelo": "Renegade"}], "combo", "envio"),
    # ninguno cotiza
    ([{"producto": "fundas", "modelo": "Hilux"}, {"producto": "tipo tapizado", "modelo": "Renegade"}], "consulta", "caba"),
    ([{"producto": "fundas", "modelo": "Batimovil"}], "consulta", "envio"),
])
def test_pendiente_de_confirmacion_no_sale_en_ningun_camino(consultas, tipo, modalidad):
    res = motor_conv14(consultas, modalidad, tipo)
    r, ctx = conv14(consultas, modalidad=modalidad, tipo=tipo)
    al_cliente = [res["mensaje_cotizacion"] or "", *res["mensajes_cotizacion"], *textos(ctx),
                  r["continuacion_obligatoria"]]
    assert not any(PENDIENTE in t.lower() for t in al_cliente), al_cliente
    # En la cotización va solo lo que se pudo cotizar: ningún texto de motivo ni de opciones.
    motivos = [i["motivo"] for i in res["items"] if i.get("motivo")]
    assert not any(m in t for m in motivos for t in res["mensajes_cotizacion"])
    assert "Opciones:" not in (res["mensaje_cotizacion"] or "")
    assert len(res["mensajes_cotizacion"]) == len(ctx.sesion.salientes)


def test_si_nada_se_pudo_cotizar_no_hay_mensaje_de_cotizacion():
    # Antes el motor armaba «Fundas a medida para Hilux\nEncontré más de una variante…\nOpciones: …».
    # Ese texto nunca se mandaba, pero era el mensaje de la cotización: ahora no hay ninguno.
    res = motor_conv14([{"producto": "fundas", "modelo": "Hilux"}, {"producto": "tipo tapizado", "modelo": "Renegade"}],
                       "caba")
    assert res["estado"] == "requiere_aclaracion"
    assert res["mensaje_cotizacion"] is None and res["mensajes_cotizacion"] == []


def test_el_mensaje_de_la_cotizacion_es_la_union_de_sus_mensajes():
    res = motor_conv14([{"producto": "fundas", "modelo": "Renegade"}], "caba")
    assert res["mensajes_cotizacion"] == en_el_taller("El juego completo de fundas a medida para Renegade (5 plazas) "
                                                      "sale $199.000 por transferencia.")
    # 31/12: entero (con su pregunta) sigue siendo el que se compara para no repetir una cotización.
    assert res["mensaje_cotizacion"] == "\n\n".join(res["mensajes_cotizacion"])


# --- Fundas a medida con envío para varios vehículos (texto de Mateo) -------------------------

HILUX_Y_RENEGADE = [{"producto": "fundas", "modelo": "Hilux", "anio": 2026}, {"producto": "fundas", "modelo": "Renegade"}]
ENVIO_HILUX = ("El juego completo de fundas en cuero automotor y a medida tiene un valor de $211.000 para tu Hilux 2026 "
               "en el diseño y color que elijas.\n\nAbonando en transferencia tenes un 10% de descuento realizando una seña "
               "en el encargo y el restante previo a su envio.(abonas en dos partes)\n\nTambién podes abonar en 3 "
               "cuotas sin interés los días miércoles y sábado en el precio indicado")
ENVIO_RENEGADE = "Para tu Renegade tiene un valor de $199.000"


@pytest.mark.parametrize("metodo", [None, "cuotas"])
def test_dos_vehiculos_con_envio_el_primero_completo_y_el_otro_en_un_mensaje_aparte(metodo):
    r, ctx = conv14(HILUX_Y_RENEGADE, metodo=metodo)
    assert globos(ctx) == [("cotizacion", ENVIO_HILUX), ("cotizacion", ENVIO_RENEGADE)]
    assert r["estado"] == "cotizado" and r["cotizacion_enviada"] is True and r["continuacion_obligatoria"] == ""
    # El id que queda anotado es el del primer mensaje.
    assert r["envio"] == {"estado": "aceptado", "motivo": None, "registro_confirmado": True,
                          "chatwoot_message_id": ctx.sesion.salientes[0].chatwoot_message_id}
    assert sin_importes(r)
    fila = ctx.sesion.registro("precios")[ctx.solicitud_id("precios-v1")]
    assert fila["estado"] == "aceptado"
    assert fila["resultado"]["mensajes_cotizacion"] == [ENVIO_HILUX, ENVIO_RENEGADE]
    assert fila["resultado"]["mensaje_cotizacion"] == ENVIO_HILUX + "\n\n" + ENVIO_RENEGADE


def test_tres_vehiculos_con_envio_son_tres_mensajes():
    _, ctx = conv14(HILUX_Y_RENEGADE + [{"producto": "fundas", "modelo": "Partner"}])
    assert globos(ctx) == [("cotizacion", ENVIO_HILUX), ("cotizacion", ENVIO_RENEGADE),
                           ("cotizacion", "Para tu Partner tiene un valor de $159.000")]


def test_el_vehiculo_se_nombra_como_lo_paso_el_modelo():
    _, ctx = conv14([{"producto": "fundas", "modelo": "toyota hilux", "anio": 2026},
                     {"producto": "fundas", "modelo": "JEEP RENEGADE"}])
    assert [t.split("\n\n")[0] for t in textos(ctx)] == [
        "El juego completo de fundas en cuero automotor y a medida tiene un valor de $211.000 para tu Toyota Hilux 2026 "
        "en el diseño y color que elijas.",
        "Para tu Jeep Renegade tiene un valor de $199.000"]


def test_con_envio_si_un_vehiculo_tiene_que_elegir_la_variante_se_cotiza_el_otro_y_se_pregunta():
    # El caso de la conversación 14 con fundas a medida: la Hilux tiene tres variantes.
    r, ctx = conv14([{"producto": "fundas", "modelo": "Hilux"}, {"producto": "fundas", "modelo": "Renegade"}])
    # El pedido nombra dos vehículos: el texto dice de cuál es el precio.
    assert globos(ctx) == [("cotizacion", "El juego completo de fundas en cuero automotor y a medida tiene un valor de "
                                          "$199.000 para tu Renegade en el diseño y color que elijas.\n\n" + ABONOS_ENVIO)]
    assert r["estado"] == "parcial" and r["cotizacion_enviada"] is True and "requiere_derivacion" not in r
    # Pedido de Mateo del 30/11: la Hilux es doble cabina; como la vieja y la 2026 valen distinto
    # en esta hoja, se pregunta el año (antes, la lista de las tres variantes).
    assert r["continuacion_obligatoria"] == "De qué año es tu Hilux? Pregunto para confirmar que contemos con las medidas para las fundas"


def test_si_el_cliente_pide_otra_vez_el_precio_vuelven_a_salir_todos_los_mensajes():
    sesion = SesionLocal(conversation_id=7)
    conv14(HILUX_Y_RENEGADE, sesion)
    r2, ctx2 = conv14(HILUX_Y_RENEGADE, sesion)  # otro turno: la misma cotización no se repite sola
    assert r2["envio"]["motivo"] == "cotizacion_ya_enviada" and len(sesion.salientes) == 2

    assert herramienta.reenviar_repetida(ctx2) is True

    assert globos(ctx2) == [("cotizacion", ENVIO_HILUX), ("cotizacion", ENVIO_RENEGADE)] * 2
    fila = sesion.registro("precios")[ctx2.solicitud_id("precios-v1")]
    assert (fila["estado"], fila["chatwoot_message_id"]) == ("aceptado", sesion.salientes[2].chatwoot_message_id)
    assert herramienta.reenviar_repetida(ctx2) is False and len(sesion.salientes) == 4


def test_una_cotizacion_guardada_antes_del_cambio_se_reenvia_como_un_solo_mensaje():
    # Las conversaciones que ya están guardadas en producción no tienen `mensajes_cotizacion`.
    sesion = SesionLocal(conversation_id=7)
    campana(PARTNER, sesion)
    _, ctx2 = campana(PARTNER, sesion)
    for fila in sesion.registro("precios").values():
        fila["resultado"].pop("mensajes_cotizacion")
    assert herramienta.reenviar_repetida(ctx2) is True
    assert textos(ctx2) == [*COTIZACION_PARTNER, "\n\n".join(COTIZACION_PARTNER)]


def test_si_un_mensaje_de_la_cotizacion_no_sale_el_envio_queda_desconocido():
    sesion = SesionLocal(conversation_id=7)
    mandar = sesion.mandar

    def mandar_el_primero(tipo, texto="", **datos):
        if sesion.salientes:
            raise RuntimeError("se cortó")
        return mandar(tipo, texto, **datos)
    sesion.mandar = mandar_el_primero
    r, _ = conv14(HILUX_Y_RENEGADE, sesion)
    assert r["envio"] == {"estado": "desconocido", "motivo": "envio_no_confirmado", "chatwoot_message_id": None,
                          "registro_confirmado": True}
    assert r["continuacion_obligatoria"] == ERROR_ENVIO and len(sesion.salientes) == 1


def test_dos_vehiculos_que_el_cliente_nombro_igual_se_distinguen_por_su_anio():
    # Dos Duster de distinto año: «para tu Duster» y «Para tu Duster» no dirían cuál es cuál.
    _, ctx = campana([{"producto": "fundas", "modelo": "Duster", "anio": 2010},
                      {"producto": "fundas", "modelo": "Duster", "anio": 2019}], modalidad="envio")
    assert [t.split("\n\n")[0] for t in textos(ctx)] == [
        "El juego completo de fundas en cuero automotor y a medida tiene un valor de $170.000 para tu Duster 2010 en el "
        "diseño y color que elijas.",
        "Para tu Duster 2019 tiene un valor de $175.000"]


def test_el_mismo_vehiculo_pedido_dos_veces_se_cotiza_una_sola():
    _, ctx = conv14([{"producto": "fundas", "modelo": "Renegade"}, {"producto": "fundas", "modelo": "Jeep Renegade"}])
    assert globos(ctx) == [("cotizacion", "El juego completo de fundas en cuero automotor y a medida tiene un valor de "
                                          "$199.000 para tu Renegade en el diseño y color que elijas.\n\n" + ABONOS_ENVIO)]


# En la planilla hay filas que valen para más de un vehículo («Voyager / Grand Voyager»).
HOJA_VOYAGER = {"title": "Fundas a medida", "sheetId": 877828453, "values": [
    ["CHRYSLER"], _ENC, _MEDIOS,
    ["Voyager / Grand Voyager", 190000, 199000, 95000, 99000],
]}


def test_dos_vehiculos_que_comparten_la_fila_de_la_planilla_se_nombran_los_dos():
    # Si se tomaran como el mismo vehículo pedido dos veces, el segundo quedaría sin nombrar.
    ctx = contexto(modalidad="envio")
    consultas = [{"producto": "fundas", "modelo": "Voyager"}, {"producto": "fundas", "modelo": "Grand Voyager"}]
    herramienta.ejecutar(pedido(consultas), ctx, leer_hojas=lambda titulos: [copy.deepcopy(HOJA_VOYAGER)])
    assert [t.split("\n\n")[0] for t in textos(ctx)] == [
        "El juego completo de fundas en cuero automotor y a medida tiene un valor de $199.000 para tu Voyager en el "
        "diseño y color que elijas.",
        "Para tu Grand Voyager tiene un valor de $199.000"]


def test_con_humano_no_sale_ninguno_de_los_mensajes():
    sesion = SesionLocal(conversation_id=7, etiquetas=["humano"])
    r, _ = conv14(HILUX_Y_RENEGADE, sesion)
    assert r["envio"]["estado"] == "control_humano" and sesion.salientes == []


def test_una_cotizacion_de_varios_mensajes_tampoco_se_repite_sola_y_si_cambia_se_manda():
    sesion = SesionLocal(conversation_id=7)
    conv14(HILUX_Y_RENEGADE, sesion)
    r, _ = conv14(HILUX_Y_RENEGADE, sesion)  # otro turno, la misma cotización
    assert r["envio"]["motivo"] == "cotizacion_ya_enviada" and len(sesion.salientes) == 2
    r, ctx = conv14(HILUX_Y_RENEGADE[:1], sesion)  # ahora pide solo la Hilux: es otro texto
    assert r["envio"]["estado"] == "aceptado" and len(sesion.salientes) == 3
    assert textos(ctx)[-1].startswith("El juego completo de fundas en cuero automotor y a medida tiene un valor de "
                                      "$211.000 para tu Hilux 2026 en el diseño")


# --- El mismo producto para varios vehículos, en cualquier otro caso --------------------------

def test_dos_vehiculos_en_el_taller_el_segundo_va_corto_en_el_mismo_mensaje():
    r, ctx = conv14(HILUX_Y_RENEGADE, modalidad="caba")
    assert globos(ctx) == como_cotizacion(en_el_taller(
        "El juego completo de fundas a medida para Hilux 2026 (5 plazas) sale $211.000 por transferencia.\n\nPara tu "
        "Renegade sale $199.000."))
    assert r["estado"] == "cotizado" and r["continuacion_obligatoria"] == "" and sin_importes(r)


TAPIZADO_HILUX = {"producto": "tipo tapizado", "modelo": "Hilux", "anio": 2017}
TAPIZADO_HILUX_2017 = "El juego completo de fundas tipo tapizado para Hilux 2017 (5 plazas) sale $310.000 por transferencia."


@pytest.mark.parametrize("modalidad", ["caba", "envio"])
def test_tipo_tapizado_para_dos_vehiculos_el_segundo_va_corto(modalidad):
    # Tipo tapizado no lleva el texto fijo de envío: con envío sale igual que en el taller.
    _, ctx = conv14([TAPIZADO_HILUX, {"producto": "tipo tapizado", "modelo": "Renegade", "anio": 2013}],
                    modalidad=modalidad)
    cotizacion = TAPIZADO_HILUX_2017 + "\n\nPara tu Renegade 2013 sale $312.000."
    # 29/12: en el taller cierra con la pregunta del taller; con envío, no.
    assert globos(ctx) == como_cotizacion(en_el_taller(cotizacion) if modalidad == "caba" else [cotizacion])


@pytest.mark.parametrize("metodo, primero", [
    ("efectivo", "El juego completo de fundas a medida para Hilux 2026 (5 plazas) sale $201.000 en efectivo."),
    ("cuotas", "El juego completo de fundas a medida para Hilux 2026 (5 plazas) sale $211.000 en total, en 3 cuotas "
               "sin interés."),
])
def test_el_segundo_vehiculo_va_corto_con_cualquier_medio_de_pago(metodo, primero):
    _, ctx = conv14(HILUX_Y_RENEGADE, modalidad="caba", metodo=metodo)
    assert textos(ctx) == en_el_taller(
        primero + "\n\nPara tu Renegade sale " + ("$190.000" if metodo == "efectivo" else "$199.000") + ".")


def test_con_envio_dos_butacas_para_dos_vehiculos_no_llevan_el_texto_fijo():
    # El texto fijo de envío es del juego completo. Dos butacas siguen con su oración.
    _, ctx = conv14([{**c, "configuracion": "2 plazas"} for c in HILUX_Y_RENEGADE])
    assert textos(ctx) == ["El juego de fundas a medida para Hilux 2026 (2 plazas) sale $111.000 por transferencia."
                           "\n\nPara tu Renegade sale $99.000."]


def test_con_otra_cobertura_cada_vehiculo_lleva_su_oracion_completa():
    _, ctx = conv14([HILUX_Y_RENEGADE[0], {**HILUX_Y_RENEGADE[1], "configuracion": "2 plazas"}], modalidad="caba")
    assert textos(ctx) == en_el_taller(
        "El juego completo de fundas a medida para Hilux 2026 (5 plazas) sale $211.000 por transferencia.\n\nEl juego "
        "de fundas a medida para Renegade (2 plazas) sale $99.000 por transferencia.")


def test_con_mas_de_un_juego_cada_vehiculo_lleva_su_oracion_completa():
    _, ctx = conv14([{**c, "cantidad": 2} for c in HILUX_Y_RENEGADE], modalidad="caba")
    assert textos(ctx) == en_el_taller(
        "Los 2 juegos completos de fundas a medida para Hilux 2026 (5 plazas cada uno) salen $422.000 por "
        "transferencia en total ($211.000 por juego).\n\nLos 2 juegos completos de fundas a medida para Renegade (5 "
        "plazas cada uno) salen $398.000 por transferencia en total ($199.000 por juego).")


def test_con_dos_productos_y_dos_vehiculos_cada_producto_junta_sus_vehiculos():
    _, ctx = conv14([HILUX_Y_RENEGADE[0], {"producto": "alfombra", "modelo": "Renegade", "anio": 2020},
                     HILUX_Y_RENEGADE[1], {"producto": "alfombra", "modelo": "Hilux", "anio": 2020}], modalidad="caba")
    assert textos(ctx) == en_el_taller(
        "El juego completo de fundas a medida para Hilux 2026 (5 plazas) sale $211.000 por transferencia.\n\nPara tu "
        "Renegade sale $199.000.\n\nLa alfombra termoformada para Renegade 2020 sale $34.000 por transferencia.\n\n"
        "Para tu Hilux 2020 sale $35.000.")


def test_dos_variantes_del_mismo_vehiculo_se_nombran_por_la_fila():
    _, ctx = conv14([TAPIZADO_HILUX, {"producto": "tipo tapizado", "modelo": "Hilux", "anio": 2013}], modalidad="caba")
    assert textos(ctx) == en_el_taller(TAPIZADO_HILUX_2017 + "\n\nPara tu Hilux 2013 sale $311.000.")


def test_la_comparacion_de_las_dos_fundas_de_un_vehiculo_sigue_en_un_parrafo():
    _, ctx, _ = correr(pedido([{"producto": "fundas", "modelo": "Clio"}, {"producto": "tipo tapizado", "modelo": "Clio"}],
                              tipo="comparacion"), modalidad="caba")
    assert textos(ctx) == en_el_taller(
        "El juego completo de fundas a medida para Clio (5 plazas) sale $150.000 por transferencia. El juego completo "
        "de fundas tipo tapizado para Clio (5 plazas) sale $130.000 por transferencia.")


# --- El texto fijo de envío no se pierde por pedir además otro producto -----------------------

ENVIO_ECO_SPORT = ("El juego completo de fundas en cuero automotor y a medida tiene un valor de $150.000 para tu Eco "
                   "Sport en el diseño y color que elijas.\n\n" + ABONOS_ENVIO)


def test_fundas_y_cubrevolante_con_envio_las_fundas_conservan_su_texto():
    # Antes: «El juego completo de fundas a medida para Eco Sport (5 plazas) sale $150.000 por transferencia.»
    r, ctx = conv14([{"producto": "fundas", "modelo": "Eco Sport"}, {"producto": "cubrevolante"}])
    assert globos(ctx) == [("cotizacion", ENVIO_ECO_SPORT + "\n\nEl cubrevolante sale $22.000 por transferencia.")]
    assert r["estado"] == "cotizado" and r["continuacion_obligatoria"] == ""


def test_el_orden_del_pedido_se_respeta():
    _, ctx = conv14([{"producto": "cubrevolante"}, {"producto": "fundas", "modelo": "Eco Sport"}])
    assert textos(ctx) == ["El cubrevolante sale $22.000 por transferencia.\n\n" + ENVIO_ECO_SPORT]


@pytest.mark.parametrize("modelo, nombre", [("Ford Eco Sport", "Ford Eco Sport 2015"), ("ecosport", "Ecosport 2015"),
                                            ("eco sport 2015", "Eco Sport 2015")])
def test_el_mismo_vehiculo_escrito_de_otra_forma_no_cuenta_como_otro(modelo, nombre):
    # 8/12: cada producto nombra su vehículo como llegó en el pedido, con el año que dio el cliente.
    _, ctx = conv14([{"producto": "fundas", "modelo": "Eco Sport"}, {"producto": "alfombra", "modelo": modelo,
                                                                     "anio": 2015}])
    assert textos(ctx) == [ENVIO_ECO_SPORT + f"\n\nLa alfombra termoformada para {nombre} sale $33.000 por "
                                             "transferencia."]


def test_fundas_de_un_vehiculo_y_alfombra_de_otro_con_envio():
    _, ctx = conv14([HILUX_Y_RENEGADE[0], {"producto": "alfombra", "modelo": "Renegade", "anio": 2020}])
    assert textos(ctx) == [ENVIO_HILUX + "\n\nLa alfombra termoformada para Renegade 2020 sale $34.000 por "
                                         "transferencia."]


def test_fundas_para_dos_vehiculos_y_otro_producto_con_envio():
    # Lo que sigue a la línea corta del segundo vehículo va en otro mensaje, para que no se mezclen.
    _, ctx = conv14([{"producto": "cubrevolante"}, *HILUX_Y_RENEGADE, {"producto": "alfombra", "modelo": "Renegade",
                                                                      "anio": 2020}])
    assert textos(ctx) == ["El cubrevolante sale $22.000 por transferencia.\n\n" + ENVIO_HILUX, ENVIO_RENEGADE,
                           "La alfombra termoformada para Renegade 2020 sale $34.000 por transferencia."]


def test_la_comparacion_con_envio_lleva_el_texto_fijo_de_las_fundas():
    _, ctx = conv14([HILUX_Y_RENEGADE[0], TAPIZADO_HILUX], tipo="comparacion")
    assert textos(ctx) == [
        "El juego completo de fundas en cuero automotor y a medida tiene un valor de $211.000 para tu Hilux 2026 en el "
        "diseño y color que elijas.\n\n" + ABONOS_ENVIO + "\n\nEl juego completo de fundas tipo tapizado para Hilux 2017 "
        "(5 plazas) sale "
        "$310.000 por transferencia."]


def test_el_total_de_un_combo_con_envio_sigue_en_una_sola_oracion():
    # «Todo junto» es un total: no se desarma en el texto de las fundas más el resto.
    _, ctx = conv14([{"producto": "fundas", "modelo": "Eco Sport"}, {"producto": "cubrevolante"}], tipo="combo")
    assert textos(ctx) == ["Por el juego completo de fundas a medida (5 plazas) y el cubrevolante para tu Eco Sport, el "
                           "total de la compra es de $172.000 por transferencia."]


def test_cubrevolante_y_alfombra_con_envio_sale_el_cubrevolante_y_se_pregunta_el_anio():
    # Conversación 14: «El cubrevolante sale … \n\nAlfombra termoformada para Eco Sport: pendiente de confirmación.».
    r, ctx = conv14([{"producto": "cubrevolante"}, {"producto": "alfombra", "modelo": "Eco Sport"}])
    assert globos(ctx) == [("cotizacion", "El cubrevolante sale $22.000 por transferencia.")]
    assert r["estado"] == "parcial" and "requiere_derivacion" not in r
    assert r["continuacion_obligatoria"] == ANIO_DEL_VEHICULO + " Pregunto para confirmar que contemos con las medidas para la alfombra"  # un solo vehículo: la de siempre


# --- La pregunta por el año dice de qué vehículo ----------------------------------------------

def test_tipo_tapizado_para_dos_vehiculos_cotiza_uno_y_pregunta_el_anio_del_otro():
    # Conversación 14: «…Hilux 2017 (5 plazas) sale $786.500 por transferencia.\n\nFundas tipo tapizado para
    # Renegade: pendiente de confirmación.» y después «De qué año es tu vehículo?», sin decir cuál.
    sesion = SesionLocal(conversation_id=7)
    r, ctx = conv14([TAPIZADO_HILUX, {"producto": "tipo tapizado", "modelo": "Renegade"}], sesion, modalidad="caba")
    assert globos(ctx) == como_cotizacion(en_el_taller(TAPIZADO_HILUX_2017))
    assert r["estado"] == "parcial" and "requiere_derivacion" not in r
    assert r["continuacion_obligatoria"] == "De qué año es tu Renegade? Pregunto para confirmar que contemos con las medidas para las fundas tipo tapizado"
    # La variante que se le preguntó queda anotada como ofrecida, igual que con la pregunta de siempre.
    assert clave_opcion("Renegade 2013") in sesion.registro("precios_aclaraciones")["0"]["ofrecidas"]


@pytest.mark.parametrize("modelo, pregunta", [
    ("jeep renegade", "De qué año es tu Jeep Renegade? Pregunto para confirmar que contemos con las medidas para las fundas tipo tapizado"),
    ("RENEGADE", "De qué año es tu Renegade? Pregunto para confirmar que contemos con las medidas para las fundas tipo tapizado"),
])
def test_el_vehiculo_de_la_pregunta_es_el_que_paso_el_modelo(modelo, pregunta):
    r, _ = conv14([TAPIZADO_HILUX, {"producto": "tipo tapizado", "modelo": modelo}], modalidad="caba")
    assert r["continuacion_obligatoria"] == pregunta


def test_si_ninguno_cotiza_tambien_dice_de_que_vehiculo_es_el_anio():
    r, ctx = conv14([{"producto": "tipo tapizado", "modelo": "Renegade"}, {"producto": "tipo tapizado", "modelo": "Hilux"}],
                    modalidad="caba")
    assert ctx.sesion.salientes == [] and r["estado"] == "requiere_aclaracion"
    assert r["continuacion_obligatoria"] == "De qué año es tu Renegade? Pregunto para confirmar que contemos con las medidas para las fundas tipo tapizado"


@pytest.mark.parametrize("consultas", [
    [{"producto": "alfombra", "modelo": "Eco Sport"}],
    # dos productos para el mismo vehículo, o uno que no lleva vehículo: sigue habiendo uno solo
    [{"producto": "fundas", "modelo": "Eco Sport"}, {"producto": "alfombra", "modelo": "Ford Eco Sport"}],
    [{"producto": "fundas", "modelo": "Eco Sport"}, {"producto": "alfombra", "modelo": "Ecosport"}],  # junto o separado
    [{"producto": "cubrevolante"}, {"producto": "alfombra", "modelo": "Eco Sport"}],
])
def test_con_un_solo_vehiculo_la_pregunta_por_el_anio_sigue_igual(consultas):
    r, _ = conv14(consultas, modalidad="caba")
    assert r["continuacion_obligatoria"] == ANIO_DEL_VEHICULO + " Pregunto para confirmar que contemos con las medidas para la alfombra"


def test_la_pregunta_por_el_anio_tampoco_se_repite_dos_turnos_seguidos():
    sesion = SesionLocal(conversation_id=7)
    consultas = [TAPIZADO_HILUX, {"producto": "tipo tapizado", "modelo": "Renegade"}]
    conv14(consultas, sesion, modalidad="caba")
    r, _ = conv14(consultas, sesion, modalidad="caba")
    assert pasa_a_una_persona(r) and [g.texto for g in sesion.salientes] == en_el_taller(TAPIZADO_HILUX_2017)


def test_si_varios_necesitan_una_aclaracion_se_pregunta_de_a_una():
    r, ctx = conv14([{"producto": "fundas", "modelo": "Hilux"}, {"producto": "tipo tapizado", "modelo": "Renegade"}],
                    modalidad="caba")
    assert ctx.sesion.salientes == [] and r["continuacion_obligatoria"] == "De qué año es tu Hilux?" + " Pregunto para confirmar que contemos con las medidas para las fundas"


# --- Una fila sin importes no pregunta el año --------------------------------------------------
# Tipo tapizado para Partner: la planilla tiene «PARTNER 2018» sin ningún importe. Se le preguntaba
# el año al cliente y, cuando lo contestaba, la conversación pasaba a Candela igual. Desde el 29/12
# (Mateo) cuenta como que no están las medidas: se lo invita al taller a tomarlas.

def test_una_fila_sin_importes_no_pregunta_el_anio():
    r, ctx = conv14([{"producto": "tipo tapizado", "modelo": "Partner"}], modalidad="caba")
    assert invita_al_taller(r) and ctx.sesion.salientes == []
    assert (r["estado"], r["items"][0]["estado"]) == ("no_disponible", "no_encontrado")


@pytest.mark.parametrize("modalidad, mensajes", [
    ("caba", en_el_taller(
        "El juego completo de fundas a medida para Partner (5 plazas) sale $159.000 por transferencia.")),
    ("envio", ["El juego completo de fundas en cuero automotor y a medida tiene un valor de $159.000 para tu Partner en "
               "el diseño y "
               "color que elijas.\n\n" + ABONOS_ENVIO]),
])
def test_comparar_las_dos_fundas_cuando_tipo_tapizado_no_tiene_importes(modalidad, mensajes):
    r, ctx = conv14([{"producto": "fundas", "modelo": "Partner"}, {"producto": "tipo tapizado", "modelo": "Partner"}],
                    modalidad=modalidad, tipo="comparacion")
    assert globos(ctx) == como_cotizacion(mensajes)  # las fundas a medida se cotizan
    # Por el tipo tapizado se lo invita al taller (con envío, el turno lo cambia por el pase: ver
    # test_f7_recorrido_de_fundas.py).
    assert r["estado"] == "parcial" and invita_al_taller(r)


def test_una_fila_con_importes_sigue_preguntando_el_anio():
    r, _ = conv14([{"producto": "tipo tapizado", "modelo": "Renegade"}], modalidad="caba")
    assert "requiere_derivacion" not in r and r["continuacion_obligatoria"] == ANIO_DEL_VEHICULO + " Pregunto para confirmar que contemos con las medidas para las fundas tipo tapizado"


# --- La descripción le avisa al modelo que puede pedir varios vehículos juntos ----------------

def test_la_descripcion_dice_que_varios_vehiculos_van_en_una_sola_llamada():
    assert AVISO_VARIOS_VEHICULOS in DESCRIPCION_PEDIDO_BUSCAR_PRECIO
    assert "una consulta por vehículo" in DESCRIPCION_BUSCAR_PRECIO
    assert PENDIENTE not in (DESCRIPCION_BUSCAR_PRECIO + DESCRIPCION_PEDIDO_BUSCAR_PRECIO + INSTRUCCIONES).lower()


# -- Regla de Mateo (25/11): en TIPO TAPIZADO una fila con año vale desde ese año en adelante ----
# «Renegade 2013» cubre 2013 en adelante. Con dos filas del mismo vehículo, cada una cubre hasta
# el año anterior al de la siguiente (HILUX 2013: 2013 a 2016; HILUX 2017: 2017 en adelante).

def _tt(modelo, anio=None):
    return {"producto": "tipo tapizado", "modelo": modelo, **({"anio": anio} if anio else {})}


def test_tipo_tapizado_la_fila_con_anio_vale_desde_ese_anio_en_adelante():
    r, ctx = conv14([_tt("Renegade", 2017)], modalidad="caba")

    assert r["estado"] == "cotizado", r
    assert "$312.000" in textos(ctx)[0]
    assert "Renegade 2017" in textos(ctx)[0] and "2013" not in textos(ctx)[0], "no se le nombra un año que no es el suyo"


@pytest.mark.parametrize("anio, importe", [(2013, "$311.000"), (2016, "$311.000"), (2017, "$310.000"), (2024, "$310.000")])
def test_con_dos_filas_cada_una_cubre_hasta_el_anio_anterior_a_la_siguiente(anio, importe):
    r, ctx = conv14([_tt("Hilux", anio)], modalidad="caba")

    assert r["estado"] == "cotizado", r
    assert importe in textos(ctx)[0] and f"Hilux {anio}" in textos(ctx)[0]


def test_un_anio_anterior_al_primero_publicado_invita_al_taller():
    # 29/12 (Mateo): antes de ese año no hay medidas. Hasta ahí pasaba a una persona.
    r, ctx = conv14([_tt("Renegade", 2010)], modalidad="caba")

    assert r["estado"] != "cotizado" and textos(ctx) == []
    assert invita_al_taller(r)


def test_sin_el_anio_se_sigue_preguntando():
    r, _ = conv14([_tt("Renegade")], modalidad="caba")
    assert r["continuacion_obligatoria"] == ANIO_DEL_VEHICULO + " Pregunto para confirmar que contemos con las medidas para las fundas tipo tapizado"


def test_en_fundas_a_medida_la_fila_con_un_anio_tambien_vale_de_ese_anio_en_adelante():
    # El 25/11 la regla era solo de la hoja TIPO TAPIZADO. El 1/12 Mateo la pidió para todos los
    # productos: «HILUX 2026» de Fundas a medida cubre un 2027, y se le nombra con su año.
    r, ctx = conv14([{"producto": "fundas", "modelo": "Hilux", "anio": 2027}], modalidad="caba")
    assert r["estado"] == "cotizado" and "Hilux 2027" in textos(ctx)[0]


# =============================================================================
# Pedido de Mateo del 1/12 (conversación 14): varias opciones del mismo modelo
# =============================================================================
# «fundas para 208» → «Para fundas, cuál de estas opciones corresponde a tu vehículo: 208 GT o
# 208?», y después «Para alfombra, cuál de estas opciones corresponde a tu vehículo: Peugeot 208
# Generacion 1 (2014-2020) ALTERNATIVAS 13+ o Peugeot 208 Generacion 2 2020+?».
# Lo que pidió: con varias alternativas del mismo modelo, lo único que se pregunta es el año. Con
# el año se cotiza la fila que arranca en ese año o antes. Su ejemplo: «Tracker 2020 = 450.000,
# Tracker 2010 = 425.000; el cliente dice Tracker 2017 → la de 2010». En todos los productos.

_ENC_ALFOMBRA = ["Marca", "Vehículo/Modelo", "EFECTIVO", "TRANSFERENCIA"]
# El ejemplo de Mateo, en cada hoja. La cuarta columna dice cómo se nombra el Tracker 2017.
HOJAS_TRACKER = {
    "fundas": {"title": "Fundas a medida", "sheetId": 877828453, "values": [
        ["CHEVROLET"], _ENC[:3], _MEDIOS[:3],
        ["TRACKER 2020", 440000, 450000],
        ["TRACKER 2010", 415000, 425000]]},
    "tipo tapizado": {"title": "TIPO TAPIZADO", "sheetId": 613213257, "values": [
        ["CHEVROLET"], _ENC[:3], _MEDIOS[:3],
        ["Tracker 2020", 440000, 450000],
        ["Tracker 2010", 415000, 425000]]},
    "tapiceria": {"title": "TAPICERIA", "sheetId": 972378170, "values": [
        ["CHEVROLET"], _ENC_TAPICERIA[:3], _MEDIOS[:3],
        ["TRACKER 2020", 440000, 450000],
        ["TRACKER 2010", 415000, 425000]]},
    "alfombra": {"title": "Termoformadas", "sheetId": 0, "values": [
        _ENC_ALFOMBRA,
        ["Chevrolet", "Chevrolet Tracker 2020", 440000, 450000],
        ["Chevrolet", "Chevrolet Tracker 2010", 415000, 425000]]},
}
PRODUCTOS_TRACKER = sorted(HOJAS_TRACKER)


def tracker(producto, anio=None, modelo="Tracker"):
    return item_de(HOJAS_TRACKER[producto], {"producto": producto, "modelo": modelo, **({"anio": anio} if anio else {})})


@pytest.mark.parametrize("producto", PRODUCTOS_TRACKER)
def test_con_varias_opciones_del_mismo_modelo_solo_se_pregunta_el_anio(producto):
    item = tracker(producto)
    de_que = {"alfombra": "la alfombra", "fundas": "las fundas", "tapiceria": "el tapizado",
              "tipo tapizado": "las fundas tipo tapizado"}[producto]
    assert item["estado"] == "requiere_aclaracion" and item["motivo"] == "De qué año es tu vehículo? Pregunto para confirmar que contemos con las medidas para " + de_que
    assert "opciones" not in item and "requiere_derivacion" not in item  # la lista no viaja


@pytest.mark.parametrize("producto", PRODUCTOS_TRACKER)
@pytest.mark.parametrize("anio, fila, importe", [
    (2017, "2010", 425000),  # el ejemplo de Mateo: es «a partir de ese modelo»
    (2010, "2010", 425000), (2019, "2010", 425000),
    (2020, "2020", 450000), (2024, "2020", 450000),
])
def test_con_el_anio_se_cotiza_la_fila_que_arranca_en_ese_anio_o_antes(producto, anio, fila, importe):
    item = tracker(producto, anio)
    assert item["estado"] == "cotizado" and item["modelo"].lower().endswith(f"tracker {fila}")
    assert item["precios"]["transferencia"] == importe


@pytest.mark.parametrize("producto", PRODUCTOS_TRACKER)
def test_al_cliente_se_le_nombra_el_vehiculo_con_su_anio_y_no_con_el_de_la_fila(producto):
    item = tracker(producto, 2017)
    assert item["modelo_visible"].lower().endswith("tracker 2017")


@pytest.mark.parametrize("producto", PRODUCTOS_TRACKER)
def test_un_anio_anterior_a_todas_las_opciones_no_se_cotiza(producto):
    item = tracker(producto, 2008)
    if producto == "tipo tapizado":  # 29/12 (Mateo): no están las medidas, se lo invita al taller
        assert item["motivo"] == SIN_MEDIDAS and "requiere_derivacion" not in item
    else:
        assert item["motivo"] == ANIO_NO_CUBIERTO and item["requiere_derivacion"] == "revision_especial"


def test_el_anio_escrito_junto_al_modelo_tambien_decide():
    item = tracker("fundas", modelo="Tracker 2017")
    assert (item["estado"], item["modelo"]) == ("cotizado", "TRACKER 2010")


def test_por_la_herramienta_pregunta_el_anio_y_despues_cotiza():
    leer = lambda titulos: [copy.deepcopy(HOJAS_TRACKER["fundas"])]  # noqa: E731
    sesion = SesionLocal(conversation_id=7)
    r = herramienta.ejecutar(pedido([{"producto": "fundas", "modelo": "Tracker"}]), contexto(sesion), leer_hojas=leer)
    assert r["continuacion_obligatoria"] == "De qué año es tu vehículo?" + " Pregunto para confirmar que contemos con las medidas para las fundas" and sesion.salientes == []
    r = herramienta.ejecutar(pedido([{"producto": "fundas", "modelo": "Tracker", "anio": 2017}]), contexto(sesion),
                             leer_hojas=leer)
    assert r["estado"] == "cotizado"
    assert [g.texto for g in sesion.salientes] == en_el_taller(
        "El juego completo de fundas a medida para Tracker 2017 (5 plazas) sale $425.000 por transferencia.")


# -- Las filas de la conversación 14 ---------------------------------------------------------

HOJA_208_FUNDAS = {"title": "Fundas a medida", "sheetId": 877828453, "values": [
    ["PEUGEOT"], _ENC[:3], _MEDIOS[:3],
    ["208 GT ", 456000, 466092],
    [208, 417000, 427350]]}
HOJA_208_ALFOMBRA = {"title": "Termoformadas", "sheetId": 0, "values": [
    _ENC_ALFOMBRA,
    ["Peugeot", "Peugeot 208 Generacion 1 (2014-2020) ALTERNATIVAS 13+", 377000, 387079],
    ["Peugeot", "Peugeot 208 Generacion 2 2020+", 377000, 387079]]}


def test_el_208_de_fundas_cotiza_el_que_nombro_el_cliente_con_o_sin_anio():
    # La planilla no trae años para «208» y «208 GT»: el año no los distingue. Se cotiza el que
    # el cliente nombró tal cual, y el GT solo si lo nombra.
    item = item_de(HOJA_208_FUNDAS, {"producto": "fundas", "modelo": "208"})
    assert (item["estado"], item["modelo"], item["precios"]["transferencia"]) == ("cotizado", "208", 427350)
    item = item_de(HOJA_208_FUNDAS, {"producto": "fundas", "modelo": "208", "anio": 2019})
    assert (item["estado"], item["modelo"], item["precios"]["transferencia"]) == ("cotizado", "208", 427350)
    item = item_de(HOJA_208_FUNDAS, {"producto": "fundas", "modelo": "208 GT"})
    assert (item["estado"], item["modelo"], item["precios"]["transferencia"]) == ("cotizado", "208 GT", 466092)


def test_si_todas_las_opciones_valen_lo_mismo_se_cotiza_sin_preguntar():
    # Las dos generaciones del 208 valen lo mismo en alfombra: no hace falta el año para cotizar.
    item = item_de(HOJA_208_ALFOMBRA, {"producto": "alfombra", "modelo": "208"})
    assert item["estado"] == "cotizado" and item["precios"]["transferencia"] == 387079
    assert item["modelo_visible"] == "peugeot 208"  # como lo pidió el cliente, sin el rótulo de una generación


@pytest.mark.parametrize("anio, fila, visible", [
    (2016, "Peugeot 208 Generacion 1 (2014-2020) ALTERNATIVAS 13+", "Peugeot 208 Generacion 1 (2014-2020)"),
    (2013, "Peugeot 208 Generacion 1 (2014-2020) ALTERNATIVAS 13+", "Peugeot 208 Generacion 1 (2014-2020)"),
])
def test_alternativas_no_es_una_duda_y_no_se_le_muestra_al_cliente(anio, fila, visible):
    # Antes: «La descripción de años está incompleta o es ambigua. Hay que confirmar la variante.»
    item = item_de(HOJA_208_ALFOMBRA, {"producto": "alfombra", "modelo": "208", "anio": anio})
    assert (item["estado"], item["modelo"], item["modelo_visible"]) == ("cotizado", fila, visible)


def test_una_sola_fila_con_alternativas_pregunta_el_anio_y_cotiza():
    hoja = {"title": "Termoformadas", "sheetId": 0, "values": [
        _ENC_ALFOMBRA, ["Fiat", "Fiat 500 (2014+) ALTERNATIVA +2012", 377000, 387079]]}
    assert item_de(hoja, {"producto": "alfombra", "modelo": "Fiat 500"})["motivo"] == "De qué año es tu vehículo?" + " Pregunto para confirmar que contemos con las medidas para la alfombra"
    item = item_de(hoja, {"producto": "alfombra", "modelo": "Fiat 500", "anio": 2013})
    assert (item["estado"], item["modelo_visible"]) == ("cotizado", "Fiat 500 (2014+)")
    assert item_de(hoja, {"producto": "alfombra", "modelo": "Fiat 500", "anio": 2010})["motivo"] == ANIO_NO_CUBIERTO


# -- Rangos escritos, filas sin años y vehículos distintos ----------------------------------

HOJA_KANGOO = {"title": "TAPICERIA", "sheetId": 972378170, "values": [
    ["RENAULT"], _ENC_TAPICERIA[:3], _MEDIOS[:3],
    ["KANGO HASTA 2015", 800000, 834900],
    ["KANGO 2015 +", 1000000, 1076900]]}


@pytest.mark.parametrize("anio, fila", [(2010, "KANGO HASTA 2015"), (2015, "KANGO 2015 +"), (2021, "KANGO 2015 +")])
def test_entre_dos_filas_que_cubren_el_anio_gana_la_que_arranco_ultimo(anio, fila):
    item = item_de(HOJA_KANGOO, {"producto": "tapiceria", "modelo": "Kangoo", "anio": anio})
    assert (item["estado"], item["modelo"]) == ("cotizado", fila)


def test_los_rangos_escritos_no_se_estiran():
    # «SURAN 2017-2019» dice hasta cuándo: un 2021 no entra en «2017-2019» por la regla del año suelto.
    hoja = {"title": "Fundas a medida", "sheetId": 877828453, "values": [
        ["VOLKSWAGEN"], _ENC[:3], _MEDIOS[:3], ["SURAN 2017-2019", 143000, 153000]]}
    assert item_de(hoja, {"producto": "fundas", "modelo": "Suran", "anio": 2018})["estado"] == "cotizado"
    assert item_de(hoja, {"producto": "fundas", "modelo": "Suran", "anio": 2021})["motivo"] == ANIO_NO_CUBIERTO


@pytest.mark.parametrize("anio, estado, fila", [
    (2012, "cotizado", "SURAN 2009"), (2016, "cotizado", "SURAN 2009"), (2018, "cotizado", "SURAN 2017-2019"),
])
def test_suran_de_un_anio_intermedio_ya_no_pasa_a_una_persona(anio, estado, fila):
    item = item_campana({"producto": "fundas", "modelo": "Suran", "anio": anio})
    assert (item["estado"], item["modelo"]) == (estado, fila)


def test_lo_que_el_anio_no_distingue_y_nadie_nombro_pasa_a_una_persona():
    # Ninguna de las dos es «la que nombró el cliente»: no se elige por descarte ni se ofrece la lista.
    hoja = {"title": "Fundas a medida", "sheetId": 877828453, "values": [
        ["FORD"], _ENC[:3], _MEDIOS[:3],
        ["FOCUS 2", 417000, 427350],
        ["FOCUS 3", 456000, 466092]]}
    assert item_de(hoja, {"producto": "fundas", "modelo": "Focus"})["motivo"] == "De qué año es tu vehículo? Pregunto para confirmar que contemos con las medidas para las fundas"
    item = item_de(hoja, {"producto": "fundas", "modelo": "Focus", "anio": 2016})
    assert item["estado"] == "requiere_aclaracion" and item["requiere_derivacion"] == "revision_especial"
    item = item_de(hoja, {"producto": "fundas", "modelo": "Focus 3"})
    assert (item["estado"], item["modelo"]) == ("cotizado", "FOCUS 3")


HOJA_RAPTOR = {"title": "Termoformadas", "sheetId": 0, "values": [
    _ENC_ALFOMBRA,
    ["Ford", "Ford Raptor 2023+", 396000, 406040],
    ["Ford", "Ford F-150 Raptor 2020 +", 625000, 635220]]}


def test_otro_vehiculo_que_comparte_una_palabra_no_es_una_variante():
    # «Raptor» es «Ford Raptor 2023+». La F-150 Raptor es otro vehículo: el año no la elige.
    item = item_de(HOJA_RAPTOR, {"producto": "alfombra", "modelo": "Raptor", "anio": 2021})
    assert item["motivo"] == ANIO_NO_CUBIERTO and item["requiere_derivacion"] == "revision_especial"
    item = item_de(HOJA_RAPTOR, {"producto": "alfombra", "modelo": "Raptor", "anio": 2024})
    assert (item["estado"], item["modelo"]) == ("cotizado", "Ford Raptor 2023+")
    item = item_de(HOJA_RAPTOR, {"producto": "alfombra", "modelo": "F-150 Raptor", "anio": 2021})
    assert (item["estado"], item["modelo"]) == ("cotizado", "Ford F-150 Raptor 2020 +")


def test_dos_vehiculos_distintos_se_siguen_preguntando_con_la_lista():
    # «Corolla Cross» frente a «Corolla G12» y «T-Cross»: cada fila explica una palabra distinta.
    r, ctx = el_2111([{"producto": "funda baul", "modelo": "Corolla Cross"}])
    assert r["continuacion_obligatoria"] == ("Para funda baul, ¿cuál de estas opciones corresponde a tu vehículo: "
                                             "Corolla G12 o T-Cross?")
    assert "requiere_derivacion" not in r and textos(ctx) == []


def test_ranger_2015_6_son_dos_anios_y_no_una_descripcion_ambigua():
    hoja = {"title": "TIPO TAPIZADO", "sheetId": 613213257, "values": [
        ["FORD"], _ENC[:3], _MEDIOS[:3],
        ["Ranger 2024", 776000, 786500],
        ["RANGER 2015/6", 700000, 710000]]}
    item = item_de(hoja, {"producto": "tipo tapizado", "modelo": "Ranger", "anio": 2020})
    assert (item["estado"], item["modelo"], item["modelo_visible"]) == ("cotizado", "RANGER 2015/6", "RANGER 2020")
    assert item_de(hoja, {"producto": "tipo tapizado", "modelo": "Ranger", "anio": 2025})["modelo"] == "Ranger 2024"
    assert item_de(hoja, {"producto": "tipo tapizado", "modelo": "Ranger", "anio": 2012})["motivo"] == SIN_MEDIDAS


def test_el_peugeot_2008_mal_escrito_en_la_planilla_no_se_lee_como_un_anio():
    # Funda de baúl «PEUGUEOT 2008»: el 2008 es el modelo. Antes preguntaba el año del vehículo.
    hoja = {"title": "Funda Baúl - Antiderrame", "sheetId": 941782890, "values": [
        ["FUNDA ANTIDERRAME BAÚL"],
        ["Marca", "Vehículo/Modelo ", "", "EFECTIVO", "TRANSFERENCIA"],
        ["PEUGEOT", "PEUGUEOT 2008", "", 205000, 215622]]}
    item = item_de(hoja, {"producto": "funda baul", "modelo": "Peugeot 2008"})
    assert (item["estado"], item["modelo"]) == ("cotizado", "PEUGUEOT 2008") and "modelo_visible" not in item
