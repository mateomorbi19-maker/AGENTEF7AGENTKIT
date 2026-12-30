"""Recorrido de fundas, pedido de Mateo del 29/12/2026. Sin red y sin gastar tokens.

El recorrido nuevo, con sus frases tal cual:

1. El modelo del vehículo, si falta: «Qué modelo de vehículo buscas proteger y renovar?».
2. Envío o taller, con la pregunta de siempre. Antes ya no van la presentación («Cada funda se
   realiza a medida…») ni el video.
3. Si pide el precio sin contestar esa pregunta: «Necesitaría saber si es para colocar en CABA o
   preferis la opción de envio, para enviarte las opciones disponibles»; la segunda vez, «El valor
   no cambia; la colocación y el envio es GRATIS»; de ahí en adelante, otra vez la primera.
4. Qué se le muestra: en el taller, las dos opciones; con envío, las dos solo si su vehículo figura
   en TIPO TAPIZADO (si hace falta el año, se pregunta antes), y si no, solo las fundas a medida.
5. Las dos opciones: dos textos, el video comparativo y «Cual de las dos opciones se adapta mas a
   lo que estas buscando?». Después, la cotización de la que elija, sin otro video.
6. Solo fundas a medida: un texto, su video y «Quisieras elegir el diseño y color o simplemente
   saber su valor ?». Si quiere elegir, el catálogo de WhatsApp y «Hay alguna de estas opciones
   que te haya gustado?». (Mateo, 29/12, después de ver el recorrido: el catálogo va en lugar de
   las fotos de los diseños y la carta de colores.)
7. La cotización de fundas para el taller cierra con «Quisieras visitarnos para conocer la calidad
   del trabajo que realizamos o preferís encargarlo por transferencia?», también fuera de la promo.

El modelo es uno de mentira: cuando una respuesta la resuelve el código, no se lo llama (si se lo
llamara sin respuestas previstas, el turno daría error).
"""

from __future__ import annotations

import copy
import json
import sys
from pathlib import Path

import pytest
from langchain_core.messages import AIMessage

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from agente.f7.local import ContextoTurno, SesionLocal  # noqa: E402
from agente.f7.prompt import leer_bloques  # noqa: E402
from agente.f7.precios import herramienta, promo  # noqa: E402
from agente.f7.turno import AgenteF7  # noqa: E402
from test_f7_promo_diciembre import EN_DICIEMBRE  # noqa: E402
from test_f7_turno import ModeloFalso, _sistema, llamada  # noqa: E402

RAIZ = Path(__file__).resolve().parents[1]
RUTA_GUION = RAIZ / "prompts" / "f7" / "SYSTEM_PROMPT_F7_V1.md"

# --- Las frases de Mateo, tal cual ---------------------------------------------------------------
PREGUNTA_MODALIDAD = ("Hacemos envios a todo el pais y nuestro taller esta situado en CABA. "
                      "Quisieras la opción de envio o colocarlo en nuestro taller?")
MODALIDAD_EN_GLOBOS = ["Hacemos envios a todo el pais y nuestro taller esta situado en CABA",
                       "Quisieras la opción de envio o colocarlo en nuestro taller?"]
NECESITARIA = ("Necesitaría saber si es para colocar en CABA o preferis la opción de envio, para enviarte las "
               "opciones disponibles")
NO_CAMBIA = "El valor no cambia; la colocación y el envio es GRATIS"
DOS_OPCIONES = ["Tengo estas dos opciones para ofrecerte", "El diseño y color es a eleccion"]
CUAL_DE_LAS_DOS = "Cual de las dos opciones se adapta mas a lo que estas buscando?"
SOLO_FUNDAS = "Este es el tipo de funda que podemos confeccionar para tu vehiculo"
DISENO_O_VALOR = "Quisieras elegir el diseño y color o simplemente saber su valor ?"
ALGUNA_TE_GUSTO = "Hay alguna de estas opciones que te haya gustado?"
PREGUNTA_TALLER = ("Quisieras visitarnos para conocer la calidad del trabajo que realizamos o preferís encargarlo "
                   "por transferencia?")
SIN_MEDIDAS = ("No contamos con las medidas de tu vehiculo, te invito a pasar por nuestro taller en CABA para "
               "tomarlas y asi poder confeccionar las fundas")
ANIO_PARA_LAS_FUNDAS = ["De qué año es tu vehículo? Pregunto para confirmar que contemos con las medidas para "
                        "las fundas"]
PASE = "Aguardame un momento y ya te respondo"
VIDEO_COMPARATIVO, VIDEO_DE_FUNDAS, VIDEO_TIPO_TAPIZADO = "MP01", "MP02", "TT01"
# El catálogo de WhatsApp: va en lugar de las fotos de los cinco diseños y la carta de colores.
CATALOGO = "https://wa.me/c/5491156013327"
FOTOS_DE_DISENOS_Y_COLORES = {"MP05", "MP06", "MP07", "N8N10", "MP08", "MP04"}

# --- Una planilla inventada, con la forma de la oficial -------------------------------------------
_ENC = ["Marca y Modelo de vehículo", "Juego completo (5 plazas)", "", "", "2 ASIENTOS INDIVIDUALES", ""]
_MEDIOS = ["", "EFECTIVO", "TRANSFERENCIA", "CREDITO", "EFECTIVO", "TRANF"]
_JUEGO = [330000, 363000, 427351, 260000, 336622]
PLANILLA = [
    {"title": "Fundas a medida", "sheetId": 877828453, "values": [
        ["VOLKSWAGEN"], _ENC, _MEDIOS,
        ["GOL TREND", *_JUEGO],
        ["POLO", *_JUEGO],
        ["TOYOTA"], _ENC, _MEDIOS,
        ["HILUX", *_JUEGO]]},
    # Gol Trend figura; Polo no; la Hilux cambia de precio según el año.
    {"title": "TIPO TAPIZADO", "sheetId": 613213257, "values": [
        ["FUNDAS TIPO TAPIZADO - NUEVO SISTEMA"], ["VOLKSWAGEN"], _ENC,
        ["", "EFECTIVO", "TRANSFER", "CREDITO", "EFECTIVO", "TRANF"],
        ["Gol Trend", 490000, 539242, 634403, 370000, 479039],
        ["TOYOTA"], _ENC,
        ["", "EFECTIVO", "TRANSFER", "CREDITO", "EFECTIVO", "TRANF"],
        ["Hilux 2005", 480000, 520000, 610000, 360000, 470000],
        ["Hilux 2016", 500000, 550000, 640000, 380000, 490000]]},
    {"title": "Termoformadas", "sheetId": 0, "values": [
        ["Marca", "Vehículo/Modelo", "EFECTIVO", "TRANSFERENCIA"],
        ["Volkswagen", "Volkswagen Gol Trend", 369127, 406040]]},
    {"title": "Otros", "sheetId": 59879218, "values": [
        ["OTROS ACCESORIOS"],
        ["Producto/servicio", "Valor EFECTIVO", "TRANSFERENCIA + 21%", "POSNET o CUOTAS 21% + 9%"],
        [],
        ["CUBRE VOLANTE", 66000, 72600, 80000]]},
]
GOL = {"producto": "fundas", "modelo": "Gol Trend"}
CON_ALGO_MAS = "hola, fundas para gol trend, soy de lanus"
POLO = {"producto": "fundas", "modelo": "Polo"}
HILUX = {"producto": "fundas", "modelo": "Hilux"}
FUNDAS_GOL_TALLER = "El juego completo de fundas a medida para Gol Trend (5 plazas) sale $363.000 por transferencia."
TAPIZADO_GOL_TALLER = ("El juego completo de fundas tipo tapizado para Gol Trend (5 plazas) sale $539.242 por "
                       "transferencia.")


def lector(titulos):
    return [copy.deepcopy(h) for h in PLANILLA if h["title"] in titulos]


