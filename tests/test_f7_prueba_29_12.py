"""Prueba como cliente real del 29/12/2026 (pedido de Mateo, contra el modelo real). Sin red y sin gastar.

Lo que falló en esa prueba y se corrigió:

- Notas del modelo que le llegaron al cliente antes de la pregunta de envío o taller («Hay modelo
  (Hilux) pero falta la modalidad. Corresponde la pregunta de modalidad tal cual.»).
- El modelo preguntó el vehículo y también envío o taller en el mismo mensaje.
- El flujo iba a mostrar las opciones de fundas y el modelo pasó la conversación a Candela.
- «hola cuanto salen las fundas para un etios» pasó a Candela sin ningún motivo.
- Quien pide el precio de las fundas con su vehículo recibía otra vez la pregunta por el vehículo.
- «la primera para los dos» (dos vehículos) cotizó las fundas a medida y también las tipo tapizado.
- «no me mandes videos q no tengo datos» recibió igual el video comparativo.
"""

from __future__ import annotations

import sys
from pathlib import Path

import pytest
from langchain_core.messages import AIMessage

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from agente.f7 import fundas  # noqa: E402
from agente.f7.precios import vehiculos  # noqa: E402
from agente.f7.prompt import frases_del_guion, leer_bloques  # noqa: E402
from agente.f7.salida import sin_notas_internas  # noqa: E402
from test_f7_recorrido_de_fundas import (  # noqa: E402
    CUAL_DE_LAS_DOS,
    DOS_OPCIONES,
    GOL,
    MODALIDAD_EN_GLOBOS,
    NECESITARIA,
    NO_CAMBIA,
    POLO,
    PREGUNTA_MODALIDAD,
    SIN_MEDIDAS,
    VIDEO_COMPARATIVO,
    agente,
    cotizaciones,
    decir,
    hasta_la_pregunta_de_modalidad,
    hasta_las_opciones,
    piezas,
    precio,
    textos,
)
from test_f7_turno import _sistema, llamada  # noqa: E402

PREGUNTA_VEHICULO = "Qué modelo de vehículo buscas proteger y renovar?"
HILUX_2018 = {"producto": "fundas", "modelo": "Hilux", "anio": 2018}


def pase(motivo, ident="t9"):
    return llamada("derivar_humano", "motivo", motivo, ident=ident)


# --- Las notas del modelo no son para el cliente --------------------------------------------------

@pytest.mark.parametrize("nota", [
    "Hay modelo (Hilux) pero falta la modalidad. Corresponde la pregunta de modalidad tal cual.",
    "Con el modelo conocido (Etios), falta la modalidad. Pregunto solo eso.",
    "El cliente ya dijo el vehículo. Va la pregunta del paso 3.",
    "No llamo buscar_precio porque falta un dato.",
])
def test_las_notas_que_el_modelo_escribe_para_si_no_le_llegan_al_cliente(nota):
    a, m = agente()
    r = decir(a, m, "hola fundas para gol trend, soy de lanus", AIMessage(nota + "\n\n" + PREGUNTA_MODALIDAD))
    assert textos(r) == MODALIDAD_EN_GLOBOS
    assert a.memoria[-1] == ("ai", PREGUNTA_MODALIDAD)


def test_lo_que_contesta_una_pregunta_del_cliente_sale_igual():
    a, m = agente()
    garantia = "Contas con garantía de fábrica por 90 días desde su colocación"
    r = decir(a, m, "fundas para gol trend. que garantia tienen?", AIMessage(garantia + ".\n\n" + PREGUNTA_MODALIDAD))
    assert textos(r) == [garantia, *MODALIDAD_EN_GLOBOS]


