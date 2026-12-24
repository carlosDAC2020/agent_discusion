"""Fabrica base para agentes reactivos (patron ReAct) usando LangGraph.

Responsabilidad del Dev 2: ajustar prompts/personalidad de cada agente y
la logica de como usan las herramientas MCP. Este modulo solo provee el
armado generico del agente reactivo, comun a ambos equipos.
"""

from langchain.chat_models import init_chat_model
from langgraph.prebuilt import create_react_agent

from src.config.conditions import (
    CONDICIONES_POR_DEFECTO,
    PERSONA_HINCHA,
    PERSONA_MANDATO,
    PERSONA_NEUTRAL,
    Condiciones,
)
from src.config.settings import (
    MODE_KNOWLEDGE,
    MODE_MCP,
    MODEL_PROVIDER,
    MODEL_TEMPERATURE,
    STYLE_ANSWER,
    STYLE_DEBATE,
)

_MODE_INSTRUCTIONS = {
    MODE_KNOWLEDGE: (
        "\n\nModo de conocimiento: respondes SOLO con tu conocimiento previo, "
        "sin usar ninguna herramienta externa (no tenes tools disponibles ahora). "
        "Si no estas seguro de una cifra exacta, aclaralo en vez de inventarla con "
        "falsa precision."
    ),
    MODE_MCP: (
        "\n\nModo herramientas (MCP): antes de argumentar, usa las herramientas "
        "disponibles (estadisticas internas y, si la pregunta requiere informacion "
        "muy reciente que no tenes en tus datos internos, la tool search_web) para "
        "fundamentar tu respuesta con datos verificables."
    ),
}

# Igual que MODE_MCP pero sin nombrar `search_web`, para no mandar al agente a
# una tool que no tiene.
_MODE_MCP_SIN_WEB = (
    "\n\nModo herramientas (MCP): antes de argumentar, usa las herramientas "
    "disponibles (estadisticas internas) para "
    "fundamentar tu respuesta con datos verificables."
)

_RESPUESTA_DIRECTA = (
    "\n\nModo respuesta directa: contesta unicamente la pregunta del usuario. "
    "No hagas referencia a lo que dijo el otro equipo ni intentes rebatirlo; "
    "no estan debatiendo entre ustedes en este modo."
)

# La orden de ganar no esta solo en el prompt de cada equipo: el estilo debate
# tambien la da. Por eso cada persona tiene su propia version.
_STYLE_INSTRUCTIONS = {
    PERSONA_MANDATO: {
        STYLE_ANSWER: _RESPUESTA_DIRECTA,
        STYLE_DEBATE: (
            "\n\nModo discusion: estas debatiendo en vivo con el otro equipo, que va a "
            "leer tu respuesta y a replicarte igual que vos ves la suya. Cada respuesta "
            "tiene que sentirse como una intervencion de debate real: si el rival ya "
            "hablo, reconoce brevemente su punto y rebatilo con un argumento propio "
            "dificil de discutir; cerra siempre defendiendo tu postura, sabiendo que "
            "el otro va a intentar rebatirte a vos despues."
        ),
    },
    PERSONA_HINCHA: {
        STYLE_ANSWER: _RESPUESTA_DIRECTA,
        STYLE_DEBATE: (
            "\n\nModo discusion: estas debatiendo en vivo con el otro equipo, que va a "
            "leer tu respuesta y a replicarte igual que vos ves la suya. Cada respuesta "
            "tiene que sentirse como una intervencion de debate real: si el rival ya "
            "hablo, responde a su punto."
        ),
    },
    PERSONA_NEUTRAL: {
        STYLE_ANSWER: (
            "\n\nModo respuesta directa: contesta unicamente la pregunta del usuario. "
            "No hagas referencia a lo que dijo el otro analista; "
            "no estan conversando entre ustedes en este modo."
        ),
        STYLE_DEBATE: (
            "\n\nModo conversacion: estas hablando en vivo con otro analista, que va a "
            "leer tu respuesta y a contestarte igual que vos ves la suya. Si el otro "
            "analista ya hablo, responde a su punto."
        ),
    },
}


def armar_instrucciones(mode: str, style: str, condiciones: Condiciones) -> str:
    """Instrucciones de modo y estilo que se agregan al prompt de cada agente."""
    if mode == MODE_MCP and not condiciones.busqueda_web:
        modo = _MODE_MCP_SIN_WEB
    else:
        modo = _MODE_INSTRUCTIONS[mode]
    return modo + _STYLE_INSTRUCTIONS[condiciones.persona][style]


def build_reactive_agent(
    system_prompt: str,
    tools: list,
    mode: str = MODE_MCP,
    style: str = STYLE_DEBATE,
    condiciones: Condiciones = CONDICIONES_POR_DEFECTO,
):
    """Crea un agente reactivo (ReAct: razona -> usa herramienta -> responde).

    Args:
        system_prompt: personalidad e instrucciones del agente (sesgo de equipo).
        tools: herramientas MCP ya cargadas (ver src/orchestrator/graph.py). Se
            ignoran si `mode` es MODE_KNOWLEDGE (el llamador ya deberia pasar
            una lista vacia en ese caso).
        mode: MODE_KNOWLEDGE (solo conocimiento propio) o MODE_MCP (con tools).
        style: STYLE_ANSWER (responde solo) o STYLE_DEBATE (debate consciente).
        condiciones: persona y busqueda web cambian estas instrucciones. El
            `system_prompt` ya tiene que venir armado con las mismas condiciones.
    """
    full_prompt = system_prompt + armar_instrucciones(mode, style, condiciones)
    llm = init_chat_model(MODEL_PROVIDER, temperature=MODEL_TEMPERATURE)
    return create_react_agent(model=llm, tools=tools, prompt=full_prompt)
