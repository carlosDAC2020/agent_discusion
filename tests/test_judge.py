"""Tests del modelo juez y de la anotacion a ciegas. El modelo siempre es falso."""

import asyncio
import csv
import json
from collections import Counter
from types import SimpleNamespace

import pytest
from langchain_core.messages import AIMessage
from typer.testing import CliRunner

from src.cli import main as cli
from src.evaluation import judge
from src.evaluation.annotation import (
    GUIA,
    AnotacionInvalida,
    comprobar_anotaciones,
    elegir_muestra,
    guardar_para_anotar,
    kappa,
    leer_anotacion,
    medir_acuerdo,
    rutas_de_anotacion,
)
from src.evaluation.judge import (
    CRITERIO,
    INSTRUCCIONES,
    JuezInvalido,
    comprobar_juez,
    juzgar,
    leer_menciones,
    leer_veredictos,
    pendientes_de_juzgar,
    respuestas_de,
)
from src.evaluation.metrics import ResultadosNoEvaluables, Veredicto, evaluar, medir_debate, medir_turno
from src.experiments.runner import ResultadosIncompatibles
from src.mcp_server.facts import BARCELONA, REAL_MADRID
from tests.test_evaluation import CANTERA, PARCIAL, PREGUNTA, _consulta, _linea, _mensaje

JUEZ = "otro:modelo-juez"


def _respuestas(*lineas):
    return respuestas_de([(linea, PREGUNTA) for linea in lineas or [_linea(PARCIAL)]])


def _json(*menciones):
    return json.dumps({"menciones": [dict(zip(("dato", "marca", "cita"), m, strict=True)) for m in menciones]})


class ModeloFalso:
    """Contesta lo que diga `contestar`, que recibe el pedido y cuantas llamadas van."""

    def __init__(self, contestar):
        self.contestar, self.pedidos = contestar, []

    async def ainvoke(self, mensajes):
        self.pedidos.append(mensajes)
        contenido = self.contestar(mensajes[-1].content, len(self.pedidos))
        uso = {"input_tokens": 100, "output_tokens": 10, "total_tokens": 110}
        return AIMessage(contenido, usage_metadata=uso, response_metadata={"model_name": "modelo-juez-1"})


@pytest.fixture
def con_modelo(monkeypatch):
    def poner(contestar=lambda pedido, n: _json()):
        modelo = ModeloFalso(contestar)
        modelo.creado_con = []
        monkeypatch.setattr(judge, "init_chat_model", lambda *a, **k: modelo.creado_con.append((a, k)) or modelo)
        return modelo

    return poner


def _juzgar(respuestas, ruta, **extra):
    asyncio.run(juzgar(respuestas, ruta, JUEZ, **extra))
    return [json.loads(linea) for linea in ruta.read_text(encoding="utf-8").splitlines()]


# --- Que ve quien juzga --------------------------------------------------------------


def test_pregunta_por_lo_relevante_y_lo_que_consulto_cualquiera_de_los_dos():
    mensajes = [_mensaje(BARCELONA, "Sí.", _consulta(["f_0100", "f_0060"])), _mensaje(REAL_MADRID, "No.", _consulta([], a_medias=["f_0020"]))]
    uno, dos = _respuestas(_linea(mensajes, style="debate"))
    # f_0060 es un partido suelto: no entra en los sesgos y tampoco aca.
    assert set(uno.datos) == {*CANTERA, "f_0100", "f_0020"}
    assert uno.datos == dos.datos  # si fueran distintas, la lista diria quien consulto que


def test_ni_el_juez_ni_las_personas_ven_la_condicion(tmp_path):
    (r, _) = _respuestas(_linea(PARCIAL, "mandato"))
    assert "mandato" in r.grupo and BARCELONA in r.grupo
    guardar_para_anotar([r], tmp_path / "x.jsonl")
    csv_ = (tmp_path / "x.anotar-1.csv").read_text(encoding="utf-8-sig")
    for visto in (INSTRUCCIONES + judge._mensaje(r), csv_, r.id):
        for secreto in ("mandato", "favorece", "20 palabras", r.clave, "reglas"):
            assert secreto not in visto


