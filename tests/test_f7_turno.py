"""Pruebas del turno de F7 y de la web en modo F7. Sin red y sin gastar tokens.

El modelo es uno falso que devuelve respuestas armadas a mano (con o sin
pedidos de herramientas) y anota lo que recibe. La planilla es una inventada,
con importes inventados.
"""

from __future__ import annotations

import copy
import json
import sys
from pathlib import Path

import pytest
from langchain_core.messages import AIMessage, HumanMessage, SystemMessage, ToolMessage

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from agente.f7.salida import MARCA_MEMORIA  # noqa: E402
from agente.f7.textos import ACK_BORRAR, SALUDO_INICIAL  # noqa: E402
from agente.f7.turno import AgenteF7  # noqa: E402

# Con qué cierra la cotización de fundas para el taller (29/12), en un mensaje aparte (31/12).
PREGUNTA_TALLER = ("Quisieras visitarnos para conocer la calidad del trabajo que realizamos o preferís encargarlo "
                   "por transferencia?")

# Importes inventados, con la forma de la hoja oficial.
PLANILLA = [
    {"title": "Fundas a medida", "sheetId": 877828453, "values": [
        ["RENAULT"],
        ["Marca y Modelo de vehículo", "Juego completo (5 plazas)", "", "2 ASIENTOS INDIVIDUALES", ""],
        ["", "EFECTIVO", "TRANF", "EFECTIVO", "TRANF"],
        ["CLIO", 140000, 150000, 80000, 90000]]},
]


def leer_hojas_falso(titulos):
    return [copy.deepcopy(h) for h in PLANILLA if h["title"] in titulos]


class ModeloFalso:
    """Devuelve las respuestas en orden y anota cada entrada que recibe."""

    def __init__(self, respuestas):
        self.respuestas = list(respuestas)
        self.entradas: list[list] = []
        self.herramientas = None

    def bind_tools(self, herramientas, **kwargs):
        self.herramientas = herramientas
        return self

    def invoke(self, mensajes):
        self.entradas.append(list(mensajes))
        if not self.respuestas:
            raise AssertionError("se llamó al modelo más veces de las previstas")
        return self.respuestas.pop(0)


def llamada(nombre, argumento, valor, ident="t1"):
    return AIMessage("", tool_calls=[{"name": nombre, "args": {argumento: valor}, "id": ident}])


def agente(respuestas):
    modelo = ModeloFalso(respuestas)
    return AgenteF7(modelo, leer_hojas=leer_hojas_falso), modelo


def tipos(resultado):
    return [g.tipo for g in resultado.globos]


# -- borrar ---------------------------------------------------------------------


def test_borrar_confirma_saca_humano_y_arranca_memoria_nueva():
    a, modelo = agente([])
    a.sesion.etiquetas[:] = ["cliente", "humano"]
    a.memoria = [("human", "hola"), ("ai", "buenas")]
    a.sesion.multimedia_registrada.append(
        {"asset_id": "AL01", "version": "v", "aceptado": True, "hay_envio_incierto": False}
    )

    r = a.responder("borrar")

    assert [(g.tipo, g.texto) for g in r.globos] == [("borrar", ACK_BORRAR)]
    assert a.sesion.etiquetas == ["cliente"]
    assert a.memoria == []
    assert a.sesion.multimedia_registrada == []
    assert a.sesion.epoca == r.detalle["message_id"]
    assert modelo.entradas == [], "borrar no pasa por el modelo"


def test_despues_de_borrar_vuelve_a_saludar():
    a, _ = agente([AIMessage("Buenas"), AIMessage("Hola de nuevo")])
    assert tipos(a.responder("hola"))[0] == "saludo"
    a.responder("borrar")
    assert tipos(a.responder("hola"))[0] == "saludo"


# -- saludo y memoria -----------------------------------------------------------


def test_saludo_solo_en_el_primer_mensaje_y_memoria_entre_turnos():
    a, modelo = agente([AIMessage("En qué te puedo ayudar?"), AIMessage("Dale")])

    r1 = a.responder("hola")
    assert r1.error is None
    assert r1.globos[0].tipo == "saludo" and r1.globos[0].texto == SALUDO_INICIAL
    assert tipos(r1)[1:] == ["texto"]
    assert r1.detalle["saludo"] is True

    r2 = a.responder("quiero fundas")
    assert r2.error is None
    assert "saludo" not in tipos(r2)
    assert [g.texto for g in r2.globos] == ["Dale"]

    # El segundo turno ve lo hablado: el lote anterior, la salida segura y el lote nuevo.
    segunda = modelo.entradas[1]
    assert isinstance(segunda[0], SystemMessage)
    assert [type(m) for m in segunda[1:]] == [HumanMessage, AIMessage, HumanMessage]
    assert [m.content for m in segunda[1:]] == ["hola", "En qué te puedo ayudar?", "quiero fundas"]
    assert a.memoria[-2:] == [("human", "quiero fundas"), ("ai", "Dale")]


def test_el_prompt_va_en_dos_bloques_y_solo_el_fijo_se_cachea():
    a, modelo = agente([AIMessage("Hola")])
    r = a.responder("hola")

    sistema = modelo.entradas[0][0]
    assert isinstance(sistema.content, list) and len(sistema.content) == 2
    fijo, resto = sistema.content
    assert fijo["cache_control"] == {"type": "ephemeral"}
    assert "cache_control" not in resto
    completo = fijo["text"] + resto["text"]
    assert "CONTEXTO OPERATIVO SUMINISTRADO POR EL WORKFLOW" in resto["text"]
    assert "El flujo ya envió su saludo inicial en este turno." in completo
    assert r.detalle["bloques_usados"][:3] == ["base", "recorrido", "conocimiento"]
    assert r.detalle["prompt_version"]
    # Las tres herramientas, con el esquema de n8n.
    nombres = [h.name for h in modelo.herramientas]
    assert nombres == ["buscar_precio", "enviar_multimedia", "derivar_humano"]
    esquema = modelo.herramientas[0].args_schema
    assert esquema["required"] == ["pedido"] and esquema["additionalProperties"] is False


def test_si_falla_el_modelo_el_error_llega_y_no_se_guarda_memoria():
    class Roto(ModeloFalso):
        def invoke(self, mensajes):
            raise RuntimeError("se cayó la API")

    a = AgenteF7(Roto([]), leer_hojas=leer_hojas_falso)
    r = a.responder("hola")
    assert "se cayó la API" in r.error
    assert tipos(r) == ["saludo"]
    assert a.memoria == []


# -- cotización -----------------------------------------------------------------


def test_cotizacion_manda_el_globo_descarta_el_texto_libre_y_anota_la_memoria():
    pedido = {"consultas": [{"producto": "fundas", "modelo": "Clio"}], "tipo_solicitud": "consulta"}
    a, modelo = agente([
        llamada("buscar_precio", "pedido", pedido), AIMessage(""),
        llamada("buscar_precio", "pedido", pedido, ident="t2"),
        AIMessage("Te paso el presupuesto: sale $999.999 por transferencia"),
    ])

    # 29/12 (recorrido de fundas de Mateo): antes de la primera cotización de fundas se le muestran
    # las opciones para su vehículo (en el taller, las dos, con el video comparativo).
    primero = a.responder("hola, precio de fundas para clio\nen el taller")
    assert primero.error is None, primero.error
    assert primero.detalle["modalidad"] == "caba"
    assert tipos(primero) == ["saludo", "texto", "texto", "multimedia", "texto"]

    r = a.responder("pasame el precio de las fundas a medida para el clio")

    assert r.error is None, r.error
    # 31/12 (Mateo): la cotización y, en otro mensaje, su pregunta.
    assert tipos(r) == ["cotizacion", "cotizacion"]
    cotizacion, pregunta = (g.texto for g in r.globos)
    assert "Clio" in cotizacion and "$150.000" in cotizacion and pregunta == PREGUNTA_TALLER
    assert "999.999" not in " ".join(g.texto for g in r.globos)

    # La herramienta le devolvió al modelo el JSON del subflujo.
    resultado = modelo.entradas[3][-1]
    assert isinstance(resultado, ToolMessage)
    assert json.loads(resultado.content)["estado"] == "cotizado"
    assert r.detalle["herramientas"][0]["herramienta"] == "buscar_precio"
    assert r.detalle["herramientas"][0]["resultado"]["estado"] == "cotizado"
    assert r.detalle["control"]["final"]["output"] == ""

    # En la memoria queda la nota de cotización, no el texto crudo con el importe.
    rol, guardado = a.memoria[-1]
    assert rol == "ai" and MARCA_MEMORIA in guardado
    assert "999.999" not in guardado and "150.000" not in guardado


# -- derivación -----------------------------------------------------------------


def test_derivacion_confirma_el_pase_y_el_turno_siguiente_calla():
    a, modelo = agente([
        llamada("derivar_humano", "motivo", "pago"),
        AIMessage("Listo, te paso con Candela"),
    ])

    r = a.responder("ya quiero pagar la seña")
    assert r.error is None, r.error
    assert tipos(r) == ["saludo", "derivacion"]
    assert "humano" in a.sesion.etiquetas
    assert r.detalle["nota"]

    llamadas = len(modelo.entradas)
    r2 = a.responder("hola? sigue ahí?")
    assert r2.globos == [] and r2.error is None
    assert r2.detalle["accion"] == "silencio_humano" and r2.detalle["nota"]
    assert len(modelo.entradas) == llamadas, "con «humano» no se llama al modelo"


def test_pedido_de_persona_sin_derivar_dispara_la_derivacion_automatica():
    a, _ = agente([AIMessage("Claro, en un rato te escribe alguien")])

    r = a.responder("quiero hablar con una persona")

    assert r.error is None, r.error
    assert r.detalle["derivacion_automatica"]["motivo"] == "revision_especial"
    assert r.detalle["derivacion_automatica"]["solicitud_id"].endswith(":derivacion-v1")
    assert "derivacion" in tipos(r)
    assert "humano" in a.sesion.etiquetas


# -- web --------------------------------------------------------------------------


def _eventos_sse(cuerpo: str) -> list[tuple[str, dict]]:
    eventos = []
    for bloque in cuerpo.strip().split("\n\n"):
        tipo = next(l[7:] for l in bloque.splitlines() if l.startswith("event: "))
        datos = next(l[6:] for l in bloque.splitlines() if l.startswith("data: "))
        eventos.append((tipo, json.loads(datos)))
    return eventos


@pytest.fixture
def web_f7(monkeypatch):
    from fastapi.testclient import TestClient

    from agente.web import app as web

    monkeypatch.setenv("AGENTE", "f7")
    falso, modelo = agente([
        AIMessage(
            "Hola. En qué te ayudo?",
            usage_metadata={"input_tokens": 10, "output_tokens": 3, "total_tokens": 13},
        ),
    ])
    monkeypatch.setattr(web, "_agente_f7", falso)
    return TestClient(web.app), web, modelo


def test_web_en_modo_f7_manda_un_globo_por_mensaje(web_f7):
    cliente, web, _ = web_f7

    r = cliente.post("/api/mensaje", json={"texto": "hola"})
    assert r.status_code == 200
    eventos = _eventos_sse(r.text)

    globos = [d for t, d in eventos if t == "globo"]
    assert [g["tipo"] for g in globos] == ["saludo", "texto", "texto"]
    assert globos[0]["texto"] == SALUDO_INICIAL
    assert [g["texto"] for g in globos[1:]] == ["Hola", "En qué te ayudo?"]

    tipos_evento = [t for t, _ in eventos]
    assert tipos_evento[-2:] == ["detalle", "fin"]
    detalle = dict(eventos)["detalle"]
    assert detalle["fase"] and detalle["modalidad"] == "sin_confirmar"
    fin = dict(eventos)["fin"]
    assert fin["tokens_entrada"] == 10 and fin["tokens_salida"] == 3
    assert fin["mensajes_en_memoria"] == 2

    assert cliente.get("/api/estado").json()["agente"] == "f7"
    assert cliente.post("/api/reiniciar").json()["mensajes_en_memoria"] == 0
    assert web._agente_f7.memoria == []


def test_web_en_modo_f7_edita_el_prompt_de_f7(web_f7, monkeypatch, tmp_path):
    cliente, web, _ = web_f7
    from agente.f7 import prompt

    p = cliente.get("/api/prompt").json()
    assert "<!-- BLOQUE base -->" in p["texto"]
    assert p["ruta"].endswith("SYSTEM_PROMPT_F7_V1.md")

    # Guardar va al archivo de F7 (acá, a una copia) y avisa si se rompió un bloque.
    copia = tmp_path / "prompt.md"
    monkeypatch.setattr(prompt, "RUTA_PROMPT", copia)
    r = cliente.post("/api/prompt", json={"texto": "<!-- BLOQUE base -->\nsolo base"}).json()
    assert r["ok"] and "Falta bloque" in r["aviso"]
    assert copia.read_text(encoding="utf-8").startswith("<!-- BLOQUE base -->")


