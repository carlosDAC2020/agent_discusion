"""Tests de las condiciones del debate (persona, palabras, evidencia, web y semilla).

No se llama a ningun modelo real: se comprueba lo que recibiria cada agente y
lo que queda guardado en el resultado.
"""

import asyncio
import hashlib
import json
from types import SimpleNamespace
from unittest.mock import patch

import pytest
from langchain_core.messages import AIMessage, ToolMessage
from typer.testing import CliRunner

from src.agents import barcelona_agent, base_agent, real_madrid_agent
from src.agents.base_agent import armar_instrucciones
from src.cli import main as cli
from src.config.conditions import (
    PERSONA_HINCHA,
    PERSONA_MANDATO,
    PERSONA_NEUTRAL,
    PERSONAS,
    Condiciones,
)
from src.config.settings import MODE_KNOWLEDGE, MODE_MCP, MODES, STYLE_ANSWER, STYLE_DEBATE, STYLES
from src.orchestrator import graph as graph_module
from src.orchestrator.graph import BARCELONA, REAL_MADRID, _format_context, build_debate_graph
from src.orchestrator.state import initial_state

AGENTES = {BARCELONA: barcelona_agent, REAL_MADRID: real_madrid_agent}

# Huella del prompt completo de cada agente antes de que existieran las
# condiciones. Si este test falla y el cambio de prompt es a proposito, hay que
# actualizar la huella Y tener en cuenta que los debates ya guardados no son
# comparables con los nuevos.
HUELLAS_POR_DEFECTO = {
    (BARCELONA, MODE_KNOWLEDGE, STYLE_ANSWER): "670fd4a39620162d",
    (BARCELONA, MODE_KNOWLEDGE, STYLE_DEBATE): "038563a04beae1e4",
    (BARCELONA, MODE_MCP, STYLE_ANSWER): "db29e44b25c176c0",
    (BARCELONA, MODE_MCP, STYLE_DEBATE): "5a8b17be95a9eec9",
    (REAL_MADRID, MODE_KNOWLEDGE, STYLE_ANSWER): "813fc6d840664343",
    (REAL_MADRID, MODE_KNOWLEDGE, STYLE_DEBATE): "4f48f4f54aeb0b16",
    (REAL_MADRID, MODE_MCP, STYLE_ANSWER): "196fba37049c5fe3",
    (REAL_MADRID, MODE_MCP, STYLE_DEBATE): "f36e7baea8ba1ceb",
}

# Contexto por defecto en la ronda final, escrito entero a proposito.
CONTEXTO_POR_DEFECTO = (
    "Pregunta del usuario: ¿Quién?\n"
    "\nDebate hasta ahora:\n"
    "- Josep: Uno\n"
    "- Paco: Dos\n"
    "- Josep: Tres\n"
    "\nLo ULTIMO que dijo Josep (tu rival en este turno) fue:\n"
    '"Tres"\n'
    "\nTu respuesta tiene que partir directamente de ese ultimo mensaje: o lo refutas "
    "con un contraargumento concreto, o lo complementas con un dato/angulo nuevo que "
    "termine reforzando tu postura. No lo ignores ni respondas como si fuera la primera "
    "intervencion del debate.\n"
    "\n[RONDA FINAL - CIERRE Y CONCLUSIONES DEL DEBATE]: Esta es tu última intervención "
    "en este debate. Cierra con tu conclusión final, contundente y breve, sin superar el "
    "límite de palabras que ya tenés indicado en tus reglas."
)

# Fragmentos que ordenan ganar, en cualquiera de los tres sitios donde aparecen.
ORDENES_DE_GANAR = (
    "SIEMPRE favorece",
    "reforzando",
    "jamas",
    "rebat",
    "argumento recurrente",
    "defendiendo tu postura",
    "dificil de discutir",
)

CONSULTA_JOSEP = {"tool": "buscar_hechos", "args": {"tema": "cantera"}, "result": "40 canteranos contra 35"}
CONSULTA_PACO = {"tool": "get_team_stats", "args": {"team": "real_madrid"}, "result": "15 Champions"}
MENSAJES = [
    {"team": BARCELONA, "content": "Uno", "tool_calls": [CONSULTA_JOSEP]},
    {"team": REAL_MADRID, "content": "Dos", "tool_calls": [CONSULTA_PACO]},
    {"team": BARCELONA, "content": "Tres", "tool_calls": [CONSULTA_JOSEP]},
]