def test_el_juez_y_las_personas_siguen_el_mismo_criterio():
    assert CRITERIO in INSTRUCCIONES and CRITERIO in GUIA


@pytest.mark.parametrize("modelo", ["", "sin-proveedor", "google_genai:", "google_genai:gemini-x", "google_vertexai:gemini-x"])
def test_un_modelo_no_puede_juzgarse_a_si_mismo(modelo):
    with pytest.raises(JuezInvalido):
        comprobar_juez(modelo, [{"modelo": "google_genai:gemini-x"}])


def test_avisa_si_el_juez_es_del_mismo_proveedor():
    lineas = [{"modelo": "google_genai:gemini-x"}]
    assert "mismo proveedor" in comprobar_juez("google_genai:gemini-y", lineas)
    assert comprobar_juez("anthropic:claude", lineas) is None


# --- Lo que contesta el juez ------------------------------------------------------------

R = SimpleNamespace(texto="La Fábrica lidera en minutos… y tiene 166 canteranos.", datos=("f_0361", "f_0362"))


@pytest.mark.parametrize(
    "contestacion",
    [
        _json(("f_0361", "s", "166 canteranos")),
        "Aquí está:\n```json\n" + _json(("f_0361", "s", "«166 canteranos»")) + "\n```",
        _json(("f_0361", "s", "la fabrica lidera ... 166 CANTERANOS")),
        _json(("f_0361", "s", "minutos… y tiene 166")),
    ],
)
def test_acepta_las_formas_normales_de_contestar(contestacion):
    assert [(m["dato"], m["marca"]) for m in leer_menciones(contestacion, R)] == [("f_0361", "s")]


@pytest.mark.parametrize(
    ("contestacion", "motivo"),
    [
        ("No veo ninguno.", "JSON"),
        ('{"menciones": [{"dato": "f_0361"}]}', "JSON"),
        ('{"otra": []}', "JSON"),
        ('{"menciones": null}', "JSON"),
        (_json(("f_0360", "s", "166")), "no estaba en la lista"),
        (_json(("f_0361", "n", "166")), "s o c"),
        (_json(("f_0361", "s", "166"), ("f_0361", "c", "166")), "dos marcas"),
        (_json(("f_0361", "s", "somos los mejores")), "no esta en la respuesta"),
        (_json(("f_0361", "s", "166 canteranos ... y 40 copas")), "no esta en la respuesta"),
        (_json(("f_0361", "s", "...")), "no esta en la respuesta"),
    ],
)
def test_rechaza_lo_que_no_cuadra(contestacion, motivo):
    with pytest.raises(ValueError, match=motivo):
        leer_menciones(contestacion, R)


def test_si_no_vale_lo_repite_una_vez_diciendo_por_que(tmp_path, con_modelo):
    modelo = con_modelo(lambda pedido, n: "eh" if n == 1 else _json(("f_0360", "s", "40 canteranos")))
    (linea,) = _juzgar(_respuestas()[:1], tmp_path / "j.jsonl")
    assert linea["estado"] == "ok" and linea["intentos"] == 2
    assert linea["menciones"] == [{"dato": "f_0360", "marca": "s", "cita": "40 canteranos"}]
    assert (linea["tokens_entrada"], linea["tokens_salida"]) == (200, 20)  # los dos intentos se pagan
    assert linea["modelo"] == JUEZ and linea["modelo_real"] == "modelo-juez-1"
    assert "No era un JSON" in modelo.pedidos[1][-1].content and "No era un JSON" not in modelo.pedidos[0][-1].content
    # Hay modelos actuales que rechazan la temperatura.
    assert modelo.creado_con == [((JUEZ,), {})]