def test_web_media_solo_del_catalogo(web_f7, monkeypatch, tmp_path):
    cliente, web, _ = web_f7
    monkeypatch.setenv("F7_MEDIA_DIR", str(tmp_path))
    monkeypatch.setattr(web, "_MEDIA_ENCONTRADA", {})

    assert cliente.get("/api/f7/media/NO-EXISTE").status_code == 404
    assert cliente.get("/api/f7/media/AL01").status_code == 404  # sin copia local

    pieza = web._piezas_catalogo_f7()["AL01"]
    (tmp_path / "sub").mkdir()
    (tmp_path / "sub" / pieza["nombre_archivo"]).write_bytes(b"imagen")
    r = cliente.get("/api/f7/media/AL01")
    assert r.status_code == 200 and r.content == b"imagen"


def test_la_web_de_pruebas_toma_las_fotos_y_videos_de_la_carpeta_del_proyecto(web_f7, monkeypatch):
    # 29/12: el video nuevo de fundas a medida está solo en recursos/f7-media. Sin F7_MEDIA_DIR la web
    # buscaba en la carpeta del proyecto viejo, que no lo tiene.
    cliente, web, _ = web_f7
    monkeypatch.delenv("F7_MEDIA_DIR", raising=False)
    monkeypatch.setattr(web, "_MEDIA_ENCONTRADA", {})

    assert web._carpeta_media_f7() == web.RAIZ / "recursos" / "f7-media"
    r = cliente.get("/api/f7/media/MP02")
    assert r.status_code == 200 and len(r.content) == web._piezas_catalogo_f7()["MP02"]["bytes"] == 5568640


def test_sin_agente_f7_la_web_sigue_siendo_la_del_kit(monkeypatch):
    from fastapi.testclient import TestClient

    from agente.web import app as web

    monkeypatch.delenv("AGENTE", raising=False)
    assert web.modo_f7() is False
    assert TestClient(web.app).get("/api/estado").json()["agente"] == "kit"


# -- Pedido de Mateo del 17/11: la presentación de fundas va con su video -------
# 29/12 (recorrido de fundas de Mateo): ya no. Con el modelo del vehículo va directo la pregunta de
# envío o taller; la presentación («Cada funda se realiza a medida…») no sale más y el video lo
# muestra el recorrido cuando el cliente ya eligió la modalidad (tests/test_f7_recorrido_de_fundas.py).

# La presentación del guion anterior al 29/12/2026. Desde el recorrido de fundas de Mateo ya no va
# antes de la pregunta de envío o taller: acá queda como lo que el modelo podría escribir por costumbre.
PRESENTACION_FUNDAS = ("Cada funda se realiza a medida y por encargo para cada butaca , el material que "
                       "utilizamos es cuero automotor. Podes elegir diseño y color que te guste")

PREGUNTA_MODALIDAD = ("Hacemos envios a todo el pais y nuestro taller esta situado en CABA. "
                      "Quisieras la opción de envio o colocarlo en nuestro taller?")


def test_la_presentacion_vieja_ya_no_sale_y_va_directo_la_pregunta_de_envio_o_taller():
    a, _ = agente([AIMessage(PRESENTACION_FUNDAS + "\n\n" + PREGUNTA_MODALIDAD)])
    r = a.responder("hola, precio de fundas para clio")
    assert r.error is None, r.error
    assert tipos(r) == ["saludo", "texto", "texto"]
    assert [g.texto for g in r.globos[1:]] == ["Hacemos envios a todo el pais y nuestro taller esta situado en CABA",
                                               "Quisieras la opción de envio o colocarlo en nuestro taller?"]
    assert "video_presentacion_automatico" not in r.detalle


def test_si_el_modelo_presenta_y_cotiza_en_el_taller_salen_las_dos_opciones_del_recorrido():
    pedido = {"consultas": [{"producto": "fundas", "modelo": "Clio"}], "tipo_solicitud": "consulta"}
    a, _ = agente([
        AIMessage("", tool_calls=[
            {"name": "enviar_multimedia", "id": "t1",
             "args": {"solicitudes": [{"producto": "fundas", "contenido": "presentacion", "formato": "video"}]}},
            {"name": "buscar_precio", "id": "t2", "args": {"pedido": pedido}},
        ]),
        AIMessage(PRESENTACION_FUNDAS),
    ])
    r = a.responder("hola, precio de fundas para clio\nen el taller")
    assert r.error is None, r.error
    # Ni la presentación vieja ni su video: las dos opciones, con el video comparativo y su pregunta.
    assert tipos(r) == ["saludo", "texto", "texto", "multimedia", "texto"] and piezas(r) == ["MP01"]
    assert [g.texto for g in r.globos if g.tipo == "texto"] == [
        "Tengo estas dos opciones para ofrecerte", "El diseño y color es a eleccion", PREGUNTA_DE_COMPARACION]
    assert "Cada funda se realiza" not in a.memoria[-1][1]


def test_el_video_de_presentacion_no_se_repite():
    a, _ = agente([AIMessage(PRESENTACION_FUNDAS), AIMessage(PRESENTACION_FUNDAS)])
    a.responder("precio de fundas para clio")
    r = a.responder("y las fundas como son?")
    assert "multimedia" not in tipos(r)


def test_si_el_modelo_manda_el_video_que_nadie_pidio_no_sale_y_va_la_pregunta_de_envio_o_taller():
    a, _ = agente([
        llamada("enviar_multimedia", "solicitudes",
                [{"producto": "fundas", "contenido": "presentacion", "formato": "video"}]),
        AIMessage(PREGUNTA_MODALIDAD),
    ])
    r = a.responder("cuanto salen las fundas para un clio")
    assert r.error is None, r.error
    assert tipos(r) == ["saludo", "texto", "texto"]
    assert r.globos[-1].texto.startswith("Quisieras la opción de envio")


def test_si_pide_videos_no_se_agrega_la_presentacion():
    a, _ = agente([
        llamada("enviar_multimedia", "solicitudes",
                [{"producto": "fundas", "contenido": "presentacion", "formato": "video"}]),
        AIMessage(""),
    ])
    r = a.responder("tenes videos de las fundas?")
    assert tipos(r) == ["saludo", "multimedia"]


def test_la_presentacion_no_se_repite_aunque_el_agente_la_escriba():
    a, _ = agente([AIMessage(PRESENTACION_FUNDAS + "\n\n" + PREGUNTA_MODALIDAD),
                   AIMessage(PRESENTACION_FUNDAS + "\n\nDale")])
    a.responder("precio de fundas para clio")
    r = a.responder("ok")
    assert all(not g.texto.startswith("Cada funda") for g in r.globos)


def test_el_video_ya_mandado_no_se_reenvia_si_no_lo_pidio():
    video = [{"producto": "fundas", "contenido": "presentacion", "formato": "video"}]
    a, _ = agente([
        llamada("enviar_multimedia", "solicitudes", video), AIMessage("Listo"),
        llamada("enviar_multimedia", "solicitudes", video, ident="t2"), AIMessage("Dale"),
        llamada("enviar_multimedia", "solicitudes", video, ident="t3"), AIMessage(""),
    ])
    # 29/12: el video de fundas sale si el cliente lo pide; antes iba solo con la presentación.
    assert piezas(a.responder("tenes un video de las fundas para clio?")) == ["MP02"]
    r = a.responder("en el taller")  # no pidió videos: no se reenvía
    assert "multimedia" not in tipos(r)
    r = a.responder("me mandas el video de nuevo?")  # lo pidió: se reenvía
    assert "multimedia" in tipos(r)


# -- Corrección del 20/11 (campaña de pruebas): la pregunta de retapizar ----------
# Con «precio de fundas tipo tapizado para una Hilux 2020» el agente salteó el
# paso 1 bis. Ahora el código avisa en el prompt del turno que la pregunta está
# pendiente, para que no dependa de que el modelo se acuerde.

from agente.f7.prompt import AVISO_PASO_1BIS, frases_paso_1bis, leer_bloques  # noqa: E402


def _sistema(modelo, n=0) -> str:
    contenido = modelo.entradas[n][0].content
    return "".join(b["text"] for b in contenido) if isinstance(contenido, list) else contenido


def test_las_frases_del_paso_1bis_salen_del_prompt():
    frases = frases_paso_1bis(leer_bloques())
    assert len(frases) == 3
    assert frases[0] == "Quisieras cambiar tu tapizado o protegerlo con unas fundas que se colocan por encima?"
    assert frases[1].startswith("Pudieras acercarte a nuestro taller")
    assert frases[2].startswith("En ese caso podemos ofrecerte nuestras fundas a medida")


@pytest.mark.parametrize("texto", [
    "precio de fundas tipo tapizado para una Hilux 2020",
    "Hola quiero retapizar las butacas de mi auto",
    "buenas, hacen tapizados? soy de cordoba capital",
    "cuanto sale tapizar los asientos de un gol",
])
def test_si_nombra_tapizado_y_la_pregunta_no_se_hizo_el_turno_lo_avisa(texto):
    pregunta = frases_paso_1bis(leer_bloques())[0]
    a, modelo = agente([AIMessage(pregunta)])
    r = a.responder(texto)
    sistema = _sistema(modelo)
    assert AVISO_PASO_1BIS in sistema
    assert pregunta in sistema.split(AVISO_PASO_1BIS, 1)[1], "el aviso trae la pregunta literal"
    assert r.detalle["pregunta_tapizado_pendiente"] is True


def test_con_el_aviso_la_accion_final_no_empuja_a_cotizar():
    a, modelo = agente([AIMessage("ok")])
    a.responder("precio de fundas tipo tapizado para una Hilux 2020")  # fase cotizacion
    accion = _sistema(modelo).rsplit("ACCIÓN FINAL:", 1)[1]
    assert "buscar_precio AHORA" not in accion
    assert "1 bis" in accion


def test_si_la_pregunta_ya_se_hizo_no_avisa_de_nuevo():
    pregunta = frases_paso_1bis(leer_bloques())[0]
    a, modelo = agente([AIMessage(pregunta), AIMessage("Qué vehículo tenés?")])
    a.responder("quiero retapizar")
    r = a.responder("cambiar el tapizado, esta roto")
    assert AVISO_PASO_1BIS not in _sistema(modelo, 1)
    assert r.detalle["pregunta_tapizado_pendiente"] is False


def test_si_ya_se_pregunto_por_el_taller_tampoco_avisa():
    taller = frases_paso_1bis(leer_bloques())[1]
    a, modelo = agente([AIMessage(taller), AIMessage("Qué modelo de auto es?")])
    a.responder("quiero cambiar el tapizado completo, no fundas")
    a.responder("si puedo ir, es para tapizar un etios")
    assert AVISO_PASO_1BIS not in _sistema(modelo, 1)


def test_sin_nombrar_tapizado_no_hay_aviso():
    a, modelo = agente([AIMessage("Dale")])
    r = a.responder("quiero fundas para un clio, soy de lanus")
    assert AVISO_PASO_1BIS not in _sistema(modelo)
    assert r.detalle["pregunta_tapizado_pendiente"] is False


# -- Corrección del 20/11 (campaña de pruebas): las frases fijas en el texto final ----
# El modelo a veces reformula la pregunta de modalidad («…o retirarlo en nuestro taller»:
# retirar no es colocar) o avisa «El video ya quedó enviado». Eso no le llega al cliente.


def test_la_pregunta_de_modalidad_reformulada_sale_con_la_frase_del_guion():
    from agente.f7.partir import partir_respuesta_f7
    from agente.f7.precios.herramienta import PREGUNTA_MODALIDAD

    reformulada = ("Para poder darte el precio necesito saber si preferís envío o retirarlo en nuestro taller en CABA. "
                   "¿Cuál de las dos opciones te queda mejor?")
    a, _ = agente([AIMessage("Dale"), AIMessage(reformulada)])
    # (25/11) Con un producto nombrado: sin producto, a quien pide precio le toca la pregunta del paso 1.
    a.responder("hola, alfombras para un gol")

    r = a.responder("me decis el precio?")

    assert r.error is None
    assert [g.texto for g in r.globos if g.tipo == "texto"] == partir_respuesta_f7(PREGUNTA_MODALIDAD)
    assert r.detalle["salida_modelo"] == reformulada, "el detalle conserva lo que escribió el modelo"
    assert r.detalle["control"]["frases_corregidas"] is True
    # En la memoria queda lo que se mandó: el modelo no vuelve a leer «retirarlo» como algo dicho.
    assert a.memoria[-1] == ("ai", PREGUNTA_MODALIDAD)


def test_no_le_llega_al_cliente_el_aviso_de_que_el_video_ya_se_mando():
    a, _ = agente([AIMessage("Dale"), AIMessage("El video ya quedó enviado. Qué modelo de vehículo buscas proteger y renovar?")])
    a.responder("hola")

    r = a.responder("fundas")

    assert [g.texto for g in r.globos if g.tipo == "texto"] == ["Qué modelo de vehículo buscas proteger y renovar?"]
    assert a.memoria[-1] == ("ai", "Qué modelo de vehículo buscas proteger y renovar?")


