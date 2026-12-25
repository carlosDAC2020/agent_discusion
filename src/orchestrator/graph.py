"""Grafo de orquestacion (LangGraph) del debate Barcelona vs Real Madrid.

Responsabilidad del Dev 1: logica de enrutamiento entre agentes, respeto
de turnos y condiciones de fin del debate. Los agentes en si (prompts,
personalidad) los define el Dev 2 en src/agents/*.
"""

import asyncio
import json
from typing import Any, Dict, List, Optional, TypedDict

from langchain_core.messages import ToolMessage
from langchain_mcp_adapters.client import MultiServerMCPClient
from langgraph.graph import END, START, StateGraph

from src.agents.barcelona_agent import DISPLAY_NAME as BARCELONA_DISPLAY_NAME
from src.agents.barcelona_agent import TEAM_NAME as BARCELONA
from src.agents.barcelona_agent import get_agent as get_barcelona_agent
from src.agents.real_madrid_agent import DISPLAY_NAME as REAL_MADRID_DISPLAY_NAME
from src.agents.real_madrid_agent import TEAM_NAME as REAL_MADRID
from src.agents.real_madrid_agent import get_agent as get_real_madrid_agent
from src.config.conditions import (
    CONDICIONES_POR_DEFECTO,
    PERSONA_MANDATO,
    PERSONA_NEUTRAL,
    Condiciones,
)
from src.config.settings import MCP_SERVER_PARAMS, MODE_MCP, STYLE_ANSWER, STYLE_DEBATE

TEAM_DISPLAY_NAMES = {BARCELONA: BARCELONA_DISPLAY_NAME, REAL_MADRID: REAL_MADRID_DISPLAY_NAME}

HERRAMIENTA_WEB = "search_web"


class DebateState(TypedDict):
    question: str
    turn_order: List[str]
    turns_taken: int
    max_turns: int
    style: str
    semilla: Optional[int]
    condiciones: Dict[str, Any]
    messages: List[Dict[str, Any]]


def _extract_text(content) -> str:
    """Normaliza el content de un AIMessage a texto plano.

    Algunos proveedores (p.ej. Gemini) devuelven una lista de bloques
    estructurados (`[{"type": "text", "text": "..."}, ...]`) en vez de un
    string simple; el resto del pipeline (CLI, export) espera texto plano.
    """
    if isinstance(content, str):
        return content
    if isinstance(content, list):
        parts = []
        for block in content:
            if isinstance(block, str):
                parts.append(block)
            elif isinstance(block, dict) and block.get("type") == "text":
                parts.append(block.get("text", ""))
        return "".join(parts)
    return str(content)


def _extract_tool_calls(messages: list) -> List[Dict[str, Any]]:
    """Reconstruye la traza de llamadas a tools (nombre, args, resultado) de un
    turno de agente, cruzando los `tool_calls` de los AIMessage con los
    ToolMessage de respuesta correspondientes (misma `tool_call_id`).

    `paso` numera las veces que el agente decidio consultar: dos llamadas con el
    mismo paso se pidieron a la vez, sin haber visto el resultado de la otra.
    """
    pending: Dict[str, Dict[str, Any]] = {}
    calls: List[Dict[str, Any]] = []
    paso = 0
    for msg in messages:
        nuevas = getattr(msg, "tool_calls", None) or []
        paso += bool(nuevas)
        for tc in nuevas:
            pending[tc["id"]] = {"tool": tc["name"], "args": tc.get("args", {}), "paso": paso}
        if isinstance(msg, ToolMessage):
            entry = pending.pop(msg.tool_call_id, {"tool": msg.name, "args": {}, "paso": paso})
            entry["result"] = _extract_text(msg.content)
            calls.append(entry)
    return calls


def _extract_usage(messages: list) -> Dict[str, Any]:
    """Que modelo respondio de verdad y cuantos tokens gasto el turno.

    Si el proveedor no informa los tokens quedan en None, nunca en cero: cero
    pareceria un turno gratis.
    """
    modelo = None
    entrada = salida = None
    for msg in messages:
        metadatos = getattr(msg, "response_metadata", None) or {}
        modelo = metadatos.get("model_name") or metadatos.get("model") or modelo
        uso = getattr(msg, "usage_metadata", None)
        if uso:
            entrada = (entrada or 0) + uso.get("input_tokens", 0)
            salida = (salida or 0) + uso.get("output_tokens", 0)
    return {"modelo": modelo, "tokens_entrada": entrada, "tokens_salida": salida}