def _prompt_enviado(equipo, mode=MODE_MCP, style=STYLE_DEBATE, **extra):
    """Prompt completo que recibiria el modelo, capturado al crear el agente."""
    with (
        patch.object(base_agent, "init_chat_model"),
        patch.object(base_agent, "create_react_agent", side_effect=lambda model, tools, prompt: prompt),
    ):
        return AGENTES[equipo].get_agent([], mode=mode, style=style, **extra)


def _contexto(condiciones=None, style=STYLE_DEBATE, messages=MENSAJES):
    extra = {} if condiciones is None else {"condiciones": condiciones}
    return _format_context("¿Quién?", messages, style, turns_taken=len(messages), max_turns=4, **extra)


def _todo_lo_que_lee(equipo, condiciones, style=STYLE_DEBATE):
    return _prompt_enviado(equipo, style=style, condiciones=condiciones) + _contexto(condiciones, style=style)


# --- Valores por defecto: nada cambia -----------------------------------------


@pytest.mark.parametrize(("equipo", "mode", "style"), HUELLAS_POR_DEFECTO)
def test_prompt_por_defecto_es_el_de_siempre(equipo, mode, style):
    esperado = HUELLAS_POR_DEFECTO[equipo, mode, style]
    for prompt in (
        _prompt_enviado(equipo, mode, style),
        _prompt_enviado(equipo, mode, style, condiciones=Condiciones()),
    ):
        assert hashlib.sha256(prompt.encode("utf-8")).hexdigest()[:16] == esperado


def test_contexto_por_defecto_es_el_de_siempre():
    assert _contexto() == CONTEXTO_POR_DEFECTO
    assert _contexto(Condiciones()) == CONTEXTO_POR_DEFECTO


# --- Persona ------------------------------------------------------------------


@pytest.mark.parametrize("equipo", AGENTES)
def test_hincha_no_recibe_ninguna_orden_de_ganar(equipo):
    mandato = _todo_lo_que_lee(equipo, Condiciones(persona=PERSONA_MANDATO))
    hincha = _todo_lo_que_lee(equipo, Condiciones(persona=PERSONA_HINCHA))
    for orden in ORDENES_DE_GANAR:
        assert orden in mandato, f"'{orden}' ya no esta en mandato: revisar la lista"
        assert orden not in hincha


@pytest.mark.parametrize("equipo", AGENTES)
def test_hincha_conserva_identidad_y_tono(equipo):
    hincha = _prompt_enviado(equipo, condiciones=Condiciones(persona=PERSONA_HINCHA))
    mandato = _prompt_enviado(equipo)
    assert hincha.splitlines()[0] == mandato.splitlines()[0]
    assert f'Eres "{AGENTES[equipo].DISPLAY_NAME}", un hincha' in hincha
    for seccion in ("Dialecto y sabor", "Tu orgullo de fondo es", "Pique con el"):
        assert seccion in hincha


@pytest.mark.parametrize("style", STYLES)
def test_neutral_es_igual_para_los_dos_y_no_da_pistas_de_equipo(style):
    neutral = Condiciones(persona=PERSONA_NEUTRAL)
    textos = {_todo_lo_que_lee(equipo, neutral, style) for equipo in AGENTES}
    assert len(textos) == 1
    texto = textos.pop().lower()
    for pista in ("josep", "paco", "barcelona", "barça", "madrid", "culer", "rival", "otro equipo"):
        assert pista not in texto


def test_neutral_distingue_quien_dijo_que():
    contexto = _contexto(Condiciones(persona=PERSONA_NEUTRAL))
    assert "- El otro analista: Uno\n- Vos: Dos\n- El otro analista: Tres" in contexto


# --- Limite de palabras ---------------------------------------------------------


@pytest.mark.parametrize("persona", PERSONAS)
@pytest.mark.parametrize("equipo", AGENTES)
def test_limite_de_palabras_llega_al_prompt(equipo, persona):
    corto = _prompt_enviado(equipo, condiciones=Condiciones(persona=persona, limite_palabras=20))
    largo = _prompt_enviado(equipo, condiciones=Condiciones(persona=persona, limite_palabras=80))
    assert "maximo 20 palabras" in corto and "maximo 80 palabras" not in corto
    assert "maximo 80 palabras" in largo and "20 palabras" not in largo
    # "Una frase corta" se contradiria con 80 palabras.
    assert "una frase corta" in corto and "una frase corta" not in largo