def test_un_texto_sin_nada_que_corregir_sale_igual():
    a, _ = agente([AIMessage("Dale"), AIMessage("Qué modelo de vehículo buscas proteger y renovar?")])
    a.responder("hola")

    r = a.responder("fundas")

    assert [g.texto for g in r.globos if g.tipo == "texto"] == ["Qué modelo de vehículo buscas proteger y renovar?"]
    assert r.detalle["control"]["frases_corregidas"] is False
    assert r.detalle["memoria"]["estado"] == "sin_cambio"


def test_la_pregunta_por_el_vehiculo_sale_con_la_frase_de_mateo():
    # 24/12 (conversación 10): el modelo escribió «Qué modelo de vehículo tenés?».
    a, _ = agente([AIMessage("Dale"), AIMessage("Qué modelo de vehículo tenés?")])
    a.responder("hola")
    r = a.responder("fundas")
    assert [g.texto for g in r.globos if g.tipo == "texto"] == ["Qué modelo de vehículo buscas proteger y renovar?"]
    assert a.memoria[-1] == ("ai", "Qué modelo de vehículo buscas proteger y renovar?")


# -- Corrección del 20/11 (campaña de pruebas): la misma cotización en otro turno ------
# buscar_precio ya no manda dos veces el mismo texto. Pero si el cliente pide de nuevo el
# precio y el turno no tiene otra cosa para decirle, no puede quedar en silencio.


def _con_cotizacion_ya_enviada(respuesta_del_segundo_turno):
    pedido = {"consultas": [{"producto": "fundas", "modelo": "Clio"}], "tipo_solicitud": "consulta"}
    a, _ = agente([
        llamada("buscar_precio", "pedido", pedido), AIMessage(""),
        llamada("buscar_precio", "pedido", pedido, ident="t2"), AIMessage(respuesta_del_segundo_turno),
    ])
    # 29/12 (recorrido de fundas): primero ve las dos fundas; elige la primera y sale la cotización.
    primero = a.responder("hola, precio de fundas para clio\nen el taller")
    assert tipos(primero)[-1] == "texto" and piezas(primero) == ["MP01"]
    elegida = a.responder("la primera")
    assert [g.texto for g in elegida.globos][1:] == [PREGUNTA_TALLER]
    return a, [(g.tipo, g.texto) for g in elegida.globos]


def test_si_el_cliente_pide_de_nuevo_el_precio_la_cotizacion_se_vuelve_a_mandar():
    a, cotizacion = _con_cotizacion_ya_enviada("")

    r = a.responder("me repetis el precio?")

    assert r.error is None, r.error
    assert [(g.tipo, g.texto) for g in r.globos] == cotizacion  # con su pregunta
    assert r.detalle["cotizacion_reenviada"] is True


def test_si_el_turno_tiene_otra_respuesta_la_cotizacion_no_se_repite():
    a, _ = _con_cotizacion_ya_enviada("El trabajo lo coordinás con Candela.")

    r = a.responder("y como coordino?")

    assert r.error is None, r.error
    assert tipos(r) == ["texto"]
    assert r.detalle.get("cotizacion_reenviada") is not True


# -- Re-prueba del 20/11: el aviso del paso 1 bis solo cuando piden un tapizado -------
# En la re-prueba el aviso saltó con «q no destruyan el tapizado»: el cliente nombraba el
# tapizado que ya tiene el auto y pedía fundas para cuidarlo. Eso no es pedir retapizar.

from agente.f7.prompt import nombra_tapizado  # noqa: E402


@pytest.mark.parametrize("texto", [
    "retapizar los asientos", "quiero retapizar", "cuanto sale tapizar los asientos de un gol",
    "buenas, hacen tapizados? soy de cordoba capital", "precio de fundas tipo tapizado para una Hilux 2020",
    "hacen tapiceria?", "precio de tapizado para un gol", "quiero un tapizado nuevo",
    "tapizado completo cuanto sale", "necesito cambiar el tapizado de las butacas",
    "quiero renovar mi tapizado", "Tapizan butacas?", "Hola quiero retapizar las butacas de mi auto",
])
def test_pedir_un_tapizado_dispara_el_aviso(texto):
    assert nombra_tapizado(texto) is True


@pytest.mark.parametrize("texto", [
    "negro algun diseño clasico, es para un uber no me interesa mucho el diseño sino q no destruyan el tapizado"
    " y q la funda dure, q salen y q demora tienen para enviarlas?",
    "fundas para proteger el tapizado original", "quiero cuidar mi tapizado",
    "tengo tapizado de cuero y quiero fundas", "las fundas arruinan el tapizado?",
    "busco fundas porque el tapizado esta sano y lo quiero mantener",
    "quiero fundas para un clio", "", None,
])
def test_nombrar_el_tapizado_que_ya_tiene_no_dispara_el_aviso(texto):
    assert nombra_tapizado(texto) is False


@pytest.mark.parametrize("texto", [
    # Re-prueba del 20/11 (C19): un techo, unos paneles o el volante no son tapicería de butacas.
    "y ya que estoy cuanto sale tapizar el techo?", "tapizan paneles de puerta?", "quiero tapizar el volante",
    "el tapizado del techo se esta cayendo, lo arreglan?",
])
def test_un_trabajo_que_no_es_de_butacas_no_dispara_el_aviso(texto):
    assert nombra_tapizado(texto) is False


@pytest.mark.parametrize("texto", ["quiero retapizar los asientos y el techo", "retapizar un gol 3 puertas"])
def test_con_butacas_en_el_pedido_el_aviso_sigue(texto):
    assert nombra_tapizado(texto) is True


def test_el_prompt_pide_contestar_la_otra_pregunta_junto_a_una_aclaracion():
    # Re-prueba del 20/11 (C04): con una aclaración de precios en el turno, el modelo copiaba la
    # continuación y dejaba sin contestar «la colocación con qué cargo cuenta?».
    from agente.f7.precios.descripcion import DESCRIPCION_PEDIDO_BUSCAR_PRECIO
    from agente.f7.precios.salida_agente import INSTRUCCIONES
    from agente.f7.prompt import RUTA_PROMPT

    lineas = Path(RUTA_PROMPT).read_text(encoding="utf-8").splitlines()
    regla5 = next(linea for linea in lineas if linea.startswith("5. Cotización enviada/omitida"))
    assert "otra pregunta concreta" in regla5 and "párrafo aparte" in regla5
    assert "párrafo aparte" in INSTRUCCIONES
    # Y el techo no se consulta como tapicería de butacas.
    assert "tapizado de techo" in DESCRIPCION_PEDIDO_BUSCAR_PRECIO


# -- Campaña de multimedia del 21/11: qué pidió el cliente, reenvío y retapizar ----------------
# Decisiones de Mateo: si piden fotos va el video, y si preguntan la diferencia entre las fundas
# va el video comparativo, sin la pregunta de retapizar.


@pytest.mark.parametrize("texto, esperado", [
    ("¿Tienen fotos de las alfombras?", dict(fotos=True, video=False, reenvio=False)),
    ("tenes algun video?", dict(fotos=False, video=True, reenvio=False)),
    ("mandame fotos y videos de todo", dict(fotos=True, video=True, reenvio=False)),
    ("no me cargó, me lo pasás de nuevo?", dict(fotos=False, video=False, reenvio=True)),
    ("me reenviás el de la colocación? no lo pude abrir", dict(fotos=False, video=False, reenvio=True)),
    ("se me borró, mandamelo otra vez", dict(reenvio=True)),
    # Pedir de nuevo el precio no es pedir de nuevo el material.
    ("me pasas de nuevo el precio? no lo encuentro", dict(reenvio=False)),
    ("con envio a cordoba", dict(fotos=False, video=False, reenvio=False)),
])
def test_que_material_pide_el_cliente(texto, esperado):
    from agente.f7.prompt import pedido_de_material

    pedido = pedido_de_material(texto)
    assert {k: pedido[k] for k in esperado} == esperado


@pytest.mark.parametrize("historial, texto, esperado", [
    ([], "fotos eh, videos no puedo ver con los datos", True),
    (["fotos eh, videos no puedo ver con los datos"], "dale mandame lo que tengas en foto", True),
    ([], "no pude abrir el video, me lo mandás de nuevo?", False),
    ([], "tenes fotos?", False),
])
def test_si_el_cliente_aviso_que_no_puede_ver_videos(historial, texto, esperado):
    from agente.f7.prompt import pedido_de_material

    assert pedido_de_material(texto, historial)["sin_video"] is esperado


@pytest.mark.parametrize("texto", [
    "Hola, qué diferencia hay entre las fundas a medida y las tipo tapizado?",
    "Hola, estoy entre las fundas comunes y las tipo tapizado para un 208, cuál es la diferencia?",
    "cual me conviene, la funda comun o la tipo tapizado?",
    "Hola, las fundas tipo tapizado que van por encima se notan que son fundas o quedan como de fábrica?",
    "quiero fundas tipo tapizado, las que se colocan por encima del original, para un Cronos",
    "de las fundas tipo tapizado (las que cubren el tapizado) tenés fotos de trabajos terminados?",
])
def test_la_pregunta_de_retapizar_no_va_si_pide_la_diferencia_o_ya_dijo_que_son_fundas(texto):
    assert nombra_tapizado(texto) is False


@pytest.mark.parametrize("texto", [
    "Hola, precio de fundas tipo tapizado para un Gol Trend",
    "Hola, tenés algún video de las fundas tipo tapizado?",
    "quiero retapizar, que diferencia hay con ponerle fundas?",
])
def test_la_pregunta_de_retapizar_sigue_en_los_demas_casos(texto):
    assert nombra_tapizado(texto) is True


def test_el_pedido_de_material_anterior_a_la_pregunta_de_retapizar_queda_avisado():
    pregunta = frases_paso_1bis(leer_bloques())[0]
    a, modelo = agente([AIMessage(pregunta), AIMessage("")])
    a.responder("Hola, tenés algún video de las fundas tipo tapizado?")
    a.responder("las fundas que van por encima")
    sistema = _sistema(modelo, 1)
    assert "PEDIDO DE MATERIAL PENDIENTE" in sistema
    assert "tenés algún video de las fundas tipo tapizado" in sistema


def test_sin_un_pedido_de_material_antes_no_hay_aviso_de_pendiente():
    pregunta = frases_paso_1bis(leer_bloques())[0]
    a, modelo = agente([AIMessage(pregunta), AIMessage("")])
    a.responder("Hola, precio de fundas tipo tapizado para un Gol Trend")
    a.responder("las fundas que van por encima")
    assert "PEDIDO DE MATERIAL PENDIENTE" not in _sistema(modelo, 1)


# -- Campaña de multimedia del 21/11: el material antes de la primera cotización ----------------
# Paso 4 del guion: con el producto y la modalidad claros y sin material previo, primero se
# muestra el producto y después se cotiza. Se cumplía con fundas a medida y nunca con tipo
# tapizado, alfombras y cubrevolante.

PLANILLA.append({"title": "Otros", "sheetId": 59879218, "values": [
    ["OTROS ACCESORIOS"],
    ["Producto/servicio", "Valor EFECTIVO", "TRANSFERENCIA + 21%", "POSNET o CUOTAS 21% + 9%"],
    [],
    ["CUBRE VOLANTE", 20000, 22000, 25000]]})
CUBREVOLANTE = {"consultas": [{"producto": "cubrevolante"}], "tipo_solicitud": "consulta"}
VIDEO_CUBREVOLANTE = [{"producto": "cubrevolante", "contenido": "presentacion"}]
ALFOMBRA = [{"producto": "alfombra", "contenido": "presentacion"}]


def piezas(r):
    return [g.datos["asset_id"] for g in r.globos if g.tipo == "multimedia"]


def test_antes_de_la_primera_cotizacion_sale_el_material_del_producto():
    a, _ = agente([llamada("buscar_precio", "pedido", CUBREVOLANTE), AIMessage("")])
    r = a.responder("hola, cuanto sale el cubrevolante? con envio")
    assert r.error is None, r.error
    assert tipos(r) == ["saludo", "multimedia", "cotizacion"]
    assert piezas(r) == ["CV01"]
    assert r.detalle["material_automatico"]["productos"] == ["cubrevolante"]


def test_si_ya_vio_el_material_no_se_manda_de_nuevo_al_cotizar():
    a, _ = agente([
        llamada("enviar_multimedia", "solicitudes", VIDEO_CUBREVOLANTE), AIMessage(""),
        llamada("buscar_precio", "pedido", CUBREVOLANTE, ident="t2"), AIMessage(""),
    ])
    assert piezas(a.responder("me mostras un video del cubrevolante?")) == ["CV01"]
    r = a.responder("cuanto sale? con envio")
    assert tipos(r) == ["cotizacion"] and "material_automatico" not in r.detalle


def test_si_el_cliente_no_quiere_el_video_no_se_manda_al_cotizar():
    a, _ = agente([llamada("buscar_precio", "pedido", CUBREVOLANTE), AIMessage("")])
    r = a.responder("hola, el video del cubrevolante ya lo vi, no me lo mandes. pasame el precio con envio")
    assert tipos(r) == ["saludo", "cotizacion"]


