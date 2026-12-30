"""17/12: lo que encontró la auditoría de precios sobre la planilla real de diciembre, sin el modelo.

Pedido de Mateo: que los dueños prueben el agente y el vehículo y el precio salgan bien siempre.
"""

import pytest
from langchain_core.messages import AIMessage

from agente.f7.precios import promo
from agente.f7.precios.motor import leer_hoja
from agente.f7.prompt import elige_tipo_tapizado
from agente.f7.salida import respuestas_antes_del_pase, sin_descuento_por_transferencia, sin_jerga
from test_f7_precios import item_de
from test_f7_ronda_14_12 import ACK, agente, diciembre, textos  # noqa: F401
from test_f7_turno import PREGUNTA_MODALIDAD, llamada, piezas

_ENC = ["Marca y Modelo de vehículo", "Juego completo (5 plazas)", "", "2 ASIENTOS INDIVIDUALES", ""]
_MEDIOS = ["", "EFECTIVO", "TRANF", "EFECTIVO", "TRANF"]
FUNDAS = {"title": "Fundas a medida", "sheetId": 877828453, "values": [
    ["DODGE"], _ENC, _MEDIOS,
    ["JOURNEY", 390, 429, 278, 359], ["RAM", 391, 430, 278, 359],
    ["LAND ROVER"], _ENC, _MEDIOS,
    ["discovery", 392, 431, 278, 359], ["Range Rover", 393, 432, 278, 359],
    ["FORD"], _ENC, _MEDIOS,
    ["RANGER", 330, 363, 260, 336], ["NUEVA RANGER (2016+)", 330, 363, 260, 336],
    ["RANGER 6 PLAZAS ( Con Apoya brazos delantero )", 390, 429, 278, 359],
    ]}
FUNDAS_VW = {"title": "Fundas a medida", "sheetId": 877828453, "values": [
    ["VOLKSWAGEN"], _ENC, _MEDIOS,
    ["GOL", 330, 363, 260, 336], ["GOL TREND", 330, 363, 260, 336], ["GOL COUNTRI", 330, 363, 260, 336]]}
TAPIZADO = {"title": "TIPO TAPIZADO", "sheetId": 613213257, "values": [
    ["TOYOTA"], _ENC, _MEDIOS, ["Corolla 2014/2022/2026", 490, 539, 370, 479],
    ["CITROEN"], _ENC, _MEDIOS, ["C3 2023", 490, 539, 370, 479]]}
ALFOMBRAS = {"title": "Termoformadas", "sheetId": 0, "values": [
    ["Marca", "Vehículo/Modelo", "EFECTIVO", "TRANSFERENCIA"],
    ["Dodge-Ram-Jeep", "RAM 1.500 & 2500 (5th. Generation)", 365, 441],
    ["Dodge-Ram-Jeep", "RAM Rampange", 335, 406],
    ["TOYOTA", "TOYOTA SW4 05-15"],
    ["Toyota", "Toyota SW4-Innova 1ra y 2da fila  (2016 en adelante)", 335, 406],
    ["Toyota", "Toyota SW4-Innova 1ra y 2da fila con Overmat", 347, 420],
    ["Toyota", "Toyota SW4-Innova SC Combo 7 asientos", 549, 664],
    ["Toyota", "Toyota SW4 SC Combo 5 Asientos", 525, 635],
    ["Toyota", "Toyota SW4 baul 5 Asientos", 287, 348],
    ["Volkswagen", "Volkswagen Vento MK5 2008 -11", 319, 387],
    ["Volkswagen", "Volkswagen Volkswagen Vento MK6 2011 -18", 320, 388],
    ["Volkswagen", "Volkswagen Vento MK7 2018+", 319, 387]]}


@pytest.mark.parametrize("hoja, producto, modelo, anio, importe", [
    (FUNDAS, "fundas", "RAM", None, 430), (FUNDAS, "fundas", "Dodge RAM 2500", None, 430),
    (FUNDAS, "fundas", "ram 1500", 2020, 430), (FUNDAS, "fundas", "Journey", None, 429),
    (FUNDAS, "fundas", "Range Rover", None, 432), (FUNDAS, "fundas", "range rover evoque", 2018, 432),
    (FUNDAS, "fundas", "Land Rover Discovery", None, 431),
    # Valen lo mismo con cualquier año: se cotiza sin preguntar.
    (FUNDAS, "fundas", "Ranger", None, 363), (FUNDAS, "fundas", "Ford Ranger", None, 363),
    (FUNDAS_VW, "fundas", "Gol Power", None, 363),
    (ALFOMBRAS, "alfombra", "RAM 1500", None, 441), (ALFOMBRAS, "alfombra", "dodge ram 2500", None, 441),
    (ALFOMBRAS, "alfombra", "Rampage", None, 406),
    (ALFOMBRAS, "alfombra", "Vento", 2014, 388), (ALFOMBRAS, "alfombra", "Vento", 2020, 387),
    # La alfombra sin más es la de habitáculo, no el combo con baúl.
    (ALFOMBRAS, "alfombra", "SW4", 2019, 406), (ALFOMBRAS, "alfombra", "SW4 combo 7 asientos", 2019, 664),
    (ALFOMBRAS, "alfombra", "SW4 combo 5 asientos", 2019, 635),
])
def test_cotiza_la_fila_que_corresponde(hoja, producto, modelo, anio, importe):
    consulta = {"producto": producto, "modelo": modelo, **({"anio": anio} if anio else {})}
    item = item_de(hoja, consulta)
    assert (item["estado"], item["precios"].get("transferencia")) == ("cotizado", importe), item


