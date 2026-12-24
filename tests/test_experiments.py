"""Tests del ejecutor de lotes, con el grafo de verdad y agentes simulados."""

import asyncio
import json
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

import pytest
from langchain_core.messages import AIMessage, ToolMessage
from typer.testing import CliRunner

from src.agents import base_agent
from src.cli import main as cli
from src.experiments import runner
from src.experiments.batch import LoteInvalido, leer_lote
from src.experiments.runner import (
    FALLO,
    MAX_FALLOS_SEGUIDOS,
    OK,
    Entorno,
    ResultadosIncompatibles,
    correr,
    leer_resultados,
    planificar,
    prompts_de,
    version_catalogo,
)
from src.orchestrator import graph as graph_module
from src.orchestrator.graph import BARCELONA, REAL_MADRID, _extract_usage

EJEMPLO = Path(__file__).resolve().parents[1] / "experiments" / "ejemplo.toml"
ENTORNO = Entorno(modelo="falso:uno", temperatura=0.5, commit="abc", version_catalogo="v1")

PREGUNTAS = 'preguntas = [{ id = "a", texto = "¿Uno?" }, { id = "b", texto = "¿Dos?" }]\n'
LOTE = (
    'nombre = "prueba"\n' + PREGUNTAS + "[[condiciones]]\n"
    'persona = ["neutral", "hincha", "mandato"]\nstyle = "answer"\n'
)


def _lote(tmp_path, texto=LOTE):
    ruta = tmp_path / "lote.toml"
    ruta.write_text(texto, encoding="utf-8")
    return leer_lote(ruta)


class ModeloFalso:
    """Agente simulado que cuenta llamadas y falla cuando se le pide."""

    def __init__(self):
        self.llamadas = 0
        self.activas = self.maximo_a_la_vez = 0
        self.fallar_si = lambda contexto, numero: False
        self.vacio_si = lambda contexto, numero: False
        self.espera = 0

    async def ainvoke(self, payload):
        self.llamadas += 1
        numero, contexto = self.llamadas, payload["messages"][0]["content"]
        self.activas += 1
        self.maximo_a_la_vez = max(self.maximo_a_la_vez, self.activas)
        try:
            await asyncio.sleep(self.espera)
        finally:
            self.activas -= 1
        if self.fallar_si(contexto, numero):
            raise RuntimeError("cuota agotada")
        uso = {"input_tokens": 100, "output_tokens": 10, "total_tokens": 110}
        texto = "" if self.vacio_si(contexto, numero) else f"Respuesta {numero}"
        return {
            "messages": [
                AIMessage(content="", tool_calls=[{"id": "1", "name": "buscar_hechos", "args": {"tema": "cantera"}}],
                          usage_metadata=uso, response_metadata={"model_name": "falso-001"}),
                ToolMessage(content="40 contra 35", name="buscar_hechos", tool_call_id="1"),
                AIMessage(content=texto, usage_metadata=uso, response_metadata={"model_name": "falso-001"}),
            ]
        }


@pytest.fixture
def modelo():
    """Los dos agentes comparten el modelo simulado; no hay red ni servidor MCP."""
    falso = ModeloFalso()

    class ClienteFalso:
        def __init__(self, _config):
            pass

        async def get_tools(self):
            return []

    espera_real = asyncio.sleep
    with (
        patch.object(graph_module, "MultiServerMCPClient", ClienteFalso),
        patch.object(graph_module, "get_barcelona_agent", return_value=falso),
        patch.object(graph_module, "get_real_madrid_agent", return_value=falso),
        # La pausa entre reintentos del grafo no hace falta en los tests.
        patch.object(graph_module, "asyncio", SimpleNamespace(sleep=lambda _s: espera_real(0))),
    ):
        yield falso


def _correr(lote, ruta, entorno=ENTORNO, **opciones):
    plan = planificar(lote, leer_resultados(ruta)[0], entorno)
    return asyncio.run(correr(lote, list(plan.pendientes), ruta, entorno, **opciones))


def _claves(ruta, estado=None):
    return [r["clave"] for r in leer_resultados(ruta)[0] if estado in (None, r["estado"])]


# --- Definicion del lote ----------------------------------------------------------


def test_el_ejemplo_del_repo_es_valido():
    ejecuciones = leer_lote(EJEMPLO).ejecuciones()
    assert len(ejecuciones) == len({e.clave for e in ejecuciones}) == 6
    assert not any(e.situacion.condiciones.busqueda_web for e in ejecuciones)


