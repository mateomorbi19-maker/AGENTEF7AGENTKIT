"""Las tres herramientas de F7 como herramientas de LangChain.

El modelo ve exactamente lo mismo que en n8n: el nombre, la descripción y un
solo argumento con su descripción, sin forma impuesta (decisión D7):

    {"type": "object",
     "properties": {<argumento>: {"description": <descripción del argumento>}},
     "required": [<argumento>],
     "additionalProperties": false}

El `ContextoTurno` (conversación, último mensaje del lote, modalidad) no lo
ve el modelo: cada turno arma sus herramientas cerrando sobre su contexto.

Cada llamada queda anotada en `pasos` con la forma de los
`intermediateSteps` de n8n, que es lo que espera el control de salida:
    {"action": {"tool": <nombre>, "toolInput": {<argumento>: ...}}, "observation": <resultado>}
"""

from __future__ import annotations

import json
from typing import Callable

from langchain_core.tools import StructuredTool

from . import derivacion, fundas, multimedia
from .local import ContextoTurno
from .precios import herramienta as precios
from .precios import planilla
from .salida import _pregunto_otra_cosa


# 25/12 (pedido de Mateo): «Hola! Quiero información ¿Puedo chatear con alguien?» es el mensaje con
# que llegan desde los anuncios. No es pedir una persona: si el modelo igual pide el pase por
# «persona», la conversación no pasa y el modelo sigue el recorrido.
SIN_PASE = {
    "estado": "sin_pase",
    "indicacion": (
        "El cliente no pidió una persona: «¿Puedo chatear con alguien?» junto a un pedido de información "
        "es el mensaje de entrada de los anuncios. La conversación no pasó a Candela. Seguí el recorrido "
        "con lo que pidió; si todavía no nombró ningún producto, hacé la pregunta del paso 1, tal cual."
    ),
}


# Prueba como cliente real del 29/12: el flujo iba a mostrar las opciones de fundas («colocacion en
# caba») y el modelo pasó la conversación a Candela por «revision_especial»; y «hola cuanto salen las
# fundas para un etios» pasó sin ningún motivo. Ese pase no se hace: el modelo sigue.
# Ronda corta del mismo día: la segunda vez el pase se hacía, por si había un motivo que el código no
# ve, y un cliente que solo dijo «colocadas» terminó en Candela sin ver las opciones. Ahora la segunda
# vez vale solo si el cliente contó algo de sus butacas o preguntó otra cosa (`_puede_haber_motivo`).
def _sin_pase(indicacion: str) -> tuple[dict, dict]:
    """Lo que recibe el modelo si el pase no se hace: (puede haber otro motivo, no lo hay)."""
    return (
        {"estado": "sin_pase", "indicacion": indicacion + (
            " Si hay otro motivo real para el pase (butacas que no son las originales, un reclamo, pide una "
            "persona o comprar), volvé a invocarlo.")},
        {"estado": "sin_pase", "indicacion": indicacion + " No vuelvas a invocar derivar_humano en este turno."},
    )


SIN_PASE_POR_LAS_OPCIONES = _sin_pase(
    "La conversación no pasó a Candela: no hace falta. El flujo ya le muestra al cliente, en este turno, las "
    "opciones de fundas para su vehículo con su video y su pregunta. No escribas nada más, salvo la respuesta "
    "a otra cosa concreta que haya preguntado."
)
SIN_PASE_POR_EL_PRECIO = _sin_pase(
    "La conversación no pasó a Candela: pedir el precio de las fundas sin haber elegido envío o taller no es "
    "motivo de pase. Si el cliente ya dijo su vehículo, respondé solo con la pregunta de modalidad del paso "
    "3, tal cual; si no lo dijo, solo con la pregunta del modelo del paso 3."
)
# Re-prueba del 29/12: contestó «envio a san juan», recibió la cotización completa y el modelo pasó la
# conversación igual; y a «cuanto queda en efectivo?», con la cotización ya consultada, también. Si la
# cotización salió completa y el cliente no preguntó otra cosa, no hay nada que revisar. Un medio de pago
# sin regla (débito) no da «cotizado»: ese pase sigue.
SIN_PASE_POR_LA_COTIZACION = _sin_pase(
    "La conversación no pasó a Candela: la cotización ya le llegó completa al cliente y eso no es motivo de "
    "pase. No escribas nada más."
)
_NO_SON_PASOS = (SIN_PASE, *SIN_PASE_POR_LAS_OPCIONES, *SIN_PASE_POR_EL_PRECIO, *SIN_PASE_POR_LA_COTIZACION,
                 fundas.SIN_MATERIAL)


def _solo_cotizo(pasos: list, ctx) -> bool:
    """En este turno salió una cotización completa y el cliente no preguntó otra cosa."""
    cotizo = any((p.get("action") or {}).get("tool") == precios.NOMBRE
                 and (p.get("observation") or {}).get("estado") == "cotizado" for p in pasos)
    return cotizo and not _pregunto_otra_cosa(getattr(ctx, "texto_cliente", "") or "")