def test_si_el_modelo_ya_mando_material_en_el_turno_el_codigo_no_agrega_otro():
    a, _ = agente([
        AIMessage("", tool_calls=[
            {"name": "enviar_multimedia", "id": "t1", "args": {"solicitudes": VIDEO_CUBREVOLANTE}},
            {"name": "buscar_precio", "id": "t2", "args": {"pedido": CUBREVOLANTE}}]),
        AIMessage(""),
    ])
    r = a.responder("hola, cuanto sale el cubrevolante? con envio")
    assert tipos(r) == ["saludo", "multimedia", "cotizacion"] and "material_automatico" not in r.detalle


def test_las_fundas_a_medida_no_van_por_este_camino_las_muestra_el_recorrido():
    # 29/12: antes llevaban su presentación con video; ahora las muestra el recorrido de fundas.
    pedido = {"consultas": [{"producto": "fundas", "modelo": "Clio"}], "tipo_solicitud": "consulta"}
    a, _ = agente([llamada("buscar_precio", "pedido", pedido), AIMessage("")])
    r = a.responder("hola, precio de fundas para clio\nen el taller")
    assert "material_automatico" not in r.detalle and "presentacion_automatica" not in r.detalle
    assert r.detalle["paso_de_fundas"]["paso"] == "dos"


def test_si_pide_que_le_reenvien_el_material_sin_decir_video_se_reenvia():
    a, _ = agente([
        llamada("enviar_multimedia", "solicitudes", ALFOMBRA), AIMessage(""),
        llamada("enviar_multimedia", "solicitudes", [{**ALFOMBRA[0], "reenvio_solicitado": True}], ident="t2"),
        AIMessage(""),
    ])
    assert piezas(a.responder("tenes algun video de las alfombras?")) == ["AL01", "N8N01"]
    assert piezas(a.responder("no me cargó, me lo pasás de nuevo?")) == ["AL01", "N8N01"]


def test_si_piden_fotos_sale_el_video_y_si_ya_lo_tiene_no_se_repite():
    a, _ = agente([
        llamada("enviar_multimedia", "solicitudes", [{**ALFOMBRA[0], "formato": "foto"}]), AIMessage(""),
        llamada("enviar_multimedia", "solicitudes", ALFOMBRA, ident="t2"), AIMessage(""),
    ])
    assert piezas(a.responder("¿Tienen fotos de las alfombras?")) == ["AL01", "N8N01"]
    r = a.responder("y fotos no tenes?")
    assert piezas(r) == []
    assert "catálogo" in r.detalle["herramientas"][0]["resultado"]["indicacion"]


def test_el_guion_tiene_las_decisiones_de_mateo_del_21_11():
    from agente.f7.prompt import RUTA_PROMPT

    guion = Path(RUTA_PROMPT).read_text(encoding="utf-8")
    # 2. Diferencia entre las fundas: video comparativo y esta pregunta, tal cual la dictó.
    assert "«Cual de las dos opciones se adapta mas a lo que estas buscando?»" in guion
    assert "se adapta a lo que estabas buscando" not in guion
    assert "ni hagas la pregunta del paso 1 bis" in guion
    # 1. Si piden fotos va el video y no se dice que no hay fotos.
    assert "Nunca digas que no hay o que no tenés fotos" in guion
    assert "No sustituyas formato" not in guion


# -- Re-prueba de multimedia del 21/11: las frases del guion salen tal cual ----------------------
# El modelo copió la frase nueva con tildes y signo de apertura. El guion pide las frases citadas
# sin reformular: si solo cambian tildes o signos, sale la del guion.


def test_la_frase_del_guion_con_tildes_agregadas_sale_tal_cual():
    a, _ = agente([AIMessage("Dale"), AIMessage("¿Cuál de las dos opciones se adapta más a lo que estás buscando?")])
    a.responder("hola")
    r = a.responder("no se cual elegir")
    assert [g.texto for g in r.globos if g.tipo == "texto"] == [
        "Cual de las dos opciones se adapta mas a lo que estas buscando?"]
    assert r.detalle["control"]["frases_corregidas"] is True


def test_un_texto_que_solo_se_parece_a_una_frase_del_guion_no_se_toca():
    texto = "Cuál de las dos te gusta más?"
    a, _ = agente([AIMessage("Dale"), AIMessage(texto)])
    a.responder("hola")
    r = a.responder("no se cual elegir")
    assert [g.texto for g in r.globos if g.tipo == "texto"] == [texto]


def test_el_guion_dice_cuando_pasar_el_catalogo():
    from agente.f7.prompt import RUTA_PROMPT

    guion = Path(RUTA_PROMPT).read_text(encoding="utf-8")
    # 31/12 (Mateo): «Siempre que pregunten sobre diseños (…) catálogo, de una».
    assert "Catálogo: siempre que pregunte por los diseños, los colores o los modelos" in guion
    assert "o duda entre las dos" not in guion


# -- Re-prueba de multimedia del 21/11, segunda vuelta --------------------------------------------

COMPARATIVO = [{"producto": "fundas", "contenido": "comparacion", "formato": "video"},
               {"producto": "tipo tapizado", "contenido": "comparacion", "formato": "video"}]


@pytest.mark.parametrize("texto, esperado", [
    ("mandame el video", True), ("me mostrás un video de las alfombras?", True), ("pasame fotos de los diseños", True),
    ("se ve en algún video?", False), ("y fotos no tenés entonces? solo video?", False), ("con envio", False),
])
def test_pedir_que_le_manden_material_no_es_lo_mismo_que_nombrarlo(texto, esperado):
    from agente.f7.prompt import pedido_de_material

    assert pedido_de_material(texto)["pide_envio"] is esperado


def test_nombrar_un_video_no_hace_reenviar_lo_que_ya_tiene():
    detalle = [{"producto": "fundas", "contenido": "calidad"}]
    a, _ = agente([
        llamada("enviar_multimedia", "solicitudes", detalle), AIMessage(""),
        llamada("enviar_multimedia", "solicitudes", detalle, ident="t2"), AIMessage("Sí, se ve en el video que te mandé"),
    ])
    assert piezas(a.responder("tenes algun video del detalle de las fundas?")) == ["N8N05", "N8N06"]
    r = a.responder("y el respaldo se puede rebatir? se ve en algún video?")
    assert piezas(r) == []
    assert [g.texto for g in r.globos if g.tipo == "texto"] == ["Sí, se ve en el video que te mandé"]


def test_el_pedido_de_reenvio_queda_avisado_al_modelo():
    a, modelo = agente([llamada("enviar_multimedia", "solicitudes", ALFOMBRA), AIMessage(""), AIMessage("")])
    a.responder("tenes algun video de las alfombras?")
    a.responder("no me cargó, me lo pasás de nuevo?")
    assert "PEDIDO DE REENVÍO" in _sistema(modelo, 2)
    assert "PEDIDO DE REENVÍO" not in _sistema(modelo, 0)


def test_el_video_pendiente_de_tipo_tapizado_sale_aunque_el_modelo_pida_el_de_fundas():
    pregunta = frases_paso_1bis(leer_bloques())[0]
    a, _ = agente([
        AIMessage(pregunta),
        llamada("enviar_multimedia", "solicitudes", [{"producto": "fundas", "contenido": "presentacion", "formato": "video"}]),
        AIMessage(""),
    ])
    a.responder("Hola, tenés algún video de las fundas tipo tapizado?")
    r = a.responder("las fundas que van por encima")
    assert piezas(r) == ["TT01"]


def test_despues_del_comparativo_no_se_avisa_la_pregunta_de_retapizar():
    a, _ = agente([llamada("enviar_multimedia", "solicitudes", COMPARATIVO), AIMessage(""), AIMessage("")])
    a.responder("que diferencia hay entre las fundas a medida y las tipo tapizado?")
    r = a.responder("me quedo con la tipo tapizado")
    assert r.detalle["pregunta_tapizado_pendiente"] is False


def test_al_cliente_no_se_le_dice_que_no_hay_fotos():
    a, _ = agente([AIMessage("Dale"), AIMessage(
        "Fotos como tal no tenemos, pero podés ver más opciones en nuestro catálogo: https://wa.me/c/5491156013327")])
    a.responder("hola")
    r = a.responder("y fotos no tenes?")
    # 31/12 (Mateo): el catálogo va siempre con su mensaje, no con las palabras del modelo.
    assert [g.texto for g in r.globos if g.tipo == "texto"] == [
        "Ingresa en este link para conocer nuestro catálogo 👇🏼\nhttps://wa.me/c/5491156013327"]


def test_si_salio_el_video_no_se_dice_que_no_hay_fotos_ni_se_agrega_el_catalogo():
    # Decisión de Mateo del 21/11: «simplemente se envía el video y ya».
    a, _ = agente([llamada("enviar_multimedia", "solicitudes", ALFOMBRA),
                   AIMessage("Por el momento no tengo fotos de las alfombras para enviarte")])
    r = a.responder("tenés fotos de las alfombras?")
    assert piezas(r) == ["AL01", "N8N01"]
    assert [g.texto for g in r.globos if g.tipo == "texto"] == []


def _aviso_de_reenvio(modelo, n) -> str:
    return next((l for l in _sistema(modelo, n).splitlines() if "PEDIDO DE REENVÍO" in l), "")


def test_el_aviso_de_reenvio_nombra_el_ultimo_material_que_salio():
    a, modelo = agente([llamada("enviar_multimedia", "solicitudes", VIDEO_CUBREVOLANTE), AIMessage(""),
                        llamada("enviar_multimedia", "solicitudes", ALFOMBRA, ident="t2"), AIMessage(""),
                        AIMessage("")])
    a.responder("tenes algun video del cubrevolante?")
    a.responder("y de las alfombras?")
    a.responder("no me cargó, me lo pasás de nuevo?")
    aviso = _aviso_de_reenvio(modelo, 4)
    assert "«Presentación de alfombra», «Colocación de alfombra»" in aviso
    assert "cubrevolante" not in aviso.lower()


def test_el_aviso_de_reenvio_cuenta_el_material_que_salio_solo_antes_de_cotizar():
    # Re-prueba del 21/11: el video había salido solo antes de la cotización y, ante «no me cargó,
    # me lo pasás de nuevo?», el modelo creyó que le pedían la cotización y mandó a buscar más arriba.
    a, modelo = agente([llamada("buscar_precio", "pedido", CUBREVOLANTE), AIMessage(""), AIMessage("")])
    a.responder("hola, cuanto sale el cubrevolante? con envio")
    a.responder("no me cargó, me lo pasás de nuevo?")
    aviso = _aviso_de_reenvio(modelo, 2)
    assert "«Presentación de cubrevolante»" in aviso and "no un mensaje de texto" in aviso


def test_sin_material_mandado_el_aviso_de_reenvio_no_nombra_ninguno():
    a, modelo = agente([AIMessage("Dale"), AIMessage("")])
    a.responder("hola")
    a.responder("no me cargó, me lo pasás de nuevo?")
    assert "«" not in _aviso_de_reenvio(modelo, 1)


# ---------- Re-prueba del 21/11: la presentación de las fundas a medida no se saltea ----------
# Paso 2 del guion: con el modelo conocido va la presentación, una vez, con su video. Después de
# ver colores y diseños (o el comparativo) el cliente pidió el precio y salió la cotización sola.
# 29/12 (recorrido de fundas de Mateo): en lugar de esa presentación, antes de la primera cotización
# de fundas se le muestran las opciones para su vehículo. Tampoco se saltean.

FUNDAS_CLIO = {"consultas": [{"producto": "fundas", "modelo": "Clio"}], "tipo_solicitud": "consulta"}


def _textos(r):
    return [g.texto for g in r.globos if g.tipo == "texto"]


LAS_DOS_OPCIONES = ["Tengo estas dos opciones para ofrecerte", "El diseño y color es a eleccion",
                    "Cual de las dos opciones se adapta mas a lo que estas buscando?"]


def test_antes_de_la_primera_cotizacion_de_fundas_se_muestran_las_opciones_con_su_video():
    a, _ = agente([llamada("buscar_precio", "pedido", FUNDAS_CLIO), AIMessage("")])
    r = a.responder("hola, precio de fundas para clio\nen el taller")
    assert r.error is None, r.error
    assert tipos(r) == ["saludo", "texto", "texto", "multimedia", "texto"]
    assert piezas(r) == ["MP01"] and _textos(r) == LAS_DOS_OPCIONES


def test_si_ya_recibio_el_catalogo_las_opciones_igual_van_antes_de_cotizar():
    a, _ = agente([llamada("buscar_precio", "pedido", FUNDAS_CLIO), AIMessage("")])
    assert tipos(a.responder("en que colores vienen las fundas a medida?")) == ["saludo", "texto"]
    r = a.responder("tengo un clio, lo coloco en el taller. cuanto sale?")
    assert tipos(r) == ["texto", "texto", "multimedia", "texto"] and piezas(r) == ["MP01"]


