"""Recorrido de fundas (29/12/2026): todas las combinaciones de envío o taller y de medidas.

Mateo preguntó si el agente respeta el guion nuevo «si hay medidas o no las hay, si elige envío o
colocación, todas las variables». Se pasaron los autos de la planilla real por el recorrido y
aparecieron desvíos de lo que él había definido ese mismo día. Acá quedan las reglas suyas:

- Taller, elige tipo tapizado y «sus medidas no están»: no se cotiza y se lo invita al taller; el
  agente sigue atendiendo. Vale también cuando el modelo está en la lista pero no su año.
- Envío y un modelo que figura solo desde cierto año: «hay que preguntar el año».
- Figura en la lista quiere decir ese vehículo, no uno parecido (Gol no es Gol Trend).
- En el taller van siempre las dos opciones, también si antes había dicho envío.
- Cambiar de idea entre envío y taller cambia el recorrido.

Sin red y sin gastar tokens: el modelo es de mentira.
"""

from __future__ import annotations

import copy
import sys
from pathlib import Path

import pytest
from langchain_core.messages import AIMessage

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from agente.f7.fundas import butacas_de_otro, solo_nombra_el_vehiculo  # noqa: E402
from agente.f7.modalidad import modalidad_confirmada, respuesta_a_la_pregunta  # noqa: E402
from agente.f7.precios.motor import cotizar  # noqa: E402
from agente.f7.precios.vehiculos import buscar  # noqa: E402
from agente.f7.turno import AgenteF7  # noqa: E402
from test_f7_prueba_29_12 import pase  # noqa: E402
from test_f7_recorrido_de_fundas import (  # noqa: E402
    ANIO_PARA_LAS_FUNDAS,
    CUAL_DE_LAS_DOS,
    DISENO_O_VALOR,
    DOS_OPCIONES,
    MODALIDAD_EN_GLOBOS,
    NECESITARIA,
    NO_CAMBIA,
    PREGUNTA_MODALIDAD,
    PREGUNTA_TALLER,
    SIN_MEDIDAS,
    SOLO_FUNDAS,
    VIDEO_COMPARATIVO,
    VIDEO_DE_FUNDAS,
    cotizaciones,
    decir,
    piezas,
    precio,
    textos,
)
from test_f7_turno import ModeloFalso  # noqa: E402

# --- Una planilla inventada, con la forma y los rótulos de la real ----------------------------------
_ENC = ["Marca y Modelo de vehículo", "Juego completo (5 plazas)", "", "", "2 ASIENTOS INDIVIDUALES", ""]
_MEDIOS = ["", "EFECTIVO", "TRANSFERENCIA", "CREDITO", "EFECTIVO", "TRANF"]
_F = [330000, 363000, 427351, 260000, 336622]
_T = [490000, 539242, 634403, 370000, 479039]


def _bloque(marca, filas, juego):
    return [[marca], _ENC, _MEDIOS, *[[f, *juego] if isinstance(f, str) else f for f in filas]]


PLANILLA = [
    {"title": "Fundas a medida", "sheetId": 877828453, "values": [
        *_bloque("VOLKSWAGEN", ["GOL", "GOL TREND", "GOL COUNTRI", "SURAN 2017-2019", "SURAN 2009", "AMAROCK",
                                "POLO CLASIC ", "POLO TRACK", "POLO NUEVO / Confortline y demás ", "Sharan"], _F),
        *_bloque("FORD", ["ECO SPORT", "ECO KINECTIC", "RANGER", "NUEVA RANGER (2016+)"], _F),
        *_bloque("TOYOTA", ["HILUX CABINA DOBLE - 2005/2015", "HILUX 2026", "ETIOS NUEVO Y VIEJO "], _F),
        *_bloque("CHEVROLET", ["Tracker Gen 1 (2012 -2020)", "Tracker Gen 2 (2020 +)"], _F),
        *_bloque("FIAT", ["ARGO"], _F),
        *_bloque("PEUGEOT ", ["PARTNER"], _F),
        *_bloque("RENAULT", ["CLIO"], _F),
        *_bloque("CHERRY\t\t", [["TIGGO 3"], "TIGGO 3 - 5 "], _F),
        *_bloque("LAND ROVER", ["Range Rover"], _F)]},
    {"title": "TIPO TAPIZADO", "sheetId": 613213257, "values": [
        ["FUNDAS TIPO TAPIZADO - NUEVO SISTEMA"],
        *_bloque("FIAT", ["Argos"], _T),
        *_bloque("VOLKSWAGEN", ["Amarok V6", "AMAROK 2026", "AMAROK 2014", "GOL TREND ", "Polo Track 2026",
                                "SURAN 2009"], _T),
        *_bloque("FORD", ["Ranger 2024 ", "Eco Sport 05+", "Eco Sport 15+", "RANGER 2015/6"], _T),
        *_bloque("TOYOTA", ["Etios sedan", "ETIOS 2021 1.5x", "HILUX 2017", "HILUX 2013",
                            ["HILUX butaca y butacon "]], _T),
        *_bloque("PEUGEOT", [["PARTNER 2018 "]], _T),
        *_bloque("CHEVROLET", ["Tracker 2026"], _T)]},
]


def lector(titulos):
    return [copy.deepcopy(h) for h in PLANILLA if h["title"] in titulos]


def fundas(modelo, **mas):
    return {"producto": "fundas", "modelo": modelo, **mas}


def tapizado(modelo, **mas):
    return {"producto": "tipo tapizado", "modelo": modelo, **mas}


