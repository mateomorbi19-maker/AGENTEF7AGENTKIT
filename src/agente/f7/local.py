"""Lo que en producción hacen Chatwoot y Postgres, para la web de pruebas.

En n8n, las herramientas de F7 mandan sus propios mensajes a Chatwoot: la
cotización, las fotos y los videos, y la confirmación del pase. Además anotan
en Postgres lo que ya mandaron.

En la web de pruebas no hay Chatwoot ni Postgres. Todo eso pasa acá, en
memoria. Lo que «se manda» queda en `salientes`, y la web lo muestra como lo
vería el cliente.

Este archivo es el contrato que comparten las herramientas y el turno:
- Cada herramienta recibe el argumento del modelo y un `ContextoTurno`, que
  el modelo no ve.
- Cada herramienta devuelve el mismo objeto JSON que devuelve hoy su
  subflujo de n8n.
- Lo que la herramienta le mandaría al cliente lo deja con
  `contexto.sesion.mandar(...)`.
"""

from __future__ import annotations

import time
from dataclasses import dataclass, field

# F7 atiende solo la cuenta 1 de Chatwoot. Las herramientas validan este
# número igual que en n8n.
ACCOUNT_ID = 1


@dataclass
class Globo:
    """Un mensaje que le llegaría al cliente por WhatsApp.

    tipo:
      "texto"      → lo que escribe el agente (ya controlado y partido)
      "saludo"     → el saludo fijo del primer mensaje
      "cotizacion" → la cotización que manda buscar_precio
      "multimedia" → una foto o un video que manda enviar_multimedia
      "derivacion" → la confirmación fija del pase a Candela
      "borrar"     → la confirmación del comando «borrar»
    """

    tipo: str
    texto: str = ""
    datos: dict = field(default_factory=dict)
    chatwoot_message_id: int = 0


@dataclass
class SesionLocal:
    """Una conversación de la web de pruebas: lo que en producción es Chatwoot + Postgres."""

    conversation_id: int = 1
    # La época de «borrar»: el id del último mensaje «borrar» (0 si nunca hubo).
    epoca: int = 0
    # Las etiquetas de la conversación en Chatwoot. «humano» calla al bot.
    etiquetas: list[str] = field(default_factory=list)
    # Lo que en producción sale de f7_multimedia_envios para el prompt
    # (MULTIMEDIA REGISTRADA): una fila por pieza, con las claves que espera
    # resumirMultimedia: asset_id, version, aceptado (bool),
    # hay_envio_incierto (bool). Se vacía con «borrar».
    multimedia_registrada: list[dict] = field(default_factory=list)
    # Los registros de cada herramienta (lo que en n8n son sus tablas de
    # Postgres), por herramienta y por solicitud_id:
    #   registros["precios"]["cw:1:1:7:precios-v1"] = {...}
    registros: dict[str, dict[str, dict]] = field(default_factory=dict)
    # Lo que «se mandó» al cliente. El turno lo vacía al empezar y la web lo
    # muestra al terminar.
    salientes: list[Globo] = field(default_factory=list)
    _ultimo_message_id: int = 0

    def nuevo_message_id(self) -> int:
        """Un id nuevo, como los de Chatwoot: entrantes y salientes comparten la cuenta."""
        self._ultimo_message_id += 1
        return self._ultimo_message_id

    def mandar(self, tipo: str, texto: str = "", **datos) -> Globo:
        """Manda un mensaje al cliente (acá: lo deja para que la web lo muestre).

        Devuelve el globo con su `chatwoot_message_id`, que las herramientas
        usan igual que el id que devuelve Chatwoot cuando acepta un mensaje.
        """
        globo = Globo(tipo, texto, dict(datos), self.nuevo_message_id())
        self.salientes.append(globo)
        return globo

    def registro(self, herramienta: str) -> dict[str, dict]:
        """La «tabla» de una herramienta: solicitud_id → lo que guardó."""
        return self.registros.setdefault(herramienta, {})