def _puede_haber_motivo(ctx) -> bool:
    """¿El cliente dijo algo por lo que «revision_especial» puede corresponder igual?

    Que sus butacas no son las originales, en cualquier momento de la charla (el guion las pasa a
    Candela), o una pregunta en este mensaje que quizá el guion no contesta.
    """
    return (any(fundas.butacas_de_otro(t) for t in getattr(ctx, "textos_cliente", None) or ())
            or _pregunto_otra_cosa(getattr(ctx, "texto_cliente", "") or ""))


def esquema(argumento: str, descripcion_argumento: str) -> dict:
    """El esquema JSON del argumento, igual al de n8n."""
    return {
        "type": "object",
        "properties": {argumento: {"description": descripcion_argumento}},
        "required": [argumento],
        "additionalProperties": False,
    }


def _herramienta(modulo, ejecutar: Callable, contexto: ContextoTurno, pasos: list) -> StructuredTool:
    def correr(**entrada) -> str:
        resultado = ejecutar(entrada.get(modulo.ARGUMENTO), contexto)
        if any(resultado is fijo for fijo in _NO_SON_PASOS):
            # No hubo pase (o no se mandó el video que nadie pidió): no queda anotado como un paso
            # del turno y el modelo sigue.
            return json.dumps(resultado, ensure_ascii=False)
        pasos.append(
            {
                "action": {"tool": modulo.NOMBRE, "toolInput": dict(entrada)},
                "observation": resultado,
            }
        )
        return json.dumps(resultado, ensure_ascii=False)

    return StructuredTool.from_function(
        func=correr,
        name=modulo.NOMBRE,
        description=modulo.DESCRIPCION,
        args_schema=esquema(modulo.ARGUMENTO, modulo.DESCRIPCION_ARGUMENTO),
    )


def crear_herramientas(
    contexto: ContextoTurno,
    pasos: list,
    *,
    leer_hojas: Callable[[list[str]], list[dict]] | None = None,
) -> list[StructuredTool]:
    """Las tres herramientas de este turno, en el orden del principal de n8n.

    `leer_hojas` reemplaza la lectura de la planilla (para las pruebas sin red).
    """

    # 29/12 (recorrido de fundas): en un turno la planilla se consulta más de una vez (qué opciones
    # hay para el vehículo y, después, la cotización). Se baja una sola vez por turno.
    lector = leer_hojas or planilla.lector_de_un_turno()

    def ejecutar_precio(pedido, ctx):
        # Antes de cotizar fundas, el recorrido puede tener algo para mostrar (ver fundas.py).
        try:
            resultado, pedido = fundas.compuerta(pedido, ctx, lector)
        except Exception:  # el recorrido no puede romper la herramienta
            resultado = None
        if resultado is None:
            resultado = precios.ejecutar(pedido, ctx, leer_hojas=lector)
            try:
                resultado = fundas.sin_invitar_al_taller(resultado, ctx)
            except Exception:
                pass
        if (ctx.insistencia and isinstance(resultado, dict)
                and resultado.get("motivo") == "modalidad_no_confirmada_por_cliente"):
            # Pide el precio de las fundas sin haber elegido envío o taller: va la frase de Mateo.
            resultado = {**resultado, "continuacion_obligatoria": ctx.insistencia}
        return resultado

    def ejecutar_multimedia(solicitudes, ctx):
        try:
            quedan = fundas.sin_material_no_pedido(solicitudes, ctx)
        except Exception:  # la regla no puede romper la herramienta
            quedan = solicitudes
        if isinstance(solicitudes, list) and solicitudes and quedan == []:
            ctx.video_frenado = True
            return fundas.SIN_MATERIAL
        return multimedia.ejecutar(quedan, ctx)

    def ejecutar_derivacion(motivo, ctx):
        if ctx.no_pidio_persona and motivo == "persona":
            return SIN_PASE
        if motivo == "revision_especial":
            frenado = (SIN_PASE_POR_LAS_OPCIONES if getattr(ctx, "paso_de_fundas", None)
                       else SIN_PASE_POR_EL_PRECIO if ctx.solo_pide_precio_de_fundas
                       else SIN_PASE_POR_LA_COTIZACION if _solo_cotizo(pasos, ctx) else None)
            puede = _puede_haber_motivo(ctx)
            if frenado is not None and not (puede and ctx.pase_frenado):
                ctx.pase_frenado = True
                return frenado[0 if puede else 1]
        return derivacion.ejecutar(motivo, ctx)

    return [
        _herramienta(precios, ejecutar_precio, contexto, pasos),
        _herramienta(multimedia, ejecutar_multimedia, contexto, pasos),
        _herramienta(derivacion, ejecutar_derivacion, contexto, pasos),
    ]