def agente(respuestas=()):
    modelo = ModeloFalso(respuestas)
    return AgenteF7(modelo, leer_hojas=lector), modelo


def precio(*consultas, tipo="consulta", metodo="transferencia", modalidad="envio"):
    """El modelo pide cotizar. La modalidad que escribe el modelo no cuenta: la pone el turno."""
    return llamada("buscar_precio", "pedido", {"consultas": list(consultas), "modalidad": modalidad,
                                               "tipo_solicitud": tipo, "metodo_pago": metodo})


def video(*solicitudes):
    return llamada("enviar_multimedia", "solicitudes", list(solicitudes))


def textos(r):
    return [g.texto for g in r.globos if g.tipo == "texto"]


def piezas(r):
    return [g.datos["asset_id"] for g in r.globos if g.tipo == "multimedia"]


def cotizaciones(r):
    return [g.texto for g in r.globos if g.tipo == "cotizacion"]


def tipos(r):
    return [g.tipo for g in r.globos if g.tipo != "saludo"]


def decir(a, modelo, texto, *respuestas):
    """Un mensaje del cliente. `respuestas` es lo que contestaría el modelo si se lo llamara."""
    modelo.respuestas[:] = list(respuestas)
    r = a.responder(texto)
    assert r.error is None, r.error
    assert modelo.respuestas == [], "el modelo no usó todas las respuestas previstas"
    return r


def hasta_la_pregunta_de_modalidad(pedido="hola, fundas para gol trend"):
    """El cliente pide fundas con su vehículo y recibe la pregunta de envío o taller.

    A un mensaje así, sin nada más, la contesta el código (ver test_f7_combinaciones_29_12). Para lo que
    prueba qué hace o qué recibe el modelo en ese paso está `CON_ALGO_MAS`.
    """
    a, m = agente()
    r = decir(a, m, pedido)
    return a, m, r


def hasta_las_opciones(consulta, modalidad, pedido):
    """…y contesta envío o taller: el modelo pide el precio y el flujo muestra las opciones."""
    a, m, _ = hasta_la_pregunta_de_modalidad(pedido)
    r = decir(a, m, modalidad, precio(consulta), AIMessage(""))
    return a, m, r


# --- 2. Con el modelo va directo la pregunta de envío o taller ------------------------------------

def test_con_el_vehiculo_va_la_pregunta_de_envio_o_taller_sin_presentacion_ni_video():
    _, _, r = hasta_la_pregunta_de_modalidad()
    assert textos(r) == MODALIDAD_EN_GLOBOS
    assert piezas(r) == [] and cotizaciones(r) == []


def test_el_video_de_fundas_que_nadie_pidio_no_sale_antes_de_elegir_envio_o_taller():
    # El modelo, por costumbre, manda el video de presentación junto con la pregunta.
    a, m = agente()
    r = decir(a, m, CON_ALGO_MAS,
              video({"producto": "fundas", "contenido": "presentacion", "formato": "video"}),
              AIMessage(PREGUNTA_MODALIDAD))
    assert piezas(r) == []
    assert textos(r) == MODALIDAD_EN_GLOBOS
    assert not any("Cada funda se realiza" in t for t in textos(r))


@pytest.mark.parametrize("del_modelo", [
    "",
    "Listo, ya te mandé el video de presentación.",
    "Te mando un video para que veas cómo quedan.",
    "Cada funda se realiza a medida y por encargo para cada butaca , el material que utilizamos es cuero automotor. "
    "Podes elegir diseño y color que te guste",
])
def test_si_el_modelo_solo_quiso_mandar_el_video_el_cliente_recibe_la_pregunta_de_envio_o_taller(del_modelo):
    # Ni el video, ni el aviso de un video que no salió, ni la presentación vieja: el paso que sigue.
    a, m = agente()
    r = decir(a, m, CON_ALGO_MAS,
              video({"producto": "fundas", "contenido": "presentacion", "formato": "video"}), AIMessage(del_modelo))
    assert piezas(r) == [] and textos(r) == MODALIDAD_EN_GLOBOS
    assert a.memoria[-1] == ("ai", PREGUNTA_MODALIDAD)


def test_si_el_modelo_quiso_mandar_el_video_y_pregunta_el_vehiculo_sale_solo_esa_pregunta():
    a, m = agente()
    r = decir(a, m, "hola, quiero fundas",
              video({"producto": "fundas", "contenido": "presentacion", "formato": "video"}),
              AIMessage("Qué modelo de vehículo buscas proteger y renovar?"))
    assert piezas(r) == [] and textos(r) == ["Qué modelo de vehículo buscas proteger y renovar?"]


def test_si_pide_ver_las_fundas_el_video_sale_aunque_no_haya_elegido_envio_o_taller():
    a, m = agente()
    r = decir(a, m, "hola, tenes un video de las fundas?",
              video({"producto": "fundas", "contenido": "presentacion", "formato": "video"}), AIMessage(""))
    assert piezas(r) == [VIDEO_DE_FUNDAS]


# --- 3. Insiste con el precio sin elegir envío o taller ------------------------------------------

def test_si_insiste_con_el_precio_se_le_pide_la_modalidad_las_veces_que_haga_falta():
    a, m, _ = hasta_la_pregunta_de_modalidad("hola, cuanto salen las fundas para un gol trend?")
    dichos = [textos(decir(a, m, insiste)) for insiste in
              ("cuanto sale?", "pero decime el precio", "el precio??", "precio", "pasame el valor")]
    assert dichos == [[NECESITARIA], [NO_CAMBIA], [NECESITARIA], [NECESITARIA], [NECESITARIA]]
    assert "humano" not in a.sesion.etiquetas
    assert a.memoria[-2:] == [("human", "pasame el valor"), ("ai", NECESITARIA)]


def test_despues_de_insistir_elige_envio_o_taller_y_sigue_el_recorrido():
    a, m, _ = hasta_la_pregunta_de_modalidad()
    decir(a, m, "cuanto sale?")
    r = decir(a, m, "lo coloco ahi", precio(GOL), AIMessage(""))
    assert textos(r) == [*DOS_OPCIONES, CUAL_DE_LAS_DOS]


def test_si_ademas_del_precio_pregunta_otra_cosa_contesta_el_modelo():
    a, m, _ = hasta_la_pregunta_de_modalidad()
    plazo = "La confección lleva 5 días hábiles desde la seña"
    r = decir(a, m, "cuanto sale? y cuanto tardan en hacerlas?", AIMessage(plazo + "\n\n" + NECESITARIA))
    assert textos(r) == [plazo, NECESITARIA]


def test_la_frase_de_insistencia_sale_como_la_dicto_mateo_aunque_el_modelo_le_ponga_tildes():
    a, m, _ = hasta_la_pregunta_de_modalidad()
    con_tildes = ("Necesitaría saber si es para colocar en CABA o preferís la opción de envío, para enviarte las "
                  "opciones disponibles")
    r = decir(a, m, "cuanto sale? y cuanto tardan en hacerlas?", AIMessage(con_tildes))
    assert textos(r) == [NECESITARIA]


@pytest.mark.parametrize("del_modelo", [
    "La confección lleva 5 días hábiles desde la seña\n\n" + PREGUNTA_MODALIDAD,  # escribe la pregunta de siempre
    "La confección lleva 5 días hábiles desde la seña",                            # no pide la modalidad
    "La confección lleva 5 días hábiles desde la seña\n\n" + NO_CAMBIA,            # escribe la otra frase
])
def test_si_contesta_el_modelo_la_frase_que_toca_va_en_lugar_de_la_pregunta_de_envio_o_taller(del_modelo):
    a, m, _ = hasta_la_pregunta_de_modalidad()
    r = decir(a, m, "cuanto sale? y cuanto tardan en hacerlas?", AIMessage(del_modelo))
    assert textos(r) == ["La confección lleva 5 días hábiles desde la seña", NECESITARIA]
    assert a.memoria[-1][1].endswith(NECESITARIA) and PREGUNTA_MODALIDAD not in a.memoria[-1][1]