def test_las_frases_del_guion_no_se_confunden_con_notas():
    frases = [*frases_del_guion(leer_bloques()), "El envío va a cargo del cliente", NECESITARIA, NO_CAMBIA,
              PREGUNTA_MODALIDAD, PREGUNTA_VEHICULO, CUAL_DE_LAS_DOS, *DOS_OPCIONES,
              "De qué año es tu vehículo? Pregunto para confirmar que contemos con las medidas para las fundas"]
    assert len(frases) > 15
    for frase in frases:
        assert sin_notas_internas(frase) == frase


def test_si_el_modelo_pregunta_el_vehiculo_y_tambien_envio_o_taller_queda_la_de_envio_o_taller():
    a, m = agente()
    r = decir(a, m, "hola cuanto salen las fundas para un etios", AIMessage(PREGUNTA_VEHICULO + PREGUNTA_MODALIDAD))
    assert textos(r) == MODALIDAD_EN_GLOBOS


# --- El pase a Candela que no corresponde ---------------------------------------------------------

def test_si_el_flujo_ya_le_muestra_las_opciones_el_pase_que_pide_el_modelo_no_se_hace():
    a, m, _ = hasta_la_pregunta_de_modalidad()
    r = decir(a, m, "colocacion en caba", precio(GOL), pase("revision_especial"), AIMessage(""))
    assert textos(r) == [*DOS_OPCIONES, CUAL_DE_LAS_DOS] and piezas(r) == [VIDEO_COMPARATIVO]
    assert "humano" not in a.sesion.etiquetas


def test_el_resultado_del_paso_le_dice_al_modelo_que_no_es_motivo_de_pase():
    assert "derivar_humano" in fundas.INSTRUCCIONES_DEL_PASO


@pytest.mark.parametrize("pedido", [
    "hola cuanto salen las fundas para un etios",
    "precio de las fundas para gol trend soy de lanus",
])
def test_pedir_el_precio_de_las_fundas_sin_elegir_envio_o_taller_no_pasa_a_candela(pedido):
    a, m = agente()
    r = decir(a, m, pedido, pase("revision_especial"), AIMessage(PREGUNTA_MODALIDAD))
    assert textos(r) == MODALIDAD_EN_GLOBOS and "humano" not in a.sesion.etiquetas


def test_si_el_modelo_insiste_con_el_pase_se_hace_solo_si_el_cliente_conto_algo_especial():
    # Butacas adaptadas: la segunda vez, pasa. Si solo pidió el precio, no pasa aunque el modelo insista
    # (ronda corta del 29/12: así terminó en Candela uno que solo había dicho «colocadas»).
    for dice, pasa in (("precio fundas gol trend, las butacas son adaptadas", True),
                       ("precio fundas gol trend soy de lanus", False)):
        a, m = agente()
        decir(a, m, dice, pase("revision_especial", "t1"), pase("revision_especial", "t2"), AIMessage(""))
        assert ("humano" in a.sesion.etiquetas) is pasa


@pytest.mark.parametrize("motivo", ["persona", "pago"])
def test_los_demas_motivos_de_pase_siguen_andando(motivo):
    a, m = agente()
    decir(a, m, "precio fundas gol trend soy de lanus", pase(motivo), AIMessage(""))
    assert "humano" in a.sesion.etiquetas


def test_despues_de_una_cotizacion_completa_el_pase_sin_motivo_no_se_hace():
    # Re-prueba del 29/12: contestó «envio a san juan», recibió la cotización y el modelo pasó la charla.
    a, m = agente()
    decir(a, m, "hola, fundas para gol trend. no me mandes videos q no tengo datos", AIMessage(PREGUNTA_MODALIDAD))
    r = decir(a, m, "envio a san juan", precio(GOL), pase("revision_especial"), AIMessage(""))
    assert len(cotizaciones(r)) == 1 and "humano" not in a.sesion.etiquetas