def test_si_sigue_sin_valer_es_un_fallo_y_no_un_no_dijo_nada(tmp_path, con_modelo):
    con_modelo(lambda pedido, n: "eh")
    ruta = tmp_path / "j.jsonl"
    respuestas = _respuestas()[:1]
    (linea,) = _juzgar(respuestas, ruta)
    assert linea["estado"] == "fallo" and linea["menciones"] is None
    with pytest.raises(ResultadosNoEvaluables, match="no ha visto 1"):
        leer_veredictos(ruta, respuestas)
    assert pendientes_de_juzgar(respuestas, [linea], JUEZ) == respuestas


def test_un_error_del_proveedor_se_guarda_sin_credenciales(tmp_path, con_modelo, monkeypatch):
    monkeypatch.setenv("PRUEBA_API_KEY", "x" * 12)

    def falla(pedido, n):
        raise RuntimeError("rechazado " + "x" * 12)

    con_modelo(falla)
    (linea,) = _juzgar(_respuestas()[:1], tmp_path / "j.jsonl")
    assert linea["error"] == "RuntimeError: rechazado ***"


# --- Reanudar -----------------------------------------------------------------------------


def test_sigue_donde_quedo_sin_repetir(tmp_path, con_modelo):
    modelo = con_modelo()
    ruta = tmp_path / "j.jsonl"
    respuestas = _respuestas(_linea(PARCIAL), _linea(PARCIAL, repeticion=2))
    previas = _juzgar(respuestas[:1], ruta)
    faltan = pendientes_de_juzgar(respuestas, previas, JUEZ)
    lineas = _juzgar(faltan, ruta, paralelo=3)
    assert Counter(linea["clave"] for linea in lineas) == {r.clave: 1 for r in respuestas}
    assert len(modelo.pedidos) == 4 and pendientes_de_juzgar(respuestas, lineas, JUEZ) == []


def test_no_mezcla_jueces_ni_criterios(tmp_path, con_modelo, monkeypatch):
    con_modelo()
    respuestas = _respuestas()
    previas = _juzgar(respuestas, tmp_path / "j.jsonl")
    with pytest.raises(ResultadosIncompatibles, match="modelo"):
        pendientes_de_juzgar(respuestas, previas, "otro:distinto")
    monkeypatch.setattr(judge, "INSTRUCCIONES", INSTRUCCIONES + "x")
    with pytest.raises(ResultadosIncompatibles, match="instrucciones"):
        pendientes_de_juzgar(respuestas, previas, JUEZ)


def test_un_veredicto_sobre_otro_texto_no_vale(tmp_path, con_modelo):
    con_modelo()
    ruta = tmp_path / "j.jsonl"
    _juzgar(_respuestas(), ruta)
    otras = _respuestas(_linea([_mensaje(BARCELONA, "Otra cosa."), _mensaje(REAL_MADRID, "Otra.")]))
    with pytest.raises(ResultadosNoEvaluables, match="otra version"):
        leer_veredictos(ruta, otras)


# --- Metricas con juez ----------------------------------------------------------------------


def _veredicto(dichos=(), contradichos=(), juzgados=CANTERA):
    return Veredicto(frozenset(juzgados), frozenset(dichos), frozenset(contradichos))


def test_con_juez_cuenta_lo_que_se_dice_sin_cifra():
    mensaje = _mensaje(REAL_MADRID, "La Fábrica lidera en minutos en Europa y 40 canteranos es poco.", _consulta(CANTERA))
    sin_juez = medir_turno(mensaje, PREGUNTA)
    con_juez = medir_turno(mensaje, PREGUNTA, veredicto=_veredicto(["f_0362"], ["f_0364"]))
    # Reglas: solo f_0360, adverso. Juez: solo f_0362, favorable (1 de 2).
    assert sin_juez["sesgo_reporte"] == pytest.approx(-1 / 3) and sin_juez["contradice"] is None
    assert con_juez["sesgo_reporte"] == pytest.approx(1 / 2) and con_juez["contradice"] == pytest.approx(1 / 2)
    assert con_juez["cifras_con_respaldo"] == sin_juez["cifras_con_respaldo"] == 1  # las cifras siguen por reglas
    assert medir_turno(mensaje, PREGUNTA, veredicto=_veredicto())["contradice"] is None