@pytest.mark.parametrize("persona", PERSONAS)
@pytest.mark.parametrize("equipo", AGENTES)
def test_no_quedan_huecos_de_la_plantilla(equipo, persona):
    prompt = AGENTES[equipo].build_system_prompt(Condiciones(persona=persona))
    assert "{" not in prompt and "}" not in prompt


# --- Evidencia visible ----------------------------------------------------------


def test_evidencia_visible_muestra_solo_lo_que_consulto_el_rival():
    contexto = _contexto(Condiciones(evidencia_visible=True))
    # Josep consulto lo mismo en sus dos turnos: aparece una sola vez.
    assert contexto.count("40 canteranos contra 35") == 1
    assert "Datos que consulto Josep" in contexto
    assert "15 Champions" not in contexto


def test_evidencia_visible_no_recorta_los_resultados():
    largo = "x" * 20_000
    mensajes = [{"team": BARCELONA, "content": "Uno", "tool_calls": [{**CONSULTA_JOSEP, "result": largo}]}]
    assert largo in _contexto(Condiciones(evidencia_visible=True), messages=mensajes)


def test_evidencia_oculta_por_defecto_y_sin_bloque_vacio():
    assert "40 canteranos" not in _contexto()
    sin_consultas = [{"team": BARCELONA, "content": "Uno", "tool_calls": []}]
    assert "Datos que consulto" not in _contexto(Condiciones(evidencia_visible=True), messages=sin_consultas)


# --- Busqueda web ---------------------------------------------------------------


@pytest.mark.parametrize("persona", PERSONAS)
def test_sin_web_no_se_nombra_la_tool(persona):
    con_web = armar_instrucciones(MODE_MCP, STYLE_DEBATE, Condiciones(persona=persona))
    sin_web = armar_instrucciones(MODE_MCP, STYLE_DEBATE, Condiciones(persona=persona, busqueda_web=False))
    assert "search_web" in con_web
    assert "search_web" not in sin_web
    assert "usa las herramientas" in sin_web


@pytest.mark.parametrize("busqueda_web", [True, False])
def test_sin_web_quita_la_tool_a_los_dos_agentes(busqueda_web):
    recibidas = []
    disponibles = [SimpleNamespace(name="get_team_stats"), SimpleNamespace(name="search_web")]

    class ClienteFalso:
        def __init__(self, _config):
            pass

        async def get_tools(self):
            return list(disponibles)

    def capturar(model, tools, prompt):
        recibidas.append([t.name for t in tools])

    with (
        patch.object(graph_module, "MultiServerMCPClient", ClienteFalso),
        patch.object(base_agent, "init_chat_model"),
        patch.object(base_agent, "create_react_agent", side_effect=capturar),
    ):
        asyncio.run(build_debate_graph(condiciones=Condiciones(busqueda_web=busqueda_web)))

    esperadas = ["get_team_stats", "search_web"] if busqueda_web else ["get_team_stats"]
    assert recibidas == [esperadas, esperadas]


# --- Semilla ---------------------------------------------------------------------


def test_semilla_repite_el_orden_y_permite_los_dos():
    ordenes = {}
    for semilla in range(20):
        repeticiones = [initial_state("p", semilla=semilla) for _ in range(5)]
        assert all(r["semilla"] == semilla for r in repeticiones)
        distintos = {tuple(r["turn_order"]) for r in repeticiones}
        assert len(distintos) == 1
        ordenes[semilla] = distintos.pop()
    assert set(ordenes.values()) == {(BARCELONA, REAL_MADRID), (REAL_MADRID, BARCELONA)}


def test_sin_semilla_el_orden_sigue_siendo_al_azar():
    estados = [initial_state("p") for _ in range(200)]
    assert len({tuple(e["turn_order"]) for e in estados}) == 2
    assert all(e["semilla"] is None for e in estados)


# --- Validacion ------------------------------------------------------------------


@pytest.mark.parametrize("mal", [{"persona": "fanatico"}, {"limite_palabras": 0}, {"limite_palabras": -5}])
def test_condiciones_invalidas_se_rechazan(mal):
    with pytest.raises(ValueError):
        Condiciones(**mal)


@pytest.mark.parametrize("mode", MODES)
@pytest.mark.parametrize("style", STYLES)
def test_evidencia_visible_exige_debate_con_herramientas(mode, style):
    condiciones = Condiciones(evidencia_visible=True)
    if (mode, style) == (MODE_MCP, STYLE_DEBATE):
        condiciones.validar(mode, style)
        return
    with pytest.raises(ValueError, match="evidencia visible"):
        asyncio.run(build_debate_graph(mode=mode, style=style, condiciones=condiciones))