def test_la_segunda_vez_que_insiste_y_contesta_el_modelo_va_la_segunda_frase():
    a, m, _ = hasta_la_pregunta_de_modalidad()
    assert textos(decir(a, m, "cuanto sale?")) == [NECESITARIA]
    r = decir(a, m, "pero cuanto sale? y cuanto tardan en hacerlas?",
              AIMessage("La confección lleva 5 días hábiles desde la seña\n\n" + PREGUNTA_MODALIDAD))
    assert textos(r) == ["La confección lleva 5 días hábiles desde la seña", NO_CAMBIA]


def test_si_el_modelo_pide_el_precio_sin_la_modalidad_la_herramienta_le_da_la_frase_que_toca():
    a, m, _ = hasta_la_pregunta_de_modalidad()
    r = decir(a, m, "cuanto sale? y cuanto tardan en hacerlas?", precio(GOL),
              AIMessage("La confección lleva 5 días hábiles desde la seña\n\n" + NECESITARIA))
    assert r.detalle["herramientas"][0]["resultado"]["continuacion_obligatoria"] == NECESITARIA
    assert textos(r) == ["La confección lleva 5 días hábiles desde la seña", NECESITARIA]
    assert cotizaciones(r) == [] and "humano" not in a.sesion.etiquetas


def test_con_otro_producto_no_van_las_frases_de_insistencia():
    # Alfombras, cubrevolantes y el resto siguen como estaban: contesta el modelo.
    alfombra = {"producto": "alfombra", "modelo": "Gol Trend"}
    a, m = agente()
    decir(a, m, "hola, alfombra para gol trend", precio(alfombra), AIMessage(PREGUNTA_MODALIDAD))
    r = decir(a, m, "cuanto sale?", precio(alfombra), AIMessage(PREGUNTA_MODALIDAD))
    assert textos(r) == MODALIDAD_EN_GLOBOS


def test_preguntar_cuanto_sale_el_envio_no_es_insistir_con_el_precio():
    a, m, _ = hasta_la_pregunta_de_modalidad()
    r = decir(a, m, "cuanto sale el envio?", AIMessage("El envío está incluido dentro del precio"))
    assert textos(r) == ["El envío está incluido dentro del precio"]


# --- 4 y 5. Las dos opciones -----------------------------------------------------------------------

@pytest.mark.parametrize("del_modelo", ["", CUAL_DE_LAS_DOS, "Te muestro las opciones que tenemos"])
def test_en_el_taller_se_muestran_las_dos_opciones(del_modelo):
    a, m, _ = hasta_la_pregunta_de_modalidad()
    r = decir(a, m, "en el taller", precio(GOL), AIMessage(del_modelo))
    assert [(g.tipo, g.texto or g.datos.get("asset_id")) for g in r.globos] == [
        ("texto", DOS_OPCIONES[0]), ("texto", DOS_OPCIONES[1]), ("multimedia", VIDEO_COMPARATIVO),
        ("texto", CUAL_DE_LAS_DOS)]
    assert a.memoria[-1] == ("ai", "\n\n".join([*DOS_OPCIONES, CUAL_DE_LAS_DOS]))


def test_en_el_taller_se_muestran_las_dos_aunque_el_vehiculo_no_figure_en_tipo_tapizado():
    _, _, r = hasta_las_opciones(POLO, "en el taller", "hola, fundas para polo")
    assert textos(r) == [*DOS_OPCIONES, CUAL_DE_LAS_DOS] and piezas(r) == [VIDEO_COMPARATIVO]


def test_con_envio_se_muestran_las_dos_si_el_vehiculo_figura_en_tipo_tapizado():
    _, _, r = hasta_las_opciones(GOL, "con envio", "hola, fundas para gol trend")
    assert textos(r) == [*DOS_OPCIONES, CUAL_DE_LAS_DOS] and piezas(r) == [VIDEO_COMPARATIVO]
    assert cotizaciones(r) == []


def test_si_ademas_pregunto_otra_cosa_la_respuesta_del_modelo_va_antes_de_las_opciones():
    a, m, _ = hasta_la_pregunta_de_modalidad()
    garantia = "Contas con garantía de fábrica por 90 días desde su colocación"
    r = decir(a, m, "en el taller, tienen garantia?", precio(GOL), AIMessage(garantia))
    assert textos(r) == [garantia, *DOS_OPCIONES, CUAL_DE_LAS_DOS]
    assert tipos(r) == ["texto", "texto", "texto", "multimedia", "texto"]


def test_si_ya_dijo_la_modalidad_las_opciones_salen_sin_preguntarla():
    a, m = agente()
    r = decir(a, m, "hola, fundas para gol trend con envio", precio(GOL), AIMessage(""))
    assert textos(r) == [*DOS_OPCIONES, CUAL_DE_LAS_DOS] and piezas(r) == [VIDEO_COMPARATIVO]


def test_elige_la_primera_y_recibe_la_cotizacion_de_fundas_a_medida_sin_otro_video():
    a, m, _ = hasta_las_opciones(GOL, "en el taller", "hola, fundas para gol trend")
    r = decir(a, m, "la primera")
    assert cotizaciones(r) == [FUNDAS_GOL_TALLER + "\n\n" + PREGUNTA_TALLER]
    assert piezas(r) == [] and textos(r) == []


@pytest.mark.parametrize("elige", ["la segunda", "las completas", "las tipo tapizado", "la ultima"])
def test_elige_la_segunda_y_recibe_la_cotizacion_de_tipo_tapizado_sin_otro_video(elige):
    a, m, _ = hasta_las_opciones(GOL, "en el taller", "hola, fundas para gol trend")
    r = decir(a, m, elige)
    assert cotizaciones(r) == [TAPIZADO_GOL_TALLER + "\n\n" + PREGUNTA_TALLER]
    assert piezas(r) == [] and textos(r) == []


@pytest.mark.parametrize("pide", ["cuanto sale cada una?", "pasame el precio de las dos", "y los precios?", "ambas"])
def test_si_pide_el_precio_de_las_dos_recibe_las_dos_cotizaciones(pide):
    a, m, _ = hasta_las_opciones(GOL, "en el taller", "hola, fundas para gol trend")
    r = decir(a, m, pide)
    assert cotizaciones(r) == [FUNDAS_GOL_TALLER + " " + TAPIZADO_GOL_TALLER + "\n\n" + PREGUNTA_TALLER]
    assert piezas(r) == []


def test_en_el_taller_elige_tipo_tapizado_sin_medidas_y_se_lo_invita_a_tomarlas():
    a, m, _ = hasta_las_opciones(POLO, "en el taller", "hola, fundas para polo")
    r = decir(a, m, "la segunda")
    assert textos(r) == [SIN_MEDIDAS] and cotizaciones(r) == []
    assert "humano" not in a.sesion.etiquetas, "el agente sigue atendiendo"
    # …y si entonces prefiere las otras, se las cotiza.
    r = decir(a, m, "bueno, entonces la primera")
    assert cotizaciones(r) == ["El juego completo de fundas a medida para Polo (5 plazas) sale $363.000 por "
                               "transferencia.\n\n" + PREGUNTA_TALLER]


def test_con_envio_la_cotizacion_de_la_elegida_no_invita_al_taller():
    a, m, _ = hasta_las_opciones(GOL, "con envio", "hola, fundas para gol trend")
    r = decir(a, m, "la segunda")
    assert cotizaciones(r) == ["El juego completo de fundas tipo tapizado para Gol Trend (5 plazas) sale $539.242 "
                               "por transferencia."]
    assert piezas(r) == []