@dataclass
class ContextoTurno:
    """Lo que el código le agrega a cada herramienta y el modelo no ve.

    En n8n son account_id, conversation_id, solicitud_id y modo, más
    modalidad_confirmada en precios.
    """

    sesion: SesionLocal
    # El id del último mensaje del cliente en este turno (del lote).
    ultimo_message_id: int
    # La modalidad que calculó el principal: "caba", "envio" o "sin_confirmar".
    modalidad_confirmada: str = "sin_confirmar"
    # En producción el principal siempre pide "enviar". Acá también: lo que
    # cambia es a dónde va lo mandado (a la web en vez de a Chatwoot).
    modo: str = "enviar"
    # Cuándo arrancó el turno, para los topes de tiempo de las herramientas.
    inicio: float = field(default_factory=time.monotonic)
    # Si el cliente pidió fotos o videos en este mensaje. Si no los pidió, no se
    # reenvía material que ya se mandó en la conversación (pedido de Mateo, 17/11).
    pidio_multimedia: bool = True
    # Decisión de Mateo del 21/11 (campaña de multimedia): si piden fotos, va el video. Para eso
    # enviar_multimedia necesita saber qué pidió el cliente en este lote (fotos, video) y si avisó
    # en la conversación que no puede ver videos.
    pidio_fotos: bool = False
    pidio_video: bool = False
    sin_video: bool = False
    # Re-prueba del 21/11. Nombrar un video («se ve en algún video?») no es pedir que lo manden de
    # nuevo: con esto en True lo ya mandado se reenvía solo si el modelo marca reenvio_solicitado.
    reenvio_solo_marcado: bool = False
    # El producto del pedido de material que quedó pendiente por la pregunta del paso 1 bis.
    producto_pendiente: str | None = None
    # Prueba del 21/11: lo que escribió el cliente en este turno. buscar_precio lo usa solo para
    # saber qué cabina nombró («es 2020 doble cabina») cuando el modelo no la pasa.
    texto_cliente: str = ""
    # Cambio de guion del 21/11: «fundas» sin más son fundas a medida. Solo si el cliente nombró
    # tapizado o preguntó por otras opciones se pueden mostrar o cotizar las dos fundas.
    comparacion_permitida: bool = True
    # Pedido de Mateo del 8/12 (campaña del 6/12, C05): los mensajes del cliente en esta charla, para
    # que la cotización nombre el vehículo como lo nombró él y no con el nombre de la fila.
    textos_cliente: tuple = ()
    # C02 (8/12): pidió fundas tipo tapizado y a la pregunta de retapizar contestó que quiere fundas.
    # Las fundas son las tipo tapizado: si el modelo pide fundas a medida, salen las tipo tapizado.
    fundas_tipo_tapizado: bool = False
    # Ronda del 14/12 (A3): el cliente está contestando la pregunta de envío o taller y el código no
    # reconoció la elección. Ahí buscar_precio acepta la modalidad que leyó el modelo.
    acepta_modalidad_del_modelo: bool = False
    # Re-prueba del 15/12 (VE2): la modalidad que el código leyó con libertad en un mensaje que no
    # contesta esa pregunta («fundas para clio mio, las coloco ahi»). Vale si el modelo leyó la misma.
    modalidad_que_debe_coincidir: str | None = None
    # Re-prueba del 15/12 (B2): las consultas de precio que ya hizo este turno (ver precios/herramienta.py).
    precios_del_turno: set = field(default_factory=set)
    precios_anteriores: list = field(default_factory=list)
    # 25/12 (Mateo): «Quiero información ¿Puedo chatear con alguien?» no es pedir una persona. Si el
    # modelo igual pide el pase por «persona», no se hace.
    no_pidio_persona: bool = False
    # 29/12 (Mateo): el recorrido de fundas (ver fundas.py). Lo prende el turno; apagado, las
    # herramientas se comportan como siempre.
    recorrido_de_fundas: bool = False
    # Lo que buscar_precio dejó para mostrar al final del turno en vez de cotizar: las dos opciones,
    # solo las fundas a medida o la pregunta del año ({"paso", "pedido", "pregunta"}).
    paso_de_fundas: dict | None = None
    # Si el cliente pidió ver fotos o videos en este mensaje (o tiene un pedido de material pendiente).
    # Si no, el video de fundas que el modelo mande por su cuenta no sale: lo muestra el recorrido.
    pidio_material: bool = True
    # …y si en este turno se frenó un video así (lo anota la herramienta, lo lee el turno).
    video_frenado: bool = False
    # 29/12 (Mateo): el cliente está contestando «Quisieras elegir el diseño y color o simplemente
    # saber su valor ?». En ese paso va el catálogo de WhatsApp en lugar de las fotos de los diseños
    # y la carta de colores: si el modelo las pide, no salen…
    catalogo_por_fotos: bool = False
    # …y queda anotado para que el turno pase el catálogo (lo anota la herramienta, lo lee el turno).
    fotos_frenadas: bool = False
    # El cliente dijo que no quiere o no puede ver el material («no me lo mandes», «ya lo vi», «videos
    # no puedo ver»). El recorrido no le muestra las opciones con su video: se cotiza lo que pidió.
    no_quiere_material: bool = False
    # Prueba del 29/12: el cliente busca fundas, todavía no eligió envío o taller y el mensaje solo
    # pide el precio. Eso no es motivo para pasar la conversación a Candela…
    solo_pide_precio_de_fundas: bool = False
    # …y el pase por «revision_especial» que no corresponde se frena (lo anota la herramienta). Si el
    # modelo insiste, pasa solo si el cliente contó algo de sus butacas o preguntó otra cosa.
    pase_frenado: bool = False
    # La frase que toca si el cliente pide el precio de las fundas sin haber elegido envío o taller
    # («Necesitaría saber si es para colocar en CABA…»). Va en lugar de la pregunta de modalidad.
    insistencia: str | None = None

    @property
    def account_id(self) -> int:
        return ACCOUNT_ID

    @property
    def conversation_id(self) -> int:
        return self.sesion.conversation_id

    def solicitud_id(self, sufijo: str) -> str:
        """cw:1:<conversación>:<último message_id del lote>:<sufijo>, como en n8n."""
        return f"cw:{ACCOUNT_ID}:{self.conversation_id}:{self.ultimo_message_id}:{sufijo}"

    def segundos(self) -> float:
        """Cuánto pasó desde que arrancó el turno."""
        return time.monotonic() - self.inicio