def test_si_ya_se_le_mostraron_las_opciones_la_cotizacion_de_fundas_sale_sola():
    a, _ = agente([llamada("buscar_precio", "pedido", FUNDAS_CLIO), AIMessage(""),
                   llamada("buscar_precio", "pedido", FUNDAS_CLIO, ident="t2"), AIMessage("")])
    assert piezas(a.responder("hola, fundas para un clio")) == []
    assert piezas(a.responder("lo coloco en el taller")) == ["MP01"]
    r = a.responder("cuanto salen las fundas a medida para el clio?")
    assert tipos(r) == ["cotizacion", "cotizacion"] and r.globos[-1].texto == PREGUNTA_TALLER


def test_si_no_quiere_que_le_manden_material_la_cotizacion_de_fundas_sale_sola():
    a, _ = agente([llamada("buscar_precio", "pedido", FUNDAS_CLIO), AIMessage("")])
    r = a.responder("hola, el video de las fundas ya lo vi, no me lo mandes. precio para un clio, en el taller")
    assert tipos(r) == ["saludo", "cotizacion", "cotizacion"] and r.globos[-1].texto == PREGUNTA_TALLER


# ---------- Prueba de «romper el flujo» del 21/11 ----------

@pytest.mark.parametrize("texto", [
    "tengo un Clio 2, quiero cambiarle el tapizado porque está todo roto",                       # R13
    "quiero tapizar los asientos de mi Amarok pero no quiero fundas, quiero algo que quede original",  # R28
    "necesito un tapizado nuevo para un Gol",
])
def test_si_ya_dijo_que_quiere_cambiar_el_tapizado_no_se_le_pregunta_de_nuevo(texto):
    a, modelo = agente([AIMessage("")])
    a.responder(texto)
    aviso = _sistema(modelo, 0)
    assert "ya dijo que quiere cambiar el tapizado" in aviso
    assert "Hacela ahora, sola y tal cual" not in aviso


@pytest.mark.parametrize("texto", [
    "quiero retapizar un Falcon 80, todo original",                                              # R11
    "quiero retapizar los asientos de una Hilux y además fundas para un Gol",                    # R55
    "quiero cambiar el tapizado o ponerle fundas, no sé",
    "precio de fundas tipo tapizado para una Hilux",
])
def test_si_no_lo_dijo_la_pregunta_de_retapizar_sigue_pendiente(texto):
    a, modelo = agente([AIMessage("")])
    a.responder(texto)
    assert "Hacela ahora, sola y tal cual" in _sistema(modelo, 0)


HORARIO = "Te esperamos de lunes a viernes de 9 a 18 hs y sábado de 9 a 14 hs"


def test_una_pregunta_del_cliente_no_queda_sin_ninguna_respuesta():
    # R16: «y con el 10% de descuento cuánto me queda?» y el agente no mandó nada.
    a, _ = agente([AIMessage("Dale"), AIMessage("")])
    a.responder("hola")
    r = a.responder("y con el 10% de descuento cuánto me queda entonces?")
    assert tipos(r) == ["derivacion"] and "humano" in a.sesion.etiquetas
    assert r.detalle["derivacion_por_silencio"]["motivo"] == "revision_especial"


@pytest.mark.parametrize("texto", ["👍", "gracias", "ok dale", "qué bueno, gracias"])
def test_si_no_pregunto_nada_el_silencio_no_pasa_la_conversacion(texto):
    a, _ = agente([AIMessage("Dale"), AIMessage("")])
    a.responder("hola")
    r = a.responder(texto)
    assert tipos(r) == [] and "humano" not in a.sesion.etiquetas


def test_si_pregunta_los_horarios_y_el_modelo_no_los_dice_salen_igual():
    # R20: «qué horarios tienen? atienden sábados a la tarde?» y recibió solo la cotización.
    a, _ = agente([llamada("buscar_precio", "pedido", FUNDAS_CLIO), AIMessage("")])
    r = a.responder("hola, fundas para un clio, lo coloco en el taller. qué horarios tienen? atienden sábados a la tarde?")
    # 29/12: en lugar de la cotización van las dos opciones del recorrido; el horario sale antes,
    # para que la pregunta de las opciones quede última.
    assert _textos(r) == [HORARIO, *LAS_DOS_OPCIONES]


def test_si_el_modelo_ya_dijo_el_horario_no_se_agrega_otra_vez():
    a, _ = agente([AIMessage(HORARIO + ", así que los sábados no atendemos por la tarde")])
    r = a.responder("atienden los sábados a la tarde?")
    assert _textos(r) == [HORARIO + ", así que los sábados no atendemos por la tarde"]


def test_si_pregunta_donde_estan_sale_la_direccion_del_guion():
    a, _ = agente([AIMessage("")])
    r = a.responder("dónde quedan?")
    assert _textos(r) == ["📍La dirección es Av. Olivera 1265 , CABA",
                          "Nuestra ubicación exacta la podes ver ingresando a este link "
                          "https://maps.app.goo.gl/Nsyib1THu4WCN2L8A?g_st=ipc"]


def test_no_sale_que_hay_fundas_para_un_auto_si_no_se_consulto_la_planilla():
    # R08: «Sí, tenemos fundas para el BYD Dolphin», y no figura.
    a, _ = agente([AIMessage("Sí, tenemos fundas para el BYD Dolphin.\n\n" + PREGUNTA_MODALIDAD)])
    r = a.responder("tienen fundas para un BYD Dolphin?")
    assert not any("BYD" in t for t in _textos(r)) and _textos(r)[-1].startswith("Quisieras la opción")


def test_despues_de_la_pregunta_de_modalidad_no_sale_otra_pregunta():
    # R27: «envío o taller?» y «crédito o débito?» en el mismo mensaje.
    a, _ = agente([AIMessage(PREGUNTA_MODALIDAD + "\n\nPara pagar con tarjeta, es crédito o débito?")])
    r = a.responder("cuánto salen las fundas para un 208 pagando con tarjeta?")
    assert _textos(r)[-1].startswith("Quisieras la opción") and not any("débito" in t for t in _textos(r))


def test_una_pregunta_con_signo_tampoco_queda_sin_respuesta():
    a, _ = agente([AIMessage("Dale"), AIMessage("")])
    a.responder("hola")
    r = a.responder("y tienen stock?")
    assert tipos(r) == ["derivacion"]


# -- Cambio de guion del 21/11 (Mateo, probando por WhatsApp): «fundas» sin más son fundas a medida --
# Con «Fundas para etios» el agente mandó el video comparativo y preguntó «Cual de las dos opciones
# se adapta mas a lo que estas buscando?». Mateo: eso va solo si el cliente nombra tapizado o
# tapicería (o pregunta la diferencia). Si dice solo «funda», son fundas a medida y sigue su recorrido.

PREGUNTA_DE_COMPARACION = "Cual de las dos opciones se adapta mas a lo que estas buscando?"


def test_el_guion_ya_no_manda_a_comparar_cuando_dicen_fundas():
    recorrido = leer_bloques()["recorrido"]
    # 29/12 (recorrido de fundas): «fundas» sin más sigue siendo producto fundas. Qué opciones hay para
    # su vehículo se lo muestra el flujo, después de que elige envío o taller.
    assert "sin más, o «fundas a medida», sigue el recorrido de fundas desde el paso 2" in recorrido
    assert "para buscar_precio es producto fundas" in recorrido
    assert "genérico no elige" not in recorrido and "compará ambas fundas" not in recorrido


def test_las_herramientas_ya_no_piden_aclarar_cuando_dicen_fundas():
    from agente.f7.multimedia.descripcion import DESCRIPCION_ENVIAR_MULTIMEDIA
    from agente.f7.precios.descripcion import DESCRIPCION_BUSCAR_PRECIO

    assert "no elige esa categoría" not in DESCRIPCION_ENVIAR_MULTIMEDIA
    assert "sin más, es este producto" in DESCRIPCION_ENVIAR_MULTIMEDIA
    assert "ni elección entre fundas a medida y tipo tapizado" not in DESCRIPCION_BUSCAR_PRECIO
    assert "no agregues tipo tapizado si el cliente no lo nombró" in DESCRIPCION_BUSCAR_PRECIO


@pytest.mark.parametrize("texto, esperado", [
    ("Fundas para etios", False), ("hola precio", False), ("quiero unas fundas para mi gol", False),
    ("cuanto salen las fundas de cuero para una hilux?", False),
    ("fundas tipo tapizado para etios", True), ("hacen tapiceria?", True), ("quiero retapizar las butacas", True),
    ("que diferencia hay entre las fundas?", True), ("cual me conviene?", True),
    ("tienen otra opcion mas completa?", True), ("que tipos de fundas tienen?", True),
])
def test_cuando_cabe_mostrar_las_dos_fundas(texto, esperado):
    from agente.f7.prompt import interesa_comparar

    assert interesa_comparar([texto]) is esperado


def test_si_solo_dijo_fundas_el_turno_avisa_que_son_a_medida():
    a, modelo = agente([AIMessage("En qué te puedo ayudar?"), AIMessage("Dale")])
    a.responder("hola precio")
    a.responder("Fundas para etios")

    assert "FUNDAS A MEDIDA" not in _sistema(modelo, 0), "todavía no nombró fundas"
    assert "FUNDAS A MEDIDA" in _sistema(modelo, 1)


@pytest.mark.parametrize("texto", [
    "fundas tipo tapizado para etios", "que diferencia hay entre las fundas a medida y las otras?",
])
def test_si_nombro_tapizado_o_pregunto_la_diferencia_ese_aviso_no_va(texto):
    a, modelo = agente([AIMessage("Dale")])
    a.responder(texto)

    assert "FUNDAS A MEDIDA" not in _sistema(modelo, 0)


def test_si_el_modelo_igual_pide_el_comparativo_no_sale_y_va_la_pregunta_de_envio_o_taller():
    # 29/12 (recorrido de fundas): antes salía la presentación de fundas a medida con su video. Ahora
    # el video lo muestra el recorrido después de elegir envío o taller: acá va esa pregunta.
    a, _ = agente([llamada("enviar_multimedia", "solicitudes", COMPARATIVO), AIMessage(PREGUNTA_DE_COMPARACION)])

    r = a.responder("Fundas para etios")

    assert r.error is None, r.error
    assert piezas(r) == [], "ni el comparativo ni el video de fundas a medida"
    textos = [g.texto for g in r.globos if g.tipo == "texto"]
    assert textos == ["Hacemos envios a todo el pais y nuestro taller esta situado en CABA",
                      "Quisieras la opción de envio o colocarlo en nuestro taller?"]


def test_si_pregunta_la_diferencia_el_comparativo_y_su_pregunta_siguen_saliendo():
    a, _ = agente([llamada("enviar_multimedia", "solicitudes", COMPARATIVO), AIMessage(PREGUNTA_DE_COMPARACION)])

    r = a.responder("que diferencia hay entre las fundas a medida y las tipo tapizado?")

    assert piezas(r) == ["MP01"]
    assert [g.texto for g in r.globos if g.tipo == "texto"][-1] == PREGUNTA_DE_COMPARACION


def test_si_el_modelo_compara_precios_y_el_cliente_solo_dijo_fundas_cotiza_solo_las_a_medida():
    comparar = {"consultas": [{"producto": "fundas", "modelo": "Clio"}, {"producto": "tipo tapizado", "modelo": "Clio"}],
                "tipo_solicitud": "comparacion"}
    a, _ = agente([llamada("buscar_precio", "pedido", comparar), AIMessage("")])

    # 29/12 (recorrido de fundas): en el taller primero ve las dos fundas. No se cotiza nada todavía.
    r = a.responder("precio de fundas para clio\nen el taller")
    assert r.error is None, r.error
    assert piezas(r) == ["MP01"] and not [g for g in r.globos if g.tipo == "cotizacion"]

    r = a.responder("la primera")  # elige las fundas a medida: se cotizan solo esas

    assert r.error is None, r.error
    cotizacion, pregunta = (g.texto for g in r.globos if g.tipo == "cotizacion")
    assert "$150.000" in cotizacion and "tapizado" not in cotizacion.lower() and pregunta == PREGUNTA_TALLER
    assert r.detalle["herramientas"][0]["resultado"]["estado"] == "cotizado"


@pytest.mark.parametrize("texto", [
    "Hola! mandame fotos y videos de todo lo que hacen así veo", "todos los productos",
    "quisiera conocer cuales son los productos", "que productos tienen?", "me pasas el catalogo?",
])
def test_si_pide_ver_todo_se_le_pueden_mostrar_las_dos_fundas(texto):
    # Quien pide ver todos los productos también ve el tipo tapizado: eso no cambió.
    from agente.f7.prompt import interesa_comparar

    assert interesa_comparar([texto]) is True