def test_si_elige_y_ademas_pregunta_algo_contesta_el_modelo_y_cotiza_lo_elegido():
    a, m, _ = hasta_las_opciones(GOL, "en el taller", "hola, fundas para gol trend")
    # El plazo sale con la frase del guion (el control de salida la deja tal cual está escrita ahí).
    plazo = "La confección aproximada es de 7 días hábiles desde la seña"
    r = decir(a, m, "la segunda, cuanto tardan en hacerlas?",
              precio({"producto": "tipo tapizado", "modelo": "Gol Trend"}), AIMessage(plazo))
    assert cotizaciones(r) == [TAPIZADO_GOL_TALLER + "\n\n" + PREGUNTA_TALLER]
    assert textos(r) == [plazo] and piezas(r) == []


def test_las_opciones_se_muestran_una_sola_vez():
    a, m, _ = hasta_las_opciones(GOL, "en el taller", "hola, fundas para gol trend")
    # No eligió y el modelo vuelve a pedir el precio de las fundas: ya no hay otro paso, cotiza.
    r = decir(a, m, "dale, las fundas", precio(GOL), AIMessage(""))
    assert cotizaciones(r) == [FUNDAS_GOL_TALLER + "\n\n" + PREGUNTA_TALLER]
    assert piezas(r) == [] and textos(r) == []


def test_con_otro_producto_en_el_pedido_se_cotiza_todo_cuando_elige():
    alfombra = {"producto": "alfombra", "modelo": "Gol Trend"}
    a, m = agente()
    decir(a, m, "hola, fundas y alfombra para gol trend", precio(GOL, alfombra), AIMessage(PREGUNTA_MODALIDAD))
    r = decir(a, m, "en el taller", precio(GOL, alfombra), AIMessage(""))
    assert textos(r) == [*DOS_OPCIONES, CUAL_DE_LAS_DOS] and cotizaciones(r) == []
    r = decir(a, m, "la primera")
    (cotizacion,) = cotizaciones(r)
    assert "$363.000" in cotizacion and "$406.040" in cotizacion and cotizacion.endswith(PREGUNTA_TALLER)


# --- 4 y 6. Solo fundas a medida -------------------------------------------------------------------

def test_con_envio_si_el_vehiculo_no_figura_en_tipo_tapizado_van_solo_las_fundas_a_medida():
    a, m, _ = hasta_la_pregunta_de_modalidad("hola, cuanto salen las fundas para un polo?")
    r = decir(a, m, "con envio", precio(POLO), AIMessage(""))
    assert [(g.tipo, g.texto or g.datos.get("asset_id")) for g in r.globos] == [
        ("texto", SOLO_FUNDAS), ("multimedia", VIDEO_DE_FUNDAS), ("texto", DISENO_O_VALOR)]
    # Había pedido el precio, pero la pregunta va igual y la cotización todavía no.
    assert cotizaciones(r) == []
    assert a.memoria[-1] == ("ai", SOLO_FUNDAS + "\n\n" + DISENO_O_VALOR)


@pytest.mark.parametrize("quiere", ["el valor", "simplemente saber el valor", "cuanto sale?", "el precio nomas",
                                    "no quiero elegir, decime el precio"])
def test_si_quiere_el_valor_recibe_la_cotizacion(quiere):
    a, m, _ = hasta_las_opciones(POLO, "con envio", "hola, fundas para polo")
    r = decir(a, m, quiere)
    (cotizacion,) = cotizaciones(r)
    assert cotizacion.startswith("El juego completo de fundas en cuero automotor y a medida tiene un valor de "
                                 "$363.000 para tu Polo")
    assert "visitarnos" not in cotizacion, "con envío no se lo invita al taller"
    assert piezas(r) == [] and textos(r) == []


@pytest.mark.parametrize("quiere", ["elegir el diseño y color", "quiero ver los diseños", "los colores",
                                    "las dos cosas", "elegir"])
def test_si_quiere_elegir_recibe_el_catalogo_de_whatsapp_y_la_pregunta(quiere):
    # Mateo, 29/12: «en vez de enviar las fotos enviamos eso» (el catálogo). Lo demás sigue igual.
    a, m, _ = hasta_las_opciones(POLO, "con envio", "hola, fundas para polo")
    r = decir(a, m, quiere)
    assert [(g.tipo, g.texto) for g in r.globos] == [("texto", CATALOGO), ("texto", ALGUNA_TE_GUSTO)]
    assert not FOTOS_DE_DISENOS_Y_COLORES & set(piezas(r)) and cotizaciones(r) == []
    assert a.memoria[-1] == ("ai", CATALOGO + "\n\n" + ALGUNA_TE_GUSTO)


def test_el_catalogo_que_se_pasa_es_el_que_dice_el_guion(tmp_path):
    # Si Mateo cambia el link en el guion, el agente pasa el nuevo.
    otro = "https://wa.me/c/5490000000000"
    guion = tmp_path / "guion.md"
    guion.write_bytes(RUTA_GUION.read_bytes().replace(CATALOGO.encode(), otro.encode()))
    m = ModeloFalso([])
    a = AgenteF7(m, leer_hojas=lector, ruta_prompt=guion)
    decir(a, m, "hola, fundas para polo")
    decir(a, m, "con envio", precio(POLO), AIMessage(""))
    r = decir(a, m, "elegir el diseño y color")
    assert textos(r) == [otro, ALGUNA_TE_GUSTO]


# El modelo también puede querer mandar las fotos: cuando el cliente quiere elegir y además pregunta
# otra cosa, el turno lo contesta el modelo. En ese paso las fotos no salen aunque las pida.
FOTOS_DE_FUNDAS = [{"producto": "fundas", "contenido": "disenos", "formato": "foto"},
                   {"producto": "fundas", "contenido": "colores", "formato": "foto"}]
QUIERE_ELEGIR_Y_PREGUNTA = "quiero ver los colores, y que garantia tienen?"


@pytest.mark.parametrize("pide", [
    FOTOS_DE_FUNDAS,                                                           # los diseños y los colores
    [{"producto": "fundas", "contenido": "colores"}],                          # la carta de colores sola
    [{"producto": "fundas", "contenido": "disenos", "disenos": ["baston"]}],   # un diseño
    [{"producto": "fundas", "contenido": "presentacion", "formato": "foto"}],  # «fotos de las fundas»
], ids=["disenos y colores", "colores", "un diseno", "fotos de las fundas"])
def test_si_en_ese_paso_el_modelo_pide_las_fotos_tambien_va_el_catalogo(pide):
    a, m, _ = hasta_las_opciones(POLO, "con envio", "hola, fundas para polo")
    r = decir(a, m, QUIERE_ELEGIR_Y_PREGUNTA, video(*pide), AIMessage("Entiendo"))
    assert piezas(r) == [] and cotizaciones(r) == []
    # Primero lo que contestó el modelo; el catálogo va solo en su mensaje y la pregunta cierra.
    assert textos(r) == ["Entiendo", CATALOGO, ALGUNA_TE_GUSTO]
    assert a.memoria[-1] == ("ai", "Entiendo\n\n" + CATALOGO + "\n\n" + ALGUNA_TE_GUSTO)
    # Queda anotado que ya se le pasó: cuando elige una opción va la cotización, sin el modelo.
    r = decir(a, m, "el baston en negro")
    (cotizacion,) = cotizaciones(r)
    assert "$363.000 para tu Polo" in cotizacion


def test_el_modelo_se_entera_de_que_en_lugar_de_las_fotos_va_el_catalogo():
    a, m, _ = hasta_las_opciones(POLO, "con envio", "hola, fundas para polo")
    r = decir(a, m, QUIERE_ELEGIR_Y_PREGUNTA, video(*FOTOS_DE_FUNDAS), AIMessage("Entiendo"))
    resultado = r.detalle["herramientas"][0]["resultado"]
    assert resultado["estado"] == "sin_envio"
    assert "catálogo de WhatsApp" in resultado["indicacion"] and "no los escribas" in resultado["indicacion"]