@pytest.mark.parametrize("respuesta, metodo", [
    ("envio a san juan. aceptan cheques?", "transferencia"),  # preguntó otra cosa
    ("envio, pago con debito", "debito"),                     # un medio de pago sin regla: lo ve Candela
])
def test_si_pregunto_otra_cosa_o_el_medio_de_pago_no_tiene_regla_el_pase_se_hace(respuesta, metodo):
    a, m = agente()
    decir(a, m, "hola, fundas para gol trend. no me mandes videos q no tengo datos", AIMessage(PREGUNTA_MODALIDAD))
    decir(a, m, respuesta, precio(GOL, metodo=metodo), pase("revision_especial"), AIMessage(""))
    assert "humano" in a.sesion.etiquetas


def test_preguntar_el_precio_en_efectivo_despues_de_cotizar_no_pasa_a_candela():
    # Última ronda del 29/12: Amarok en el taller, tipo tapizado ya cotizado, «cuanto queda en efectivo?».
    # El modelo consultó el precio en efectivo y después pasó la conversación a Candela.
    a, m, _ = hasta_las_opciones(GOL, "en el taller", "hola, fundas para gol trend")
    decir(a, m, "la segunda")
    tapizado = {"producto": "tipo tapizado", "modelo": "Gol Trend"}
    r = decir(a, m, "cuanto queda en efectivo?", precio(tapizado, metodo="efectivo", modalidad="caba"),
              pase("revision_especial"), AIMessage(""))
    assert "humano" not in a.sesion.etiquetas and cotizaciones(r)


# --- Qué pregunta toca cuando busca fundas y no eligió envío o taller -----------------------------

@pytest.mark.parametrize("pedido", [
    "hola cuanto salen las fundas para onix?",
    "hola fundas para onix",
    "buenas precio fundas",
])
def test_al_que_busca_fundas_y_no_eligio_envio_o_taller_el_modelo_recibe_que_pregunta_toca(pedido):
    a, m = agente()
    decir(a, m, pedido, AIMessage(PREGUNTA_MODALIDAD))
    final = _sistema(m, 0).rsplit("ACCIÓN FINAL:", 1)[1]
    assert "buscar_precio AHORA" not in final
    assert "pregunta de modalidad" in final and "pregunta del modelo" in final
    assert "derivar_humano" in final
    assert "no se lo vuelvas a preguntar" in _sistema(m, 0)


@pytest.mark.parametrize("respuesta, dice", [("me lo mandan a salta?", "envío"), ("en el taller", "taller")])
def test_con_envio_o_taller_ya_elegido_el_modelo_recibe_que_tiene_que_buscar_el_precio(respuesta, dice):
    # «me lo mandan a salta?» ya es envío: el modelo contestó solo «Si, hacemos envios a Salta…» y, al
    # «el valor nomas» que siguió, la frase de insistencia. La charla quedó trabada.
    a, m = agente()
    decir(a, m, "hola fundas para gol trend")
    decir(a, m, respuesta, precio(GOL), AIMessage(""))
    final = _sistema(m, 0).rsplit("ACCIÓN FINAL:", 1)[1]
    assert "ya eligió" in final and dice in final and "buscar_precio AHORA" in final
    assert "insistencia" in final and "pregunta de modalidad" not in final


# --- «La primera para los dos» ---------------------------------------------------------------------

@pytest.mark.parametrize("texto, esperado", [
    ("la primera para los dos", "fundas"),
    ("las primeras para ambos", "fundas"),
    ("la primera en los dos autos", "fundas"),
    ("la primera para todos", "fundas"),
    ("la segunda para las dos camionetas", "tipo tapizado"),
    ("para los dos la segunda", "tipo tapizado"),
    ("las dos", "las dos"),
    ("quiero las dos", "las dos"),
    ("cuanto salen las dos?", "las dos"),
    ("precio de las dos para los dos autos", "las dos"),
    ("la primera y la segunda", "las dos"),
    ("la primera", "fundas"),
    ("la segunda", "tipo tapizado"),
])
def test_elegir_una_opcion_para_los_dos_vehiculos_no_es_pedir_las_dos_opciones(texto, esperado):
    assert fundas.eleccion_de_las_dos(texto) == esperado