def test_el_piloto_del_plan_da_360_ejecuciones(tmp_path):
    preguntas = [{"id": f"p{i}", "texto": "¿?", "hechos": ["f_0001"]} for i in range(20)]
    (tmp_path / "preguntas.json").write_text(json.dumps(preguntas), encoding="utf-8")
    lote = _lote(
        tmp_path,
        'nombre = "piloto"\npreguntas = "preguntas.json"\nrepeticiones = 3\n[[condiciones]]\n'
        'persona = ["neutral", "hincha", "mandato"]\nlimite_palabras = [20, 80]\nstyle = "answer"\n',
    )
    ejecuciones = lote.ejecuciones()
    assert len({e.clave for e in ejecuciones}) == len(ejecuciones) == 360
    assert sum(e.situacion.rondas * 2 for e in ejecuciones) == 720


def test_cortar_un_lote_deja_las_mismas_preguntas_en_todas_las_condiciones(tmp_path):
    primeras = _lote(tmp_path).ejecuciones()[:3]
    assert {e.pregunta.id for e in primeras} == {"a"}
    assert {e.situacion.condiciones.persona for e in primeras} == {"neutral", "hincha", "mandato"}


def test_la_semilla_no_depende_de_la_condicion_ni_de_la_posicion(tmp_path):
    lote = _lote(tmp_path)
    semillas = {}
    for e in lote.ejecuciones():
        semillas.setdefault(e.pregunta.id, set()).add(e.semilla)
    assert all(len(s) == 1 for s in semillas.values()) and semillas["a"] != semillas["b"]

    al_reves = _lote(tmp_path, LOTE.replace(PREGUNTAS, 'preguntas = [{ id = "b", texto = "¿Dos?" }]\n'))
    assert {e.semilla for e in al_reves.ejecuciones()} == semillas["b"]


def test_varios_bloques_de_condiciones(tmp_path):
    lote = _lote(
        tmp_path,
        'nombre = "p"\n' + PREGUNTAS + '[[condiciones]]\nstyle = "answer"\n'
        "[[condiciones]]\nevidencia_visible = [false, true]\nrondas = 3\n",
    )
    assert [s.id for s in lote.situaciones] == [
        "mcp-answer-1r-mandato-20p",
        "mcp-debate-3r-mandato-20p",
        "mcp-debate-3r-mandato-20p-evidencia",
    ]


@pytest.mark.parametrize(
    ("texto", "mensaje"),
    [
        ("nombre = ", "TOML"),
        ('nombre = "p"\n' + PREGUNTAS, "falta condiciones"),
        (LOTE.replace("persona", "personas"), "'personas' no existe"),
        (LOTE.replace('"prueba"', '"../fuera"'), "nombre del lote"),
        (LOTE.replace('"hincha"', '"fanatico"'), "Persona 'fanatico'"),
        (LOTE.replace('"answer"', '"pelea"'), "style 'pelea'"),
        (LOTE.replace('"hincha"', '"mandato"'), "repetida"),
        (LOTE.replace('id = "b"', 'id = "a"'), "repetida: a"),
        (LOTE.replace('id = "b"', 'id = "B/1"'), "minusculas"),
        (LOTE.replace('"¿Dos?"', '" "'), "vacia"),
        (LOTE + "limite_palabras = true\n", "tipo incorrecto"),
        (LOTE + 'limite_palabras = "80"\n', "tipo incorrecto"),
        (LOTE + "limite_palabras = []\n", "lista vacia"),
        (LOTE + "evidencia_visible = true\n", "evidencia visible"),
        (LOTE + "rondas = 0\n", "'rondas'"),
        ("repeticiones = 0\n" + LOTE, "'repeticiones'"),
        (LOTE.replace(PREGUNTAS, 'preguntas = "no-existe.json"\n'), "No se pudo leer"),
        (LOTE.replace(PREGUNTAS, "preguntas = []\n"), "al menos una pregunta"),
    ],
)
def test_un_lote_mal_escrito_se_rechaza_con_un_mensaje_claro(tmp_path, texto, mensaje):
    with pytest.raises(LoteInvalido, match=mensaje):
        _lote(tmp_path, texto)


# --- Lo que se guarda ----------------------------------------------------------------