def test_si_el_modelo_ya_escribio_el_catalogo_y_la_pregunta_no_salen_dos_veces():
    a, m, _ = hasta_las_opciones(POLO, "con envio", "hola, fundas para polo")
    r = decir(a, m, QUIERE_ELEGIR_Y_PREGUNTA, video(*FOTOS_DE_FUNDAS),
              AIMessage("Entiendo\n\nTe paso el catálogo: " + CATALOGO + "\n\n" + ALGUNA_TE_GUSTO))
    assert textos(r) == ["Entiendo", CATALOGO, ALGUNA_TE_GUSTO] and piezas(r) == []


def test_si_en_ese_paso_el_modelo_escribe_el_catalogo_sale_solo_y_con_su_pregunta():
    # El modelo no pidió las fotos: escribió el link, como le dice el aviso del turno. Sale igual que
    # cuando lo pasa el código: solo en su mensaje, con la pregunta, y queda anotado.
    a, m, _ = hasta_las_opciones(POLO, "con envio", "hola, fundas para polo")
    r = decir(a, m, QUIERE_ELEGIR_Y_PREGUNTA, AIMessage("Entiendo\n\nTe dejo el catálogo: " + CATALOGO))
    assert textos(r) == ["Entiendo", CATALOGO, ALGUNA_TE_GUSTO] and piezas(r) == []
    r = decir(a, m, "el baston en negro")
    (cotizacion,) = cotizaciones(r)
    assert "$363.000 para tu Polo" in cotizacion


def test_el_aviso_de_las_fotos_que_no_salieron_tampoco_sale():
    a, m, _ = hasta_las_opciones(POLO, "con envio", "hola, fundas para polo")
    r = decir(a, m, QUIERE_ELEGIR_Y_PREGUNTA, video(*FOTOS_DE_FUNDAS),
              AIMessage("Te mando las fotos de los diseños para que elijas."))
    assert textos(r) == [CATALOGO, ALGUNA_TE_GUSTO] and piezas(r) == []


def test_si_en_ese_paso_el_modelo_tambien_cotiza_el_catalogo_va_sin_la_pregunta():
    # Ya tiene el precio, que cierra con su pregunta: el catálogo va igual, solo.
    a, m, _ = hasta_las_opciones(POLO, "con envio", "hola, fundas para polo")
    r = decir(a, m, "mostrame los colores y pasame el precio, hacen factura?", video(*FOTOS_DE_FUNDAS),
              precio(POLO), AIMessage("Entiendo"))
    (cotizacion,) = cotizaciones(r)
    assert "$363.000 para tu Polo" in cotizacion
    assert piezas(r) == [] and textos(r) == ["Entiendo", CATALOGO]


def test_lo_demas_que_pida_el_modelo_en_ese_paso_sale_igual():
    # Solo se cambian las fotos de los diseños y la carta de colores: el video de la alfombra sale.
    a, m, _ = hasta_las_opciones(POLO, "con envio", "hola, fundas para polo")
    r = decir(a, m, "quiero ver los colores, y tenes un video de las alfombras?",
              video(*FOTOS_DE_FUNDAS, {"producto": "alfombra", "contenido": "presentacion", "formato": "video"}),
              AIMessage(""))
    assert piezas(r) and not FOTOS_DE_DISENOS_Y_COLORES & set(piezas(r)), "sale el material de la alfombra"
    assert textos(r) == [CATALOGO, ALGUNA_TE_GUSTO]


def test_fuera_de_ese_paso_las_fotos_de_los_disenos_salen_como_siempre():
    # El catálogo reemplaza las fotos en el paso de elegir el diseño y el color. Si un cliente pide las
    # fotos de los diseños en otro momento de la charla, salen como hasta ahora (regla del 21/11).
    # Avisado a Mateo el 29/12: falta que diga si ahí también va el catálogo.
    a, m = agente()
    r = decir(a, m, "hola, me mostras fotos de los diseños y colores de las fundas?", video(*FOTOS_DE_FUNDAS),
              AIMessage(""))
    assert set(piezas(r)) == FOTOS_DE_DISENOS_Y_COLORES


@pytest.mark.parametrize("elige", ["el baston en negro", "me gusto el hexagonal", "la segunda", "si, el vip",
                                   "cuanto sale el diamante?"])
def test_cuando_elige_un_diseno_recibe_la_cotizacion(elige):
    a, m, _ = hasta_las_opciones(POLO, "con envio", "hola, fundas para polo")
    decir(a, m, "elegir el diseño y color")
    r = decir(a, m, elige)
    (cotizacion,) = cotizaciones(r)
    assert "$363.000 para tu Polo" in cotizacion
    assert piezas(r) == [] and textos(r) == []


def test_si_no_le_gusta_ningun_diseno_contesta_el_modelo():
    a, m, _ = hasta_las_opciones(POLO, "con envio", "hola, fundas para polo")
    decir(a, m, "elegir el diseño y color")
    r = decir(a, m, "no me gusta ninguno", AIMessage("Entiendo"))
    assert textos(r) == ["Entiendo"] and cotizaciones(r) == []


def test_con_solo_las_fundas_a_medida_no_se_cotiza_tipo_tapizado_aunque_el_modelo_lo_pida():
    a, m, _ = hasta_las_opciones(POLO, "con envio", "hola, fundas para polo")
    r = decir(a, m, "y las otras fundas que tienen?",
              precio(POLO, {"producto": "tipo tapizado", "modelo": "Polo"}, tipo="comparacion"), AIMessage(""))
    (cotizacion,) = cotizaciones(r)
    assert "$363.000 para tu Polo" in cotizacion
    assert SIN_MEDIDAS not in textos(r)


# --- 4. Con envío, si hace falta el año para saber si figura --------------------------------------

def test_con_envio_si_hace_falta_el_anio_se_pregunta_antes_de_mostrar_las_opciones():
    a, m, _ = hasta_la_pregunta_de_modalidad("hola, fundas para una hilux")
    r = decir(a, m, "con envio", precio(HILUX), AIMessage(""))
    assert textos(r) == ANIO_PARA_LAS_FUNDAS and piezas(r) == [] and cotizaciones(r) == []
    r = decir(a, m, "es 2020", precio({**HILUX, "anio": 2020}), AIMessage(""))
    assert textos(r) == [*DOS_OPCIONES, CUAL_DE_LAS_DOS] and piezas(r) == [VIDEO_COMPARATIVO]
    r = decir(a, m, "la segunda")
    assert cotizaciones(r) == ["El juego completo de fundas tipo tapizado para Hilux 2020 (5 plazas) sale $550.000 "
                               "por transferencia."]


def test_con_envio_y_un_anio_que_no_figura_van_solo_las_fundas_a_medida():
    a, m, _ = hasta_la_pregunta_de_modalidad("hola, fundas para una hilux")
    decir(a, m, "con envio", precio(HILUX), AIMessage(""))
    r = decir(a, m, "es 2001", precio({**HILUX, "anio": 2001}), AIMessage(""))
    assert textos(r) == [SOLO_FUNDAS, DISENO_O_VALOR] and piezas(r) == [VIDEO_DE_FUNDAS]


def test_el_anio_no_se_pregunta_dos_veces():
    a, m, _ = hasta_la_pregunta_de_modalidad("hola, fundas para una hilux")
    decir(a, m, "con envio", precio(HILUX), AIMessage(""))
    # No dio el año y el modelo vuelve a consultar sin él: van solo las fundas a medida.
    r = decir(a, m, "no se de que año es", precio(HILUX), AIMessage(""))
    assert textos(r) == [SOLO_FUNDAS, DISENO_O_VALOR]


def test_en_el_taller_no_hace_falta_el_anio_para_mostrar_las_dos_opciones():
    _, _, r = hasta_las_opciones(HILUX, "en el taller", "hola, fundas para una hilux")
    assert textos(r) == [*DOS_OPCIONES, CUAL_DE_LAS_DOS]