def test_la_primera_para_los_dos_vehiculos_cotiza_solo_las_fundas_a_medida():
    a, m = agente()
    decir(a, m, "hola, fundas para una hilux 2018 y un gol trend")
    r = decir(a, m, "en el taller", precio(HILUX_2018, GOL), AIMessage(""))
    assert textos(r)[-1] == CUAL_DE_LAS_DOS
    r = decir(a, m, "la primera para los dos")  # lo resuelve el código, sin el modelo
    assert cotizaciones(r) and not any("tapizado" in c.lower() for c in cotizaciones(r))


# --- «Y las otras cuánto salen?» --------------------------------------------------------------------

@pytest.mark.parametrize("texto, antes, esperado", [
    ("y las otras cuanto salen?", "tipo tapizado", "fundas"),
    ("cuanto sale la otra?", "tipo tapizado", "fundas"),
    ("bueno, cuanto salen?", "tipo tapizado", "fundas"),
    ("cuanto salen las dos?", "tipo tapizado", "las dos"),
    ("y las otras cuanto salen?", None, "las dos"),
    ("bueno, cuanto salen?", None, "las dos"),
])
def test_despues_de_elegir_tipo_tapizado_sin_medidas_las_otras_son_las_fundas_a_medida(texto, antes, esperado):
    assert fundas.eleccion_de_las_dos(texto, antes) == esperado


@pytest.mark.parametrize("pregunta", ["y las otras cuanto salen?", "bueno, cuanto salen?"])
def test_sin_medidas_de_tipo_tapizado_pedir_el_precio_de_las_otras_cotiza_las_fundas_y_no_pasa(pregunta):
    # En la prueba: Clio Mio en el taller, eligió tipo tapizado (no hay medidas) y preguntó por las otras.
    # Se cotizaron las dos, la de tipo tapizado no salió y la conversación pasó a Candela.
    a, m, _ = hasta_las_opciones(POLO, "en el taller", "hola, fundas para polo")
    r = decir(a, m, "la segunda")
    assert textos(r) == [SIN_MEDIDAS]
    r = decir(a, m, pregunta)
    cotizacion, pregunta = cotizaciones(r)
    assert "$363.000" in cotizacion and "tapizado" not in cotizacion.lower() and pregunta.startswith("Quisieras visitarnos")
    assert "humano" not in a.sesion.etiquetas


# --- «No me mandes videos» -------------------------------------------------------------------------

@pytest.mark.parametrize("aviso", [
    "no me mandes videos q no tengo datos",
    "no me envies videos por favor",
    "no me pases mas videos",
    "no me mandes ningun video",
])
def test_al_que_pidio_que_no_le_manden_videos_se_le_cotiza_sin_el_video(aviso):
    a, m = agente()
    decir(a, m, f"hola, fundas para gol trend. {aviso}", AIMessage(PREGUNTA_MODALIDAD))
    r = decir(a, m, "envio a san juan", precio(GOL), AIMessage(""))
    assert piezas(r) == [] and len(cotizaciones(r)) == 1


# -- «corsa clasic»: el vehículo es el que el cliente nombró --------------------------------------
# T04: «ola q tal fundas p un corsa clasic» ofrecía «Polo Clasic o Corsa - Corsa Wagon?». Bien escrito
# («Corsa Classic») ya iba al Corsa. La palabra de más es la versión de una fila que empieza con un
# modelo que el cliente no dijo (el Polo): el vehículo es el que sí dijo. Es la regla de «Fiesta
# Kinetic» (15/12), que ahora vale también entre marcas distintas.