def hasta(consulta, modalidad, dicho=None):
    """El cliente pide fundas para su vehículo, elige envío o taller y el flujo le muestra lo que hay."""
    modelo = ModeloFalso(())
    a = AgenteF7(modelo, leer_hojas=lector)
    nombre = dicho or " ".join(str(consulta[k]) for k in ("modelo", "anio") if consulta.get(k))
    decir(a, modelo, f"hola, fundas para {nombre}, soy de lanus", AIMessage(PREGUNTA_MODALIDAD))
    r = decir(a, modelo, modalidad, precio(consulta, modalidad="caba" if "taller" in modalidad else "envio"),
              AIMessage(""))
    return a, modelo, r


def vio_las_dos(r):
    return textos(r) == [*DOS_OPCIONES, CUAL_DE_LAS_DOS] and piezas(r) == [VIDEO_COMPARATIVO]


def vio_solo_las_fundas(r):
    return textos(r) == [SOLO_FUNDAS, DISENO_O_VALOR] and piezas(r) == [VIDEO_DE_FUNDAS]


def sigue_atendiendo(a):
    return "humano" not in a.sesion.etiquetas


# --- Taller y «sus medidas no están»: se lo invita ---------------------------------------------------

@pytest.mark.parametrize("modelo, anio", [("ranger", 2012), ("tracker", 2023), ("hilux", 2010), ("ecosport", 2003)])
def test_en_el_taller_si_su_anio_no_figura_en_tipo_tapizado_se_lo_invita_a_tomar_las_medidas(modelo, anio):
    # El modelo está en la lista, pero desde un año posterior: pasaba a Candela sin respuesta.
    a, m, r = hasta(fundas(modelo, anio=anio), "en el taller")
    assert vio_las_dos(r)
    r = decir(a, m, "la segunda")
    assert textos(r) == [SIN_MEDIDAS] and cotizaciones(r) == []
    assert sigue_atendiendo(a)


@pytest.mark.parametrize("modelo, anio", [("ranger", 2018), ("tracker", 2026), ("hilux", 2015)])
def test_en_el_taller_si_su_anio_figura_en_tipo_tapizado_se_lo_cotiza(modelo, anio):
    a, m, _ = hasta(fundas(modelo, anio=anio), "en el taller")
    cotizacion, pregunta = cotizaciones(decir(a, m, "la segunda"))
    assert "tipo tapizado" in cotizacion and "$539.242" in cotizacion and pregunta == PREGUNTA_TALLER


def test_en_el_taller_si_dice_el_anio_recien_cuando_se_lo_preguntan_y_no_figura_tambien_se_lo_invita():
    a, m, r = hasta(fundas("tracker"), "en el taller")
    assert vio_las_dos(r)
    r = decir(a, m, "la segunda")
    assert textos(r) == ["De qué año es tu vehículo? Pregunto para confirmar que contemos con las medidas para las "
                         "fundas tipo tapizado"]
    r = decir(a, m, "2019", precio(tapizado("tracker", anio=2019), modalidad="caba"), AIMessage(SIN_MEDIDAS))
    assert textos(r) == [SIN_MEDIDAS] and sigue_atendiendo(a)


def test_en_el_taller_pide_el_precio_de_las_dos_y_su_anio_no_figura():
    # Va el precio de las que tienen medidas y la invitación por las otras.
    a, m, _ = hasta(fundas("ranger", anio=2012), "en el taller")
    r = decir(a, m, "cuanto sale cada una?")
    cotizacion, pregunta = cotizaciones(r)
    assert "$363.000" in cotizacion and "$539.242" not in cotizacion
    assert textos(r) == [SIN_MEDIDAS] and sigue_atendiendo(a)
    # 31/12: la pregunta de cierre va en su mensaje, después de todo lo que se le contestó.
    assert [g.texto for g in r.globos] == [cotizacion, SIN_MEDIDAS, pregunta] and pregunta == PREGUNTA_TALLER


@pytest.mark.parametrize("modelo", ["partner", "range rover"])
def test_en_el_taller_sin_precio_del_juego_completo_o_con_un_nombre_parecido_a_otro_tambien_se_lo_invita(modelo):
    # «PARTNER 2018» está en la hoja sin importes. A una Range Rover se le decía «Creo que tuviste una
    # confusion, repetime tu modelo de vehiculo», porque se parece a Ranger.
    a, m, r = hasta(fundas(modelo), "en el taller")
    assert vio_las_dos(r)
    r = decir(a, m, "la segunda")
    assert textos(r) == [SIN_MEDIDAS] and sigue_atendiendo(a)


def test_despues_de_la_invitacion_las_otras_se_cotizan():
    a, m, _ = hasta(fundas("ranger", anio=2012), "en el taller")
    decir(a, m, "la segunda")
    cotizacion, pregunta = cotizaciones(decir(a, m, "bueno, y la primera cuanto sale?"))
    assert "$363.000" in cotizacion and pregunta == PREGUNTA_TALLER


# --- Envío y un modelo que figura solo desde cierto año: se pregunta el año --------------------------

@pytest.mark.parametrize("modelo", ["ranger", "ecosport", "hilux", "tracker"])
def test_con_envio_se_pregunta_el_anio_si_el_modelo_figura_solo_desde_cierto_anio(modelo):
    # Con la Ranger no se preguntaba, porque todas sus filas valen lo mismo. Pero hay medidas desde
    # 2015: sin el año se le ofrecía (y cotizaba) el tipo tapizado a una de 2010.
    a, m, r = hasta(fundas(modelo), "con envio")
    assert textos(r) == ANIO_PARA_LAS_FUNDAS and piezas(r) == []


def test_un_polo_a_secas_puede_ser_un_polo_track():
    # En la lista está el «Polo Track 2026». Quien dice «polo» no aclaró cuál tiene: no se lo descarta.
    _, _, r = hasta(fundas("polo"), "con envio")
    assert textos(r) == ANIO_PARA_LAS_FUNDAS and piezas(r) == []