# --- Lo que no cambia ------------------------------------------------------------------------------

def test_si_ya_eligio_entre_las_dos_con_el_video_comparativo_no_se_le_muestran_de_nuevo():
    # Preguntó la diferencia, vio el video comparativo y eligió: al definir la modalidad se cotiza.
    a, m = agente()
    comparar = video({"producto": "fundas", "contenido": "comparacion", "formato": "video"},
                     {"producto": "tipo tapizado", "contenido": "comparacion", "formato": "video"})
    r = decir(a, m, "hola, que diferencia hay entre las fundas a medida y las tipo tapizado?",
              comparar, AIMessage(CUAL_DE_LAS_DOS))
    assert piezas(r) == [VIDEO_COMPARATIVO] and textos(r) == [CUAL_DE_LAS_DOS]
    decir(a, m, "la primera, para un gol trend", precio(GOL), AIMessage(PREGUNTA_MODALIDAD))
    r = decir(a, m, "en el taller", precio(GOL), AIMessage(""))
    assert cotizaciones(r) == [FUNDAS_GOL_TALLER + "\n\n" + PREGUNTA_TALLER]
    assert piezas(r) == [] and textos(r) == []


def test_una_alfombra_se_cotiza_como_siempre():
    alfombra = {"producto": "alfombra", "modelo": "Gol Trend"}
    a, m = agente()
    r = decir(a, m, "hola, alfombra para gol trend con envio", precio(alfombra), AIMessage(""))
    assert len(cotizaciones(r)) == 1 and "$406.040" in cotizaciones(r)[0]
    assert not cotizaciones(r)[0].endswith("?"), "alfombras y cubrevolantes siguen sin pregunta de cierre"
    assert textos(r) == []


def test_si_las_fundas_ya_estaban_cotizadas_un_precio_nuevo_no_pasa_por_las_opciones():
    # Una conversación que venía de antes del cambio: ya tiene su cotización.
    a, m = agente()
    ctx = ContextoTurno(sesion=a.sesion, ultimo_message_id=a.sesion.nuevo_message_id(), modalidad_confirmada="envio")
    herramienta.ejecutar({"consultas": [GOL], "tipo_solicitud": "consulta"}, ctx, leer_hojas=lector)
    a.memoria = [("human", "fundas para gol trend con envio"), ("ai", "")]
    r = decir(a, m, "y si voy al taller?", precio(GOL), AIMessage(""))
    assert cotizaciones(r) == [FUNDAS_GOL_TALLER + "\n\n" + PREGUNTA_TALLER]


# --- Tipo tapizado pedido de entrada, con envío y sin medidas ------------------------------------

TAPIZADO_POLO = {"producto": "tipo tapizado", "modelo": "Polo"}
PREGUNTA_1BIS = "Quisieras cambiar tu tapizado o protegerlo con unas fundas que se colocan por encima?"


def _pidio_tipo_tapizado(modalidad_dicha):
    a, m = agente()
    decir(a, m, "hola, fundas tipo tapizado para un polo", AIMessage(PREGUNTA_1BIS))
    decir(a, m, "fundas, no quiero retapizar", precio(TAPIZADO_POLO), AIMessage(PREGUNTA_MODALIDAD))
    return a, m, decir(a, m, modalidad_dicha, precio(TAPIZADO_POLO), AIMessage(""))


def test_tipo_tapizado_con_envio_y_sin_medidas_muestra_las_fundas_a_medida():
    _, _, r = _pidio_tipo_tapizado("con envio")
    assert textos(r) == [SOLO_FUNDAS, DISENO_O_VALOR] and piezas(r) == [VIDEO_DE_FUNDAS]
    assert not any("taller" in t for t in textos(r)), "a quien eligió envío no se lo invita al taller"


def test_tipo_tapizado_en_el_taller_y_sin_medidas_invita_a_tomarlas_como_siempre():
    a, _, r = _pidio_tipo_tapizado("en el taller")
    assert textos(r) == [SIN_MEDIDAS] and "humano" not in a.sesion.etiquetas


def test_despues_de_mostrarle_las_fundas_a_medida_el_valor_es_el_de_las_fundas_a_medida():
    a, m, _ = _pidio_tipo_tapizado("con envio")
    r = decir(a, m, "el valor")
    (cotizacion,) = cotizaciones(r)
    assert "fundas en cuero automotor y a medida tiene un valor de $363.000 para tu Polo" in cotizacion
    assert textos(r) == []


def test_si_ya_tenia_el_video_de_fundas_no_se_le_manda_de_nuevo():
    a, m = agente()
    r = decir(a, m, "hola, tenes un video de las fundas?",
              video({"producto": "fundas", "contenido": "presentacion", "formato": "video"}),
              AIMessage("Qué modelo de vehículo buscas proteger y renovar?"))
    assert piezas(r) == [VIDEO_DE_FUNDAS]
    decir(a, m, "para un polo")
    r = decir(a, m, "con envio", precio(POLO), AIMessage(""))
    assert textos(r) == [SOLO_FUNDAS, DISENO_O_VALOR] and piezas(r) == []


def test_si_insiste_con_tipo_tapizado_por_envio_y_no_hay_medidas_pasa_a_candela():
    a, m, _ = _pidio_tipo_tapizado("con envio")
    r = decir(a, m, "pero yo quiero las tipo tapizado", precio(TAPIZADO_POLO), AIMessage(""))
    assert tipos(r) == ["derivacion"] and "humano" in a.sesion.etiquetas
    assert not any("taller" in g.texto for g in r.globos)


# --- 7. La cotización para el taller cierra con la pregunta, también fuera de la promo -------------

def cotizar(consultas, modalidad, tipo="consulta", metodo="transferencia", sesion=None, textos_cliente=()):
    sesion = sesion or SesionLocal(conversation_id=7)
    ctx = ContextoTurno(sesion=sesion, ultimo_message_id=sesion.nuevo_message_id(), modalidad_confirmada=modalidad,
                        textos_cliente=tuple(textos_cliente))
    herramienta.ejecutar({"consultas": consultas, "tipo_solicitud": tipo, "metodo_pago": metodo}, ctx,
                         leer_hojas=lector)
    return [g.texto for g in sesion.salientes if g.tipo == "cotizacion"], sesion


@pytest.mark.parametrize("consultas, tipo", [
    ([GOL], "consulta"),
    ([{"producto": "tipo tapizado", "modelo": "Gol Trend"}], "consulta"),
    ([{**GOL, "configuracion": "2 plazas"}], "consulta"),
    ([GOL, {"producto": "alfombra", "modelo": "Gol Trend"}], "consulta"),
    ([GOL, {"producto": "cubrevolante"}], "combo"),
    ([GOL, HILUX], "consulta"),
])
def test_para_el_taller_la_cotizacion_de_fundas_cierra_con_la_pregunta(consultas, tipo):
    globos, _ = cotizar(consultas, "caba", tipo)
    assert globos and globos[-1].endswith("\n\n" + PREGUNTA_TALLER)
    assert "".join(globos).count(PREGUNTA_TALLER) == 1


@pytest.mark.parametrize("consultas, modalidad", [
    ([GOL], "envio"),
    ([{"producto": "tipo tapizado", "modelo": "Gol Trend"}], "envio"),
    ([{"producto": "alfombra", "modelo": "Gol Trend"}], "caba"),
    ([{"producto": "cubrevolante"}], "caba"),
])
def test_las_demas_cotizaciones_siguen_sin_pregunta_de_cierre(consultas, modalidad):
    globos, _ = cotizar(consultas, modalidad)
    assert globos and "visitarnos" not in "".join(globos) and not globos[-1].endswith("?")