@pytest.mark.parametrize("modelo", ["Corolla Cross", "Toyota Corolla Cross", "C3 Aircross"])
def test_otro_vehiculo_que_comparte_el_nombre_no_se_cotiza(modelo):
    item = item_de(TAPIZADO, {"producto": "tipo tapizado", "modelo": modelo, "anio": 2023})
    assert item["estado"] == "no_encontrado" and "No contamos con las medidas" in item["motivo"]


def test_una_marca_sin_importes_sigue_siendo_un_titulo():
    assert [f["modelo"] for f in leer_hoja(FUNDAS)][:4] == ["JOURNEY", "RAM", "discovery", "Range Rover"]


# --- Conversaciones simuladas como los dueños, con el modelo real (17/12) ---------------------------

GOL = {"producto": "fundas", "modelo": "Gol Trend"}
MODALIDAD_EN_GLOBOS = ["Hacemos envios a todo el pais y nuestro taller esta situado en CABA",
                       "Quisieras la opción de envio o colocarlo en nuestro taller?"]


def precio(*consultas, metodo="transferencia"):
    return llamada("buscar_precio", "pedido", {"consultas": list(consultas), "modalidad": "envio",
                                               "tipo_solicitud": "consulta", "metodo_pago": metodo})


def cotizaciones(r):
    return [g.texto for g in r.globos if g.tipo == "cotizacion"]


def con_fundas_cotizadas(*despues):
    """Una conversación con las fundas a medida ya cotizadas, con envío.

    29/12 (recorrido de fundas de Mateo): antes de cotizar se le muestran las opciones para su
    vehículo. Elige las fundas a medida y la cotización sale sin pasar por el modelo.
    """
    a, modelo = agente([precio(GOL), AIMessage(""), *despues])
    r = a.responder("fundas para gol trend, con envio")
    assert r.error is None and cotizaciones(r) == []
    r = a.responder("las fundas a medida")
    assert r.error is None and "$363.000" in cotizaciones(r)[0]
    return a, modelo


def test_si_el_modelo_solo_manda_el_video_el_cliente_recibe_la_pregunta_de_envio_o_taller(diciembre):
    # P5: «fundas para 208» recibió la presentación y el video, sin ninguna pregunta.
    # 29/12 (recorrido de fundas de Mateo): la presentación y el video ya no van antes de la pregunta
    # de envío o taller. Si el modelo manda el video por su cuenta no sale, y el cliente recibe la pregunta.
    video = llamada("enviar_multimedia", "solicitudes",
                    [{"producto": "fundas", "contenido": "presentacion", "formato": "video"}])
    a, _ = agente([video, AIMessage("Listo, ya te mandé el video de presentación.")])
    r = a.responder("fundas para gol trend")
    assert piezas(r) == [] and textos(r) == MODALIDAD_EN_GLOBOS
    assert a.memoria[-1][1].endswith(PREGUNTA_MODALIDAD)


def test_la_frase_de_envios_no_sale_dos_veces_con_el_signo_mal_puesto():
    # D1: «¿Hacemos envíos a todo el país y nuestro taller está en CABA. Quisieras…».
    a, _ = agente([AIMessage("¿Hacemos envíos a todo el país y nuestro taller está en CABA. Quisieras la opción de "
                             "envío o colocarlo en nuestro taller?")])
    assert textos(a.responder("alfombras para un gol trend")) == MODALIDAD_EN_GLOBOS


def test_lo_que_agrega_se_cotiza_aunque_el_modelo_solo_mande_el_video(diciembre):
    # D1: «Tenes cubre volante / Y alfombras» con las fundas cotizadas y el envío elegido.
    material = llamada("enviar_multimedia", "solicitudes", [{"producto": "cubrevolante", "contenido": "presentacion"}])
    a, _ = con_fundas_cotizadas(material, AIMessage("Sí, tenemos cubrevolante, te mandé info."))
    r = a.responder("Tenes cubre volante")
    assert r.error is None and piezas(r) == ["CV01"]
    assert cotizaciones(r) == ["El cubrevolante sale $72.600 por transferencia."] and textos(r) == []