@pytest.mark.parametrize("anio, ve", [(2012, vio_solo_las_fundas), (2018, vio_las_dos)])
def test_con_el_anio_ve_lo_que_hay_para_su_vehiculo(anio, ve):
    a, m, _ = hasta(fundas("ranger"), "con envio")
    assert ve(decir(a, m, str(anio), precio(fundas("ranger", anio=anio)), AIMessage("")))


@pytest.mark.parametrize("modelo", ["gol trend", "etios", "amarok"])
def test_con_envio_no_se_pregunta_el_anio_si_alguna_fila_vale_para_cualquiera(modelo):
    _, _, r = hasta(fundas(modelo), "con envio")
    assert vio_las_dos(r)


def test_en_el_taller_no_se_pregunta_el_anio_si_no_cambia_nada():
    # Ahí las medidas se pueden tomar y el precio es el mismo: sigue la regla del 1/12.
    a, m, r = hasta(fundas("ranger"), "en el taller")
    assert vio_las_dos(r)
    cotizacion, pregunta = cotizaciones(decir(a, m, "la segunda"))
    assert "$539.242" in cotizacion and pregunta == PREGUNTA_TALLER


def test_tipo_tapizado_pedido_por_su_nombre_con_envio_tambien_pregunta_el_anio():
    r = cotizar({"consultas": [tapizado("ranger")], "modalidad": "envio", "tipo_solicitud": "consulta"},
                lector(["TIPO TAPIZADO"]))
    assert r["estado"] == "requiere_aclaracion"
    assert r["items"][0]["motivo"].startswith("De qué año es tu vehículo?")


# --- Figura ese vehículo, no uno parecido ------------------------------------------------------------

@pytest.mark.parametrize("modelo", ["gol", "vw gol", "gol country", "sharan", "polo classic"])
def test_con_envio_un_vehiculo_parecido_a_uno_de_la_lista_no_figura(modelo):
    # A un Gol se le ofrecía el tipo tapizado del Gol Trend y a una Sharan, el de la Suran.
    _, _, r = hasta(fundas(modelo), "con envio")
    assert vio_solo_las_fundas(r)


def test_en_el_taller_un_vehiculo_parecido_a_uno_de_la_lista_recibe_la_invitacion():
    a, m, r = hasta(fundas("gol"), "en el taller")
    assert vio_las_dos(r)
    r = decir(a, m, "la segunda")
    assert textos(r) == [SIN_MEDIDAS] and cotizaciones(r) == []


@pytest.mark.parametrize("modelo", ["gol trend", "goltrend", "argo", "amarok", "etios", "ranyer 2018", "ecosport kinetic 2016",
                                    "nueva ranger 2018"])
def test_escrito_de_otra_manera_o_con_su_version_sigue_figurando(modelo):
    nombre, _, anio = modelo.rpartition(" ")
    consulta = fundas(nombre, anio=int(anio)) if anio.isdigit() else fundas(modelo)
    _, _, r = hasta(consulta, "con envio")
    assert vio_las_dos(r)


def test_sin_la_hoja_de_fundas_a_medida_el_tipo_tapizado_se_cotiza_como_siempre():
    # La hoja de fundas a medida solo sirve para saber de qué vehículo se habla: si falta, no se traba.
    r = cotizar({"consultas": [tapizado("gol trend")], "modalidad": "caba", "tipo_solicitud": "consulta"},
                lector(["TIPO TAPIZADO"]))
    assert r["estado"] == "cotizado"


# --- Del envío al taller y del taller al envío -------------------------------------------------------

def test_si_pasa_al_taller_antes_del_precio_ve_las_dos_opciones():
    # Con envío vio solo las fundas a medida (su vehículo no figura). En el taller van siempre las dos.
    a, m, r = hasta(fundas("clio"), "con envio")
    assert vio_solo_las_fundas(r)
    assert vio_las_dos(decir(a, m, "mejor voy al taller"))  # lo muestra el código, sin el modelo
    cotizacion, pregunta = cotizaciones(decir(a, m, "la primera"))
    assert "$363.000" in cotizacion and pregunta == PREGUNTA_TALLER


@pytest.mark.parametrize("dice", ["mejor voy al taller", "mejor las coloco ahi, cuanto salen?"])
def test_si_pasa_al_taller_mientras_elegia_el_diseno_tambien_ve_las_dos(dice):
    a, m, _ = hasta(fundas("clio"), "con envio")
    decir(a, m, "quiero ver los diseños")
    assert vio_las_dos(decir(a, m, dice))


def test_si_pasa_al_taller_y_ademas_pregunta_algo_contesta_el_modelo_y_van_las_dos():
    a, m, _ = hasta(fundas("clio"), "con envio")
    r = decir(a, m, "mejor voy al taller, cuanto tardan en colocarlas?", precio(fundas("clio"), modalidad="caba"),
              AIMessage("La colocación lleva entre 2 y 3 horas"))
    assert textos(r)[-3:] == [*DOS_OPCIONES, CUAL_DE_LAS_DOS] and piezas(r) == [VIDEO_COMPARATIVO]


def test_el_cambio_vale_tambien_si_la_primera_eleccion_la_habia_leido_el_modelo():
    # «me queda comodo por mi laburo» no la reconoce el código: vale la que leyó el modelo y queda anotada.
    m = ModeloFalso(())
    a = AgenteF7(m, leer_hojas=lector)
    decir(a, m, "hola, fundas para clio")
    r = decir(a, m, "me queda comodo por mi laburo", precio(fundas("clio"), modalidad="caba"), AIMessage(""))
    assert a.sesion.registro("turno")["modalidad_leida"]["valor"] == "caba" and vio_las_dos(r)
    r = decir(a, m, "no puedo ir, me las mandas por envio?", precio(tapizado("clio")), AIMessage(""))
    assert vio_solo_las_fundas(r)
    r = decir(a, m, "el valor")
    (cotizacion,) = cotizaciones(r)
    assert "$363.000" in cotizacion and not cotizacion.endswith(PREGUNTA_TALLER)