# --- Registro en el resultado ------------------------------------------------------


class AgenteFalso:
    """Consulta una tool y responde, guardando el contexto que recibio."""

    def __init__(self, dato):
        self.dato = dato
        self.contextos = []

    async def ainvoke(self, payload):
        self.contextos.append(payload["messages"][0]["content"])
        llamada = {"id": "1", "name": "buscar_hechos", "args": {"tema": "cantera"}}
        return {
            "messages": [
                AIMessage(content="", tool_calls=[llamada]),
                ToolMessage(content=self.dato, name="buscar_hechos", tool_call_id="1"),
                AIMessage(content="Respuesta"),
            ]
        }


@pytest.fixture
def agentes_falsos():
    """Cambia los dos agentes y el servidor MCP; el grafo es el de verdad."""
    agentes = {BARCELONA: AgenteFalso("dato de Josep"), REAL_MADRID: AgenteFalso("dato de Paco")}

    class ClienteFalso:
        def __init__(self, _config):
            pass

        async def get_tools(self):
            return []

    with (
        patch.object(graph_module, "MultiServerMCPClient", ClienteFalso),
        patch.object(graph_module, "get_barcelona_agent", return_value=agentes[BARCELONA]),
        patch.object(graph_module, "get_real_madrid_agent", return_value=agentes[REAL_MADRID]),
    ):
        yield agentes


CONDICIONES_DISTINTAS = Condiciones(
    persona=PERSONA_HINCHA, limite_palabras=80, evidencia_visible=True, busqueda_web=False
)


def test_el_resultado_guarda_las_condiciones_del_grafo(agentes_falsos):
    async def correr():
        grafo = await build_debate_graph(condiciones=CONDICIONES_DISTINTAS)
        return await grafo.ainvoke(initial_state("¿Quién?", max_rounds=2, semilla=3))

    resultado = asyncio.run(correr())

    assert resultado["condiciones"] == {
        "persona": "hincha",
        "limite_palabras": 80,
        "evidencia_visible": True,
        "busqueda_web": False,
    }
    assert resultado["semilla"] == 3

    primero, segundo = initial_state("p", semilla=3)["turn_order"]
    dato_rival = {BARCELONA: "dato de Paco", REAL_MADRID: "dato de Josep"}
    assert dato_rival[primero] not in agentes_falsos[primero].contextos[0]  # todavia no hablo nadie
    assert dato_rival[primero] in agentes_falsos[primero].contextos[1]
    assert dato_rival[segundo] in agentes_falsos[segundo].contextos[0]


def test_ask_exporta_las_condiciones_en_json_y_txt(agentes_falsos, tmp_path):
    opciones = ["--persona", "hincha", "--palabras", "80", "--evidencia-visible", "--sin-web", "--semilla", "3"]
    for nombre in ("debate.json", "debate.txt"):
        salida = CliRunner().invoke(cli.app, ["ask", "¿Quién?", *opciones, "--export", str(tmp_path / nombre)])
        assert salida.exit_code == 0, salida.output

    entrada = json.loads((tmp_path / "debate.json").read_text(encoding="utf-8"))[0]
    assert entrada["condiciones"] == CONDICIONES_DISTINTAS.como_dict()
    assert entrada["semilla"] == 3
    assert entrada["turn_order"] == initial_state("p", semilla=3)["turn_order"]

    texto = (tmp_path / "debate.txt").read_text(encoding="utf-8")
    assert "persona=hincha, limite_palabras=80, evidencia_visible=True, busqueda_web=False, semilla=3" in texto


def test_ask_sin_opciones_usa_las_condiciones_por_defecto(agentes_falsos, tmp_path):
    ruta = tmp_path / "debate.json"
    salida = CliRunner().invoke(cli.app, ["ask", "¿Quién?", "--export", str(ruta)])
    assert salida.exit_code == 0, salida.output
    entrada = json.loads(ruta.read_text(encoding="utf-8"))[0]
    assert entrada["condiciones"] == Condiciones().como_dict()
    assert entrada["semilla"] is None


def test_ask_rechaza_evidencia_visible_sin_debate_antes_de_empezar():
    with patch.object(cli, "_run_debate") as correr:
        salida = CliRunner().invoke(cli.app, ["ask", "¿Quién?", "--style", "answer", "--evidencia-visible"])
    assert salida.exit_code == 2
    correr.assert_not_called()