@pytest.mark.parametrize("texto", ["de que material es el cubrevolante?", "como se limpia el volante?",
                                   "no quiero el volante"])
def test_si_pregunta_otra_cosa_no_se_cotiza_solo(diciembre, texto):
    a, _ = con_fundas_cotizadas(AIMessage("Es de cuero automotor"))
    assert cotizaciones(a.responder(texto)) == []


def test_un_vehiculo_nuevo_despues_de_la_pregunta_no_queda_en_silencio():
    # E3: «Tengo una hilux 2017 / Y una jeep renegade 2017».
    a, _ = agente([AIMessage(PREGUNTA_MODALIDAD), AIMessage(PREGUNTA_MODALIDAD)])
    a.responder("alfombras")
    assert textos(a.responder("Tengo una hilux 2017\nY una jeep renegade 2017")) == MODALIDAD_EN_GLOBOS


def test_el_plazo_sale_aunque_en_el_mismo_parrafo_nombre_a_candela():
    plazo = "La confección de las fundas lleva 5 días hábiles desde la seña, y la colocación 4 a 5 horas."
    assert respuestas_antes_del_pase(plazo + " El costo de envío te lo confirma Candela.") == [plazo]
    a, _ = agente([llamada("derivar_humano", "motivo", "revision_especial"),
                   AIMessage(plazo + " El costo de envío te lo confirma Candela.")])
    r = a.responder("Qué precio tiene el envío y cuánto tiempo tardan en fabricarlos")
    assert [g.texto for g in r.globos if g.tipo != "saludo"] == [plazo.rstrip("."), ACK]


def test_pregunta_si_en_credito_sale_lo_mismo_y_va_el_valor_de_las_cuotas(diciembre):
    # M2: se le reenviaba la misma cotización. El modelo además decía que era el mismo valor.
    a, _ = con_fundas_cotizadas(precio(GOL), AIMessage("Sí, es el mismo valor en 3 cuotas de crédito."))
    r = a.responder("Ósea sale mismo en crédito que en transferencia ?")
    assert cotizaciones(r) == ["Para tu Gol Trend podes abonar en 3 cuotas de $142.451 cada una con tarjeta de "
                               "crédito los días miércoles, viernes y sábado"]
    assert textos(r) == []


def test_no_se_afirma_que_en_cuotas_sale_lo_mismo():
    assert sin_descuento_por_transferencia("Sí, es el mismo valor en 3 cuotas que en transferencia.") == ""
    assert sin_descuento_por_transferencia("Las 3 cuotas son con tarjeta de crédito") != ""


def test_preguntar_la_diferencia_no_elige_tipo_tapizado():
    assert not elige_tipo_tapizado("Cual es la diferencia de tipo tapizado\nY fundas a medida", True)
    assert elige_tipo_tapizado("Quiero tipo tapizado", True)


def test_precio_sin_producto_y_pregunta_por_envios_contesta_las_dos_cosas():
    # E1: «Precio / Partner / Hacen envíos» recibía solo la pregunta por el producto.
    a, _ = agente([AIMessage("")])
    dichos = textos(a.responder("Precio\nPartner\nHacen envíos"))
    assert dichos[0] == "Si, hacemos envios a todo el pais" and dichos[-1].startswith("Te gustaría recibir información")


def test_los_dos_precios_le_avisa_al_modelo_que_se_cotizo(diciembre):
    a, modelo = con_fundas_cotizadas(precio({"producto": "cubrevolante"}), AIMessage(""), AIMessage(""))
    a.responder("Y el volante que precio tiene ?")
    r = a.responder("Pásame los dos precios en efectivo y en 3 cuotas")
    assert r.detalle["ya_cotizados"] == "fundas Gol Trend; cubrevolante"


@pytest.mark.parametrize("texto", ["Cómo se abona en 2 veces", "Se puede pagar en dos partes?"])
def test_como_se_abona_en_dos_partes_se_contesta_sin_pasar_a_candela(diciembre, texto):
    a, _ = con_fundas_cotizadas()
    r = a.responder(texto)
    assert textos(r) == [promo.DOS_PARTES_ENVIO] and "humano" not in a.sesion.etiquetas


def test_sin_palabras_de_las_instrucciones():
    assert sin_jerga("El tema del logo lo confirma Candela, que ve factibilidad e inclusión con vos.") == (
        "El tema del logo lo confirma Candela.")
    assert sin_jerga("Podes elegir el diseño que te guste") == "Podes elegir el diseño que te guste"