def test_en_diciembre_las_delanteras_para_el_taller_tambien_cierran_con_la_pregunta(monkeypatch):
    monkeypatch.setattr(promo, "ahora", lambda: EN_DICIEMBRE)
    globos, _ = cotizar([{**GOL, "configuracion": "2 plazas"}], "caba")
    assert globos[-1].endswith("\n\n" + PREGUNTA_TALLER)


@pytest.mark.parametrize("dice, salen", [
    ("dale, paso a verlas", ["📍La dirección es Av. Olivera 1265 , CABA",
                             "Te esperamos de lunes a viernes de 9 a 18 hs y sábado de 9 a 14 hs",
                             "Nuestra ubicación exacta la podes ver ingresando a este link "
                             "https://maps.app.goo.gl/Nsyib1THu4WCN2L8A?g_st=ipc"]),
])
def test_fuera_de_la_promo_si_quiere_visitarlos_salen_la_direccion_el_horario_y_el_link(dice, salen):
    a, m, _ = hasta_las_opciones(GOL, "en el taller", "hola, fundas para gol trend")
    decir(a, m, "la primera")
    r = decir(a, m, dice)
    assert textos(r) == salen


def test_fuera_de_la_promo_si_elige_encargarlo_por_transferencia_pasa_a_candela():
    a, m, _ = hasta_las_opciones(GOL, "en el taller", "hola, fundas para gol trend")
    decir(a, m, "la primera")
    r = decir(a, m, "dale, lo encargo por transferencia")
    assert [(g.tipo, g.texto) for g in r.globos] == [("derivacion", PASE)]


def test_fuera_de_la_promo_como_se_abona_en_dos_partes_lo_contesta_el_modelo():
    # «el restante en su colocación EN EFECTIVO» es de los textos de diciembre: fuera de la promo no va.
    a, m, _ = hasta_las_opciones(GOL, "en el taller", "hola, fundas para gol trend")
    decir(a, m, "la primera")
    r = decir(a, m, "como se abona en 2 partes?", AIMessage("La seña y el saldo los coordina Candela"))
    assert not any("EN EFECTIVO" in t for t in textos(r))


# --- Lo que el turno le avisa al modelo en cada punto del recorrido -------------------------------

GARANTIA = "Contas con garantía de fábrica por 90 días desde su colocación"
AVISOS_DEL_RECORRIDO = ("RECORRIDO DE FUNDAS", "OPCIONES DE FUNDAS YA MOSTRADAS", "FUNDAS A MEDIDA YA MOSTRADAS",
                        "DISEÑOS YA MOSTRADOS", "AÑO PARA LAS FUNDAS", "INSISTE CON EL PRECIO")


def aviso(modelo, titulo):
    """El aviso con ese título que recibió el modelo en su última llamada, o None."""
    return next((linea for linea in _sistema(modelo, -1).splitlines() if linea.startswith(f"- {titulo}:")), None)


def test_al_modelo_se_le_avisa_el_orden_del_recorrido_y_que_las_opciones_las_muestra_el_flujo():
    a, m = agente()
    decir(a, m, CON_ALGO_MAS, AIMessage(PREGUNTA_MODALIDAD))
    recorrido = aviso(m, "RECORRIDO DE FUNDAS")
    assert recorrido and "buscar_precio con producto fundas" in recorrido
    assert "no hagas ninguna presentación" in recorrido and "no mandes videos" in recorrido
    # La presentación con su video ya no se le pide en ningún lado.
    assert "presentación con su video" not in _sistema(m, -1)
    assert "Cada funda se realiza a medida" not in _sistema(m, -1)


def test_con_las_dos_opciones_mostradas_el_modelo_sabe_que_no_van_de_nuevo_ni_otro_video():
    a, m, _ = hasta_las_opciones(GOL, "en el taller", "hola, fundas para gol trend")
    decir(a, m, "y tienen garantia?", AIMessage(GARANTIA))
    mostradas = aviso(m, "OPCIONES DE FUNDAS YA MOSTRADAS")
    assert mostradas and f"«{CUAL_DE_LAS_DOS}»" in mostradas and "sin mandar otro video" in mostradas
    assert aviso(m, "RECORRIDO DE FUNDAS") is None


def test_con_solo_las_fundas_a_medida_mostradas_el_modelo_sabe_que_sigue_y_que_no_ofrece_tipo_tapizado():
    a, m, _ = hasta_las_opciones(POLO, "con envio", "hola, fundas para polo")
    decir(a, m, "y tienen garantia?", AIMessage(GARANTIA))
    mostradas = aviso(m, "FUNDAS A MEDIDA YA MOSTRADAS")
    assert mostradas and f"«{DISENO_O_VALOR}»" in mostradas and f"«{ALGUNA_TE_GUSTO}»" in mostradas
    assert "no las ofrezcas" in mostradas
    # Para elegir el diseño y el color va el catálogo, no las fotos.
    assert CATALOGO in mostradas and "en lugar de las fotos" in mostradas


def test_con_los_disenos_mostrados_el_modelo_sabe_que_cuando_elige_va_la_cotizacion():
    a, m, _ = hasta_las_opciones(POLO, "con envio", "hola, fundas para polo")
    decir(a, m, "elegir el diseño y color")
    decir(a, m, "no me gusta ninguno", AIMessage("Entiendo"))
    mostrados = aviso(m, "DISEÑOS YA MOSTRADOS")
    assert mostrados and f"«{ALGUNA_TE_GUSTO}»" in mostrados and "buscar_precio con producto fundas" in mostrados
    assert "se le pasó el catálogo de WhatsApp" in mostrados and "las fotos de los diseños" not in mostrados


def test_despues_de_preguntarle_el_anio_el_modelo_sabe_que_las_opciones_las_muestra_el_flujo():
    a, m, _ = hasta_la_pregunta_de_modalidad("hola, fundas para una hilux")
    decir(a, m, "con envio", precio(HILUX), AIMessage(""))
    decir(a, m, "es 2020", precio({**HILUX, "anio": 2020}), AIMessage(""))
    anio = aviso(m, "AÑO PARA LAS FUNDAS")
    assert anio and "buscar_precio con producto fundas" in anio and "las muestra el flujo" in anio


def test_si_insiste_con_el_precio_y_contesta_el_modelo_le_llega_la_frase_que_toca():
    a, m, _ = hasta_la_pregunta_de_modalidad()
    decir(a, m, "cuanto sale? tienen garantia?", AIMessage(GARANTIA))
    assert f"«{NECESITARIA}»" in aviso(m, "INSISTE CON EL PRECIO")
    decir(a, m, "pero cuanto sale? y cuanto tardan en hacerlas?", AIMessage("La confección es de 5 días hábiles"))
    assert f"«{NO_CAMBIA}»" in aviso(m, "INSISTE CON EL PRECIO")


def test_los_avisos_del_recorrido_no_van_con_otro_producto():
    alfombra = {"producto": "alfombra", "modelo": "Gol Trend"}
    a, m = agente()
    decir(a, m, "hola, cuanto sale la alfombra para gol trend?", precio(alfombra), AIMessage(PREGUNTA_MODALIDAD))
    assert [t for t in AVISOS_DEL_RECORRIDO if aviso(m, t)] == []


def test_los_avisos_del_recorrido_no_van_con_las_fundas_ya_cotizadas():
    a, m, _ = hasta_las_opciones(GOL, "en el taller", "hola, fundas para gol trend")
    decir(a, m, "la primera")
    decir(a, m, "y tienen garantia?", AIMessage(GARANTIA))
    assert [t for t in AVISOS_DEL_RECORRIDO if aviso(m, t)] == []


def test_mientras_esta_pendiente_la_pregunta_de_retapizar_no_va_el_aviso_del_recorrido():
    a, m = agente()
    decir(a, m, "hola, fundas tipo tapizado para un polo", AIMessage(PREGUNTA_1BIS))
    assert aviso(m, "PASO 1 BIS PENDIENTE") and aviso(m, "RECORRIDO DE FUNDAS") is None