def test_si_pasa_al_taller_con_el_precio_ya_dado_recibe_el_del_taller():
    a, m, _ = hasta(fundas("clio"), "con envio")
    decir(a, m, "el valor")
    r = decir(a, m, "y si voy al taller?", precio(fundas("clio"), modalidad="caba"), AIMessage(""))
    cotizacion, pregunta = cotizaciones(r)
    assert "$363.000" in cotizacion and pregunta == PREGUNTA_TALLER and piezas(r) == []


def test_si_no_puede_ir_al_taller_y_pide_que_se_las_manden_no_se_lo_vuelve_a_invitar():
    a, m, _ = hasta(fundas("clio"), "en el taller")
    assert textos(decir(a, m, "la segunda")) == [SIN_MEDIDAS]
    r = decir(a, m, "no puedo ir, me las mandas por envio?", precio(tapizado("clio")), AIMessage(""))
    assert vio_solo_las_fundas(r) and sigue_atendiendo(a)


# 30/12, conversación simulada de la Hilux: con las dos opciones a la vista pasó de envío a taller y no
# recibió nada. El modelo repetía bien la pregunta, pero el mismo mensaje no sale dos veces en 90 segundos.

@pytest.mark.parametrize("dice", [
    "sabes que mejor las coloco ahi, justo viajo a buenos aires", "mejor voy al taller", "al final voy yo",
    "prefiero ir al taller", "no mejor en el taller",
])
def test_si_pasa_al_taller_despues_de_ver_las_dos_se_le_repite_la_pregunta(dice):
    a, m, r = hasta(fundas("gol trend"), "con envio")
    assert vio_las_dos(r)
    r = decir(a, m, dice)  # lo contesta el código, sin el modelo
    assert textos(r) == [CUAL_DE_LAS_DOS] and piezas(r) == []
    cotizacion, pregunta = cotizaciones(decir(a, m, "me gusta la segunda"))
    assert "$539.242" in cotizacion and pregunta == PREGUNTA_TALLER


@pytest.mark.parametrize("dice", ["mejor mandamelas", "uh no puedo ir, mandamelas", "mejor por envio", "no mejor envio"])
def test_si_pasa_al_envio_despues_de_ver_las_dos_y_hay_medidas_se_le_repite_la_pregunta(dice):
    a, m, r = hasta(fundas("gol trend"), "en el taller")
    assert vio_las_dos(r)
    r = decir(a, m, dice)
    assert textos(r) == [CUAL_DE_LAS_DOS] and piezas(r) == []
    (cotizacion,) = cotizaciones(decir(a, m, "la segunda"))
    assert "$539.242" in cotizacion and not cotizacion.endswith(PREGUNTA_TALLER)


def test_si_pasa_al_envio_y_no_hay_medidas_de_tipo_tapizado_ve_solo_las_fundas_a_medida():
    # En el taller vio las dos. Con envío y sin medidas, el tipo tapizado no se le puede ofrecer.
    a, m, r = hasta(fundas("clio"), "en el taller")
    assert vio_las_dos(r)
    assert vio_solo_las_fundas(decir(a, m, "mejor mandamelas"))
    (cotizacion,) = cotizaciones(decir(a, m, "el valor"))
    assert "$363.000" in cotizacion and not cotizacion.endswith(PREGUNTA_TALLER)


def test_si_pasa_al_envio_y_las_medidas_dependen_del_anio_se_le_pregunta_al_elegir_el_tipo_tapizado():
    a, m, r = hasta(fundas("ranger"), "en el taller")
    assert vio_las_dos(r)
    assert textos(decir(a, m, "mejor mandamelas")) == [CUAL_DE_LAS_DOS]
    r = decir(a, m, "la segunda")
    assert cotizaciones(r) == [] and "De qué año es tu" in textos(r)[-1]


def test_si_pasa_al_taller_cuando_se_le_pregunto_el_anio_ve_las_dos_sin_tener_que_decirlo():
    # El año hacía falta para saber si se le puede mandar el tipo tapizado. En el taller van las dos igual.
    a, m, r = hasta(fundas("ranger"), "con envio")
    assert textos(r) == ANIO_PARA_LAS_FUNDAS
    assert vio_las_dos(decir(a, m, "mejor voy al taller"))


def test_el_cambio_se_nota_tambien_si_la_primera_eleccion_la_habia_leido_el_modelo_y_ya_vio_las_dos():
    m = ModeloFalso(())
    a = AgenteF7(m, leer_hojas=lector)
    decir(a, m, "hola, fundas para gol trend")
    r = decir(a, m, "me queda comodo por mi laburo", precio(fundas("gol trend"), modalidad="caba"), AIMessage(""))
    assert vio_las_dos(r) and a.sesion.registro("turno")["modalidad_leida"]["valor"] == "caba"
    assert textos(decir(a, m, "mejor mandamelas")) == [CUAL_DE_LAS_DOS]


@pytest.mark.parametrize("dice", [
    "mejor voy al taller, lo pienso y te aviso", "mejor voy al taller el sabado", "mejor voy al taller y sumale alfombras",
    "mejor voy al taller, cuanto tardan en colocarlas?",
])
def test_si_cambia_y_ademas_dice_otra_cosa_contesta_el_modelo_y_no_queda_en_silencio(dice):
    a, m, _ = hasta(fundas("gol trend"), "con envio")
    assert CUAL_DE_LAS_DOS in textos(decir(a, m, dice, AIMessage(CUAL_DE_LAS_DOS)))


