"""Un turno de F7: lo que hoy hace el principal de n8n con cada lote del cliente.

    borrar? → humano? → saludo si es el primer mensaje de la época → modalidad
    → fase y prompt del turno → modelo + herramientas → control de salida
    (y derivación automática si lo pide) → memoria (lote + salida segura +
    nota de cotización) → humano? → partir la respuesta → mandar

Es para la web de pruebas: la conversación vive en una `SesionLocal` y la
memoria en este objeto, dentro del proceso (se pierde al reiniciar el
servidor). Lo que «se manda» al cliente sale como una lista de globos, en el
orden en que le llegarían.

Diferencias a propósito con n8n, por ser la web de pruebas:
- No hay buffer ni la espera de 7 s antes del saludo: cada envío de la web
  es un lote.
- Si falla el modelo o el control, el error se muestra en pantalla (en
  producción sería silencio).
"""

from __future__ import annotations

import json
import re
import time
from dataclasses import dataclass, field, replace
from pathlib import Path

from langchain_core.messages import AIMessage, HumanMessage, SystemMessage, ToolMessage

from . import catalogo, derivacion, envio, fundas
from .herramientas import crear_herramientas
from .multimedia import herramienta as multimedia
from .local import ContextoTurno, Globo, SesionLocal
from .modalidad import cambio_de_idea, nombra_la_modalidad, preparar_estado, puede_ser_eleccion, resolver_modalidad
from .modalidad import respuesta_a_la_pregunta as modalidad_dicha_con_libertad
from .partir import partir_respuesta_f7, separar_frases
from .precios import herramienta as precios
from .precios import planilla, promo
from .prompt import (
    RUTA_PROMPT,
    catalogo_del_guion,
    clasificar_fase,
    contesta_que_son_fundas,
    ensamblar_prompt,
    frases_de_ubicacion_y_horario,
    frases_del_guion,
    fecha_buenos_aires,
    elige_fundas_a_medida,
    elige_tipo_tapizado,
    frases_paso_1,
    frases_paso_1bis,
    leer_bloques,
    nombra_producto,
    pide_ver_productos,
    responde_sin_elegir_funda,
    leer_metadatos_catalogo,
    mensaje_del_catalogo,
    interesa_comparar,
    nombra_funda_completa,
    nombra_fundas,
    nombra_tapizado,
    nombra_tipo_tapizado,
    pedido_de_material,
    pide_informacion,
    sin_chatear_con_alguien,
    vuelve_a_las_fundas_a_medida,
)
from .salida import (
    MARCA_MEMORIA,
    MOTIVO_DERIVACION_CONTROL,
    anuncia_material,
    con_la_insistencia,
    controlar_salida_comercial,
    corregir_frases,
    corregir_lo_del_modelo,
    frases_tal_cual,
    pregunta_del_modelo_tal_cual,
    pregunta_de_productos_tal_cual,
    preguntas_despegadas,
    reparar_memoria_comercial,
    sin_pregunta_de_retapizar,
    requiere_revision_comercial,
    respuestas_antes_del_pase,
    salida_comercial_confirmada,
    sin_afirmar_disponibilidad,
    sin_descuento_por_transferencia,
    sin_jerga,
    sin_negar_fotos,
    sin_notas_internas,
    sin_pregunta_del_vehiculo_de_mas,
    sin_pregunta_de_comparacion,
    texto_para_memoria,
    una_sola_pregunta,
    _pregunto_otra_cosa,
    verificar_memoria_comercial,
)
from .textos import ACK_BORRAR, SALUDO_INICIAL, es_comando_borrar

# Un link puede traer un signo de pregunta (el de la ubicación): no es una pregunta al cliente.
_RX_LINK = re.compile(r"https?://\S+")

# La ventana de la memoria de n8n: 30 interacciones (hasta 60 mensajes).
INTERACCIONES_EN_MEMORIA = 30
# Cuántos mensajes del cliente mira la modalidad («Leer Estado»).
HISTORIAL_HUMANO = 30
# El tope de vueltas modelo → herramientas del agente de n8n.
VUELTAS_MAXIMAS = 10
# En n8n, la derivación automática no arranca pasados 510 s del turno.
TOPE_DERIVACION_SEGUNDOS = 510
# El tramo fijo del prompt (igual en todas las fases): es el que se cachea.
BLOQUES_FIJOS = ("base", "recorrido", "conocimiento")

# El video de las fundas a medida. Hasta el 29/12 iba con la presentación («Cada funda se realiza a
# medida…») antes de la pregunta de envío o taller. Desde el recorrido nuevo de Mateo lo muestra
# `fundas.py`, después de que el cliente elige la modalidad.
VIDEO_PRESENTACION_FUNDAS = "MP02"
VIDEO_COMPARATIVO = "MP01"
VIDEO_TIPO_TAPIZADO = "TT01"
# La pregunta que va después del video comparativo (paso 4 del guion), por si el guion no la trae.
PREGUNTA_DE_COMPARACION = "Cual de las dos opciones se adapta mas a lo que estas buscando?"
# Cómo se reconoce, en lo que dijo el agente, la pregunta de envío o taller (paso 3 del guion).
_RX_LAS_OTRAS_FUNDAS = re.compile(r"\b(?:otr[ao]s?|primer[ao]s?|comunes|simples|economicas?|baratas?)\b")
_RX_MEDIO_DE_PAGO = re.compile(r"\b(?:efectivo|transferencia|tarjeta|credito|debito|cuotas?|pag\w+)\b")


def _deja_el_tipo_tapizado(texto: str) -> bool:
    """¿El cliente, que había elegido tipo tapizado, vuelve a las fundas a medida, a las otras o a comparar?
    Comparar medios de pago («qué diferencia hay entre transferencia y cuotas?») no cuenta."""
    plano = _plano(texto)
    if _RX_LAS_OTRAS_FUNDAS.search(plano):
        return True
    return vuelve_a_las_fundas_a_medida(texto) and not _RX_MEDIO_DE_PAGO.search(plano)


# Prueba del 17/12, con la forma de escribir de los dueños.
_RX_LOS_DOS = re.compile(r"\b(?:(?:los|las) (?:dos|tres|2|3)|amb[ao]s|tod[oa]s?|cada un[ao])\b")
_RX_AGREGA_PRODUCTO = {
    "alfombra": re.compile(r"\balfombras?\b"), "cubrevolante": re.compile(r"\b(?:cubre ?)?volantes?\b")}
# «de qué material son las alfombras?», «cómo se limpian?»: pregunta otra cosa, no el precio.
_RX_NO_PIDE_PRECIO = re.compile(
    r"\b(?:no|sin|material\w*|como|color\w*|disen\w*|cual\w*|incluye\w*|garantia|tard\w*|demora\w*|lav\w*|limpi\w*"
    r"|fotos?|videos?|muestr\w*|mostr\w*|ver|logos?|gracias)\b")
_RX_HACEN_ENVIOS = re.compile(r"\b(?:hace[ns]|tienen|realizan) envios?\b|\benvian (?:a|al)\b")
HACEMOS_ENVIOS = "Si, hacemos envios a todo el pais"
_RX_ANIO = re.compile(r"\b(?:19|20)\d\d\b")
_RX_DICE_EL_VEHICULO = re.compile(r"\b(?:tengo|es|para|otr[ao]) (?:un|una|el|la|mi)\b")

MARCA_PREGUNTA_MODALIDAD = "envio o colocarlo en nuestro taller"
# Repetición de la conversación 14 (25/11): el mismo mensaje no sale dos veces en este lapso.
REPETICION_SEGUNDOS = 90
LOS_CUATRO_PRODUCTOS = ("fundas", "tipo tapizado", "alfombra", "cubrevolante")
# Campaña de multimedia del 21/11. Paso 4 del guion: con el producto y la modalidad claros y sin
# material previo, primero se muestra el producto y después se cotiza. Las fundas a medida ya
# tienen su presentación con video; estos son los otros productos con material.
PRODUCTOS_QUE_SE_MUESTRAN_AL_COTIZAR = ("tipo tapizado", "alfombra", "cubrevolante")
# «no me lo mandes», «ya lo vi»: el cliente no quiere que le manden el material.
_RX_NO_QUIERE_MATERIAL = re.compile(
    r"\bno me (?:lo|la|los|las) (?:mand|envi|pas)\w*"
    r"|\bno (?:hace falta|necesito|quiero) (?:que me (?:mand|envi|pas)\w*|(?:el|los|ver) (?:videos?|fotos?|material))"
    r"|\bya (?:lo|la|los|las) vi\b"
    # Prueba del 29/12: «no me mandes videos q no tengo datos». Solo el pedido («no me mandes»), no el
    # reclamo («no me mandaste el video»).
    r"|\bno me (?:mandes|manden|envies|envien|pases|pasen)(?: (?:mas|ningun|ningunos?|los?|el|esos?|tantos?))*"
    r" (?:videos?|fotos?|material|nada)\b"
)


def _plano(texto: str) -> str:
    """Minúsculas, sin tildes ni signos: para reconocer la presentación aunque cambie un detalle."""
    import unicodedata

    sin = "".join(c for c in unicodedata.normalize("NFD", texto or "") if unicodedata.category(c) != "Mn").lower()
    return " ".join("".join(c if c.isalnum() else " " for c in sin).split())


# Prueba de «romper el flujo» del 21/11 (sobre el texto del cliente en minúsculas y sin tildes).
_RX_PREGUNTA_HORARIO = re.compile(
    r"\bhorarios?\b|\b(?:a|hasta) que hora\b|\bque dias? (?:atienden|abren|trabajan|estan)\b|\bestan abiertos?\b"
    r"|\b(?:atienden|abren|trabajan)\b[^.?!\n]*\b(?:sabados?|domingos?|findes?|fin de semana|tarde|manana|mediodia)\b"
)
_RX_PREGUNTA_UBICACION = re.compile(
    r"\bdonde (?:estan|queda|quedan|se encuentran|los encuentro)\b|\bdireccion\b|\bubicacion\b|\bubicados\b|\bcomo llego\b"
)
# Una pregunta de verdad: con signo, o con «cuánto», «cuándo», «dónde» o «cuál». «Qué bueno» no.
_RX_PREGUNTA_DEL_CLIENTE = re.compile(r"\?|\b(?:cuanto|cuanta|cuantos|cuantas|cuando|donde|cual|cuales)\b")


def _es_parte_de_presentacion(parte: str) -> bool:
    """¿Es la presentación de fundas del guion anterior al 29/12 («Cada funda se realiza a medida…»)?"""
    plano = _plano(parte)
    return plano.startswith("cada funda se realiza a medida") or plano.startswith("podes elegir diseno y color")


class ErrorDeTurno(Exception):
    """El turno no puede seguir. En n8n sería «Conservar error»: no sale nada."""


@dataclass
class ResultadoTurno:
    globos: list[Globo]
    detalle: dict
    error: str | None = None
    mensajes_en_memoria: int = 0