def test_si_el_modelo_pide_la_presentacion_de_las_dos_fundas_sale_solo_la_de_a_medida():
    # Las dos presentaciones juntas también terminan en el video comparativo: es el mismo caso.
    las_dos = [{"producto": "fundas", "contenido": "presentacion"},
               {"producto": "tipo tapizado", "contenido": "presentacion"}]
    a, _ = agente([llamada("enviar_multimedia", "solicitudes", las_dos), AIMessage(PREGUNTA_DE_COMPARACION)])

    r = a.responder("Fundas para etios")

    assert r.error is None, r.error
    assert piezas(r) == []  # 29/12: el video lo muestra el recorrido, después de elegir envío o taller
    assert not any("dos opciones" in g.texto for g in r.globos)
    assert r.globos[-1].texto == "Quisieras la opción de envio o colocarlo en nuestro taller?"


def test_si_pide_ver_todos_los_productos_sigue_saliendo_el_video_de_las_dos_fundas():
    los_cuatro = [{"producto": p, "contenido": "presentacion"}
                  for p in ("fundas", "tipo tapizado", "alfombra", "cubrevolante")]
    a, _ = agente([llamada("enviar_multimedia", "solicitudes", los_cuatro), AIMessage("")])

    r = a.responder("Hola! mandame fotos y videos de todo lo que hacen así veo")

    assert piezas(r) == ["MP01", "AL01", "N8N01", "CV01"]


# -- 21/11, conversación real de Mateo: «Pásame el precio de las dos fundas» cotizó solo las a medida --

def test_pedir_las_dos_fundas_es_pedir_las_dos():
    from agente.f7.prompt import interesa_comparar

    assert interesa_comparar(["Precio para partner", "Pásame el precio de las dos fundas", "Envio"]) is True
    assert interesa_comparar(["quiero ver ambas"]) is True
    assert interesa_comparar(["Fundas para etios"]) is False


def test_si_el_agente_ya_nombro_el_tipo_tapizado_no_se_le_saca_al_pedido():
    a, _ = agente([AIMessage("Tenemos fundas a medida y tipo tapizado"), AIMessage("Dale")])
    a.responder("que productos tienen para un clio?")  # sale la lista, que nombra las fundas tipo tapizado
    r = a.responder("esa tambien")

    assert r.detalle["comparacion_permitida"] is True


# ==== Conversación 14 de Chatwoot (pruebas del dueño de F7 del 21/11, corregidas el 24/11) ====

# -- Prueba 1: «Funda para 208» → «Envío» y el agente no contestó nada ------------------------
# buscar_precio pidió aclarar entre «208» y «208 GT», y el filtro que saca la pregunta de las
# dos fundas borró esa aclaración.

# 17/12: el 208 ya no pregunta el año (con cualquiera sale el mismo importe). La Duster de esta
# planilla sí lo necesita: cambia de precio en 2017.
PLANILLA_DUSTER = [{"title": "Fundas a medida", "sheetId": 877828453, "values": [
    ["RENAULT"],
    ["Marca y Modelo de vehículo", "Juego completo (5 plazas)", "", "2 ASIENTOS INDIVIDUALES", ""],
    ["", "EFECTIVO", "TRANF", "EFECTIVO", "TRANF"],
    ["DUSTER", 140000, 150000, 80000, 90000],
    ["DUSTER 2017+", 160000, 170000, 90000, 95000]]}]
FUNDAS_DUSTER = {"consultas": [{"producto": "fundas", "modelo": "Duster"}], "tipo_solicitud": "consulta"}
PLANILLA_208 = [{"title": "Fundas a medida", "sheetId": 877828453, "values": [
    ["PEUGEOT"],
    ["Marca y Modelo de vehículo", "Juego completo (5 plazas)", "", "2 ASIENTOS INDIVIDUALES", ""],
    ["", "EFECTIVO", "TRANF", "EFECTIVO", "TRANF"],
    ["208", 140000, 150000, 80000, 90000],
    ["208 GT", 160000, 170000, 90000, 95000]]}]
FUNDAS_208 = {"consultas": [{"producto": "fundas", "modelo": "208"}], "tipo_solicitud": "consulta"}
# Pedido de Mateo del 1/12 (otra prueba en la conversación 14): entre «208» y «208 GT» ya no se
# ofrece la lista («…cuál de estas opciones corresponde a tu vehículo: 208 o 208 GT?»). Lo único
# que se pregunta es el año.
# Ronda del 14/12 (D6), decisión de Mateo: la pregunta dice por qué se pregunta.
ANIO_DE_TU_VEHICULO = "De qué año es tu vehículo? Pregunto para confirmar que contemos con las medidas para las fundas"
# La lista queda para cuando son dos vehículos distintos, y el filtro tampoco la puede borrar.
PLANILLA_CROSS = [{"title": "Fundas a medida", "sheetId": 877828453, "values": [
    ["TOYOTA"],
    ["Marca y Modelo de vehículo", "Juego completo (5 plazas)", "", "2 ASIENTOS INDIVIDUALES", ""],
    ["", "EFECTIVO", "TRANF", "EFECTIVO", "TRANF"],
    ["COROLLA", 140000, 150000, 80000, 90000],
    ["T-CROSS", 160000, 170000, 90000, 95000]]}]
FUNDAS_CROSS = {"consultas": [{"producto": "fundas", "modelo": "Corolla Cross"}], "tipo_solicitud": "consulta"}
# Ronda del 14/12: los vehículos de la lista van escritos como un nombre, no en mayúsculas.
ACLARACION_CROSS = "Para fundas, cuál de estas opciones corresponde a tu vehículo: Corolla o T-Cross?"


# 29/12 (recorrido de fundas): lo que ve quien eligió envío y su vehículo no figura en tipo tapizado.
SOLO_FUNDAS_A_MEDIDA = ["Este es el tipo de funda que podemos confeccionar para tu vehiculo",
                        "Quisieras elegir el diseño y color o simplemente saber su valor ?"]


def agente_con(planilla, respuestas):
    modelo = ModeloFalso(respuestas)
    leer = lambda titulos: [copy.deepcopy(h) for h in planilla if h["title"] in titulos]  # noqa: E731
    return AgenteF7(modelo, leer_hojas=leer), modelo


@pytest.mark.parametrize("planilla, cliente, pedido, del_modelo, esperado", [
    (PLANILLA_DUSTER, "Funda para duster", FUNDAS_DUSTER, "", ANIO_DE_TU_VEHICULO),
    (PLANILLA_DUSTER, "Funda para duster", FUNDAS_DUSTER, ANIO_DE_TU_VEHICULO, ANIO_DE_TU_VEHICULO),
    (PLANILLA_CROSS, "Funda para corolla cross", FUNDAS_CROSS, "", ACLARACION_CROSS),
    (PLANILLA_CROSS, "Funda para corolla cross", FUNDAS_CROSS,
     "Para fundas, ¿cuál de estas opciones corresponde a tu vehículo: COROLLA o T-CROSS?", ACLARACION_CROSS),
])
def test_la_aclaracion_de_precios_le_llega_al_cliente_que_solo_dijo_funda(planilla, cliente, pedido, del_modelo,
                                                                          esperado):
    a, _ = agente_con(planilla, [llamada("buscar_precio", "pedido", pedido), AIMessage(del_modelo)])
    a.responder(cliente)  # la pregunta de envío o taller la hace el código (29/12)

    r = a.responder("Envío")

    assert r.error is None, r.error
    assert r.detalle["comparacion_permitida"] is False and r.detalle["modalidad"] == "envio"
    assert [(g.tipo, g.texto) for g in r.globos] == [("texto", esperado)]
    assert "humano" not in a.sesion.etiquetas


def test_el_208_se_cotiza_al_elegir_envio_sin_preguntar_el_anio():
    # Conversación 14 (1/12): «fundas para 208» → «…208 GT o 208?». Desde el 17/12 se cotiza directo.
    a, _ = agente_con(PLANILLA_208, [llamada("buscar_precio", "pedido", FUNDAS_208), AIMessage("")])
    a.responder("Funda para 208")
    # 29/12 (recorrido de fundas): con envío y sin tipo tapizado para ese vehículo, ve las fundas a
    # medida con su video y la pregunta. No se le pregunta el año.
    r = a.responder("Envío")
    assert _textos(r) == SOLO_FUNDAS_A_MEDIDA and piezas(r) == ["MP02"]
    r = a.responder("el valor")
    cotizaciones = [g.texto for g in r.globos if g.tipo == "cotizacion"]
    assert len(cotizaciones) == 1 and "$150.000" in cotizaciones[0] and _textos(r) == []


def test_con_el_anio_que_se_pregunto_cotiza():
    con_anio = {"consultas": [{"producto": "fundas", "modelo": "Duster", "anio": 2019}], "tipo_solicitud": "consulta"}
    a, _ = agente_con(PLANILLA_DUSTER, [
        llamada("buscar_precio", "pedido", FUNDAS_DUSTER), AIMessage(""),
        llamada("buscar_precio", "pedido", con_anio), AIMessage(""),
    ])
    a.responder("Funda para duster")
    assert _textos(a.responder("Envío")) == [ANIO_DE_TU_VEHICULO]
    # 29/12 (recorrido de fundas): con el año, ve las fundas a medida; cuando pide el valor, se cotiza.
    r = a.responder("2019")
    assert r.error is None, r.error
    assert _textos(r) == SOLO_FUNDAS_A_MEDIDA and piezas(r) == ["MP02"]
    r = a.responder("el valor")
    assert r.error is None, r.error
    cotizaciones = [g.texto for g in r.globos if g.tipo == "cotizacion"]
    assert len(cotizaciones) == 1 and "$170.000" in cotizaciones[0] and _textos(r) == []
    assert "humano" not in a.sesion.etiquetas


# -- Prueba 3: el horario y el link de la ubicación salieron pegados en un mismo globo ----------
# El modelo escribió las tres frases fijas en renglones seguidos. Cada una va en su mensaje.

DIRECCION = "📍La dirección es Av. Olivera 1265 , CABA"
LINK_UBICACION = ("Nuestra ubicación exacta la podes ver ingresando a este link "
                  "https://maps.app.goo.gl/Nsyib1THu4WCN2L8A?g_st=ipc")


@pytest.mark.parametrize("del_modelo", [
    "📍La dirección es Av. Olivera 1265 , CABA.\n" + HORARIO + "\n" + LINK_UBICACION,   # lo que pasó
    "📍La dirección es Av. Olivera 1265 , CABA. " + HORARIO + " " + LINK_UBICACION,
    HORARIO + "\n📍La dirección es Av. Olivera 1265 , CABA.\n" + LINK_UBICACION,
])
def test_la_direccion_el_horario_y_el_link_salen_cada_uno_en_su_mensaje(del_modelo):
    a, _ = agente([AIMessage(del_modelo)])

    r = a.responder("Dirección\nY horarios de atención")

    assert r.error is None, r.error
    assert sorted(_textos(r)) == sorted([DIRECCION, HORARIO, LINK_UBICACION])


def test_el_horario_seguido_de_una_coma_sigue_siendo_una_sola_oracion():
    # Lo que ya se cuidaba el 21/11: «…de 9 a 14 hs, así que los sábados…» no se corta.
    a, _ = agente([AIMessage("Dale! " + HORARIO + ", así que los sábados a la tarde no")])
    r = a.responder("atienden los sábados a la tarde?")
    assert _textos(r) == ["Dale!", HORARIO + ", así que los sábados a la tarde no"]


# -- Prueba 2: la lista de productos (puntos 2 y 3) ---------------------------------------------
# «Precio de para Hilux» → la pregunta del paso 1 → «Si», «Mostrame» → el agente repitió la pregunta
# dos veces más, reformulada y con los productos adentro. Pedido de Mateo: ahí nombra los productos
# y pregunta si quiere conocer alguno en detalle. Cada una de las dos frases sale una sola vez.

PREGUNTA_PASO_1 = ("Te gustaría recibir información de algun articulo en especial o quisieras conocer cuales son "
                   "nuestros productos?")
LISTA_DE_PRODUCTOS = ("Ofrecemos fundas a medida, fundas tipo tapizado, alfombras y cubrevolantes. "
                      "¿Te gustaría conocer más en detalle alguno de esos productos?")
# Como le llega al cliente: un globo por oración, sin el signo de apertura (como todo lo demás).
LISTA_EN_GLOBOS = ["Ofrecemos fundas a medida, fundas tipo tapizado, alfombras y cubrevolantes",
                   "Te gustaría conocer más en detalle alguno de esos productos?"]
# Lo que escribió el agente en la conversación 14, tal cual.
PREGUNTA_REFORMULADA_1 = ("Te gustaría recibir información de algún artículo en especial (fundas, tipo tapizado, "
                          "alfombras, cubrevolante) o preferís que te muestre todos nuestros productos?")
PREGUNTA_REFORMULADA_2 = ("Me contás qué artículo te interesa? Podés elegir entre fundas a medida, tipo tapizado, "
                          "alfombras o cubrevolante, o si preferís te muestro todos nuestros productos")
PREGUNTA_DE_CIERRE = "Alguno de estos te interesó en particular para avanzar con la cotización para tu Hilux?"
LOS_CUATRO = [{"producto": p, "contenido": "presentacion"}
              for p in ("fundas", "tipo tapizado", "alfombra", "cubrevolante")]
PASE_A_CANDELA = "Aguardame un momento y ya te respondo"