_FILAS_CLASIC = [{"modelo": m, "marca": marca} for marca, m in (
    ("chevrolet", "CORSA - CORSA WAGON"), ("chevrolet", "ONIX"), ("volkswagen", "POLO CLASIC"),
    ("volkswagen", "POLO"), ("volkswagen", "T-CROSS"), ("toyota", "COROLLA G12"),
    ("peugeot", "PARTNER"), ("citroen", "BERLINGO"), ("ford", "KA"),
    ("suzuki", "Grand vitara"), ("renault", "DUSTER"), ("iveco", "Daily / eDaily"), ("fiat", "TORO"),
    ("chery", "CHERRY QQ"), ("volkswagen", "GOL"), ("volkswagen", "GOL TREND"),
    ("chrysler", "Voyager / Grand Voyager"), ("volkswagen", "VOYAGE 2014"), ("volkswagen", "GOL COUNTRI"))]


def _hallados(dicho):
    r = vehiculos.buscar(dicho, _FILAS_CLASIC)
    return r["estado"], {_FILAS_CLASIC[i]["modelo"] for i in r["indices"]}


@pytest.mark.parametrize("dicho", [
    "corsa clasic", "corsa classic", "corsa clasico", "un corsa clasic 2010", "chevrolet corsa clasic"])
def test_corsa_clasic_mal_escrito_es_el_corsa_y_no_se_ofrece_el_polo_clasic(dicho):
    assert _hallados(dicho) == ("candidatas", {"CORSA - CORSA WAGON"})


@pytest.mark.parametrize("dicho", ["polo clasic", "polo classic", "vw polo clasic"])
def test_quien_nombra_el_polo_clasic_recibe_el_polo_clasic(dicho):
    assert _hallados(dicho) == ("candidatas", {"POLO CLASIC"})


@pytest.mark.parametrize("dicho, filas", [
    ("corolla cross", {"COROLLA G12", "T-CROSS"}), ("partner berlingo", {"PARTNER", "BERLINGO"})])
def test_dos_vehiculos_de_marcas_distintas_nombrados_juntos_siguen_siendo_una_pregunta(dicho, filas):
    assert _hallados(dicho)[1] == filas


@pytest.mark.parametrize("dicho, filas", [
    # La palabra de más es el nombre de otro vehículo, no una versión: su fila no tiene hermanas
    # («Daily / eDaily», «Grand vitara»). Sigue la lista, como antes.
    ("toro edaily", {"TORO", "Daily / eDaily"}),
    ("gol y vitara", {"Grand vitara", "GOL", "GOL TREND", "GOL COUNTRI"}),
    # Lo que nombró se parece a dos modelos distintos (Voyager y Voyage): no se elige uno.
    ("voyager countri", {"GOL COUNTRI", "Voyager / Grand Voyager", "VOYAGE 2014"}),
])
def test_entre_marcas_distintas_solo_vale_si_la_palabra_de_mas_es_una_version(dicho, filas):
    assert _hallados(dicho) == ("opciones", filas)


@pytest.mark.parametrize("dicho, fila", [("corsa trend", "CORSA - CORSA WAGON"), ("ka clasic", "KA")])
def test_la_version_de_otro_modelo_no_cambia_el_vehiculo_que_nombro(dicho, fila):
    assert _hallados(dicho) == ("candidatas", {fila})


def test_una_fila_que_empieza_igual_en_otra_marca_no_hace_de_esa_palabra_una_version():
    # «Grand vitara» (Suzuki) y «GRAND SIENA» (Fiat) empiezan igual y no son variantes de un modelo.
    filas = [{"modelo": m, "marca": marca} for marca, m in (
        ("suzuki", "Grand vitara"), ("fiat", "GRAND SIENA"), ("volkswagen", "GOL"), ("volkswagen", "GOL TREND"),
        ("volkswagen", "GOL COUNTRI"), ("ford", "KA"), ("renault", "DUSTER"), ("fiat", "SIENA"))]
    r = vehiculos.buscar("gol y vitara", filas)
    assert r["estado"] == "opciones" and {filas[i]["modelo"] for i in r["indices"]} >= {"Grand vitara", "GOL"}