@dataclass
class _Uso:
    entrada: int = 0
    salida: int = 0
    cache_leidos: int = 0
    cache_guardados: int = 0

    def sumar(self, mensaje) -> None:
        uso = getattr(mensaje, "usage_metadata", None) or {}
        detalle = uso.get("input_token_details") or {}
        self.entrada += uso.get("input_tokens", 0) or 0
        self.salida += uso.get("output_tokens", 0) or 0
        self.cache_leidos += detalle.get("cache_read", 0) or 0
        self.cache_guardados += detalle.get("cache_creation", 0) or 0

    def a_dict(self) -> dict:
        return {
            "entrada": self.entrada,
            "salida": self.salida,
            "cache_leidos": self.cache_leidos,
            "cache_guardados": self.cache_guardados,
        }


def _es_humano(etiqueta) -> bool:
    return isinstance(etiqueta, str) and etiqueta.strip().lower() == "humano"


def _texto_de(mensaje) -> str:
    contenido = getattr(mensaje, "content", "")
    if isinstance(contenido, str):
        return contenido
    if isinstance(contenido, list):
        return "".join(
            b.get("text", "")
            for b in contenido
            if isinstance(b, dict) and b.get("type") == "text"
        )
    return ""


class AgenteF7:
    """El agente de F7 para la web de pruebas: una conversación por vez.

    `modelo`: un modelo de LangChain ya armado (las pruebas pasan uno falso).
    Si no se pasa, se arma con `config` (o con el .env) la primera vez.
    """

    def __init__(
        self,
        modelo=None,
        *,
        config=None,
        leer_hojas=None,
        ruta_prompt: Path | str | None = None,
    ) -> None:
        self.config = config
        self._modelo = modelo
        self.leer_hojas = leer_hojas
        self.ruta_prompt = Path(ruta_prompt) if ruta_prompt else RUTA_PROMPT
        self.sesion = SesionLocal()
        # La memoria de la época actual: [("human"|"ai", texto)], como la
        # guarda n8n (solo el lote y la salida segura, sin herramientas).
        self.memoria: list[tuple[str, str]] = []

    # -- Modelo ---------------------------------------------------------------

    @property
    def modelo(self):
        if self._modelo is None:
            from ..config import Config
            from ..modelos import crear_modelo

            if self.config is None:
                self.config = Config.desde_entorno()
            self._modelo = crear_modelo(
                proveedor=self.config.proveedor,
                api_key=self.config.api_key,
                modelo=self.config.modelo,
                max_tokens=self.config.max_tokens,
            )
        return self._modelo

    def cambiar_config(self, config) -> None:
        """Otro proveedor o modelo: la conversación y la memoria se conservan."""
        self.config = config
        self._modelo = None

    @property
    def nombre_modelo(self) -> str:
        return self.config.modelo if self.config is not None else "modelo-de-prueba"

    def _usar_cache(self) -> bool:
        if self.config is None:
            return True
        return bool(self.config.cache) and self.config.proveedor == "claude"

    # -- Conversación ---------------------------------------------------------

    def reiniciar(self) -> None:
        """Conversación nueva de cero: sesión, etiquetas, registros y memoria."""
        self.sesion = SesionLocal()
        self.memoria = []

    def mensajes_en_memoria(self) -> int:
        return len(self.memoria)

    def _memoria_para_modelo(self) -> list:
        ventana = self.memoria[-2 * INTERACCIONES_EN_MEMORIA:]
        while ventana and ventana[0][0] != "human":
            ventana = ventana[1:]
        mensajes = []
        for rol, texto in ventana:
            if rol == "human":
                mensajes.append(HumanMessage(texto))
            elif texto:
                # Un silencio queda en la memoria como texto vacío, pero la API
                # de Claude no acepta mensajes vacíos: no se manda.
                mensajes.append(AIMessage(texto))
        return mensajes

    def _sistema(self, prompt: str, bloques: dict) -> SystemMessage:
        fijo = "\n\n".join(bloques[k] for k in BLOQUES_FIJOS)
        if self._usar_cache() and prompt.startswith(fijo) and len(prompt) > len(fijo):
            return SystemMessage(
                content=[
                    {"type": "text", "text": fijo, "cache_control": {"type": "ephemeral"}},
                    {"type": "text", "text": prompt[len(fijo):]},
                ]
            )
        return SystemMessage(prompt)

    # -- El turno -------------------------------------------------------------

    def responder(self, texto: str, comando_borrar: bool | None = None) -> ResultadoTurno:
        """Un lote del cliente. Devuelve los globos que le llegarían y el detalle.

        `comando_borrar`: en el servidor, quien llama sabe si el lote es el comando «borrar»
        escrito (un audio que dice «borrar» no lo es) y lo pasa. Sin pasar, se mira el texto.
        """
        sesion = self.sesion
        message_id = sesion.nuevo_message_id()
        sesion.salientes.clear()
        detalle: dict = {"message_id": message_id, "lote": texto, "nota": None}

        def resultado(error: str | None = None) -> ResultadoTurno:
            if error:
                detalle["error"] = error
            else:
                self._la_pregunta_de_cierre_al_final()
                if detalle.get("catalogo_primero"):
                    self._poner_el_catalogo_primero(detalle["catalogo_primero"])
            return ResultadoTurno(
                list(sesion.salientes), detalle, error, self.mensajes_en_memoria()
            )

        # b. «borrar»: época nueva, sin «humano», memoria nueva.
        if es_comando_borrar(texto) if comando_borrar is None else comando_borrar:
            sesion.epoca = message_id
            sesion.etiquetas[:] = [e for e in sesion.etiquetas if not _es_humano(e)]
            self.memoria = []
            sesion.multimedia_registrada.clear()
            sesion.mandar("borrar", ACK_BORRAR)
            detalle["accion"] = "borrar"
            detalle["etiquetas"] = list(sesion.etiquetas)
            return resultado()

        # c. Con «humano», silencio total: ni memoria ni modelo.
        if any(_es_humano(e) for e in sesion.etiquetas):
            detalle["accion"] = "silencio_humano"
            detalle["etiquetas"] = list(sesion.etiquetas)
            detalle["nota"] = (
                "El bot está pausado (etiqueta «humano»): no contesta ni guarda nada. "
                "Escribí «borrar» o tocá «Borrar conversación» para reactivarlo."
            )
            return resultado()

        try:
            return self._turno(texto, message_id, detalle, resultado)
        except Exception as e:  # el error tiene que llegar a la pantalla
            return resultado(f"{type(e).__name__}: {e}")

    def _turno(self, lote, message_id, detalle, resultado) -> ResultadoTurno:
        sesion = self.sesion
        humanos_previos = [t for rol, t in self.memoria if rol == "human"]
        bloques = leer_bloques(self.ruta_prompt)  # el guion, leído del archivo en cada mensaje

        # 31/12 (Mateo): «Siempre que pregunten sobre diseños (…) catálogo, de una». Si el mensaje pide
        # los diseños, los colores o los modelos, el catálogo va primero y el turno sigue con lo demás:
        # `lote` es el mensaje entero y `texto`, lo que trae además. Sin ese pedido son lo mismo.
        mensaje_catalogo, link_catalogo = mensaje_del_catalogo(bloques), catalogo_del_guion(bloques)
        pide_catalogo, texto = catalogo.pedido(lote)
        tapizado_pendiente = self._tapizado_pendiente(lote, bloques, sesion)
        if pide_catalogo == "solo" and tapizado_pendiente:
            # «Que colores tienen las tipo tapizado?»: además falta la pregunta del paso 1 bis.
            pide_catalogo, texto = "con_mas", lote
        detalle["pide_catalogo"] = pide_catalogo
        if pide_catalogo == "con_mas":
            detalle["catalogo_primero"] = mensaje_catalogo
        # Lo que dijo el cliente en toda la charla, sin los pedidos del catálogo: «me podrías mandar los
        # modelos» no elige envío, ni «los diseños de las fundas a medida» deja el tipo tapizado.
        leidos = [catalogo.demas(t) for t in humanos_previos] + [texto]

        # d. Saludo fijo si es el primer mensaje del cliente en esta época.
        saludo = not humanos_previos
        if saludo:
            sesion.mandar("saludo", SALUDO_INICIAL)
        detalle["saludo"] = saludo

        # e. Modalidad: los últimos 30 mensajes del cliente ya con el lote.
        historial = leidos[-HISTORIAL_HUMANO:]
        # Ronda del 14/12 (A3), decisión de Mateo: qué mensajes del cliente contestan la pregunta de
        # envío o taller (lo anterior que dijo el agente fue esa pregunta). Esos se leen con más libertad.
        # 31/12: el mensaje del catálogo solo no pregunta nada: lo que se había preguntado antes sigue
        # esperando la respuesta.
        tras_pregunta, anterior = [], ""
        for rol, t in [*self.memoria, ("human", lote)]:
            if rol == "human":
                t = leidos[len(tras_pregunta)]
                # 29/12 (Mateo): las frases para quien insiste con el precio también preguntan la
                # modalidad. En ellas el orden de las opciones es otro que en la pregunta de siempre:
                # después de una de ellas, «la primera» o «la segunda» no se leen.
                insistio = fundas.es_insistencia(anterior)
                tras_pregunta.append(
                    (MARCA_PREGUNTA_MODALIDAD in _plano(anterior) or insistio)
                    and not (insistio and fundas.contesta_con_un_ordinal(t)))
            elif not catalogo.es_solo_el_mensaje(t, mensaje_catalogo):
                anterior = t
        ordinal_tras_insistir = fundas.es_insistencia(anterior) and fundas.contesta_con_un_ordinal(texto)
        estado = preparar_estado(
            {"key": f"1:{sesion.conversation_id}:{sesion.epoca}", "texto": texto},
            len(humanos_previos),
            list(sesion.multimedia_registrada),
            historial,
            tras_pregunta[-HISTORIAL_HUMANO:],
        )
        modalidad = estado["modalidad_confirmada"]
        # La modalidad que en un turno anterior leyó el modelo (ver más abajo) sigue valiendo mientras
        # el cliente no vuelva a nombrar el envío o el taller.
        leida = sesion.registro("turno").get("modalidad_leida") or {}
        # Con cuál venía la charla antes de este mensaje (ver `cambio_la_modalidad`).
        previa = leida.get("valor") if leida.get("epoca") == sesion.epoca else None
        if humanos_previos:
            previa = resolver_modalidad(leidos[:-1][-HISTORIAL_HUMANO:], leidos[-2],
                                        tras_pregunta[:-1][-HISTORIAL_HUMANO:]) or previa
        if modalidad == "sin_confirmar" and leida.get("epoca") == sesion.epoca:
            # 29/12: también se puede cambiar esa («no puedo ir, me las mandas por envio?»).
            otra = cambio_de_idea(texto, leida.get("valor"))
            if otra:
                leida = {"valor": otra, "epoca": sesion.epoca, "n": len(humanos_previos) + 1}
                sesion.registro("turno")["modalidad_leida"] = leida
        if modalidad != "sin_confirmar" or leida.get("epoca") != sesion.epoca or any(
                nombra_la_modalidad(t) for t in leidos[leida.get("n") or 0:]):
            sesion.registro("turno").pop("modalidad_leida", None)
        elif leida.get("valor") in ("caba", "envio"):
            modalidad = estado["modalidad_confirmada"] = leida["valor"]
        responde_modalidad = bool(tras_pregunta[-1]) and modalidad == "sin_confirmar" and puede_ser_eleccion(texto)
        # Re-prueba del 15/12 (VE2): «hola fundas para clio mio, las coloco ahi». Lo dijo antes de que
        # se lo pregunten. Vale si la lectura libre del código y la del modelo coinciden.
        modalidad_libre = None
        if (modalidad == "sin_confirmar" and not responde_modalidad and puede_ser_eleccion(texto)
                and not ordinal_tras_insistir):
            modalidad_libre = modalidad_dicha_con_libertad(texto)
            responde_modalidad = modalidad_libre in ("caba", "envio")
        estado["responde_modalidad"] = responde_modalidad
        detalle["modalidad"] = modalidad
        # 30/12: «sabes que mejor las coloco ahi»: había elegido envío y ahora elige el taller, o al revés.
        cambio_la_modalidad = detalle["cambio_la_modalidad"] = (
            previa in ("caba", "envio") and modalidad in ("caba", "envio") and modalidad != previa)
        # 29/12 (Mateo): el recorrido de fundas (ver fundas.py). El último paso que se le mostró al
        # cliente y el pedido de precio que quedó esperando su respuesta.
        recorrido = fundas.estado_de(sesion)
        paso_fundas = detalle["paso_de_fundas_previo"] = recorrido.get("paso")
        # Con envío y un vehículo que no figura en tipo tapizado se le mostraron solo las fundas a
        # medida. De ahí en adelante no se le ofrece el tipo tapizado: «las fundas» son esas.
        solo_a_medida = paso_fundas in (fundas.PASO_SOLO, fundas.PASO_DISENOS) and modalidad == "envio"
        # Si después de eso prefiere el taller, ahí van las dos opciones, que todavía no vio.
        faltan_las_dos = fundas.faltan_las_dos(paso_fundas, modalidad) and not fundas.vio_el_comparativo(sesion)
        if faltan_las_dos:
            paso_fundas = None

        # f. Prompt del turno.
        estado["va_el_catalogo"] = bool(pide_catalogo)
        # Corrección del 20/11 (campaña de pruebas): si el cliente nombra tapizar o
        # tapizado y el paso 1 bis todavía no se hizo, el prompt del turno lo avisa.
        estado["pregunta_tapizado_pendiente"] = tapizado_pendiente
        detalle["pregunta_tapizado_pendiente"] = estado["pregunta_tapizado_pendiente"]
        # Campaña de multimedia del 21/11: el pedido de material que quedó sin atender por esa pregunta.
        estado["material_pendiente"] = self._material_pendiente(bloques)
        # Qué pidió el cliente (fotos, video, un reenvío) lo decide el código mirando su mensaje,
        # no el modelo.
        pedido = pedido_de_material(texto, [t for rol, t in self.memoria if rol == "human"])
        detalle["pedido_de_material"] = pedido
        estado["reenvio_pedido"] = pedido["reenvio"]
        # Cambio de guion del 21/11 (Mateo): «fundas» sin más son fundas a medida. El comparativo y
        # «cuál de las dos opciones» van solo si el cliente nombró tapizado o preguntó por otras opciones.
        del_cliente = humanos_previos + [lote]
        # También si el agente ya nombró el tipo tapizado: el cliente puede referirse a eso («esa también»).
        # 29/12: y si ya vio el video comparativo (las dos opciones del recorrido de fundas).
        comparacion_permitida = not solo_a_medida and (
            interesa_comparar(del_cliente) or fundas.vio_el_comparativo(sesion)
            or any(rol == "ai" and "tapizado" in t.lower() for rol, t in self.memoria))
        estado["fundas_son_a_medida"] = not comparacion_permitida and nombra_fundas(del_cliente)
        detalle["comparacion_permitida"] = comparacion_permitida
        # Conversación 14 de Chatwoot (24/11).
        dicho = [_plano(t) for rol, t in self.memoria
                 if rol == "ai" and not catalogo.es_solo_el_mensaje(t, mensaje_catalogo)]
        # - El tipo tapizado que el agente ya ofreció y el cliente elige («fundas tipo tapizado», «la
        #   segunda», «las completas») no lleva la pregunta de retapizar.
        ofrecido = any("tipo tapizado" in d for d in dicho) or any(
            r.get("asset_id") in (VIDEO_COMPARATIVO, VIDEO_TIPO_TAPIZADO) and r.get("aceptado")
            for r in sesion.multimedia_registrada)
        las_dos = self._las_dos_recien_ofrecidas(sesion, dicho) and not tras_pregunta[-1] and not solo_a_medida
        elegido = ofrecido and elige_tipo_tapizado(texto, las_dos)
        # Ronda del 14/12 (B3), decisión de Mateo: «la primera» de las dos fundas es fundas a medida.
        estado["fundas_a_medida_elegidas"] = detalle["fundas_a_medida_elegidas"] = (
            not elegido and elige_fundas_a_medida(texto, las_dos))
        estado["tipo_tapizado_elegido"] = detalle["tipo_tapizado_elegido"] = elegido
        if elegido:
            estado["pregunta_tapizado_pendiente"] = detalle["pregunta_tapizado_pendiente"] = False
            estado["fundas_son_a_medida"] = False
        del_paso_1bis = frases_paso_1bis(bloques)
        pregunta_1bis = del_paso_1bis[0] if del_paso_1bis else None
        ya_la_hizo = bool(pregunta_1bis) and any(_plano(pregunta_1bis)[:40] in d for d in dicho)
        # La pregunta de retapizar corresponde una sola vez, a quien nombró tapizar o tapizado.
        corresponde_retapizar = not ya_la_hizo and not elegido and any(nombra_tapizado(t) for t in del_cliente)
        # Campaña del 6/12 (C02), decisión de Mateo del 8/12: pidió fundas tipo tapizado y a la pregunta
        # de retapizar contestó que quiere fundas. Son las tipo tapizado: su video y su precio.
        fundas_tt = self._fundas_tipo_tapizado(lote, bloques)
        # Re-prueba del 15/12 (B2): eligió tipo tapizado («la segunda») y, al elegir el taller, el
        # modelo cotizó también las fundas a medida. La elección sigue valiendo hasta que nombre las
        # fundas a medida, las otras o pida comparar.
        eleccion = sesion.registro("turno").get("tipo_tapizado_elegido") or {}
        if elegido:
            sesion.registro("turno")["tipo_tapizado_elegido"] = {
                "epoca": sesion.epoca, "n": len(humanos_previos) + 1}
        elif eleccion.get("epoca") != sesion.epoca or estado["fundas_a_medida_elegidas"] or any(
                _deja_el_tipo_tapizado(t) for t in leidos[eleccion.get("n") or 0:]):
            sesion.registro("turno").pop("tipo_tapizado_elegido", None)
        else:
            fundas_tt = True
        if solo_a_medida:
            fundas_tt = False
        estado["fundas_tipo_tapizado"] = detalle["fundas_tipo_tapizado"] = fundas_tt
        if fundas_tt:
            estado["fundas_son_a_medida"] = False
        # - La lista de productos: la pregunta del paso 1 y la lista van una sola vez cada una.
        del_paso_1 = frases_paso_1(bloques)
        pregunta_1 = del_paso_1[0] if del_paso_1 else None
        lista = del_paso_1[1] if len(del_paso_1) > 1 else None
        ya_preguntada = bool(pregunta_1) and any(_plano(pregunta_1) in d for d in dicho)
        ya_enviada = bool(lista) and any(_plano(lista) in d for d in dicho)
        # 25/12 (Mateo): «Hola! 👋 Quiero información ¿Puedo chatear con alguien?» es el mensaje con que
        # llegan desde los anuncios. No pide una persona: quiere información.
        informacion = pide_informacion(texto, primer_mensaje=not humanos_previos)
        estado["pide_informacion"] = detalle["pide_informacion"] = informacion
        pedido_actual = sin_chatear_con_alguien(texto) if informacion else texto
        de_la_lista = None
        if lista and not nombra_producto(del_cliente):
            respondiendo = bool(pregunta_1) and bool(dicho) and _plano(pregunta_1) in dicho[-1]
            if ya_enviada:
                de_la_lista = "ya_enviada"
            elif pide_ver_productos(pedido_actual, respondiendo_la_pregunta=respondiendo):
                de_la_lista = "listar"
            elif ya_preguntada:
                de_la_lista = "ya_preguntada"
        if (de_la_lista is None and pregunta_1 and not ya_preguntada and not nombra_producto(del_cliente)
                and clasificar_fase(pedido_actual) == "cotizacion"):
            # Pide precio sin haber nombrado ningún producto: toca la pregunta del paso 1.
            de_la_lista = "preguntar"
        estado["lista_de_productos"] = detalle["lista_de_productos"] = de_la_lista
        cotizados = precios.productos_cotizados(sesion)
        # 29/12 (Mateo): si pide el precio de las fundas sin haber elegido envío o taller, se le pide
        # la modalidad con la frase que toca, las veces que haga falta. No se cotiza ni pasa a Candela.
        ya_cotizo_fundas = any(producto in ("fundas", "tipo tapizado") for producto, _, _ in cotizados)
        pregunto_modalidad = any(
            rol == "ai" and (MARCA_PREGUNTA_MODALIDAD in _plano(t) or fundas.es_insistencia(t))
            for rol, t in self.memoria)
        interes_fundas = fundas.interes_en_fundas(del_cliente)
        # Ronda corta del 29/12: a la pregunta de envío o taller contestó «me da igual» y quedó sin
        # respuesta. Con las fundas va la frase que toca; con otro producto, la pregunta otra vez.
        no_se_decide = (modalidad == "sin_confirmar" and fundas.no_se_decide(texto)
                        and (MARCA_PREGUNTA_MODALIDAD in _plano(anterior) or fundas.es_insistencia(anterior)))
        insistencia = (
            fundas.frase_de_insistencia(self.memoria)
            if (modalidad == "sin_confirmar" and pregunto_modalidad and interes_fundas
                and (no_se_decide or fundas.pide_el_precio(texto))) else None)
        estado["fundas_insiste"] = insistencia
        if insistencia:
            detalle["insistencia_por_la_modalidad"] = insistencia
        # Para los avisos del turno: en qué punto del recorrido de fundas está el cliente.
        estado["paso_de_fundas"] = None if ya_cotizo_fundas else paso_fundas
        # El que pidió tipo tapizado por su nombre sigue por el paso 1 bis: a ese no se le avisa.
        estado["fundas_sin_mostrar"] = (
            interes_fundas and not ya_cotizo_fundas and not paso_fundas and not fundas_tt and not elegido
            and not estado["pregunta_tapizado_pendiente"] and not fundas.vio_el_comparativo(sesion))
        if len(cotizados) > 1 and _RX_LOS_DOS.search(_plano(texto)):
            estado["ya_cotizados"] = detalle["ya_cotizados"] = "; ".join(
                " ".join(str(d) for d in c if d) for c in cotizados)
        armado = ensamblar_prompt(
            estado, bloques, fecha_buenos_aires(), leer_metadatos_catalogo()
        )
        detalle["fase"] = armado["fase_detectada"]
        detalle["prompt_version"] = armado["prompt_version"]
        detalle["bloques_usados"] = armado["bloques_usados"]

        # g. Modelo + herramientas, de a una llamada y en orden.
        contexto = ContextoTurno(
            sesion=sesion, ultimo_message_id=message_id, modalidad_confirmada=modalidad,
            # Si el cliente no pidió fotos ni videos, lo ya mandado no se reenvía. Pedir un reenvío
            # sin decir «video» («me lo pasás de nuevo?») también es pedirlo.
            pidio_multimedia=armado["fase_detectada"] == "multimedia" or pedido["reenvio"],
            pidio_fotos=pedido["fotos"], pidio_video=pedido["video"], sin_video=pedido["sin_video"],
            # Re-prueba del 21/11: nombrar un video («se ve en algún video?») no es pedir que se lo
            # manden otra vez. Lo que ya tiene se repite solo si lo pide o si el modelo lo marca.
            reenvio_solo_marcado=not (pedido["reenvio"] or pedido["pide_envio"]),
            texto_cliente=texto,
            # 17/12 (V4): «tenés fundas completas en cuero?» pregunta por la otra funda. Si el modelo
            # manda el video comparativo, sale.
            comparacion_permitida=(comparacion_permitida or nombra_funda_completa(texto)) and not solo_a_medida,
            # Campaña del 6/12 (C05 y C07): la cotización nombra el vehículo como lo nombró el cliente.
            textos_cliente=tuple(del_cliente),
            fundas_tipo_tapizado=fundas_tt,
            acepta_modalidad_del_modelo=responde_modalidad,
            modalidad_que_debe_coincidir=modalidad_libre,
            no_pidio_persona=bool(informacion),
            # 29/12 (Mateo): el recorrido de fundas. buscar_precio muestra las opciones antes de
            # cotizar y el video de fundas que el cliente no pidió no sale (ver fundas.py).
            recorrido_de_fundas=True,
            pidio_material=(armado["fase_detectada"] == "multimedia" or bool(estado["material_pendiente"])
                            or any(pedido[k] for k in ("fotos", "video", "reenvio", "pide_envio"))),
            insistencia=insistencia,
            # Prueba del 29/12: «hola cuanto salen las fundas para un etios» pasó a Candela sin motivo.
            solo_pide_precio_de_fundas=bool(
                estado["fundas_sin_mostrar"] and modalidad not in ("caba", "envio")
                and fundas.solo_pide_el_precio(texto)),
            no_quiere_material=pedido["sin_video"] or any(
                _RX_NO_QUIERE_MATERIAL.search(_plano(t)) for t in del_cliente),
            # Pidió el video de «tipo tapizado» y recibió la pregunta del paso 1 bis: sale ese.
            producto_pendiente=(
                "tipo tapizado"
                if "tipo tapizado" in _plano(estado["material_pendiente"] or "") else None
            ),
        )
        # 31/12 (Mateo): solo pide los diseños, los colores o los modelos: el catálogo, de una. En el
        # paso de elegir el diseño y el color va con su pregunta («Hay alguna de estas opciones…»).
        elige_el_diseno = (paso_fundas in (fundas.PASO_SOLO, fundas.PASO_DISENOS) and not ya_cotizo_fundas
                           and isinstance(recorrido.get("pedido"), dict) and modalidad in ("caba", "envio"))
        if pide_catalogo == "solo":
            if elige_el_diseno:
                return self._mostrar_los_disenos(lote, mensaje_catalogo, recorrido["pedido"], detalle, resultado)
            sesion.mandar("texto", mensaje_catalogo)
            # Lo último que se le dijo es esto: la pregunta de antes puede volver a salir.
            sesion.registro("turno")["ultimo"] = {
                "texto": _plano(mensaje_catalogo), "epoca": sesion.epoca, "t": time.time()}
            self.memoria.append(("human", lote))
            self.memoria.append(("ai", mensaje_catalogo))
            return resultado()
        # Y si el link no se le abre, ya no hay fotos para mandarle: sigue Candela.
        if (catalogo.no_se_abre(lote)
                and link_catalogo in next((t for rol, t in reversed(self.memoria) if rol == "ai"), "")):
            detalle["derivacion_por_el_catalogo"] = {
                "motivo": MOTIVO_DERIVACION_CONTROL,
                "resultado": derivacion.ejecutar(MOTIVO_DERIVACION_CONTROL, contexto)}
            self.memoria.append(("human", lote))
            self.memoria.append(("ai", ""))
            return resultado()
        # Decisión de Mateo del 1/12 (promo de diciembre): la respuesta a la pregunta con que cierra la
        # cotización la resuelve el código, sin el modelo. Elegir cómo pagar o encargar pasa a Candela;
        # querer visitar el taller trae la dirección, el horario y el link del guion.
        cotizacion = precios.ultima_cotizacion_aceptada(sesion)
        respuesta = promo.respuesta_a_la_pregunta(texto, cotizacion)
        # Campaña del 6/12 (C03), decisión de Mateo del 8/12: con las dos fundas cotizadas, «me gustan
        # más las completas» elige el tipo tapizado y el agente sigue con la pregunta de la cotización.
        if respuesta is None and elegido and promo.eligio_lo_cotizado(texto, cotizacion, "tipo tapizado"):
            respuesta = "repreguntar"
        # Re-prueba del 15/12 (VB3): lo mismo con las fundas a medida. Ya las tenía cotizadas, pidió
        # comparar y contestó «me quedo con las primeras»: quedaba sin respuesta.
        if (respuesta is None and estado["fundas_a_medida_elegidas"]
                and promo.eligio_lo_cotizado(texto, cotizacion, "fundas")):
            respuesta = "repreguntar"
        if respuesta:
            return self._responder_a_la_promo(respuesta, lote, contexto, bloques, detalle, resultado, cotizacion)
        # 24/12 (Mateo, conversación 10): «Y el envío?» después de la cotización pregunta si el envío
        # tiene algún cargo. Pasaba a Candela sin respuesta; lo contesta el código, sin el modelo.
        del_envio = envio.respuesta_al_costo(texto, cotizados, contexto.modalidad_confirmada)
        if del_envio:
            detalle["respuesta_al_costo_de_envio"] = del_envio
            for parte in partir_respuesta_f7(del_envio):
                self.sesion.mandar("texto", parte)
            self.memoria.append(("human", lote))
            self.memoria.append(("ai", del_envio))
            return resultado()
        # 25/12 (Mateo): «Hola! 👋 Quiero información ¿Puedo chatear con alguien?» pasaba a Candela. Si
        # el mensaje no trae nada más y todavía no nombró un producto, va la pregunta del paso 1 (el
        # saludo ya salió arriba), sin el modelo. Si esa pregunta ya se hizo, la lista de productos.
        if informacion == "sola" and not nombra_producto(del_cliente):
            del_paso = pregunta_1 if pregunta_1 and not ya_preguntada else lista if lista and not ya_enviada else None
            if del_paso:
                detalle["respuesta_al_pedido_de_informacion"] = del_paso
                for parte in partir_respuesta_f7(del_paso):
                    self.sesion.mandar("texto", parte)
                self.memoria.append(("human", lote))
                self.memoria.append(("ai", del_paso))
                return resultado()
        # Ronda del 14/12 (B1, B2, B3), decisión de Mateo: a la pregunta de retapizar el cliente
        # preguntó la diferencia, dudó o dijo «fundas» sin decir cuáles. Va siempre el video comparativo
        # y «Cual de las dos opciones se adapta mas a lo que estas buscando?», sin el modelo.
        if (pregunta_1bis and not fundas_tt and dicho and _plano(pregunta_1bis)[:40] in dicho[-1]
                and responde_sin_elegir_funda(texto)
                and not any(r.get("asset_id") == VIDEO_COMPARATIVO and r.get("aceptado")
                            for r in sesion.multimedia_registrada)):
            comparado = self._comparar_las_fundas(lote, contexto, bloques, detalle, resultado)
            if comparado is not None:
                return comparado

        # 29/12 (Mateo): el recorrido de fundas. Lo que contesta una de sus preguntas lo resuelve el
        # código, sin el modelo.
        # - Insiste con el precio sin elegir envío o taller, o no se decide: la frase que toca, y nada más.
        if insistencia and (no_se_decide or fundas.solo_pide_el_precio(texto)):
            self.sesion.mandar("texto", insistencia)
            self.memoria.append(("human", lote))
            self.memoria.append(("ai", insistencia))
            return resultado()
        # - Las fundas y el vehículo, nada más: la pregunta de envío o taller.
        lector = self.leer_hojas or planilla.lector_de_un_turno()
        if (estado["fundas_sin_mostrar"] and modalidad == "sin_confirmar" and not responde_modalidad
                and not pregunto_modalidad and not estado["material_pendiente"]
                and self._solo_nombra_el_vehiculo(texto, lector)):
            detalle["pregunta_de_modalidad_sin_el_modelo"] = True
            for parte in partir_respuesta_f7(precios.PREGUNTA_MODALIDAD):
                self.sesion.mandar("texto", parte)
            self.memoria.append(("human", lote))
            self.memoria.append(("ai", precios.PREGUNTA_MODALIDAD))
            return resultado()
        # - Ya vio las opciones y elige: se cotiza el pedido que había quedado esperando.
        directo = None
        guardado = recorrido.get("pedido")
        if isinstance(guardado, dict) and not ya_cotizo_fundas and modalidad in ("caba", "envio"):
            eleccion = None
            if faltan_las_dos and fundas.sin_otra_pregunta(texto):
                # «Mejor voy al taller»: el pedido que había quedado esperando le muestra las dos.
                directo = fundas.pedido_para(guardado, "fundas")
            elif paso_fundas == fundas.PASO_DOS:
                eleccion = fundas.eleccion_de_las_dos(texto, recorrido.get("elegida"))
                if eleccion is None and cambio_la_modalidad and fundas.solo_cambia_la_modalidad(texto):
                    # 30/12: cambió entre envío y taller sin decir cuál de las dos quiere, y quedaba sin
                    # respuesta. Las opciones ya las vio: va otra vez la pregunta.
                    if not fundas.sin_medidas_para_enviar(guardado, contexto, lector):
                        detalle["repite_cual_de_las_dos"] = True
                        self.sesion.mandar("texto", fundas.PREGUNTA_DOS_OPCIONES)
                        self.memoria.append(("human", lote))
                        self.memoria.append(("ai", fundas.PREGUNTA_DOS_OPCIONES))
                        return resultado()
                    # Pasó al envío y no hay medidas de tipo tapizado: se le muestran solo las fundas a medida.
                    directo = fundas.pedido_para(guardado, "tipo tapizado")
            elif paso_fundas == fundas.PASO_ANIO:
                # Con envío se le había preguntado el año. En el taller van las dos opciones igual.
                if cambio_la_modalidad and fundas.solo_cambia_la_modalidad(texto):
                    directo = fundas.pedido_para(guardado, "fundas")
            elif paso_fundas == fundas.PASO_SOLO:
                quiere = fundas.respuesta_diseno_o_valor(lote)
                if quiere == "diseno":
                    return self._mostrar_los_disenos(lote, mensaje_catalogo, guardado, detalle, resultado)
                eleccion = "fundas" if quiere == "valor" else None
            elif paso_fundas == fundas.PASO_DISENOS:
                recien = bool(dicho) and _plano(fundas.PREGUNTA_DISENOS) in dicho[-1]
                eleccion = "fundas" if fundas.eligio_un_diseno(texto, recien) else None
            if eleccion:
                directo = fundas.pedido_para(guardado, eleccion)
                detalle["cotizacion_del_recorrido"] = eleccion
                # Prueba del 29/12: si eligió tipo tapizado y no hay medidas, «las otras» son las fundas a medida.
                recorrido["elegida"] = eleccion

        pasos: list = []
        herramientas = crear_herramientas(contexto, pasos, leer_hojas=lector)
        por_nombre = {h.name: h for h in herramientas}
        uso = _Uso()
        detalle["tokens"] = uso.a_dict()
        llamadas_detalle: list[dict] = []
        detalle["herramientas"] = llamadas_detalle
        if directo is not None:
            raw = self._cotizar_lo_elegido(directo, contexto, pasos, por_nombre, llamadas_detalle)
        else:
            raw = self._correr_el_modelo(lote, armado, bloques, herramientas, por_nombre, pasos, uso, detalle,
                                         llamadas_detalle)
        detalle["salida_modelo"] = raw
        if self._cotizar_lo_agregado(texto, contexto, pasos, por_nombre, detalle, pedido):
            raw = ""  # «Sí, tenemos, te mandé info» no va después del precio
        if contexto.modalidad_confirmada != modalidad and contexto.modalidad_confirmada in ("caba", "envio"):
            # Ronda del 14/12 (A3): buscar_precio aceptó la modalidad que leyó el modelo. Queda anotada.
            sesion.registro("turno")["modalidad_leida"] = {
                "valor": contexto.modalidad_confirmada, "epoca": sesion.epoca, "n": len(humanos_previos) + 1}
            detalle["modalidad_leida_por_el_modelo"] = contexto.modalidad_confirmada

        # La memoria de n8n guarda el lote y la salida cruda apenas termina el
        # modelo; la reparación de abajo la cambia por la salida segura.
        self.memoria.append(("human", lote))
        self.memoria.append(("ai", raw))

        # h. Control de salida y, si lo pide, derivación automática.
        agente_n8n = {"output": raw, "intermediateSteps": pasos}
        salida = controlar_salida_comercial(agente_n8n, texto_cliente=texto)
        detalle["control"] = {
            "decision": salida.get("output"),
            "motivo": (salida.get("control_salida") or {}).get("motivo"),
            "requiere_derivacion": salida.get("requiere_derivacion"),
            "control_salida": salida.get("control_salida"),
        }
        detalle["derivacion_automatica"] = None
        if requiere_revision_comercial(salida):
            if contexto.segundos() > TOPE_DERIVACION_SEGUNDOS:
                raise ErrorDeTurno("Tiempo insuficiente para iniciar derivación")
            dato = derivacion.ejecutar(MOTIVO_DERIVACION_CONTROL, contexto)
            detalle["derivacion_automatica"] = {
                "motivo": MOTIVO_DERIVACION_CONTROL,
                "solicitud_id": contexto.solicitud_id(derivacion.herramienta.SUFIJO_SOLICITUD),
                "resultado": dato,
            }
        else:
            dato = salida
        final = salida_comercial_confirmada(dato, raw, texto_cliente=texto)
        # Corrección del 20/11 (campaña de pruebas): las frases fijas del guion salen como son
        # («colocarlo», no «retirarlo») y no se avisa «el video ya quedó enviado». Se corrige lo
        # que se manda y lo que queda en la memoria; `salida_modelo` conserva lo que escribió el modelo.
        # Re-prueba de multimedia del 21/11: una frase del guion copiada con tildes o signos de más
        # también sale como está escrita.
        # Decisión de Mateo del 21/11: no se le dice al cliente que no hay fotos.
        literales = frases_del_guion(bloques)
        # Si en este turno ya salió material («se envía el video y ya»), no se agrega el catálogo.
        salio_material = any(g.tipo == "multimedia" for g in sesion.salientes)
        url_catalogo = None if salio_material else link_catalogo
        # 31/12 (Mateo): el catálogo lo escribe el turno, con el mensaje exacto. Si lo escribió el modelo
        # (o quiso mandar fotos, que ya no hay), se saca de su texto y sale ese mensaje.
        lo_escribio = [True] if catalogo.esta_en(raw, mensaje_catalogo, link_catalogo) else []
        # Prueba de «romper el flujo» del 21/11: sin una cotización que lo respalde no se afirma que
        # hay un producto para un vehículo, y después de la pregunta de modalidad no va otra pregunta.
        cotizo = any((p.get("action") or {}).get("tool") == "buscar_precio"
                     and (p.get("observation") or {}).get("estado") in ("cotizado", "parcial") for p in pasos)

        def corregir(escrito: str) -> str:
            escrito = preguntas_despegadas(escrito)  # 29/12: «…renovar?Hacemos envios…»
            escrito = sin_negar_fotos(frases_tal_cual(corregir_frases(escrito), literales), url_catalogo)
            escrito, escribio = catalogo.sin_el_catalogo(
                escrito, mensaje_catalogo, link_catalogo, ya_sale=bool(pide_catalogo) or contexto.fotos_frenadas)
            if escribio:
                lo_escribio.append(True)
            # 24/12 (Mateo): la pregunta por el vehículo sale siempre con su frase.
            escrito = pregunta_del_modelo_tal_cual(escrito)
            # 31/12 (Mateo): el envío es gratis; nunca «está incluido en el precio».
            escrito = envio.envio_gratis_tal_cual(escrito)
            if not cotizo:
                escrito = sin_afirmar_disponibilidad(escrito)
            if not contexto.comparacion_permitida:
                escrito = sin_pregunta_de_comparacion(escrito)
            # Conversación 14 (24/11): la pregunta por el producto sale tal cual y una sola vez (después,
            # la lista de productos), y la de retapizar no sale cuando no corresponde.
            antes = escrito
            escrito = pregunta_de_productos_tal_cual(
                escrito, pregunta_1, lista, listar=de_la_lista == "listar",
                ya_preguntada=ya_preguntada, ya_enviada=ya_enviada)
            if ya_enviada and escrito != antes and "producto" not in sacadas:
                sacadas.append("producto")
            if not corresponde_retapizar:
                antes = escrito
                escrito = sin_pregunta_de_retapizar(escrito, pregunta_1bis)
                if escrito != antes and "retapizar" not in sacadas:
                    sacadas.append("retapizar")
            escrito = sin_jerga(una_sola_pregunta(escrito))
            # Prueba como cliente real del 29/12: las notas que el modelo escribe para sí no salen, y si
            # pregunta el vehículo y también envío o taller, queda la de envío o taller.
            escrito = sin_pregunta_del_vehiculo_de_mas(sin_notas_internas(escrito), _pregunto_otra_cosa(texto))
            if promo.vigente():
                escrito = sin_descuento_por_transferencia(escrito)  # D1 (14/12)
            return forzada or escrito

        sacadas: list[str] = []
        # Repetición de la conversación 14 (25/11): cuando el código sabe qué frase toca (pide precio
        # sin nombrar un producto, o pide que le muestren), sale esa frase escriba lo que escriba el modelo.
        forzada = None
        if not pasos and detalle["derivacion_automatica"] is None:
            forzada = pregunta_1 if de_la_lista == "preguntar" else lista if de_la_lista == "listar" else None
            # 17/12 (E1): «Precio / Partner / Hacen envíos» recibía solo la pregunta por el producto.
            if de_la_lista == "preguntar" and _RX_HACEN_ENVIOS.search(_plano(texto)):
                forzada = HACEMOS_ENVIOS + "\n\n" + pregunta_1

        # Conversación 14 (24/11): los filtros corren sobre lo que escribió el modelo. Lo que dejó
        # dicho una herramienta (la aclaración de precios, el texto del pase) sale como está.
        de_herramientas = [
            (obs or {}).get("continuacion_obligatoria")
            for obs in [*(p.get("observation") for p in pasos), dato] if isinstance(obs, dict)
        ]
        corregida = {
            campo: corregir_lo_del_modelo(final[campo], de_herramientas, corregir)
            for campo in ("output", "memoria_output")
            if isinstance(final.get(campo), str)
        }
        detalle["control"]["frases_corregidas"] = any(corregida[c] != final[c] for c in corregida)
        if sacadas:
            detalle["preguntas_sacadas"] = sacadas
        final = {**final, **corregida}
        if forzada and not (final.get("output") or "").strip():
            final = {**final, "output": forzada, "memoria_output": forzada}
        if (lo_escribio or contexto.fotos_frenadas) and not pide_catalogo:
            detalle["catalogo_primero"] = mensaje_catalogo
            detalle["catalogo_del_modelo"] = True
        detalle["control"]["final"] = {
            "output": final.get("output"),
            "motivo": (final.get("control_salida") or {}).get("motivo"),
            "origen": (final.get("control_salida") or {}).get("origen"),
            "bot_pausado": final.get("bot_pausado"),
        }

        # i. Memoria: la salida segura (más la nota de cotización) en vez de la cruda.
        segura = texto_para_memoria(final, raw)
        memoria = reparar_memoria_comercial(self.memoria[-1][1], raw, segura)
        self.memoria[-1] = ("ai", memoria["contenido"])
        final = verificar_memoria_comercial(final, memoria)
        detalle["memoria"] = {
            "estado": memoria["estado_memoria"],
            "guardado": memoria["contenido"],
        }

        # j. ¿«humano» antes de mandar? Si el turno pasó a Candela, no sale texto.
        salida_final = final.get("output") or ""
        if any(_es_humano(e) for e in sesion.etiquetas):
            if salida_final:
                detalle["texto_no_enviado_por_humano"] = salida_final
            detalle["nota"] = "El bot quedó pausado: la conversación pasó a Candela (etiqueta «humano»)."
            # Ronda del 14/12 (A1), decisión de Mateo: si además del motivo del pase el cliente preguntó
            # algo que el guion contesta, esa respuesta le llega antes del aviso del pase.
            antes_del_pase = self._responder_antes_del_pase(raw, texto, bloques, sesion, corregir)
            if antes_del_pase:
                detalle["respuesta_antes_del_pase"] = antes_del_pase
                self.memoria[-1] = ("ai", "\n\n".join([*antes_del_pase, self.memoria[-1][1]]).strip())
        else:
            self._material_antes_de_cotizar(contexto, pasos, detalle, raw)
            # Repetición de la conversación 14 (25/11): después de la lista de productos dijo «sí, por
            # favor» sin elegir y el modelo volvió a preguntar. Ahí se le muestran los cuatro.
            if (de_la_lista == "ya_enviada" and not pasos and detalle["derivacion_automatica"] is None
                    and pide_ver_productos(texto, respondiendo_la_pregunta=True)):
                todos = multimedia.ejecutar(
                    [{"producto": p, "contenido": "presentacion"} for p in LOS_CUATRO_PRODUCTOS], contexto)
                detalle["material_de_todos"] = {"estado": todos.get("estado")}
                if any(g.tipo == "multimedia" for g in sesion.salientes):
                    salida_final = ""
                    self.memoria[-1] = ("ai", "")
                    detalle.pop("preguntas_sacadas", None)
            # 29/12 (Mateo): pide el precio de las fundas sin haber elegido envío o taller y contestó
            # el modelo, porque además preguntó otra cosa. En lugar de la pregunta de modalidad va la
            # frase que toca; si el modelo no escribió ninguna de las dos, se agrega al final.
            if (insistencia and contexto.modalidad_confirmada not in ("caba", "envio")
                    and not contexto.paso_de_fundas
                    and not any(g.tipo in ("cotizacion", "derivacion") for g in sesion.salientes)):
                salida_final = con_la_insistencia(salida_final, insistencia)
                self.memoria[-1] = ("ai", con_la_insistencia(self.memoria[-1][1], insistencia))
            # El mismo mensaje no sale dos veces seguidas: el cliente escribió de a mensajes cortos y
            # recibió la pregunta de envío o taller dos veces en diez segundos.
            # Conversación 27 (30/11, decisión de Mateo): si el cliente preguntó algo («cuanto sale?»
            # antes de elegir envío o taller), la respuesta sale aunque repita la anterior.
            pregunto = "?" in texto or bool(_RX_PREGUNTA_DEL_CLIENTE.search(_plano(texto)))
            ultimo = sesion.registro("turno").get("ultimo") or {}
            llano = _plano(salida_final)
            # 17/12 (E3): «Tengo una hilux 2017 / Y una jeep renegade» después de la pregunta de envío o
            # taller quedaba en silencio. Si trae un dato nuevo, la pregunta se repite.
            previo = _plano(" ".join(humanos_previos))
            llano_cliente = _plano(texto)
            # 30/12: también si cambió entre envío y taller.
            dato_nuevo = (cambio_la_modalidad or any(a not in previo for a in _RX_ANIO.findall(llano_cliente))
                          or bool(_RX_DICE_EL_VEHICULO.search(llano_cliente))
                          or any(rx.search(llano_cliente) and not rx.search(previo)
                                 for rx in _RX_AGREGA_PRODUCTO.values()))
            if (llano and not pregunto and not dato_nuevo and not no_se_decide and not detalle.get("catalogo_primero")
                    and ultimo.get("texto") == llano and ultimo.get("epoca") == sesion.epoca
                    and time.time() - (ultimo.get("t") or 0) < REPETICION_SEGUNDOS
                    and not any(g.tipo != "saludo" for g in sesion.salientes)):
                detalle["repetido"] = True
                salida_final = ""
            elif llano:
                sesion.registro("turno")["ultimo"] = {"texto": llano, "epoca": sesion.epoca, "t": time.time()}
            # Conversación 14 (24/11): la dirección, el horario y el link van cada uno en su mensaje,
            # aunque el modelo los escriba en renglones seguidos.
            fijas = [frase for _, frase in frases_de_ubicacion_y_horario(bloques)]
            partes = self._sin_repetidas(partir_respuesta_f7(separar_frases(salida_final, fijas)), literales)
            # 29/12 (Mateo): la presentación de fundas («Cada funda se realiza a medida…») ya no va
            # antes de la pregunta de envío o taller, ni su video. Si el modelo la escribe por costumbre
            # y el cliente no preguntó nada, no sale. C02 (8/12): con las fundas tipo tapizado, tampoco.
            if not pregunto or fundas_tt:
                partes = [p for p in partes if not _es_parte_de_presentacion(p)]
            # El modelo quiso mandar el video de fundas que nadie pidió, y no salió: tampoco sale la
            # oración que lo anuncia o lo promete («Te mando un video para que veas cómo quedan»).
            if contexto.video_frenado and not any(g.tipo == "multimedia" for g in sesion.salientes):
                partes = [p for p in partes if not anuncia_material(p)]
            # 31/12 (Mateo): si el modelo pidió fotos, no salieron: tampoco sale la oración que las anuncia.
            if contexto.fotos_frenadas and not any(g.tipo == "multimedia" for g in sesion.salientes):
                partes = [p for p in partes if not anuncia_material(p)]
            # El recorrido de fundas muestra lo que buscar_precio dejó para este turno: las dos
            # opciones o solo las fundas a medida, con su video y su pregunta.
            paso_nuevo = contexto.paso_de_fundas
            if paso_nuevo and paso_nuevo["paso"] in fundas.TEXTOS_DEL_PASO:
                partes = self._mostrar_el_paso(paso_nuevo, partes, contexto, detalle, texto, bloques)
            elif paso_nuevo:
                # La pregunta del año sale como cualquier aclaración de precios. Queda anotado que se hizo.
                fundas.anotar(sesion, paso_nuevo["paso"], paso_nuevo["pedido"])
                detalle["paso_de_fundas"] = {"paso": paso_nuevo["paso"]}
            elif paso_fundas == fundas.PASO_SOLO and elige_el_diseno and detalle.get("catalogo_primero"):
                # El turno lo contestó el modelo (el cliente quiere elegir y además preguntó otra cosa):
                # en este paso va su respuesta, el catálogo y la pregunta.
                partes = self._pasar_el_catalogo(partes, detalle.pop("catalogo_primero"), recorrido.get("pedido"),
                                                 detalle, texto, bloques)
            for parte in partes:
                self._mandar_texto(sesion, parte)
            # El modelo quiso mandar el video de fundas que nadie pidió y no dijo nada más: va la pregunta
            # de envío o taller, que es el paso que sigue (17/12, P5: el cliente no queda sin respuesta).
            if (contexto.video_frenado and contexto.modalidad_confirmada not in ("caba", "envio")
                    and detalle["derivacion_automatica"] is None and not detalle.get("repetido")
                    and not any(g.tipo != "saludo" for g in sesion.salientes)):
                detalle["pregunta_de_modalidad_agregada"] = True
                for parte in partir_respuesta_f7(precios.PREGUNTA_MODALIDAD):
                    self._mandar_texto(sesion, parte)
                self.memoria[-1] = ("ai", precios.PREGUNTA_MODALIDAD)
            # Prueba del 21/11 (R20): el horario y la dirección tienen frase fija en el guion. Si el
            # cliente los preguntó y en este turno no salieron, van igual.
            for frase in self._frases_fijas_que_faltan(texto, bloques, sesion):
                for parte in partir_respuesta_f7(frase):
                    self._mandar_texto(sesion, parte)
                self.memoria[-1] = ("ai", (frase + "\n\n" + self.memoria[-1][1]).strip())
            # Corrección del 20/11 (campaña de pruebas): buscar_precio no repite una cotización que
            # ya mandó. Si por eso el turno iba a quedar en silencio, el cliente la pidió de nuevo:
            # se le vuelve a mandar.
            if not any(g.tipo != "saludo" for g in sesion.salientes) and precios.reenviar_repetida(contexto):
                detalle["cotizacion_reenviada"] = True
            # 31/12: si le contesta el catálogo que quiso pasar el modelo, no quedó sin respuesta.
            if (not any(g.tipo != "saludo" for g in sesion.salientes) and not detalle.get("repetido")
                    and not detalle.get("catalogo_del_modelo")
                    and (pregunto
                         # Conversación 14 (24/11): se sacó una pregunta repetida y no quedó nada para
                         # decirle: el cliente tampoco queda sin respuesta.
                         or detalle.get("preguntas_sacadas"))
                    and contexto.segundos() <= TOPE_DERIVACION_SEGUNDOS):
                # Prueba del 21/11 (R16): preguntó cuánto le quedaba con el descuento y no recibió nada.
                # Una pregunta no puede quedar sin ninguna respuesta: pasa a Candela.
                detalle["derivacion_por_silencio"] = {
                    "motivo": MOTIVO_DERIVACION_CONTROL,
                    "resultado": derivacion.ejecutar(MOTIVO_DERIVACION_CONTROL, contexto),
                }
            if not any(g.tipo != "saludo" for g in sesion.salientes) and not detalle.get("catalogo_primero"):
                detalle["nota"] = (
                    "El control de salida no dejó texto para mandar "
                    f"(motivo: {detalle['control']['final']['motivo']})."
                )
        return resultado()

    def _cotizar_lo_elegido(self, pedido: dict, contexto, pasos: list, por_nombre: dict, llamadas: list) -> str:
        """Cotiza, sin el modelo, las fundas que el cliente eligió en el recorrido (29/12).

        Es el mismo buscar_precio que usa el modelo. Lo que elige el cliente ya está decidido: no
        corren las reglas que cambian un producto por otro.
        """
        contexto.fundas_tipo_tapizado = False
        contexto.comparacion_permitida = True
        antes = len(pasos)
        por_nombre["buscar_precio"].invoke({
            "name": "buscar_precio", "id": "recorrido-de-fundas", "type": "tool_call", "args": {"pedido": pedido}})
        llamadas.append({"herramienta": "buscar_precio", "entrada": {"pedido": pedido},
                         "resultado": pasos[-1]["observation"] if len(pasos) > antes else None})
        return ""

    def _correr_el_modelo(self, texto, armado, bloques, herramientas, por_nombre, pasos, uso, detalle,
                          llamadas_detalle) -> str:
        """El modelo con sus herramientas, de a una llamada y en orden. Devuelve lo que escribió al final."""
        modelo = self.modelo.bind_tools(herramientas)
        mensajes = [
            self._sistema(armado["prompt_ensamblado"], bloques),
            *self._memoria_para_modelo(),
            HumanMessage(texto),
        ]
        respuesta = None
        for _ in range(VUELTAS_MAXIMAS):
            respuesta = self.modelo_invoke(modelo, mensajes)
            uso.sumar(respuesta)
            detalle["tokens"] = uso.a_dict()
            mensajes.append(respuesta)
            llamadas = getattr(respuesta, "tool_calls", None) or []
            if not llamadas:
                break
            for llamada in llamadas:
                herramienta = por_nombre.get(llamada.get("name"))
                antes = len(pasos)
                if herramienta is None:
                    contenido = json.dumps(
                        {"error": f"Herramienta desconocida: {llamada.get('name')}"},
                        ensure_ascii=False,
                    )
                    mensajes.append(ToolMessage(contenido, tool_call_id=llamada.get("id")))
                else:
                    mensajes.append(herramienta.invoke({**llamada, "type": "tool_call"}))
                llamadas_detalle.append(
                    {
                        "herramienta": llamada.get("name"),
                        "entrada": llamada.get("args"),
                        "resultado": pasos[-1]["observation"] if len(pasos) > antes else None,
                    }
                )
        else:
            raise ErrorDeTurno(
                f"El modelo siguió pidiendo herramientas después de {VUELTAS_MAXIMAS} vueltas."
            )

        return _texto_de(respuesta)

    def _cotizar_lo_agregado(self, texto, contexto, pasos: list, por_nombre: dict, detalle: dict, pedido: dict) -> bool:
        """Cotiza la alfombra o el cubrevolante que el cliente agregó, si el modelo no lo hizo.

        Prueba del 17/12 (D1): con las fundas cotizadas y el envío elegido, a «Tenes cubre volante / Y
        alfombras» le llegaron los videos sin el precio. Paso 5 del guion: con producto, modelo y
        modalidad se cotiza sin otra pregunta.
        """
        usadas = {(p.get("action") or {}).get("tool") for p in pasos}
        llano = _plano(texto)
        if (usadas & {"buscar_precio", "derivar_humano"} or contexto.modalidad_confirmada not in ("caba", "envio")
                or detalle.get("fase") == "multimedia" or any(pedido.get(k) for k in ("fotos", "video", "reenvio"))
                or _RX_NO_PIDE_PRECIO.search(llano)):
            return False
        cotizados = precios.productos_cotizados(self.sesion)
        ya = {c[0] for c in cotizados}
        nuevos = [p for p, rx in _RX_AGREGA_PRODUCTO.items() if rx.search(llano) and p not in ya]
        vehiculos = {(str(m).lower()): (m, a) for _, m, a in cotizados if m}
        if not nuevos or not cotizados or ("alfombra" in nuevos and len(vehiculos) != 1):
            return False
        consultas = []
        for producto in nuevos:
            consulta = {"producto": producto}
            if producto == "alfombra":
                modelo, anio = next(iter(vehiculos.values()))
                consulta["modelo"] = modelo
                if anio:
                    consulta["anio"] = anio
            consultas.append(consulta)
        por_nombre["buscar_precio"].invoke({
            "name": "buscar_precio", "id": "cotizar-lo-agregado", "type": "tool_call",
            "args": {"pedido": {"consultas": consultas, "modalidad": contexto.modalidad_confirmada,
                                "tipo_solicitud": "consulta", "metodo_pago": "transferencia"}}})
        detalle["cotizacion_de_lo_agregado"] = nuevos
        return True

    def _responder_a_la_promo(self, respuesta, lote, contexto, bloques, detalle, resultado,
                              cotizacion=None) -> ResultadoTurno:
        """Contesta la pregunta de la promo de diciembre sin el modelo (decisión de Mateo del 1/12)."""
        detalle["respuesta_a_la_promo"] = respuesta
        dicho = ""
        if respuesta == "pagar":
            detalle["derivacion_por_promo"] = {
                "motivo": "avance_compra", "resultado": derivacion.ejecutar("avance_compra", contexto)}
        elif respuesta == "repreguntar":
            # C03 (8/12): eligió una de las fundas ya cotizadas. Va la pregunta de su cotización.
            dicho = promo.pregunta_de(cotizacion)
            self.sesion.mandar("texto", dicho)
        elif respuesta == "dos_partes":
            dicho = promo.dos_partes(cotizacion)
            self.sesion.mandar("texto", dicho)
        else:
            frases = [frase for _, frase in frases_de_ubicacion_y_horario(bloques)]
            for frase in frases:
                for parte in partir_respuesta_f7(frase):
                    self.sesion.mandar("texto", parte)
            dicho = "\n\n".join(frases)
        self.memoria.append(("human", lote))
        self.memoria.append(("ai", dicho))
        return resultado()

    @staticmethod
    def _mandar_texto(sesion, parte: str) -> bool:
        """Manda un texto, salvo que en este turno ya haya salido uno igual.

        Ronda del 14/12 (D6), decisión de Mateo: «Hacemos envíos a todo el país…» salió dos veces
        seguidas, una con tildes y otra sin. El mismo mensaje no sale dos veces.
        """
        llano = _plano(parte)
        if llano and any(g.tipo != "multimedia" and _plano(g.texto) == llano for g in sesion.salientes):
            return False
        sesion.mandar("texto", parte)
        return True

    @staticmethod
    def _sin_repetidas(partes: list[str], literales) -> list[str]:
        """Las partes sin las que dicen lo mismo. De dos iguales queda la que está escrita como en el guion."""
        del_guion = {parte for frase in literales or () for parte in partir_respuesta_f7(frase)}
        salida: list[str] = []
        for parte in partes:
            llano = _plano(parte)
            igual = next((i for i, otra in enumerate(salida) if llano and _plano(otra) == llano), None)
            if igual is None:
                salida.append(parte)
            elif parte in del_guion and salida[igual] not in del_guion:
                salida[igual] = parte
        return salida

    def _responder_antes_del_pase(self, raw: str, texto: str, bloques: dict, sesion, corregir) -> list[str]:
        """Manda, antes del aviso del pase a Candela, lo que el cliente preguntó y el guion contesta.

        Son los párrafos del modelo que contestan algo (sin preguntas, importes ni promesas de
        contacto) y las frases fijas de dirección y horario si las preguntó. Devuelve lo que mandó.
        """
        if not ("?" in texto or _RX_PREGUNTA_DEL_CLIENTE.search(_plano(texto))):
            return []
        escritos = [corregir(p) for p in respuestas_antes_del_pase(raw)]
        escritos = [p for p in escritos if isinstance(p, str) and p.strip()]
        escritos += [f for f in self._frases_fijas_que_faltan(texto, bloques, sesion)
                     if not any(_plano(f) in _plano(p) for p in escritos)]
        fijas = [frase for _, frase in frases_de_ubicacion_y_horario(bloques)]
        del_pase = [g for g in sesion.salientes if g.tipo == "derivacion"]
        resto = [g for g in sesion.salientes if g.tipo != "derivacion"]
        sesion.salientes[:] = resto
        mandados = []
        for escrito in escritos:
            for parte in partir_respuesta_f7(separar_frases(escrito, fijas)):
                if self._mandar_texto(sesion, parte):
                    mandados.append(parte)
        sesion.salientes.extend(del_pase)
        return mandados

    def _comparar_las_fundas(self, lote, contexto, bloques, detalle, resultado) -> ResultadoTurno | None:
        """Manda el video comparativo y la pregunta de cuál de las dos fundas, sin el modelo.

        Devuelve None si el video no salió: ahí el turno sigue por el camino de siempre.
        """
        sesion = self.sesion
        contexto.comparacion_permitida = True
        contexto.pidio_multimedia = True
        dato = multimedia.ejecutar(
            [{"producto": "fundas", "contenido": "comparacion", "formato": "video"},
             {"producto": "tipo tapizado", "contenido": "comparacion", "formato": "video"}], contexto)
        if not any(g.tipo == "multimedia" and g.datos.get("asset_id") == VIDEO_COMPARATIVO for g in sesion.salientes):
            return None
        pregunta = next((f for f in frases_del_guion(bloques) if _plano(f).startswith("cual de las dos opciones")),
                        PREGUNTA_DE_COMPARACION)
        detalle["comparativo_automatico"] = {"estado": dato.get("estado") if isinstance(dato, dict) else None}
        sesion.mandar("texto", pregunta)
        self.memoria.append(("human", lote))
        self.memoria.append(("ai", pregunta))
        return resultado()

    def _frases_fijas_que_faltan(self, texto: str, bloques: dict, sesion) -> list[str]:
        """Las frases del guion de dirección y horario que el cliente preguntó y este turno no dijo."""
        plano = _plano(texto)
        pide = {"ubicacion": bool(_RX_PREGUNTA_UBICACION.search(plano)), "horario": bool(_RX_PREGUNTA_HORARIO.search(plano))}
        dicho = " ".join(_plano(g.texto) for g in sesion.salientes)
        ya = {"ubicacion": "olivera" in dicho, "horario": "9 a 18" in dicho}
        return [frase for tipo, frase in frases_de_ubicacion_y_horario(bloques) if pide[tipo] and not ya[tipo]]

    def _fundas_tipo_tapizado(self, texto: str, bloques: dict) -> bool:
        """¿Pidió fundas tipo tapizado y a la pregunta del paso 1 bis contestó que quiere fundas?

        Campaña del 6/12 (C02), decisión de Mateo del 8/12: esas fundas son las tipo tapizado que
        pidió. Deja de valer si después nombra las fundas a medida o pide comparar las dos.
        """
        frases = frases_paso_1bis(bloques)
        marca = _plano(frases[0])[:40] if frases else ""
        if not marca:
            return False
        charla = [*self.memoria, ("human", texto)]
        donde = next((i for i, (rol, t) in enumerate(charla) if rol == "ai" and marca in _plano(t)), None)
        if donde is None:
            return False
        antes = [t for rol, t in charla[:donde] if rol == "human"]
        # 31/12: preguntar por los colores en el medio no contesta esa pregunta.
        despues = [t for rol, t in charla[donde + 1:] if rol == "human" and catalogo.pedido(t).tipo != "solo"]
        return (bool(despues) and any(nombra_tipo_tapizado(t) for t in antes)
                and contesta_que_son_fundas(despues[0])
                and not any(vuelve_a_las_fundas_a_medida(t) for t in despues))

    def _material_pendiente(self, bloques: dict) -> str | None:
        """El pedido de fotos o video que quedó sin atender porque se hizo la pregunta del paso 1 bis.

        Campaña de multimedia del 21/11: el cliente pidió el video de tipo tapizado, recibió la
        pregunta de retapizar y, al contestarla, el pedido se perdió.
        """
        if len(self.memoria) < 2 or self.memoria[-1][0] != "ai" or self.memoria[-2][0] != "human":
            return None
        frases = frases_paso_1bis(bloques)
        if not frases or _plano(frases[0])[:40] not in _plano(self.memoria[-1][1]):
            return None
        anterior = self.memoria[-2][1]
        # 31/12: si lo que pidió ver eran los diseños o los colores, ya recibió el catálogo.
        return anterior if clasificar_fase(catalogo.demas(anterior)) == "multimedia" else None

    def _material_antes_de_cotizar(self, contexto, pasos: list, detalle: dict, raw: str) -> None:
        """Manda el material del producto antes de su primera cotización, si el modelo no lo hizo.

        Campaña de multimedia del 21/11: con tipo tapizado, alfombras y cubrevolante el agente
        cotizaba sin mostrar nada. No se manda si el cliente ya vio material de ese producto, si
        dijo que no lo quiere o si el modelo ya usó enviar_multimedia en este turno.
        """
        sesion = contexto.sesion
        if not any(g.tipo == "cotizacion" for g in sesion.salientes):
            return
        if any((p.get("action") or {}).get("tool") == "enviar_multimedia" for p in pasos):
            return
        if any(_RX_NO_QUIERE_MATERIAL.search(_plano(t)) for rol, t in self.memoria if rol == "human"):
            return
        cotizados = {
            item.get("producto")
            for p in pasos if (p.get("action") or {}).get("tool") == "buscar_precio"
            for item in ((p.get("observation") or {}).get("items") or [])
            if isinstance(item, dict) and item.get("estado") == "cotizado"
        }
        vistos = {r.get("asset_id") for r in sesion.multimedia_registrada if r.get("aceptado")}
        faltan = [p for p in PRODUCTOS_QUE_SE_MUESTRAN_AL_COTIZAR
                  if p in cotizados and not (multimedia.piezas_de_producto(p) & vistos)]
        # 29/12 (Mateo): las fundas a medida ya no se presentan acá. Su video lo muestra el recorrido
        # de fundas antes de cotizar (ver fundas.py), y después del video comparativo no va otro.
        if not faltan:
            return
        antes = len(sesion.salientes)
        dato = multimedia.ejecutar([{"producto": p, "contenido": "presentacion"} for p in faltan], contexto)
        nuevos = sesion.salientes[antes:]
        del sesion.salientes[antes:]
        donde = next(i for i, g in enumerate(sesion.salientes) if g.tipo == "cotizacion")
        sesion.salientes[donde:donde] = nuevos
        detalle["material_automatico"] = {"productos": faltan, "estado": dato.get("estado")}

    def _las_dos_recien_ofrecidas(self, sesion, dicho: list[str]) -> bool:
        """¿Lo último que se le ofreció al cliente fueron las dos fundas? Ahí «la segunda» es tipo tapizado.

        Vale si el último material mandado incluye el video comparativo, o si lo último que dijo el
        agente nombra las dos (la lista de productos, la pregunta de cuál de las dos).
        """
        filas = [r for r in sesion.multimedia_registrada if r.get("aceptado")]
        if filas:
            ultimo = max(r.get("lote") or 0 for r in filas)
            return any(r.get("asset_id") == VIDEO_COMPARATIVO and (r.get("lote") or 0) == ultimo for r in filas)
        return bool(dicho) and "tipo tapizado" in dicho[-1] and "fundas a medida" in dicho[-1]

    @staticmethod
    def _solo_nombra_el_vehiculo(texto: str, lector) -> bool:
        try:
            return fundas.solo_nombra_el_vehiculo(texto, lector)
        except Exception:  # sin la planilla no se sabe si es un vehículo de la lista: contesta el modelo
            return False

    def _tapizado_pendiente(self, texto: str, bloques: dict, sesion=None) -> bool:
        """¿El lote nombra tapizar o tapizado y todavía no se hizo ninguna frase del paso 1 bis?

        Mira solo el lote de este turno: si el agente ya preguntó (o ya pasó a la
        pregunta del taller o a ofrecer fundas), el paso está resuelto.
        """
        if not nombra_tapizado(texto):
            return False
        # Re-prueba del 21/11: si ya vio el video comparativo, «tipo tapizado» es una de las dos fundas.
        if sesion is not None and any(
            r.get("asset_id") == VIDEO_COMPARATIVO and r.get("aceptado") for r in sesion.multimedia_registrada
        ):
            return False
        marcas = [_plano(f)[:40] for f in frases_paso_1bis(bloques)]
        if not marcas:
            return False
        dicho = [_plano(t) for rol, t in self.memoria if rol == "ai"]
        return not any(marca and marca in d for marca in marcas for d in dicho)

    def _mostrar_el_paso(self, paso: dict, partes: list[str], contexto, detalle: dict, texto: str,
                         bloques: dict) -> list[str]:
        """Muestra el paso del recorrido de fundas que buscar_precio dejó para este turno (29/12).

        En orden: lo que el modelo contestó si el cliente preguntó otra cosa, los textos del paso, su
        video y su pregunta, que queda última. El video que el cliente ya tiene no se manda de nuevo.
        Devuelve lo que falta mandar después: nada.
        """
        sesion = contexto.sesion
        nombre = paso["paso"]
        textos, pregunta = fundas.TEXTOS_DEL_PASO[nombre], fundas.PREGUNTA_DEL_PASO[nombre]
        propias = {_plano(t) for t in (*textos, pregunta)}
        antes = [p for p in partes if _plano(p) not in propias and not _es_parte_de_presentacion(p)]
        dichas = [parte for parte in antes if self._mandar_texto(sesion, parte)]
        # El horario y la dirección, si los preguntó, van antes: la pregunta del paso cierra el turno.
        for frase in self._frases_fijas_que_faltan(texto, bloques, sesion):
            dichas += [parte for parte in partir_respuesta_f7(frase) if self._mandar_texto(sesion, parte)]
        for frase in textos:
            sesion.mandar("texto", frase)
        del_paso = replace(contexto, comparacion_permitida=True, fundas_tipo_tapizado=False, pidio_multimedia=False,
                           pidio_fotos=False, pidio_video=False, producto_pendiente=None)
        dato = multimedia.ejecutar(fundas.MATERIAL_DEL_PASO[nombre], del_paso, sufijo=fundas.SUFIJO)
        sesion.mandar("texto", pregunta)
        fundas.anotar(sesion, nombre, paso["pedido"])
        detalle["paso_de_fundas"] = {"paso": nombre, "material": dato.get("estado") if isinstance(dato, dict) else None}
        # En la memoria queda lo que se le dijo, en el orden en que salió.
        previo = self.memoria[-1][1]
        corte = previo.find(MARCA_MEMORIA)
        nota = "\n\n" + previo[corte:] if corte >= 0 else ""
        self.memoria[-1] = ("ai", "\n\n".join([*dichas, *textos, pregunta]) + nota)
        return []

    def _la_pregunta_de_cierre_al_final(self) -> None:
        """«Primero la cotización y por último» su pregunta de cierre, que va en su mensaje (Mateo, 31/12).

        Lo que además se le contestó en el turno (el plazo, la dirección, un video) queda entre las dos, y
        con dos cotizaciones la pregunta sale una vez. Detrás de ella siguen, como antes, otra pregunta que
        haga falta para completar el pedido (el año) y el aviso del pase a Candela.
        """
        salientes = self.sesion.salientes
        lugares = [i for i, g in enumerate(salientes) if g.tipo == "cotizacion" and promo.es_la_pregunta(g.texto)]
        if not lugares:
            return
        pregunta, donde = salientes[lugares[-1]], lugares[0]
        resto = [g for i, g in enumerate(salientes) if i not in lugares]
        while donde < len(resto) and (resto[donde].tipo in ("cotizacion", "multimedia") or (
                resto[donde].tipo == "texto" and "?" not in _RX_LINK.sub("", resto[donde].texto))):
            donde += 1
        salientes[:] = [*resto[:donde], pregunta, *resto[donde:]]

    def _poner_el_catalogo_primero(self, mensaje: str) -> None:
        """El mensaje del catálogo, delante de lo demás que salió en el turno y también en la memoria (31/12).

        Va al final de todo para que las reglas del turno (que una pregunta no quede sin respuesta, que
        no se repita un mensaje) miren lo demás, como si el cliente no hubiera pedido el catálogo.
        """
        salientes = self.sesion.salientes
        if any(g.tipo == "texto" and catalogo.es_solo_el_mensaje(g.texto, mensaje) for g in salientes):
            return
        self.sesion.mandar("texto", mensaje)
        salientes.insert(1 if salientes[0].tipo == "saludo" else 0, salientes.pop())
        rol, dicho = self.memoria[-1]
        self.memoria[-1] = (rol, "\n\n".join(t for t in (mensaje, dicho) if t))

    def _pasar_el_catalogo(self, partes: list[str], mensaje: str, guardado, detalle: dict, texto: str,
                           bloques: dict) -> list[str]:
        """El catálogo de WhatsApp en el paso de elegir el diseño y el color, cuando contestó el modelo (29/12).

        En orden: lo que el modelo contestó, el mensaje del catálogo y la pregunta, que queda última. Si
        en este turno ya salió una cotización va sin la pregunta: el precio ya lo tiene. Devuelve lo que
        falta mandar después: nada.
        """
        sesion = self.sesion
        pregunta = fundas.PREGUNTA_DISENOS
        antes = [p for p in partes if _plano(pregunta) not in _plano(p)]
        dichas = [parte for parte in antes if self._mandar_texto(sesion, parte)]
        # El horario y la dirección, si los preguntó, van antes: la pregunta cierra el turno.
        for frase in self._frases_fijas_que_faltan(texto, bloques, sesion):
            dichas += [parte for parte in partir_respuesta_f7(frase) if self._mandar_texto(sesion, parte)]
        cotizado = any(g.tipo == "cotizacion" for g in sesion.salientes)
        del_paso = [mensaje] if cotizado else [mensaje, pregunta]
        for frase in del_paso:
            sesion.mandar("texto", frase)
        if not cotizado:
            fundas.anotar(sesion, fundas.PASO_DISENOS, guardado)
        detalle["paso_de_fundas"] = {"paso": fundas.PASO_DISENOS, "contesto_el_modelo": True}
        # En la memoria queda lo que se le dijo, en el orden en que salió.
        previo = self.memoria[-1][1]
        corte = previo.find(MARCA_MEMORIA)
        nota = "\n\n" + previo[corte:] if corte >= 0 else ""
        self.memoria[-1] = ("ai", "\n\n".join([*dichas, *del_paso]) + nota)
        return []

    def _mostrar_los_disenos(self, lote, mensaje: str, guardado: dict, detalle: dict, resultado) -> ResultadoTurno:
        """Pasa el catálogo de WhatsApp y pregunta si alguna opción le gustó.

        Recorrido de fundas (29/12): es la respuesta a quien quiere elegir el diseño y el color. Sin el
        modelo.
        """
        sesion = self.sesion
        detalle.pop("catalogo_primero", None)  # ya va acá, con su pregunta
        sesion.mandar("texto", mensaje)
        sesion.mandar("texto", fundas.PREGUNTA_DISENOS)
        fundas.anotar(sesion, fundas.PASO_DISENOS, guardado)
        detalle["paso_de_fundas"] = {"paso": fundas.PASO_DISENOS}
        self.memoria.append(("human", lote))
        self.memoria.append(("ai", mensaje + "\n\n" + fundas.PREGUNTA_DISENOS))
        return resultado()

    def modelo_invoke(self, modelo, mensajes):
        """Una llamada al modelo (aparte para poder espiarla en las pruebas)."""
        return modelo.invoke(mensajes)