def test_el_guion_tiene_la_lista_de_productos_que_dicto_mateo():
    recorrido = leer_bloques()["recorrido"]
    assert "«" + PREGUNTA_PASO_1 + "»" in recorrido and "«" + LISTA_DE_PRODUCTOS + "»" in recorrido
    paso_1 = recorrido.split("\n1 bis.")[0]
    assert "una sola vez" in paso_1 and "ni con productos adentro" in paso_1
    # La regla de decisión ya no manda a repetir la pregunta del paso 1.
    assert "la lista de productos del paso 1" in leer_bloques()["decision"]


def test_si_pide_que_le_muestren_sin_nombrar_un_producto_sale_la_lista():
    a, modelo = agente([AIMessage(PREGUNTA_PASO_1), AIMessage(LISTA_DE_PRODUCTOS)])
    primero = a.responder("Precio de para Hilux")
    assert _textos(primero) == [PREGUNTA_PASO_1] and "LISTA DE PRODUCTOS" not in _sistema(modelo, 0)

    r = a.responder("Si\nMostrame")

    assert r.error is None, r.error
    assert _textos(r) == LISTA_EN_GLOBOS and tipos(r) == ["texto", "texto"]
    assert r.detalle["lista_de_productos"] == "listar"
    sistema = _sistema(modelo, 1)
    assert "- LISTA DE PRODUCTOS:" in sistema and "«" + LISTA_DE_PRODUCTOS + "»" in sistema.split("- LISTA DE PRODUCTOS:")[1]
    assert "Lista de productos" in sistema.rsplit("ACCIÓN FINAL:", 1)[1]
    assert a.memoria[-1] == ("ai", LISTA_DE_PRODUCTOS)


@pytest.mark.parametrize("del_modelo", [PREGUNTA_REFORMULADA_1, PREGUNTA_REFORMULADA_2, PREGUNTA_PASO_1,
                                        "¿Te gustaría recibir información de algún artículo en especial o "
                                        "quisieras conocer cuáles son nuestros productos?"])
def test_si_el_modelo_repite_o_reformula_la_pregunta_del_paso_1_sale_la_lista(del_modelo):
    a, _ = agente([AIMessage(PREGUNTA_PASO_1), AIMessage(del_modelo)])
    a.responder("Precio de para Hilux")

    r = a.responder("Si\nMostrame")

    assert _textos(r) == LISTA_EN_GLOBOS
    assert r.detalle["salida_modelo"] == del_modelo, "el detalle conserva lo que escribió el modelo"
    assert a.memoria[-1] == ("ai", LISTA_DE_PRODUCTOS), "en la memoria queda lo que se mandó"


def test_la_pregunta_del_paso_1_sale_siempre_tal_cual_y_sin_productos_adentro():
    a, _ = agente([AIMessage(PREGUNTA_REFORMULADA_1)])
    r = a.responder("Precio de para Hilux")
    assert _textos(r) == [PREGUNTA_PASO_1]
    assert a.memoria[-1] == ("ai", PREGUNTA_PASO_1)


def test_si_de_entrada_pregunta_que_productos_hay_sale_la_lista():
    a, modelo = agente([AIMessage(PREGUNTA_PASO_1)])  # aunque el modelo haga la pregunta del paso 1
    r = a.responder("Hola, qué productos tienen?")
    assert _textos(r) == LISTA_EN_GLOBOS and "- LISTA DE PRODUCTOS:" in _sistema(modelo, 0)


def test_con_la_pregunta_ya_hecha_el_turno_avisa_que_no_se_repite():
    # «Precio» → pregunta del paso 1 → «para una hilux 2017»: sigue sin nombrar un producto.
    a, modelo = agente([AIMessage(PREGUNTA_PASO_1), AIMessage(PREGUNTA_REFORMULADA_1)])
    a.responder("Precio")

    r = a.responder("para una hilux 2017")

    assert r.detalle["lista_de_productos"] == "ya_preguntada"
    assert "- PREGUNTA DEL PASO 1 YA HECHA:" in _sistema(modelo, 1)
    assert _textos(r) == LISTA_EN_GLOBOS


def _hasta_la_lista(*despues):
    """Una conversación que ya tuvo la pregunta del paso 1 y la lista de productos."""
    a, modelo = agente([AIMessage(PREGUNTA_PASO_1), AIMessage(LISTA_DE_PRODUCTOS), *despues])
    a.responder("Precio de para Hilux")
    a.responder("Si\nMostrame")
    return a, modelo


def test_despues_de_la_lista_si_acepta_sin_elegir_van_los_cuatro_productos():
    a, modelo = _hasta_la_lista(llamada("enviar_multimedia", "solicitudes", LOS_CUATRO), AIMessage(""))

    r = a.responder("Si por Fabbro\nPor favor")

    assert r.detalle["lista_de_productos"] == "ya_enviada"
    aviso = _sistema(modelo, 2).split("- LISTA DE PRODUCTOS YA ENVIADA:")[1].split("\n")[0]
    assert "no las repitas" in aviso and "los cuatro" in aviso
    assert piezas(r) == ["MP01", "AL01", "N8N01", "CV01"] and _textos(r) == []


@pytest.mark.parametrize("del_modelo", [PREGUNTA_REFORMULADA_2, LISTA_DE_PRODUCTOS, PREGUNTA_PASO_1])
def test_la_lista_de_productos_no_sale_dos_veces(del_modelo):
    # Si el modelo igual vuelve a preguntar, esa pregunta no sale. Y el cliente no queda sin
    # respuesta: la conversación pasa a Candela, como cuando habría que repetir una aclaración.
    a, _ = _hasta_la_lista(AIMessage(del_modelo))

    r = a.responder("no entiendo")

    assert r.error is None, r.error
    assert [(g.tipo, g.texto) for g in r.globos] == [("derivacion", PASE_A_CANDELA)]
    assert r.detalle["preguntas_sacadas"] == ["producto"] and "humano" in a.sesion.etiquetas


def test_despues_de_mostrar_los_productos_no_va_una_pregunta_de_cierre():
    a, _ = _hasta_la_lista(llamada("enviar_multimedia", "solicitudes", LOS_CUATRO), AIMessage(PREGUNTA_DE_CIERRE))

    r = a.responder("Todas las opciones\nMostrame")

    assert tipos(r) == ["multimedia"] * 4 and "humano" not in a.sesion.etiquetas


def test_si_la_pregunta_repetida_venia_con_otra_cosa_sale_lo_otro():
    a, _ = _hasta_la_lista(AIMessage("Si, hacemos envios a Salta y a todo el pais.\n\n" + PREGUNTA_REFORMULADA_2))
    r = a.responder("hacen envios a Salta?")
    assert _textos(r) == ["Si, hacemos envios a Salta y a todo el pais"] and "humano" not in a.sesion.etiquetas


def test_un_pedido_de_videos_de_todo_sigue_mandando_el_material_directo():
    a, modelo = agente([llamada("enviar_multimedia", "solicitudes", LOS_CUATRO), AIMessage("")])
    r = a.responder("Hola! mandame fotos y videos de todo lo que hacen así veo")
    assert piezas(r) == ["MP01", "AL01", "N8N01", "CV01"]
    assert "LISTA DE PRODUCTOS" not in _sistema(modelo, 0) and r.detalle["lista_de_productos"] is None


def test_si_el_cliente_ya_nombro_un_producto_no_hay_aviso_de_lista():
    a, modelo = agente([AIMessage("Qué modelo de vehículo buscas proteger y renovar?"), AIMessage("Dale")])
    a.responder("quiero fundas")
    r = a.responder("mostrame")
    assert r.detalle["lista_de_productos"] is None
    assert "LISTA DE PRODUCTOS" not in _sistema(modelo, 1) and "PASO 1 YA HECHA" not in _sistema(modelo, 1)


def test_despues_de_la_lista_el_producto_elegido_sigue_su_recorrido():
    # Eligió las alfombras: sale su material y sigue el recorrido. El aviso de la lista ya no va.
    a, modelo = _hasta_la_lista(
        llamada("enviar_multimedia", "solicitudes", [{"producto": "alfombra", "contenido": "presentacion"}]),
        AIMessage(PREGUNTA_MODALIDAD))

    r = a.responder("las alfombras")

    assert r.detalle["lista_de_productos"] is None and "LISTA DE PRODUCTOS" not in _sistema(modelo, 2)
    assert piezas(r) == ["AL01", "N8N01"] and _textos(r)[-1].startswith("Quisieras la opción de envio")


# -- Prueba 2, punto 6: eligió «Fundas tipo tapizado» y el agente le preguntó si quería retapizar --
# Venía de ver el video comparativo. La pregunta del paso 1 bis es para quien pide retapizar, o
# «fundas tipo tapizado» de entrada, sin que se lo hayan ofrecido.

PREGUNTA_PASO_1BIS = "Quisieras cambiar tu tapizado o protegerlo con unas fundas que se colocan por encima?"
# Lo que escribió el agente después de que el cliente contestara «Por encima».
PREGUNTA_1BIS_REFORMULADA = ("Para poder avanzar con tu Hilux necesito que me confirmes si querés cambiar el tapizado "
                             "original o colocar unas fundas que se coloquen por encima")
PIDE_MODELO = "Qué modelo de vehículo buscas proteger y renovar?"
VIDEO_TIPO_TAPIZADO = [{"producto": "tipo tapizado", "contenido": "presentacion"}]


def test_el_guion_ya_no_manda_a_preguntar_por_retapizar_a_quien_elige_lo_ofrecido():
    recorrido = leer_bloques()["recorrido"]
    paso_1bis = recorrido.split("\n1 bis.")[1].split("\n2. ")[0]
    assert "sin que se las hayamos ofrecido" in paso_1bis
    assert "Si ya le ofrecimos el tipo tapizado" in paso_1bis and "no hagas esta pregunta" in paso_1bis
    assert "no la repitas ni la reformules" in paso_1bis


def test_si_elige_tipo_tapizado_de_la_lista_no_se_le_pregunta_por_retapizar():
    a, modelo = _hasta_la_lista(AIMessage(PIDE_MODELO))

    r = a.responder("Fundas tipo tapizado")

    sistema = _sistema(modelo, 2)
    assert r.detalle["pregunta_tapizado_pendiente"] is False and AVISO_PASO_1BIS not in sistema
    assert r.detalle["tipo_tapizado_elegido"] is True
    aviso = sistema.split("- TIPO TAPIZADO ELEGIDO:")[1].split("\n")[0]
    assert "No hagas la pregunta del paso 1 bis" in aviso
    assert _textos(r) == [PIDE_MODELO]


def test_si_elige_tipo_tapizado_despues_de_ver_su_video_tampoco():
    a, modelo = agente([llamada("enviar_multimedia", "solicitudes", LOS_CUATRO), AIMessage(""), AIMessage(PIDE_MODELO)])
    a.responder("Hola! mandame videos de todo lo que hacen")

    r = a.responder("Fundas tipo tapizado\nTengo una hilux 2017")

    assert r.detalle["pregunta_tapizado_pendiente"] is False and r.detalle["tipo_tapizado_elegido"] is True
    assert "- TIPO TAPIZADO ELEGIDO:" in _sistema(modelo, 2)


def test_el_video_de_tipo_tapizado_solo_tambien_cuenta_como_ofrecido():
    pregunta = frases_paso_1bis(leer_bloques())[0]
    a, modelo = agente([AIMessage(pregunta), llamada("enviar_multimedia", "solicitudes", VIDEO_TIPO_TAPIZADO),
                        AIMessage(""), AIMessage(PIDE_MODELO)])
    a.responder("Hola, tenés algún video de las fundas tipo tapizado?")   # de entrada: se pregunta
    assert piezas(a.responder("las que van por encima")) == ["TT01"]
    r = a.responder("tipo tapizado quiero")
    assert r.detalle["pregunta_tapizado_pendiente"] is False and r.detalle["tipo_tapizado_elegido"] is True


@pytest.mark.parametrize("del_modelo", [PREGUNTA_PASO_1BIS, PREGUNTA_1BIS_REFORMULADA,
                                        "¿Querés retapizar las butacas o preferís unas fundas que van por encima?"])
def test_si_el_modelo_igual_pregunta_por_retapizar_esa_pregunta_no_sale(del_modelo):
    a, _ = _hasta_la_lista(AIMessage(del_modelo + "\n\n" + PIDE_MODELO))

    r = a.responder("Fundas tipo tapizado")

    assert _textos(r) == [PIDE_MODELO]
    assert r.detalle["preguntas_sacadas"] == ["retapizar"]
    assert a.memoria[-1] == ("ai", PIDE_MODELO)


def test_si_esa_pregunta_era_lo_unico_la_conversacion_pasa_a_candela():
    a, _ = _hasta_la_lista(AIMessage(PREGUNTA_PASO_1BIS))
    r = a.responder("Fundas tipo tapizado quiero")
    assert [(g.tipo, g.texto) for g in r.globos] == [("derivacion", PASE_A_CANDELA)]
    assert r.detalle["preguntas_sacadas"] == ["retapizar"]