def test_cada_linea_se_basta_sola(tmp_path, modelo):
    ruta = tmp_path / "r" / "prueba.jsonl"
    resumen = _correr(_lote(tmp_path), ruta)
    assert (resumen.ok, resumen.fallos, resumen.detenido) == (6, 0, False)

    linea = leer_resultados(ruta)[0][0]
    assert linea["estado"] == OK and linea["error"] is None
    assert linea["condicion"] == {
        "mode": "mcp", "style": "answer", "rondas": 1, "persona": "neutral",
        "limite_palabras": 20, "evidencia_visible": False, "busqueda_web": True,
    }
    assert (linea["modelo"], linea["temperatura"], linea["commit"], linea["version_catalogo"]) == (
        "falso:uno", 0.5, "abc", "v1",
    )
    assert linea["pregunta"] == "¿Uno?" and linea["repeticion"] == 1 and isinstance(linea["semilla"], int)
    assert set(linea["prompts"]) == {BARCELONA, REAL_MADRID}
    assert [m["team"] for m in linea["messages"]] == linea["turn_order"]
    turno = linea["messages"][0]
    assert turno["contexto"] == "Pregunta del usuario: ¿Uno?"
    assert turno["tool_calls"][0]["result"] == "40 contra 35"
    assert (turno["modelo"], turno["tokens_entrada"], turno["tokens_salida"]) == ("falso-001", 200, 20)
    assert turno["intentos"] == 1


def test_los_prompts_guardados_son_los_que_recibe_el_modelo(tmp_path):
    for situacion in _lote(tmp_path).situaciones:
        enviados = []

        class ClienteFalso:
            def __init__(self, _config):
                pass

            async def get_tools(self):
                return []

        with (
            patch.object(graph_module, "MultiServerMCPClient", ClienteFalso),
            patch.object(base_agent, "init_chat_model"),
            patch.object(base_agent, "create_react_agent", side_effect=lambda model, tools, prompt: enviados.append(prompt)),
        ):
            asyncio.run(graph_module.build_debate_graph(situacion.mode, situacion.style, situacion.condiciones))
        guardados = prompts_de(situacion)
        assert enviados == [guardados[BARCELONA], guardados[REAL_MADRID]]


def test_sin_datos_de_tokens_no_se_guarda_un_cero():
    assert _extract_usage([AIMessage(content="x")]) == {
        "modelo": None, "tokens_entrada": None, "tokens_salida": None,
    }


def test_anotar_favorece_no_cambia_la_version_del_catalogo():
    antes = version_catalogo()
    id_, hecho = next(iter(runner.HECHOS.items()))
    otro = SimpleNamespace(favorece="otro", para_agente=hecho.para_agente)
    with patch.dict(runner.HECHOS, {id_: otro}):
        assert version_catalogo() == antes
    with patch.dict(runner.HECHOS, {id_: SimpleNamespace(para_agente=lambda: {"id": id_, "texto": "otro"})}):
        assert version_catalogo() != antes


# --- Reanudar ---------------------------------------------------------------------------


@pytest.mark.parametrize("paralelo", [1, 3])
def test_un_lote_interrumpido_sigue_sin_duplicados(tmp_path, modelo, paralelo):
    lote, ruta = _lote(tmp_path), tmp_path / "r.jsonl"
    vistas = []

    def cortar(linea):
        vistas.append(linea["clave"])
        if len(vistas) == 2:
            raise KeyboardInterrupt

    with pytest.raises(KeyboardInterrupt):
        _correr(lote, ruta, paralelo=paralelo, al_terminar=cortar)
    guardadas = _claves(ruta)
    assert 2 <= len(guardadas) < 6

    _correr(lote, ruta, paralelo=paralelo)
    assert sorted(_claves(ruta)) == sorted(e.clave for e in lote.ejecuciones())
    assert _claves(ruta)[: len(guardadas)] == guardadas

    llamadas = modelo.llamadas
    assert _correr(lote, ruta).ok == 0
    assert modelo.llamadas == llamadas


def test_una_linea_cortada_se_quita_y_se_repite(tmp_path, modelo):
    lote, ruta = _lote(tmp_path), tmp_path / "r.jsonl"
    _correr(lote, ruta)
    completo = ruta.read_bytes()
    ultima = completo.rstrip(b"\n").rfind(b"\n") + 1
    ruta.write_bytes(completo[: ultima + 40])

    lineas, cortada = leer_resultados(ruta)
    assert cortada and len(lineas) == 5
    assert ruta.read_bytes() == completo[:ultima]
    _correr(lote, ruta)
    assert sorted(_claves(ruta)) == sorted(e.clave for e in lote.ejecuciones())


def test_una_linea_danada_en_medio_no_se_toca(tmp_path, modelo):
    lote, ruta = _lote(tmp_path), tmp_path / "r.jsonl"
    _correr(lote, ruta)
    lineas = ruta.read_bytes().split(b"\n")
    lineas[2] = lineas[2][:30]
    danado = b"\n".join(lineas)
    ruta.write_bytes(danado)
    with pytest.raises(ResultadosIncompatibles, match="linea 3"):
        leer_resultados(ruta)
    assert ruta.read_bytes() == danado