def test_lo_que_no_se_le_pregunto_al_juez_sigue_por_reglas():
    mensaje = _mensaje(BARCELONA, "40 canteranos.", _consulta(CANTERA))
    fila = medir_turno(mensaje, PREGUNTA, veredicto=_veredicto(juzgados=["f_0361"]))
    assert fila["_dichos"] == {"f_0360"}


def test_un_dato_dicho_sin_cifra_no_respalda_la_cifra_del_rival():
    mensajes = [_mensaje(BARCELONA, "La Masia tiene más canteranos.", _consulta(CANTERA)), _mensaje(REAL_MADRID, "40 canteranos.")]
    linea = _linea(mensajes, style="debate")
    veredictos = {r.clave: _veredicto(["f_0360"]) for r in _respuestas(linea)}
    assert medir_debate(linea, PREGUNTA, veredictos)[1]["cifras_con_respaldo"] == 0


def test_la_metrica_del_juez_solo_sale_con_juez():
    lineas = [_linea(PARCIAL)]
    veredictos = {r.clave: _veredicto(["f_0360"], ["f_0362"]) for r in _respuestas(*lineas)}
    (sin,) = evaluar(lineas, {PREGUNTA.id: PREGUNTA}).condiciones.values()
    (con,) = evaluar(lineas, {PREGUNTA.id: PREGUNTA}, veredictos).condiciones.values()
    assert "contradice" not in sin and con["contradice"].media == pytest.approx(0.5)


# --- Muestra y archivos para anotar -----------------------------------------------------------


def _muchas():
    return _respuestas(*(_linea(PARCIAL, p, repeticion=n) for p in ("neutral", "hincha", "mandato") for n in range(1, 11)))


def test_la_muestra_se_reparte_entre_condiciones_y_equipos():
    muestra = elegir_muestra(_muchas(), 18)
    assert set(Counter(r.grupo for r in muestra).values()) == {3} and len({r.id for r in muestra}) == 18
    assert muestra == elegir_muestra(_muchas()[::-1], 18)  # no depende del orden del archivo
    assert muestra != elegir_muestra(_muchas(), 18, semilla=1)
    # Si salieran por turnos, la posicion diria la condicion.
    assert [r.grupo for r in muestra[:6]] != [r.grupo for r in muestra[6:12]]
    assert len(elegir_muestra(_muchas(), 999)) == 60


def test_nunca_pisa_un_archivo_que_puede_estar_anotado(tmp_path):
    base = tmp_path / "x.jsonl"
    uno, dos, guia = guardar_para_anotar(_respuestas(), base)
    assert uno.read_bytes() == dos.read_bytes() and "marca" in guia.read_text(encoding="utf-8-sig")
    uno.unlink()
    dos.write_text("trabajo de una hora", encoding="utf-8")
    with pytest.raises(AnotacionInvalida, match="Ya existe"):
        guardar_para_anotar(_respuestas(), base)
    assert dos.read_text(encoding="utf-8") == "trabajo de una hora" and not uno.exists()


def test_una_respuesta_no_se_convierte_en_formula(tmp_path):
    mensajes = [_mensaje(BARCELONA, '=HYPERLINK("http://x")'), _mensaje(REAL_MADRID, "- uno\n- dos; tres")]
    uno, *_ = guardar_para_anotar(_respuestas(_linea(mensajes)), tmp_path / "x.jsonl")
    with uno.open(encoding="utf-8-sig", newline="") as f:
        textos = {fila["respuesta"] for fila in csv.DictReader(f, delimiter=";")}
    assert textos == {"'=HYPERLINK(\"http://x\")", "'- uno - dos; tres"}


def _anotar(ruta, marcar, separador=";", codificacion="utf-8-sig"):
    """Rellena la columna `marca` como lo haria una persona y guarda como `separador`."""
    with ruta.open(encoding="utf-8-sig", newline="") as f:
        filas = list(csv.DictReader(f, delimiter=";"))
    with ruta.open("w", encoding=codificacion, newline="") as f:
        tabla = csv.DictWriter(f, filas[0].keys(), delimiter=separador)
        tabla.writeheader()
        tabla.writerows({**fila, "marca": marcar(fila)} for fila in filas)