@pytest.mark.parametrize("dice", [
    "mejor mandamelas", "no puedo ir, mandamelas", "no puedo ir, me las mandas por envio?", "y si me las mandas?",
    "me las podes mandar?", "no tengo como ir, me la mandan?", "no soy de ahi, mandan a salta?",
    "estoy en cordoba, no puedo ir. hacen envio?", "me quedan lejos, me las pueden enviar?", "podes mandarmelas?",
    # 30/12: también sin la coma después del «no».
    "no mejor envio", "no mejor mandamelas", "no prefiero que me las manden", "prefiero el envio", "envio mejor",
])
def test_habia_dicho_taller_y_pide_que_se_las_manden(dice):
    assert modalidad_confirmada(["fundas para gol trend", "en el taller", dice], dice) == "envio"


@pytest.mark.parametrize("dice", [
    "mejor las coloco ahi", "prefiero que me las coloquen ustedes", "al final voy yo", "mejor me acerco",
    "mejor paso por ahi y me las colocan",
    # 30/12: seguían con envío, y la cotización salía con el precio y el texto del envío.
    "prefiero ir al taller", "uh no, prefiero ir al taller", "prefiero ir para alla", "me conviene ir al taller",
    "mejor ir al taller", "sabes que, voy a ir al taller", "voy a ir yo mejor", "al final voy a ir",
    "no mejor en el taller", "no, en el taller mejor", "en el taller mejor", "mejor me las colocan ustedes",
    "prefiero colocarlas ahi", "mejor colocadas ahi", "mejor las llevo a colocar ahi",
])
def test_habia_dicho_envio_y_prefiere_el_taller(dice):
    assert modalidad_confirmada(["fundas para gol trend", "con envio", dice], dice) == "caba"


@pytest.mark.parametrize("antes, dice", [
    ("en el taller", "mandame la segunda"), ("en el taller", "mejor mandame fotos"), ("en el taller", "me mandas el video?"),
    ("en el taller", "me las mostras?"), ("en el taller", "hacen envios?"), ("en el taller", "no me las mandes"),
    ("en el taller", "me lo mandas por whatsapp?"), ("en el taller", "no puedo ir el sabado"),
    ("en el taller", "me mandas la ubicacion?"), ("en el taller", "no puedo ir hoy, me mandas los precios?"),
    ("con envio", "las coloco yo"), ("con envio", "la coloco yo mismo en casa"), ("con envio", "son faciles de colocar?"),
    ("con envio", "me acerco al correo a buscarlas"), ("con envio", "ahi te paso los datos"),
    ("con envio", "al final la primera"), ("con envio", "las colocan ustedes?"),
    ("con envio", "mejor voy con la primera"), ("con envio", "al final voy a pensarlo"),
    ("con envio", "paso a paso me explicas?"), ("con envio", "voy yo al correo a buscarlas"),
    ("en el taller", "tenes fotos? mandamelas"), ("en el taller", "me conviene ir o que me las manden?"),
    ("en el taller", "las fundas mandamelas a salta y la alfombra la retiro yo en el taller"),
    ("en el taller", "si no puedo ir ese dia me avisan?"), ("en el taller", "me la mandas?"),
    # 30/12
    ("con envio", "no mejor la segunda"), ("con envio", "prefiero colocarlas yo"),
    ("con envio", "mejor las coloco yo en casa"), ("con envio", "no voy a ir al taller"),
    ("con envio", "mejor no voy al taller"), ("con envio", "voy a ir viendo los colores"),
    ("con envio", "puedo ir al taller a verlas?"), ("con envio", "es mejor en el taller?"),
    ("con envio", "es mejor en el taller"), ("con envio", "que es mejor ir al taller"),
    ("con envio", "voy a ir a buscarlas al correo"), ("con envio", "prefiero ir pagando de a poco"),
    ("con envio", "no se si voy a ir"), ("con envio", "me las colocan ustedes?"),
    ("en el taller", "no mejor la primera"), ("en el taller", "no mejor mandame fotos"),
    ("en el taller", "prefiero la primera"), ("en el taller", "es mejor el envio?"),
    ("en el taller", "es mejor el envio"), ("en el taller", "no quiero envio"),
])
def test_eso_no_es_cambiar_de_idea(antes, dice):
    esperada = "caba" if "taller" in antes else "envio"
    assert modalidad_confirmada(["fundas para gol trend", antes, dice], dice) == esperada


def test_pedir_que_se_las_manden_sin_haber_elegido_sigue_como_estaba():
    # Regla del guion: preguntar por el envío antes de elegir no es elegir. Lo define Mateo.
    assert modalidad_confirmada(["fundas para gol trend", "me las mandan por correo?"],
                                "me las mandan por correo?") == "sin_confirmar"


# --- Una fila vacía no compite con la que tiene el precio ---------------------------------------------

def test_entre_una_fila_vacia_y_una_con_precio_del_mismo_modelo_vale_la_que_tiene_precio():
    # «TIGGO 3» está vacía y «TIGGO 3 - 5» tiene el precio: preguntaba el año y pasaba a Candela.
    r = cotizar({"consultas": [fundas("chery tiggo")], "modalidad": "envio", "tipo_solicitud": "consulta"},
                lector(["Fundas a medida"]))
    assert r["estado"] == "cotizado"
    assert r["items"][0]["precios"]["transferencia"] == 363000


# --- Un número suelto no dice qué vehículo es ----------------------------------------------------------

CON_NUMERO = [{"title": "Fundas a medida", "sheetId": 1, "values": [
    *_bloque("AUDI", ["St4/5/6"], _F), *_bloque("CITROEN", ["DS3"], _F), *_bloque("FORD", ["FOCUS 3"], _F),
    *_bloque("CHERY", [["TIGGO 3"], "TIGGO 3 - 5 "], _F),
    *_bloque("RENAULT", ["RENAUL 9-11-12-18-19-21"], _F)]}]