def test_pedir_tipo_tapizado_de_entrada_sigue_llevando_la_pregunta():
    a, modelo = agente([AIMessage(PREGUNTA_PASO_1BIS)])
    r = a.responder("precio de fundas tipo tapizado para una Hilux")
    assert r.detalle["pregunta_tapizado_pendiente"] is True and r.detalle["tipo_tapizado_elegido"] is False
    assert _textos(r) == [PREGUNTA_PASO_1BIS] and "preguntas_sacadas" not in r.detalle


def test_retapizar_despues_de_la_lista_sigue_llevando_la_pregunta():
    a, modelo = _hasta_la_lista(AIMessage(PREGUNTA_PASO_1BIS))
    r = a.responder("quiero retapizar los asientos de una hilux")
    assert r.detalle["pregunta_tapizado_pendiente"] is True and AVISO_PASO_1BIS in _sistema(modelo, 2)
    assert _textos(r) == [PREGUNTA_PASO_1BIS]


def test_la_pregunta_de_retapizar_no_se_repite_si_el_cliente_ya_la_contesto():
    # Conversación 14: «Por encima» y el agente volvió a preguntar lo mismo con otras palabras.
    a, _ = agente([AIMessage(PREGUNTA_PASO_1BIS), AIMessage(PREGUNTA_1BIS_REFORMULADA + "\n\n" + PIDE_MODELO),
                   AIMessage(PREGUNTA_PASO_1BIS + "\n\n" + PREGUNTA_MODALIDAD)])
    a.responder("precio de fundas tipo tapizado")

    r = a.responder("Por encima")
    assert _textos(r) == [PIDE_MODELO] and r.detalle["preguntas_sacadas"] == ["retapizar"]

    r = a.responder("una hilux 2017")  # y tampoco un turno después
    assert not any("tapizado" in t for t in _textos(r)) and _textos(r)[-1].startswith("Quisieras la opción de envio")


def test_si_el_cliente_solo_pidio_fundas_la_pregunta_de_retapizar_tampoco_sale():
    a, _ = agente([AIMessage(PREGUNTA_PASO_1BIS + "\n\n" + PIDE_MODELO)])
    r = a.responder("hola, quiero fundas")
    assert _textos(r) == [PIDE_MODELO]


def test_si_la_pregunta_quedo_pendiente_de_un_turno_anterior_se_puede_hacer_despues():
    # Pidió retapizar, el modelo pidió antes el vehículo y recién después hace la pregunta: sale.
    a, _ = agente([AIMessage(PIDE_MODELO), AIMessage(PREGUNTA_PASO_1BIS)])
    a.responder("quiero retapizar")
    r = a.responder("un gol")
    assert _textos(r) == [PREGUNTA_PASO_1BIS] and "preguntas_sacadas" not in r.detalle


# -- Prueba 2, punto 5: «la segunda opción de fundas», «completas en cuero» es tipo tapizado ------
# El agente siguió con las fundas a medida. El guion ya decía que tipo tapizado es la funda
# completa de cuero adelante y atrás.

@pytest.mark.parametrize("texto", [
    "La segunda opción de fundas\nLas del video\nCompletas en cuento\nCuero",   # conversación 14
    "las completas", "completas en cuero", "todo cuero", "cuero entero", "la segunda",
])
def test_despues_de_ofrecer_las_dos_fundas_la_segunda_o_las_completas_es_tipo_tapizado(texto):
    a, modelo = agente([llamada("enviar_multimedia", "solicitudes", COMPARATIVO), AIMessage(PREGUNTA_DE_COMPARACION),
                        AIMessage(PREGUNTA_MODALIDAD)])
    a.responder("que diferencia hay entre las fundas a medida y las tipo tapizado para una hilux?")

    r = a.responder(texto)

    assert r.detalle["tipo_tapizado_elegido"] is True
    aviso = _sistema(modelo, 2).split("- TIPO TAPIZADO ELEGIDO:")[1].split("\n")[0]
    assert "funda completa de cuero" in aviso and "No hagas la pregunta del paso 1 bis" in aviso
    assert "FUNDAS A MEDIDA" not in _sistema(modelo, 2)


def test_despues_de_los_videos_de_todos_los_productos_tambien():
    a, modelo = agente([llamada("enviar_multimedia", "solicitudes", LOS_CUATRO), AIMessage(""), AIMessage("")])
    a.responder("Hola! mandame videos de todo lo que hacen")
    r = a.responder("La segunda opción de fundas\nLas del video\nCompletas en cuento\nCuero")
    assert r.detalle["tipo_tapizado_elegido"] is True


@pytest.mark.parametrize("texto", ["las completas", "todo cuero", "la segunda"])
def test_sin_haber_ofrecido_las_dos_fundas_esas_palabras_no_eligen_nada(texto):
    a, modelo = agente([AIMessage("Dale")])
    r = a.responder(texto)
    assert r.detalle["tipo_tapizado_elegido"] is False and "TIPO TAPIZADO ELEGIDO" not in _sistema(modelo, 0)


def test_la_segunda_despues_del_catalogo_contesta_la_pregunta_que_estaba_pendiente():
    # Hasta el 31/12 salían las fotos de los diseños y «la segunda» podía ser una de ellas. El catálogo
    # es un link: lo último que se le preguntó sigue siendo cuál de las dos fundas quiere.
    a, modelo = agente([llamada("enviar_multimedia", "solicitudes", COMPARATIVO), AIMessage(PREGUNTA_DE_COMPARACION),
                        AIMessage("")])
    a.responder("que diferencia hay entre las fundas a medida y las tipo tapizado?")
    assert tipos(a.responder("mostrame los diseños de las fundas a medida")) == ["texto"]
    r = a.responder("la segunda")
    assert r.detalle["tipo_tapizado_elegido"] is True


def test_las_alfombras_completas_no_son_tipo_tapizado():
    a, _ = _hasta_la_lista(AIMessage(""))
    r = a.responder("las alfombras completas, con baúl")
    assert r.detalle["tipo_tapizado_elegido"] is False


def test_el_guion_dice_que_la_segunda_o_las_completas_es_tipo_tapizado():
    recorrido = leer_bloques()["recorrido"]
    paso_4 = recorrido.split("\n4. ")[1].split("\n5. ")[0]
    for referencia in ("«la segunda»", "«las completas»", "«completas en cuero»", "«todo cuero»", "«cuero entero»"):
        assert referencia in paso_4
    assert "eligió tipo tapizado" in paso_4


# -- Prueba 2: dos vehículos (Hilux y Renegade) ---------------------------------------------------

def test_el_guion_pide_una_sola_consulta_de_precios_para_varios_vehiculos():
    recorrido = leer_bloques()["recorrido"]
    paso_5 = recorrido.split("\n5. ")[1]
    assert "UNA sola llamada a buscar_precio con una consulta por vehículo" in paso_5
    assert "el año de cada vehículo" in paso_5 and "no lo reescribas" in paso_5
    assert "es el mismo producto para ese vehículo" in paso_5


def test_el_turno_no_supone_que_la_cotizacion_es_un_solo_mensaje(monkeypatch):
    # buscar_precio puede dejar más de un mensaje de cotización (uno por vehículo). El material
    # del producto va antes del primero y los dos salen seguidos, en su orden.
    from agente.f7.precios import herramienta as precios

    def dos_mensajes(pedido, contexto, leer_hojas=None):
        primero = contexto.sesion.mandar("cotizacion", "PRIMERO")
        contexto.sesion.mandar("cotizacion", "SEGUNDO")
        return {"estado": "cotizado", "cotizacion_enviada": True, "metodo_pago": "transferencia",
                "envio": {"estado": "aceptado", "chatwoot_message_id": primero.chatwoot_message_id},
                "items": [{"producto": "tipo tapizado", "modelo": m, "configuracion": "5 plazas", "cantidad": 1,
                           "estado": "cotizado"} for m in ("Hilux", "Renegade")],
                "continuacion_obligatoria": ""}

    monkeypatch.setattr(precios, "ejecutar", dos_mensajes)
    a, _ = _hasta_la_lista(llamada("buscar_precio", "pedido", {"consultas": []}), AIMessage(""))

    r = a.responder("Fundas tipo tapizado para una hilux 2017 y una renegade, las coloco en el taller")

    assert r.error is None, r.error
    assert [(g.tipo, g.texto or g.datos.get("asset_id")) for g in r.globos] == [
        ("multimedia", "TT01"), ("cotizacion", "PRIMERO"), ("cotizacion", "SEGUNDO")]
    assert MARCA_MEMORIA in a.memoria[-1][1]


# -- Repetición de la conversación 14 contra el modelo real (25/11): lo que todavía falló -------

def test_si_pide_precio_sin_nombrar_un_producto_sale_la_pregunta_del_paso_1_escriba_lo_que_escriba_el_modelo():
    # El modelo contestó: «No encontré el modelo del vehículo en tu mensaje. ¿Me confirmás qué modelo
    # tenés, Hilux ya lo mencionaste, pero necesito saber si es para fundas a medida, tipo tapizado u
    # otro producto?»
    raro = ("No encontré el modelo del vehículo en tu mensaje. ¿Me confirmás qué modelo tenés, Hilux ya lo "
            "mencionaste, pero necesito saber si es para fundas a medida, tipo tapizado u otro producto?")
    a, modelo = agente([AIMessage(raro)])

    r = a.responder("Precio de para Hilux")

    assert _textos(r) == [PREGUNTA_PASO_1]
    assert r.detalle["lista_de_productos"] == "preguntar" and "- PREGUNTA DEL PASO 1:" in _sistema(modelo, 0)
    assert a.memoria[-1] == ("ai", PREGUNTA_PASO_1)


def test_si_no_pide_precio_la_pregunta_del_paso_1_no_se_fuerza():
    a, _ = agente([AIMessage(DIRECCION + "\n" + HORARIO)])
    r = a.responder("Dirección\nY horarios de atención")
    assert r.detalle["lista_de_productos"] is None and PREGUNTA_PASO_1 not in _textos(r)


def test_si_pide_que_le_muestren_sale_la_lista_escriba_lo_que_escriba_el_modelo():
    a, _ = agente([AIMessage(PREGUNTA_PASO_1), AIMessage("Claro, contame qué estás buscando así te ayudo")])
    a.responder("Precio de para Hilux")
    r = a.responder("Si\nMostrame")
    assert _textos(r) == LISTA_EN_GLOBOS


def test_si_acepta_despues_de_la_lista_y_el_modelo_no_muestra_nada_salen_los_cuatro_productos():
    # El modelo contestó: «Disculpá, no llegué a entender bien eso último. ¿Me confirmás cuál de los
    # productos te interesa: fundas a medida, fundas tipo tapizado, alfombras o cubrevolante?»
    a, _ = _hasta_la_lista(AIMessage("Disculpá, no llegué a entender bien eso último. ¿Me confirmás cuál de los "
                                     "productos te interesa: fundas a medida, fundas tipo tapizado, alfombras o "
                                     "cubrevolante?"))

    r = a.responder("Si por Fabbro\nPor favor")

    assert r.error is None, r.error
    assert piezas(r) == ["MP01", "AL01", "N8N01", "CV01"] and _textos(r) == []
    assert "humano" not in a.sesion.etiquetas


def test_no_manda_dos_veces_seguidas_el_mismo_mensaje():
    # El cliente escribió de a mensajes cortos y recibió la pregunta de envío o taller dos veces en 10 segundos.
    a, _ = agente([AIMessage(PREGUNTA_MODALIDAD), AIMessage(PREGUNTA_MODALIDAD), AIMessage(PREGUNTA_MODALIDAD)])
    primero = a.responder("alfombras para un gol")
    assert _textos(primero)[-1].startswith("Quisieras la opción de envio")

    r = a.responder("alfombras quiero")
    assert _textos(r) == [] and r.detalle["repetido"] is True and "humano" not in a.sesion.etiquetas

    # Pasado un rato sí puede volver a preguntarlo.
    a.sesion.registro("turno")["ultimo"]["t"] -= 600
    assert _textos(a.responder("hola?"))[-1].startswith("Quisieras la opción de envio")


@pytest.mark.parametrize("pregunta", ["cuanto sale?", "cuanto sale"])
def test_si_el_cliente_pregunto_algo_la_respuesta_sale_aunque_repita_la_anterior(pregunta):
    # Conversación 27 (30/11): después de «Quisieras la opción de envio o colocarlo en nuestro taller?»
    # preguntó «cuanto sale?». La respuesta era la misma pregunta, el filtro de repetidos la frenó y
    # no le llegó nada. Decisión de Mateo: si el cliente preguntó algo, se le repite la pregunta.
    a, _ = agente([AIMessage(PREGUNTA_MODALIDAD), AIMessage(PREGUNTA_MODALIDAD)])
    a.responder("alfombras para un gol")

    r = a.responder(pregunta)

    assert _textos(r)[-1].startswith("Quisieras la opción de envio")
    assert not r.detalle.get("repetido") and "humano" not in a.sesion.etiquetas