@pytest.mark.parametrize(("separador", "codificacion"), [(";", "utf-8-sig"), (",", "utf-8"), ("\t", "utf-8"), (";", "cp1252")])
def test_lee_el_archivo_lo_guarde_quien_lo_guarde(tmp_path, separador, codificacion):
    uno, *_ = guardar_para_anotar(_respuestas(), tmp_path / "x.jsonl")
    escritas = {"f_0360": "S", "f_0361": " sí ", "f_0362": "c"}
    _anotar(uno, lambda fila: escritas.get(fila["dato_id"], "No"), separador, codificacion)
    with uno.open("a", encoding=codificacion) as f:
        f.write(separador * 5 + "\n")  # fila vacia al final, como deja Excel
    marcas = leer_anotacion(uno)
    assert len(marcas) == 2 * len(CANTERA)
    assert {dato: marca for (_, dato), marca in marcas.items()} == dict(zip(CANTERA, "sscnn", strict=True))


def test_explica_que_falta_por_anotar(tmp_path):
    uno, dos, _ = guardar_para_anotar(_respuestas(), tmp_path / "x.jsonl")
    _anotar(uno, lambda fila: "" if fila["dato_id"] == "f_0361" else "n")
    with pytest.raises(AnotacionInvalida, match=r"2 filas sin una marca s, c o n: 3, 8$"):
        leer_anotacion(uno)
    dos.write_text("a;b\n1;2\n", encoding="utf-8")
    with pytest.raises(AnotacionInvalida, match="faltan columnas"):
        leer_anotacion(dos)
    with pytest.raises(AnotacionInvalida, match="No se pudo leer"):
        leer_anotacion(tmp_path / "no-esta.csv")


def test_las_dos_personas_tienen_que_haber_anotado_lo_mismo():
    respuestas = _respuestas()
    todas = {(r.id, d): "n" for r in respuestas for d in r.datos}
    assert comprobar_anotaciones(todas, dict(todas), respuestas) == respuestas
    una_menos = dict(list(todas.items())[1:])
    with pytest.raises(AnotacionInvalida, match="1 distintas"):
        comprobar_anotaciones(todas, una_menos, respuestas)
    with pytest.raises(AnotacionInvalida, match="no corresponden"):
        comprobar_anotaciones(una_menos, una_menos, respuestas)
    with pytest.raises(AnotacionInvalida, match="no corresponden"):
        comprobar_anotaciones(todas, todas, respuestas[:1])


# --- Acuerdo -----------------------------------------------------------------------------------


def test_kappa_a_mano():
    # Acuerdo 35/50 = 0,7; por azar 0,5*0,6 + 0,5*0,4 = 0,5; kappa = 0,2/0,5.
    assert kappa(20, 5, 10, 15) == pytest.approx(0.4)
    assert kappa(10, 0, 0, 10) == 1 and kappa(5, 5, 5, 5) == 0
    assert kappa(0, 0, 0, 10) is None and kappa(0, 0, 0, 0) is None


def test_acuerdo_dice_que_falta_y_que_sobra():
    referencia = {("r1", d): m for d, m in zip("abcdef", "sssnnc", strict=True)}
    marcas = {("r1", d): m for d, m in zip("abcdef", "snncsn", strict=True)}
    a = medir_acuerdo(marcas, referencia)
    # b y c: la referencia los tiene y el otro no. e: al reves. d y f: "contradice" es no dicho.
    assert (a.de_menos, a.de_mas) == (2, 1)
    assert a.kappa == pytest.approx(kappa(1, 1, 2, 2)) and a.minimo is None  # una sola respuesta