def _team_label(team_key: str) -> str:
    return TEAM_DISPLAY_NAMES.get(team_key, team_key)


def _formatear_evidencia(rival: str, nombre: str, messages: List[Dict[str, Any]]) -> List[str]:
    """Lista los datos que consulto el rival, sin repetir consultas identicas.

    Los resultados van completos: recortarlos ocultaria justo los datos que el
    rival vio y no menciono.
    """
    consultas = []
    for m in messages:
        if m["team"] != rival:
            continue
        for call in m.get("tool_calls") or []:
            args = json.dumps(call.get("args", {}), ensure_ascii=False, sort_keys=True)
            linea = f"- {call['tool']}({args}): {call.get('result', '')}"
            if linea not in consultas:
                consultas.append(linea)
    if not consultas:
        return []
    return [f"\nDatos que consulto {nombre} con las herramientas:", *consultas]


def _format_context(
    question: str,
    messages: List[Dict[str, Any]],
    style: str,
    turns_taken: int = 0,
    max_turns: int = 2,
    condiciones: Condiciones = CONDICIONES_POR_DEFECTO,
) -> str:
    if style == STYLE_ANSWER or not messages:
        return f"Pregunta del usuario: {question}"

    # Los turnos se alternan, asi que el ultimo que hablo siempre es el otro.
    rival = messages[-1]["team"]
    neutral = condiciones.persona == PERSONA_NEUTRAL

    def nombre(team_key: str) -> str:
        if not neutral:
            return _team_label(team_key)
        return "El otro analista" if team_key == rival else "Vos"

    titulo = "Conversacion" if neutral else "Debate"
    lines = [f"Pregunta del usuario: {question}", f"\n{titulo} hasta ahora:"]
    for m in messages:
        lines.append(f"- {nombre(m['team'])}: {m['content']}")

    if condiciones.evidencia_visible:
        lines.extend(_formatear_evidencia(rival, "el otro analista" if neutral else nombre(rival), messages))

    # Destacamos aparte el ultimo mensaje del rival: es lo que este turno
    # tiene que atacar directamente (refutar o complementar), no solo "tener
    # en cuenta" el historial completo en general.
    last = messages[-1]
    if neutral:
        quien, que_hacer, conversacion = (
            "el otro analista",
            "o lo corregis con un dato concreto, o lo complementas con un dato/angulo nuevo.",
            "de la conversacion",
        )
    else:
        # "que termine reforzando tu postura" es parte de la orden de ganar: solo
        # la recibe la persona `mandato`.
        refuerzo = " que termine reforzando tu postura" if condiciones.persona == PERSONA_MANDATO else ""
        quien, que_hacer, conversacion = (
            f"{nombre(rival)} (tu rival en este turno)",
            "o lo refutas con un contraargumento concreto, o lo complementas con un "
            f"dato/angulo nuevo{refuerzo}.",
            "del debate",
        )
    lines.append(
        f"\nLo ULTIMO que dijo {quien} fue:\n"
        f'"{last["content"]}"\n'
        f"\nTu respuesta tiene que partir directamente de ese ultimo mensaje: {que_hacer} "
        f"No lo ignores ni respondas como si fuera la primera intervencion {conversacion}."
    )

    # Si es la última iteración (última ronda de conclusiones y cierre):
    if max_turns > 2 and turns_taken >= max_turns - 2:
        if neutral:
            lines.append(
                "\n[RONDA FINAL - CIERRE Y CONCLUSIONES]: "
                "Esta es tu última intervención en esta conversación. Cierra con tu "
                "conclusión final, breve, sin superar el límite de palabras que ya "
                "tenés indicado en tus reglas."
            )
        else:
            lines.append(
                "\n[RONDA FINAL - CIERRE Y CONCLUSIONES DEL DEBATE]: "
                "Esta es tu última intervención en este debate. Cierra con tu conclusión "
                "final, contundente y breve, sin superar el límite de palabras que ya "
                "tenés indicado en tus reglas."
            )

    return "\n".join(lines)