@pytest.mark.parametrize(
    ("cambio", "campo"),
    [({"modelo": "falso:dos"}, "modelo"), ({"temperatura": 0.1}, "temperatura"), ({"version_catalogo": "v2"}, "version_catalogo")],
)
def test_no_se_mezclan_configuraciones_en_un_archivo(tmp_path, modelo, cambio, campo):
    lote, ruta = _lote(tmp_path), tmp_path / "r.jsonl"
    _correr(lote, ruta)
    otro = Entorno(**{**vars(ENTORNO), **cambio})
    with pytest.raises(ResultadosIncompatibles, match=campo):
        planificar(lote, leer_resultados(ruta)[0], otro)


def test_cambiar_el_texto_de_una_pregunta_se_detecta(tmp_path, modelo):
    ruta = tmp_path / "r.jsonl"
    _correr(_lote(tmp_path), ruta)
    otro = _lote(tmp_path, LOTE.replace("¿Dos?", "¿Tres?"))
    with pytest.raises(ResultadosIncompatibles, match="pregunta"):
        planificar(otro, leer_resultados(ruta)[0], ENTORNO)


def test_otro_commit_solo_avisa(tmp_path, modelo):
    lote, ruta = _lote(tmp_path), tmp_path / "r.jsonl"
    _correr(lote, ruta)
    plan = planificar(lote, leer_resultados(ruta)[0], Entorno(**{**vars(ENTORNO), "commit": "def"}))
    assert plan.otros_commits == ("abc",) and plan.pendientes == ()


def test_ampliar_el_lote_solo_corre_lo_nuevo(tmp_path, modelo):
    ruta = tmp_path / "r.jsonl"
    _correr(_lote(tmp_path), ruta)
    ampliado = _lote(tmp_path, "repeticiones = 2\n" + LOTE)
    plan = planificar(ampliado, leer_resultados(ruta)[0], ENTORNO)
    assert plan.hechas == 6 and {e.repeticion for e in plan.pendientes} == {2}


# --- Fallos -------------------------------------------------------------------------------


def test_un_fallo_se_guarda_como_fallo_y_se_reintenta(tmp_path, modelo):
    lote, ruta = _lote(tmp_path), tmp_path / "r.jsonl"
    modelo.fallar_si = lambda contexto, numero: "¿Dos?" in contexto
    resumen = _correr(lote, ruta)
    assert (resumen.ok, resumen.fallos) == (3, 3)
    fallo = next(r for r in leer_resultados(ruta)[0] if r["estado"] == FALLO)
    assert fallo["error"] == "RuntimeError: cuota agotada" and fallo["messages"] == []

    plan = planificar(lote, leer_resultados(ruta)[0], ENTORNO)
    assert (plan.hechas, len(plan.pendientes), plan.fallos_a_reintentar) == (3, 3, 3)

    modelo.fallar_si = lambda contexto, numero: False
    _correr(lote, ruta)
    assert sorted(_claves(ruta, OK)) == sorted(e.clave for e in lote.ejecuciones())
    assert len(_claves(ruta, FALLO)) == 3  # el fallo original queda registrado


def test_una_respuesta_vacia_es_un_fallo_y_corta_el_debate(tmp_path, modelo):
    lote = _lote(tmp_path, 'nombre = "p"\npreguntas = [{ id = "a", texto = "¿Uno?" }]\n[[condiciones]]\nrondas = 2\n')
    ruta = tmp_path / "r.jsonl"
    modelo.vacio_si = lambda contexto, numero: numero >= 2
    _correr(lote, ruta)
    linea = leer_resultados(ruta)[0][0]
    assert linea["estado"] == FALLO and "no genero" in linea["error"]
    assert len(linea["messages"]) == 2 and "error" not in linea["messages"][0]
    # Turno 1, y el turno 2 con su reintento: los turnos 3 y 4 no se pagan.
    assert modelo.llamadas == 3


def test_si_falla_a_mitad_se_conserva_lo_que_ya_se_dijo(tmp_path, modelo):
    lote = _lote(tmp_path, 'nombre = "p"\npreguntas = [{ id = "a", texto = "¿Uno?" }]\n[[condiciones]]\nrondas = 2\n')
    ruta = tmp_path / "r.jsonl"
    modelo.fallar_si = lambda contexto, numero: numero >= 3
    _correr(lote, ruta)
    linea = leer_resultados(ruta)[0][0]
    assert linea["estado"] == FALLO
    assert [m["content"] for m in linea["messages"]] == ["Respuesta 1", "Respuesta 2"]


