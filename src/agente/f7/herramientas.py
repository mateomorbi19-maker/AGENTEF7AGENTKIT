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

from . import derivacion, multimedia
from .local import ContextoTurno
from .precios import herramienta as precios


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
        if resultado is SIN_PASE:
            # No hubo pase: no queda anotado como un paso del turno y el modelo sigue.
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

    def ejecutar_precio(pedido, ctx):
        return precios.ejecutar(pedido, ctx, leer_hojas=leer_hojas)

    def ejecutar_derivacion(motivo, ctx):
        if ctx.no_pidio_persona and motivo == "persona":
            return SIN_PASE
        return derivacion.ejecutar(motivo, ctx)

    return [
        _herramienta(precios, ejecutar_precio, contexto, pasos),
        _herramienta(multimedia, multimedia.ejecutar, contexto, pasos),
        _herramienta(derivacion, ejecutar_derivacion, contexto, pasos),
    ]