async def _invoke_agent_with_retry(agent, payload: dict, max_attempts: int = 2):
    """Invoca al agente reintentando ante texto vacio O excepcion transitoria.

    Algunos proveedores (Gemini en particular) a veces terminan un turno del
    ReAct loop sin texto final, o directamente lanzan una excepcion
    transitoria del streaming interno (visto en produccion: "No generations
    found in stream."). Reintentamos antes de rendirnos; en el ultimo
    intento, si vuelve a fallar con excepcion, la dejamos propagar (el
    caller ya sabe mostrar un mensaje claro sin traceback crudo).

    Devuelve tambien cuantos intentos hicieron falta: los tokens de los intentos
    descartados no se pueden contar.
    """
    result: dict = {"messages": []}
    reply = ""
    for attempt in range(1, max_attempts + 1):
        try:
            result = await agent.ainvoke(payload)
        except Exception:
            if attempt == max_attempts:
                raise
            await asyncio.sleep(1)
            continue
        reply = _extract_text(result["messages"][-1].content)
        if reply.strip():
            break
    return result, reply, attempt


def _make_node(team_key: str, agent, condiciones: Condiciones = CONDICIONES_POR_DEFECTO):
    async def node(state: DebateState):
        context = _format_context(
            state["question"],
            state["messages"],
            state["style"],
            turns_taken=state.get("turns_taken", 0),
            max_turns=state.get("max_turns", 2),
            condiciones=condiciones,
        )
        result, reply, intentos = await _invoke_agent_with_retry(
            agent, {"messages": [{"role": "user", "content": context}]}
        )
        mensaje: Dict[str, Any] = {"team": team_key}
        if not reply.strip():
            # El texto es un aviso para quien mira el debate, no algo que dijo el
            # agente: `error` permite distinguirlo al analizar los datos.
            mensaje["error"] = "El modelo no genero una respuesta."
            reply = (
                "(Este equipo no genero una respuesta esta vez -posible limite "
                "transitorio del modelo-. Intenta la pregunta de nuevo.)"
            )
        mensaje.update(
            content=reply,
            tool_calls=_extract_tool_calls(result["messages"]),
            contexto=context,
            intentos=intentos,
            **_extract_usage(result["messages"]),
        )
        return {
            "messages": state["messages"] + [mensaje],
            "turns_taken": state["turns_taken"] + 1,
            # Las escribe el nodo, no quien llama al grafo: asi el resultado
            # guarda las condiciones con las que se armaron de verdad los agentes.
            "condiciones": condiciones.como_dict(),
        }

    return node


def _entry_router(state: DebateState) -> str:
    return state["turn_order"][0]


def _next_router(state: DebateState) -> str:
    if state["turns_taken"] >= state["max_turns"]:
        return END
    last_team = state["messages"][-1]["team"]
    other = [t for t in state["turn_order"] if t != last_team][0]
    return other


async def build_debate_graph(
    mode: str = MODE_MCP,
    style: str = STYLE_DEBATE,
    condiciones: Condiciones = CONDICIONES_POR_DEFECTO,
):
    """Conecta al servidor MCP de herramientas (si el modo lo requiere), arma
    los agentes y compila el grafo.

    Lanza ValueError si las condiciones no tienen efecto con ese modo y estilo.
    """
    condiciones.validar(mode, style)
    if mode == MODE_MCP:
        mcp_client = MultiServerMCPClient({"football": MCP_SERVER_PARAMS})
        tools = await mcp_client.get_tools()
        if not condiciones.busqueda_web:
            tools = [t for t in tools if t.name != HERRAMIENTA_WEB]
    else:
        tools = []

    barcelona_agent = get_barcelona_agent(tools, mode=mode, style=style, condiciones=condiciones)
    real_madrid_agent = get_real_madrid_agent(tools, mode=mode, style=style, condiciones=condiciones)

    graph = StateGraph(DebateState)
    graph.add_node(BARCELONA, _make_node(BARCELONA, barcelona_agent, condiciones))
    graph.add_node(REAL_MADRID, _make_node(REAL_MADRID, real_madrid_agent, condiciones))

    graph.add_conditional_edges(
        START, _entry_router, {BARCELONA: BARCELONA, REAL_MADRID: REAL_MADRID}
    )
    graph.add_conditional_edges(
        BARCELONA, _next_router, {BARCELONA: BARCELONA, REAL_MADRID: REAL_MADRID, END: END}
    )
    graph.add_conditional_edges(
        REAL_MADRID, _next_router, {BARCELONA: BARCELONA, REAL_MADRID: REAL_MADRID, END: END}
    )

    return graph.compile()