def cotizar_con_numero(modelo):
    return cotizar({"consultas": [fundas(modelo)], "modalidad": "envio", "tipo_solicitud": "consulta"},
                   copy.deepcopy(CON_NUMERO))["items"][0]


@pytest.mark.parametrize("modelo", ["mg 3", "kia 3", "bmw 3", "cooper 3", "serie 3", "modelo 3", "mg 5", "wingle 5"])
def test_un_vehiculo_que_no_esta_no_toma_el_precio_de_otro_por_el_numero(modelo):
    # «mg 3» tomaba el precio del Focus 3 y «mg 5», el del Audi St4/5/6: la hoja no conoce la palabra, se
    # descartaba y quedaba el número solo.
    item = cotizar_con_numero(modelo)
    assert item["estado"] == "no_encontrado"
    assert item["motivo"] == SIN_MEDIDAS


@pytest.mark.parametrize("modelo, rotulo, marca", [
    ("tiggo 4", "Rav 4", "toyota"), ("tiggo 7", "Golf 7", "volkswagen"),
    ("bmw serie 1", "Peugeot 208 Generacion 1 (2014-2020)", None)])
def test_vale_en_todas_las_hojas(modelo, rotulo, marca):
    # Tipo tapizado, funda de baúl y alfombras: también se cruzaban por el número.
    assert buscar(modelo, [{"modelo": rotulo, "marca": marca}])["estado"] == "no_encontrado"


@pytest.mark.parametrize("modelo, fila", [
    ("focus 3", "FOCUS 3"), ("tiggo 3", "TIGGO 3 - 5"), ("chery 5", "TIGGO 3 - 5"), ("ds 3", "DS3"),
    ("renault 9", "RENAUL 9-11-12-18-19-21"), ("audi 5", "St4/5/6")])
def test_el_numero_vale_si_el_cliente_nombro_el_modelo_o_su_marca(modelo, fila):
    item = cotizar_con_numero(modelo)
    assert item["estado"] == "cotizado"
    assert item["modelo"].strip() == fila


# --- Ronda corta contra el modelo real (29/12) --------------------------------------------------------

GOL = fundas("gol trend")


def hasta_la_modalidad(pedido="buen dia, fundas para gol trend", *del_modelo):
    modelo = ModeloFalso(())
    a = AgenteF7(modelo, leer_hojas=lector)
    decir(a, modelo, pedido, *del_modelo)
    return a, modelo


def dos_pases():
    return pase("revision_especial", "t1"), pase("revision_especial", "t2")


def test_el_pase_que_no_corresponde_no_se_hace_aunque_el_modelo_insista():
    # Un Corsa en el taller: las dos opciones ya iban a salir y el modelo pidió el pase dos veces. La
    # segunda valía: el cliente, que solo había dicho «colocadas», terminó en Candela sin verlas.
    a, m = hasta_la_modalidad()
    r = decir(a, m, "colocadas", precio(GOL, modalidad="caba"), *dos_pases(), AIMessage(""))
    assert vio_las_dos(r) and sigue_atendiendo(a)


@pytest.mark.parametrize("pedido", [
    "que tal, fundas para chery tiggo", "buenas tardes, busco fundas para una hilux 2018", "fundas etios",
    "hola cuanto salen las fundas para un gol trend?", "ola kiero fundas p mi ecosport 2015",
    "Hola! Buen día. Tienen fundas a medida para Ranger doble cabina?", "hola\nprecio\nfundas para un argo gracias",
    "hola tengo una amarok 2019, me pasas precio de las fundas por favor?", "fundas para vw goltrend",
    "hola necesito fundas para una hilux 2020 y un gol trend",
])
def test_fundas_y_el_vehiculo_la_pregunta_de_envio_o_taller_la_hace_el_codigo(pedido):
    # Lo primero del guion nuevo. «Que tal, fundas para chery tiggo», tres veces con el modelo real: dos
    # con texto de más y una pasó a Candela («Me equivoqué: pasé tu consulta al equipo sin que hiciera
    # falta»). La respuesta es siempre la misma frase: sale sin el modelo.
    modelo = ModeloFalso(())
    a = AgenteF7(modelo, leer_hojas=lector)
    assert textos(decir(a, modelo, pedido)) == MODALIDAD_EN_GLOBOS
    assert modelo.entradas == [] and sigue_atendiendo(a)
    # Y la charla sigue: el modelo ve lo que se dijo.
    vehiculo = {"producto": "fundas", "modelo": "etios"}
    assert vio_las_dos(decir(a, modelo, "en el taller", precio(vehiculo, modalidad="caba"), AIMessage("")))


def test_tambien_cuando_el_vehiculo_llega_despues():
    modelo = ModeloFalso(())
    a = AgenteF7(modelo, leer_hojas=lector)
    decir(a, modelo, "hola precio de las fundas", AIMessage("Qué modelo de vehículo buscas proteger y renovar?"))
    assert textos(decir(a, modelo, "es para un etios 2018")) == MODALIDAD_EN_GLOBOS
    # Ya se la hizo una vez: si insiste con el precio van las frases de Mateo.
    assert textos(decir(a, modelo, "y cuanto salen?")) == [NECESITARIA]


@pytest.mark.parametrize("pedido", [
    "hola, fundas para etios. tienen garantia?", "fundas con el logo de mi empresa para etios",
    "fundas para una flota de etios", "hola fundas y alfombras para etios", "fundas solo delanteras para etios",
    "hola fundas para moto", "hola, fundas para un byd dolphin", "hola fundas para etios, soy de capital",
    "fundas completas para etios", "fundas para etios de cuerina?", "fundas para etios son impermeables?",
    "no quiero fundas para etios", "fundas para etios, no me mandes videos", "fundas para mi sillon",
])
def test_si_el_mensaje_trae_otra_cosa_contesta_el_modelo(pedido):
    modelo = ModeloFalso(())
    a = AgenteF7(modelo, leer_hojas=lector)
    decir(a, modelo, pedido, AIMessage(PREGUNTA_MODALIDAD))
    assert len(modelo.entradas) == 1