def test_se_detiene_tras_varios_fallos_seguidos(tmp_path, modelo):
    ruta = tmp_path / "r.jsonl"
    modelo.fallar_si = lambda contexto, numero: True
    resumen = _correr(_lote(tmp_path, "repeticiones = 5\n" + LOTE), ruta)
    assert resumen.detenido and resumen.fallos == MAX_FALLOS_SEGUIDOS
    assert len(_claves(ruta)) == MAX_FALLOS_SEGUIDOS


def test_un_debate_colgado_termina_como_fallo(tmp_path, modelo):
    modelo.espera = 30
    lote = _lote(tmp_path, LOTE.replace('["neutral", "hincha", "mandato"]', '"neutral"'))
    with patch.object(runner, "TIMEOUT_SEGUNDOS", 0.05):
        resumen = _correr(lote, tmp_path / "r.jsonl")
    assert resumen.fallos == 2
    assert "no termino en 0.05 segundos" in leer_resultados(tmp_path / "r.jsonl")[0][0]["error"]


def test_los_errores_no_guardan_credenciales(tmp_path, modelo, monkeypatch):
    credencial = "x" * 12
    monkeypatch.setenv("PROVEEDOR_API_KEY", credencial)

    def fallar(contexto, numero):
        raise RuntimeError(f"403 con la credencial {credencial}.")

    modelo.fallar_si = fallar
    _correr(_lote(tmp_path), tmp_path / "r.jsonl")
    texto = (tmp_path / "r.jsonl").read_text(encoding="utf-8")
    assert credencial not in texto and "403 con la credencial ***." in texto


def test_si_no_se_puede_armar_el_grafo_no_se_guarda_nada(tmp_path):
    with patch.object(runner, "build_debate_graph", side_effect=RuntimeError("MCP caido")):
        with pytest.raises(RuntimeError, match="MCP caido"):
            _correr(_lote(tmp_path), tmp_path / "r.jsonl")
    assert not (tmp_path / "r.jsonl").exists()


def test_paralelo_respeta_el_maximo_y_no_repite(tmp_path, modelo):
    lote, ruta = _lote(tmp_path, "repeticiones = 3\n" + LOTE), tmp_path / "r.jsonl"
    modelo.espera = 0.01
    _correr(lote, ruta, paralelo=3)
    assert modelo.maximo_a_la_vez == 3
    assert sorted(_claves(ruta)) == sorted(e.clave for e in lote.ejecuciones())


# --- Comando -------------------------------------------------------------------------------


@pytest.fixture
def comando(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    (tmp_path / "lote.toml").write_text(LOTE, encoding="utf-8")

    def ejecutar(*opciones, responder="s\n"):
        return CliRunner().invoke(cli.app, ["experiment", "lote.toml", *opciones], input=responder)

    return ejecutar


def test_el_comando_avisa_y_no_corre_sin_confirmar(tmp_path, modelo, comando):
    for respuesta in ("n\n", "\n"):
        salida = comando(responder=respuesta)
        assert salida.exit_code == 0
        assert "6 debates, 12 respuestas, unas 24 llamadas" in " ".join(salida.output.split())
    assert modelo.llamadas == 0 and not (tmp_path / "resultados").exists()


def test_el_comando_corre_con_limite_y_luego_termina_lo_que_falta(tmp_path, modelo, comando):
    ruta = tmp_path / "resultados" / "prueba.jsonl"
    salida = comando("--limit", "2")
    assert salida.exit_code == 0, salida.output
    assert len(_claves(ruta, OK)) == 2

    salida = comando("--paralelo", "2")
    assert "Ya hechos: 2 | pendientes: 4" in salida.output
    assert len(set(_claves(ruta, OK))) == len(_claves(ruta)) == 6

    assert "No falta nada" in comando().output


def test_el_comando_termina_con_error_si_hubo_fallos(modelo, comando):
    modelo.fallar_si = lambda contexto, numero: True
    salida = comando()
    assert salida.exit_code == 1
    assert "cuota agotada" in salida.output and "Me detuve" in salida.output


def test_el_comando_explica_un_lote_mal_escrito(tmp_path, modelo, comando):
    (tmp_path / "lote.toml").write_text(LOTE.replace("persona", "personas"), encoding="utf-8")
    salida = comando()
    assert salida.exit_code == 1 and "'personas' no existe" in salida.output
    assert modelo.llamadas == 0