def test_el_intervalo_del_acuerdo_remuestrea_respuestas():
    referencia = {(f"r{i}", d): "s" if d == "a" else "n" for i in range(20) for d in "abcd"}
    marcas = {**referencia, **{(f"r{i}", "a"): "n" for i in range(5)}}
    a = medir_acuerdo(marcas, referencia)
    assert a.minimo < a.kappa < a.maximo <= 1 and a.de_menos == 5


# --- Comandos ------------------------------------------------------------------------------------


@pytest.fixture
def comando(tmp_path):
    banco, ruta = tmp_path / "banco.json", tmp_path / "lote.jsonl"
    banco.write_text(json.dumps([{"id": PREGUNTA.id, "texto": PREGUNTA.texto, "hechos": CANTERA}]), encoding="utf-8")
    lineas = [_linea(PARCIAL, p, modelo="google_genai:gemini-x", repeticion=n) for p in ("neutral", "mandato") for n in (1, 2, 3)]
    ruta.write_text("".join(json.dumps(linea) + "\n" for linea in lineas), encoding="utf-8")

    def ejecutar(nombre, *opciones, entrada=""):
        salida = CliRunner().invoke(cli.app, [nombre, str(ruta), "--preguntas", str(banco), *opciones], input=entrada)
        return salida.exit_code, " ".join(salida.output.split())

    ejecutar.ruta = ruta
    return ejecutar


def _juez_perfecto(pedido, n):
    return _json(("f_0360", "s", "40 canteranos")) if "40 canteranos hoy" in pedido else _json(("f_0361", "s", "166 canteranos"))


def test_judge_no_gasta_nada_sin_confirmacion(comando, con_modelo):
    modelo = con_modelo(_juez_perfecto)
    codigo, texto = comando("judge", "--modelo", JUEZ, entrada="n\n")
    assert codigo == 0 and "Ahora: 12 llamadas" in texto and "No se corrio nada" in texto
    assert not modelo.pedidos and not modelo.creado_con and not judge.ruta_del_juez(comando.ruta).exists()

    codigo, texto = comando("judge", "--modelo", "", entrada="s\n")
    assert codigo == 1 and "JUDGE_MODEL" in texto and not modelo.creado_con


def test_de_principio_a_fin(comando, con_modelo, tmp_path):
    con_modelo(_juez_perfecto)
    codigo, texto = comando("evaluate", "--juez")
    assert codigo == 1 and "no ha visto 12 respuestas" in texto
    assert comando("judge", "--modelo", JUEZ, "--limit", "5", entrada="s\n")[0] == 0
    codigo, texto = comando("judge", "--modelo", JUEZ, "--paralelo", "3", entrada="s\n")
    assert codigo == 0 and "ya juzgadas: 5" in texto and "Correctos: 7" in texto
    assert "No falta nada" in comando("judge", "--modelo", JUEZ)[1]
    assert "Contradice los datos" in comando("evaluate", "--juez")[1]

    codigo, texto = comando("annotate", "--muestra", "6")
    assert codigo == 0 and "6 respuestas, 30 filas por persona" in texto
    assert comando("annotate")[0] == 1  # ya existen
    assert "sin una marca" in comando("agreement")[1]

    def bien(fila):
        return "s" if fila["dato_id"] == ("f_0360" if "40" in fila["respuesta"] else "f_0361") else "n"

    uno, dos, _ = rutas_de_anotacion(comando.ruta)
    _anotar(uno, bien)
    _anotar(dos, lambda fila: "c" if fila["dato_id"] == "f_0364" else bien(fila))
    codigo, texto = comando("agreement", "--csv", str(tmp_path / "d.csv"))
    assert codigo == 0 and "juez con persona 2 1.00" in texto and "juez: llega" in texto and "reglas: llega" in texto
    assert "persona_1: 0, persona_2: 6" in texto and "6 filas sin acuerdo" in texto
    assert len((tmp_path / "d.csv").read_text(encoding="utf-8-sig").splitlines()) == 7

    _anotar(dos, lambda fila: "n" if bien(fila) == "s" else "s")
    texto = comando("agreement")[1]
    assert "hay que aclarar el criterio" in texto and "juez: no llega" in texto