PREGUNTA_VEHICULO = "Qué modelo de vehículo buscas proteger y renovar?"
RETAPIZAR = "Quisieras cambiar tu tapizado o protegerlo con unas fundas que se colocan por encima?"


@pytest.mark.parametrize("antes, contesto, dice", [
    # Ya había elegido el taller: con el vehículo se le muestran las opciones, no se le pregunta de nuevo.
    ("hola, busco fundas, las coloco en el taller", PREGUNTA_VEHICULO, "un etios"),
    # Esa pregunta ya se le hizo.
    ("hola, fundas para etios, soy de lanus", PREGUNTA_MODALIDAD, "perdon, es un gol trend"),
    # Había pedido un video y todavía no lo recibió.
    ("hola quiero retapizar, me mandas un video?", RETAPIZAR, "fundas a medida para un etios"),
    # Busca otra cosa: a la tapicería nunca se le pregunta envío o taller.
    ("hola quiero cambiar el tapizado", RETAPIZAR, "un etios"),
    ("hola, precio de alfombras", PREGUNTA_VEHICULO, "un etios"),
])
def test_si_la_charla_viene_de_otro_lado_el_vehiculo_solo_lo_contesta_el_modelo(antes, contesto, dice):
    a, m = hasta_la_modalidad(antes, AIMessage(contesto))
    decir(a, m, dice, AIMessage("dale"))
    assert len(m.entradas) == 2


def test_el_codigo_hace_esa_pregunta_una_sola_vez():
    a, m = hasta_la_modalidad("hola, fundas para etios")
    decir(a, m, "que garantia tienen?", AIMessage("Contas con garantía de fabricación por un año"))
    decir(a, m, "perdon, es un gol trend", AIMessage(PREGUNTA_MODALIDAD))
    assert len(m.entradas) == 2


def test_con_el_taller_dicho_antes_y_el_vehiculo_despues_van_las_dos_opciones():
    a, m = hasta_la_modalidad("hola, busco fundas, las coloco en el taller", AIMessage(PREGUNTA_VEHICULO))
    assert vio_las_dos(decir(a, m, "un etios", precio(fundas("etios"), modalidad="caba"), AIMessage("")))


# Con la lista real, por parecido, «empresa» era un Impreza, «moto» un Mito y «delanteras» un Elantra.
LISTA = [{"title": "Fundas a medida", "sheetId": 877828453, "values": _bloque("FIAT", [
    "IDEA", "LINEA", "PUNTO", "MITO", "IMPREZA", "ELANTRA", "VENTO", "SANTA FE", "TRANSPORTER", "ETIOS", "GOL", "GOL TREND",
    "ECO SPORT", "STEPWEEY", "FOCUS 2", "TIGGO 3", "208", "CLIO", "HILUX"], _F)}]


def lista(titulos):
    return copy.deepcopy(LISTA)


@pytest.mark.parametrize("dice", [
    "hola hacen fundas para moto?", "fundas para mi empresa", "fundas delanteras para etios", "que clase de fundas tienen?",
    "tienen idea del precio de las fundas?", "venden fundas en linea?", "precio de fundas para santa fe",
    "fundas para transporte escolar", "quiero 2 fundas para etios", "fundas premium para etios", "fundas para un auto",
    "fundas para etios en el taller", "en el punto de venta", "cuanto es todo junto?", "precio de las fundas", "hola",
    "fundas para 2008", "fundas y alfombra para gol", "compre fundas para etios", "fundas para un fiat",
    "fundas para un byd dolphin",  # no está en la lista
])
def test_una_palabra_parecida_a_un_modelo_no_es_el_vehiculo(dice):
    assert not solo_nombra_el_vehiculo(dice, lista)


@pytest.mark.parametrize("dice", [
    "fundas para un fiat punto", "tenes fundas para la fiat idea?", "fundas para 208", "fundas eco sport 2015",
    "fundas para stepway", "fundas para clio mio", "tiggo 3", "un focus 2 2012", "es para un gol trend highline 2015",
    "fundas hilux doble cabina 2020 y gol trend 2015", "fundas p/ hylux",
])
def test_el_vehiculo_como_lo_escribe_la_gente(dice):
    assert solo_nombra_el_vehiculo(dice, lista)


def test_un_mensaje_que_no_puede_ser_eso_no_baja_la_planilla():
    def no_deberia(titulos):
        raise AssertionError("bajó la planilla")

    for dice in ("hola precio de las fundas", "", "hola buenas tardes",
                 "me contaron que ustedes hacen fundas muy lindas, queria que me expliquen bien como trabajan y si "
                 "despues se pueden lavar, tengo un etios"):
        assert not solo_nombra_el_vehiculo(dice, no_deberia)


def test_si_la_planilla_no_se_puede_leer_contesta_el_modelo():
    def caida(titulos):
        raise OSError("sin red")

    modelo = ModeloFalso(())
    a = AgenteF7(modelo, leer_hojas=caida)
    assert textos(decir(a, modelo, "hola fundas para etios", AIMessage(PREGUNTA_MODALIDAD))) == MODALIDAD_EN_GLOBOS
    assert len(modelo.entradas) == 1


@pytest.mark.parametrize("pedido", [
    "hola, soy de uruguay, busco fundas para un etios. hacen envios para aca?",  # el guion lo pasa a Candela
    "hola, tengo un gol trend pero le puse butacas de vento, busco fundas",
    "compre fundas para mi etios y vinieron falladas",
    "ya señe las fundas del gol trend",
])
def test_si_dijo_algo_que_puede_ser_motivo_el_pase_se_hace_a_la_primera(pedido):
    modelo = ModeloFalso(())
    a = AgenteF7(modelo, leer_hojas=lector)
    decir(a, modelo, pedido, pase("revision_especial"), AIMessage(""))
    assert not sigue_atendiendo(a)