def test_al_que_elige_tipo_tapizado_de_la_lista_de_productos_no_le_va_el_aviso_del_recorrido():
    # Sigue el recorrido de tipo tapizado, como hasta ahora: no pasa por las dos opciones.
    lista = ("Ofrecemos fundas a medida, fundas tipo tapizado, alfombras y cubrevolantes. ¿Te gustaría conocer "
             "más en detalle alguno de esos productos?")
    a, m = agente()
    a.memoria = [("human", "hola, que productos tienen?"), ("ai", lista)]
    decir(a, m, "las fundas tipo tapizado", AIMessage("Qué modelo de vehículo buscas proteger y renovar?"))
    assert aviso(m, "TIPO TAPIZADO ELEGIDO") and aviso(m, "RECORRIDO DE FUNDAS") is None


def test_al_que_elige_despues_del_video_comparativo_el_modelo_no_le_manda_otro_video():
    a, m, _ = hasta_las_opciones(GOL, "en el taller", "hola, fundas para gol trend")
    decir(a, m, "la segunda, cuanto tardan en hacerlas?",
          precio({"producto": "tipo tapizado", "modelo": "Gol Trend"}), AIMessage(""))
    elegido = aviso(m, "TIPO TAPIZADO ELEGIDO")
    assert elegido and "no le mandes otro video" in elegido
    a, m, _ = hasta_las_opciones(GOL, "en el taller", "hola, fundas para gol trend")
    decir(a, m, "la primera, cuanto tardan en hacerlas?", precio(GOL), AIMessage(""))
    elegido = aviso(m, "FUNDAS A MEDIDA ELEGIDAS")
    assert elegido and "no le mandes otro video" in elegido and "la presentación con su video" not in elegido


# --- El guion ---------------------------------------------------------------------------------------

def test_el_guion_trae_las_frases_del_recorrido_tal_cual():
    recorrido = leer_bloques()["recorrido"]
    for frase in (NECESITARIA, NO_CAMBIA, *DOS_OPCIONES, CUAL_DE_LAS_DOS, SOLO_FUNDAS, DISENO_O_VALOR,
                  ALGUNA_TE_GUSTO, PREGUNTA_TALLER):
        assert f"«{frase}»" in recorrido, frase


def test_el_guion_dice_que_para_elegir_el_diseno_y_el_color_va_el_catalogo():
    recorrido = leer_bloques()["recorrido"]
    paso_4 = recorrido.split("\n4. ", 1)[1].split("\n5. ", 1)[0]
    assert "en lugar de las fotos de los diseños y la carta de colores va el link del catálogo" in paso_4
    assert f"Catálogo: {CATALOGO}" in paso_4


def test_el_guion_ya_no_pide_la_presentacion_ni_el_video_antes_de_envio_o_taller():
    recorrido = leer_bloques()["recorrido"]
    assert "Cada funda se realiza a medida" not in recorrido
    assert "enviar_multimedia con el video de presentación de fundas" not in recorrido
    paso_2 = recorrido.split("\n2. ", 1)[1].split("\n3. ", 1)[0]
    assert "«Qué modelo de vehículo buscas proteger y renovar?»" in paso_2
    assert "sin presentación y sin videos" in paso_2


def test_el_guion_dice_que_la_cotizacion_de_fundas_para_el_taller_cierra_con_su_pregunta():
    recorrido = leer_bloques()["recorrido"]
    paso_5 = recorrido.split("\n5. ", 1)[1]
    assert f"«{PREGUNTA_TALLER}»" in paso_5
    # Antes decía que toda cotización iba «en UN mensaje y sin pregunta final».
    assert "en UN mensaje y sin pregunta final" not in paso_5 and "Las demás cotizaciones van sin pregunta final" in paso_5


# --- Lo que el modelo lee de las herramientas -----------------------------------------------------

def test_buscar_precio_le_cuenta_al_modelo_las_opciones_y_la_pregunta_de_cierre_del_taller():
    from agente.f7.precios.descripcion import DESCRIPCION_BUSCAR_PRECIO

    assert "opciones_de_fundas_pendientes" in DESCRIPCION_BUSCAR_PRECIO
    assert f"«{PREGUNTA_TALLER}»" in DESCRIPCION_BUSCAR_PRECIO
    assert "sin pregunta final: el cliente sigue la conversación" not in DESCRIPCION_BUSCAR_PRECIO


def test_enviar_multimedia_le_cuenta_al_modelo_que_el_video_de_fundas_lo_manda_el_flujo():
    from agente.f7.multimedia.descripcion import DESCRIPCION_ENVIAR_MULTIMEDIA

    assert "el video de fundas lo manda el flujo" in DESCRIPCION_ENVIAR_MULTIMEDIA
    assert "solo si el cliente pide verlo" in DESCRIPCION_ENVIAR_MULTIMEDIA


def test_enviar_multimedia_le_cuenta_al_modelo_que_para_elegir_el_diseno_va_el_catalogo():
    from agente.f7.multimedia.descripcion import DESCRIPCION_ENVIAR_MULTIMEDIA

    assert ("«Quisieras elegir el diseño y color o simplemente saber su valor ?» que quiere elegir, no mandes "
            "las fotos de los diseños ni la carta de colores: en su lugar va el link del catálogo"
            ) in DESCRIPCION_ENVIAR_MULTIMEDIA


# --- El video nuevo de fundas a medida ------------------------------------------------------------

VIDEO_VIEJO = "MP02-presentacion-fundas-a-medida-messenger.mp4"
VIDEO_NUEVO = "MP02-fundas-a-medida-2026-12.mp4"


def test_el_video_de_fundas_a_medida_es_el_que_paso_mateo():
    catalogo = json.loads((RAIZ / "src/agente/f7/multimedia/catalogo.json").read_text(encoding="utf-8"))
    pieza = next(a for a in catalogo["assets"] if a["id"] == "MP02")
    assert pieza["nombre_archivo"] == VIDEO_NUEVO and pieza["bytes"] == 5568640
    assert pieza["sha256"] == "335654bd1e516f2b2c24c5d4e4d64b6ac8b6af1f04eb4386d12b2ceaf30210e8"
    # Otra versión que la del video viejo: son dos videos distintos.
    assert pieza["version"] == "2026-12-29.1" == catalogo["version"]
    # No tiene copia en Drive: viaja dentro del agente, en recursos/f7-media.
    assert pieza["fuente"] == {"tipo": "local", "id": "MP02-fundas-a-medida-2026-12"}
    carpeta = RAIZ / "recursos" / "f7-media"
    assert (carpeta / VIDEO_NUEVO).stat().st_size == 5568640
    assert not (carpeta / VIDEO_VIEJO).exists(), "el video nuevo reemplaza al viejo en todos lados"


def test_con_las_fundas_a_medida_sale_el_video_nuevo():
    a, m, _ = hasta_la_pregunta_de_modalidad("hola, fundas para polo")
    r = decir(a, m, "con envio", precio(POLO), AIMessage(""))
    (mandado,) = [g for g in r.globos if g.tipo == "multimedia"]
    assert mandado.datos["nombre_archivo"] == VIDEO_NUEVO and mandado.datos["version"] == "2026-12-29.1"


def test_a_quien_tenia_el_video_viejo_se_le_muestra_el_nuevo_con_las_fundas_a_medida():
    a, m, _ = hasta_la_pregunta_de_modalidad("hola, fundas para polo")
    a.sesion.multimedia_registrada.insert(0, {"asset_id": "MP02", "version": "2026-11-04.1", "aceptado": True,
                                              "hay_envio_incierto": False, "lote": 1})
    r = decir(a, m, "con envio", precio(POLO), AIMessage(""))
    assert textos(r) == [SOLO_FUNDAS, DISENO_O_VALOR] and piezas(r) == [VIDEO_DE_FUNDAS]