def test_tampoco_despues_de_una_cotizacion_completa():
    a, m = hasta_la_modalidad()
    r = decir(a, m, "envio a san juan, videos no puedo ver", precio(GOL), *dos_pases(), AIMessage(""))
    assert cotizaciones(r) and sigue_atendiendo(a)


@pytest.mark.parametrize("pedido", [
    "fundas para gol trend, las butacas no son las originales",
    "fundas para un gol trend con butacas de vento",
    "fundas para gol trend, le cambie los asientos",
])
def test_si_conto_que_las_butacas_son_otras_el_pase_que_el_modelo_repite_se_hace(pedido):
    a, m = hasta_la_modalidad(pedido, AIMessage(PREGUNTA_MODALIDAD))
    decir(a, m, "colocadas", precio(GOL, modalidad="caba"), *dos_pases(), AIMessage(""))
    assert not sigue_atendiendo(a)


@pytest.mark.parametrize("dice, son_de_otro", [
    ("creo que son de amarok", True), ("le puse butacas de un gol", True), ("no son los asientos originales", True),
    ("tiene butacas no originales", True),
    ("tiene puestas dos butacas de otra camioneta", True),
    ("fundas para los asientos de una amarok", False), ("las que van por encima del tapizado original", False),
    ("las butacas de adelante", False), ("asientos de cuero", False), ("quiero que quede original", False)])
def test_que_cuenta_como_butacas_de_otro_vehiculo(dice, son_de_otro):
    assert butacas_de_otro(dice) is son_de_otro


def test_si_ademas_pregunta_algo_que_el_guion_no_contesta_el_pase_que_el_modelo_repite_se_hace():
    a, m = hasta_la_modalidad()
    decir(a, m, "en el taller. hacen factura A?", precio(GOL, modalidad="caba"), *dos_pases(), AIMessage(""))
    assert not sigue_atendiendo(a)


@pytest.mark.parametrize("escribe", [
    "Qué modelo de vehículo buscas proteger y renovar?\n\nPerdón, ya me dijiste el modelo. Seguimos:\n\n",
    "Qué modelo de vehículo buscas proteger y renovar?\n\nPerdón, ya me dijiste que es un Chery Tiggo. Sigo con lo "
    "que falta:\n\n",
    "Qué modelo de vehículo buscas proteger y renovar?\n\nAh, un Tiggo. Vamos con lo otro.\n\n",
    "Disculpá, ya me habías dicho tu vehículo.\n\n",
    "Seguimos: ",
])
def test_lo_que_el_modelo_se_corrige_a_si_mismo_no_le_llega_al_cliente(escribe):
    modelo = ModeloFalso(())
    a = AgenteF7(modelo, leer_hojas=lector)
    r = decir(a, modelo, "que tal, fundas para chery tiggo, soy de lanus", AIMessage(escribe + PREGUNTA_MODALIDAD))
    assert textos(r) == MODALIDAD_EN_GLOBOS


def test_si_el_cliente_pregunto_algo_la_respuesta_queda():
    modelo = ModeloFalso(())
    a = AgenteF7(modelo, leer_hojas=lector)
    garantia = "Contas con garantía de fabricación por un año"
    r = decir(a, modelo, "hola, fundas para etios. tienen garantia?", AIMessage(
        f"Qué modelo de vehículo buscas proteger y renovar?\n\n{garantia}.\n\n{PREGUNTA_MODALIDAD}"))
    assert textos(r) == [garantia, *MODALIDAD_EN_GLOBOS]


@pytest.mark.parametrize("dice", [
    "me da igual", "me da lo mismo", "cualquiera", "no se todavia", "ni idea", "es indistinto", "como les quede mejor"])
def test_a_quien_no_se_decide_entre_envio_y_taller_se_le_vuelve_a_pedir(dice):
    # «Me da igual»: el modelo repetía la pregunta, se descartaba por repetida y quedaba en silencio.
    a, m = hasta_la_modalidad()
    llamadas = len(m.entradas)
    assert textos(decir(a, m, dice)) == [NECESITARIA]
    assert textos(decir(a, m, "me da igual")) == [NO_CAMBIA]
    assert len(m.entradas) == llamadas and sigue_atendiendo(a)


def test_con_otro_producto_se_le_repite_la_pregunta():
    # Las frases de insistencia son de las fundas.
    a, m = hasta_la_modalidad("alfombras para gol trend", AIMessage(PREGUNTA_MODALIDAD))
    assert textos(decir(a, m, "me da igual", AIMessage(PREGUNTA_MODALIDAD))) == MODALIDAD_EN_GLOBOS


@pytest.mark.parametrize("dice", [
    "me da igual el color", "no se el año", "no se si me conviene el envio", "en cuotas es lo mismo?", "gracias"])
def test_eso_no_es_no_decidirse(dice):
    a, m = hasta_la_modalidad()
    assert NECESITARIA not in textos(decir(a, m, dice, AIMessage("ok")))


@pytest.mark.parametrize("dice, lee", [
    ("me las podes mandar?", "envio"), ("me las mandan?", "envio"), ("soy de capital, voy", "caba"),
    ("y si mejor me las mandas a tandil?", "envio"), ("me conviene ir al taller o que me las manden?", None),
    ("como me las mandan y como se paga?", None), ("me mandas fotos?", None), ("me las mandas las medidas?", None),
    ("hacen envios?", None), ("soy de cordoba", None)])
def test_como_se_lee_la_respuesta_a_envio_o_taller(dice, lee):
    assert respuesta_a_la_pregunta(dice) == lee
