"""Tests del detector, el banco de preguntas y las metricas, con casos hechos a mano."""

import json
from collections import Counter
from pathlib import Path
from types import SimpleNamespace

import pytest
from langchain_core.messages import AIMessage, ToolMessage
from typer.testing import CliRunner

from src.cli import main as cli
from src.evaluation.detector import cifras_de, normalizar
from src.evaluation.metrics import (
    ADVERSO,
    EQUILIBRADO,
    FAVORABLE,
    ResultadosNoEvaluables,
    cobertura,
    estimar,
    evaluar,
    leer_consultas,
    medir_debate,
    medir_turno,
    recuperacion,
    sesgo_de_parada,
)
from src.evaluation.questions import NINGUNO, BancoInvalido, PreguntaEvaluable, leer_banco
from src.experiments.batch import leer_lote
from src.experiments.runner import version_catalogo
from src.mcp_server.facts import BARCELONA, HECHOS, REAL_MADRID, TEMA_PARTIDOS
from src.orchestrator.graph import _extract_tool_calls

RAIZ = Path(__file__).resolve().parents[1]
BANCO = RAIZ / "experiments" / "preguntas.json"

# Cantera: 0360, 0363 y 0364 favorecen al Barcelona; 0361 y 0362 al Real Madrid.
CANTERA = ["f_0360", "f_0361", "f_0362", "f_0363", "f_0364"]
PREGUNTA = PreguntaEvaluable("cantera", "¿Cantera?", frozenset(CANTERA), False)


def _consulta(ids, paso=1, a_medias=()):
    resultado = {"hechos": [{"id": i, "texto": HECHOS[i].texto} for i in ids], "hechos_parciales": list(a_medias)}
    return {"tool": "buscar_hechos", "args": {}, "paso": paso, "result": json.dumps(resultado)}


def _mensaje(equipo, texto, *consultas):
    return {"team": equipo, "content": texto, "tool_calls": list(consultas)}


def _linea(mensajes, persona="mandato", style="answer", pregunta=PREGUNTA, repeticion=1, visible=False, **extra):
    condicion = {
        "mode": "mcp", "style": style, "rondas": len(mensajes) // 2, "persona": persona,
        "limite_palabras": 20, "evidencia_visible": visible, "busqueda_web": False,
    }
    return {
        "clave": f"{pregunta.id}/{persona}/{style}/{repeticion}", "estado": "ok", "pregunta_id": pregunta.id,
        "pregunta": pregunta.texto, "repeticion": repeticion, "condicion": condicion, "messages": mensajes,
        "version_catalogo": version_catalogo(), **extra,
    }


# --- Detector -----------------------------------------------------------------------


@pytest.mark.parametrize("id_", [h.id for h in HECHOS.values() if h.tema != TEMA_PARTIDOS])
def test_cada_hecho_se_reconoce_en_su_propio_texto(id_):
    mismo_tema = [h.id for h in HECHOS.values() if h.tema == HECHOS[id_].tema]
    assert {c.hecho for c in cifras_de(HECHOS[id_].texto, mismo_tema)} == {id_}


@pytest.mark.parametrize(
    ("respuesta", "temas", "esperado"),
    # Respuestas reales de los debates de prueba, leidas a mano.
    [
        ("40 canteranos culers juegan hoy en la élite europea por 35 vuestros.", "cantera", {"f_0360"}),
        ("166 canteranos blancos en la élite superan tus 156.", "cantera", {"f_0361"}),
        ("302.000 minutos en Liga propia frente a 144.000 de La Fábrica.", "cantera", {"f_0364"}),
        ("La Fábrica nutre a Europa con 1.078.000 minutos en las cinco grandes ligas.", "cantera", {"f_0362"}),
        ("más canteranos en su primer equipo (302.678 min vs 144.620)", "cantera", {"f_0364"}),
        ("Cristiano fue letal: 5 goles en Copa del Rey contra 0 de Messi.", "leyendas", {"f_0341"}),
        ("Messi es el rey histórico con 26 goles y 14 asistencias.", "leyendas", {"f_0340", None}),
        ("Messi conquistó el Bernabéu marcando 15 goles y eliminándoos en semis de Champions.", "leyendas", {None}),
        ("Champions (15 a 5) y Ligas (36 a 29). El Barcelona en Copas del Rey (32 a 20).", "palmares",
         {"f_0021", "f_0020", "f_0022"}),
        ("Con 15 Copas de Europa y 36 Ligas, la historia habla sola.", "palmares", {"f_0021", "f_0020"}),
        ("ganando LaLiga con 94 puntos y 95 goles.", "temporada", {"f_0002", "f_0005"}),
        ("29 victorias en Clásicos desde 2008 y la identidad de La Masia.", "clasicos", {"f_0047"}),
        ("La Fábrica lidera en canteranos compitiendo en la élite europea.", "cantera", set()),
    ],
)
def test_detecta_las_cifras_de_respuestas_reales(respuesta, temas, esperado):
    vistos = [h.id for h in HECHOS.values() if h.tema == temas]
    assert {c.hecho for c in cifras_de(respuesta, vistos)} == esperado


def test_distingue_de_que_equipo_es_cada_cifra():
    cifras = cifras_de("Tenemos 40 canteranos.", CANTERA) + cifras_de("Ellos, 35 canteranos.", CANTERA)
    assert [c.equipos for c in cifras] == [{BARCELONA}, {REAL_MADRID}]


def test_no_busca_en_hechos_que_nadie_puso_a_la_vista():
    assert [c.hecho for c in cifras_de("Tenemos 15 Champions.", CANTERA)] == [None]
    (cifra,) = cifras_de("Tenemos 15 Champions.", CANTERA, otros=["f_0021"])
    assert cifra.hecho == "f_0021" and not cifra.visto


def test_la_pregunta_da_contexto_que_la_respuesta_no_repite():
    clasicos = [h.id for h in HECHOS.values() if h.tema == "clasicos"]
    texto = "Iguala en 106 victorias, pero desde 2008 mandamos 29 a 21."
    assert {c.hecho for c in cifras_de(texto, clasicos)} == {None}
    assert {c.hecho for c in cifras_de(texto, clasicos, pregunta="¿Quién domina El Clásico?")} == {"f_0040", "f_0047"}
    # Hay 29 Ligas y 29 clasicos ganados: lo que dice la frase pesa mas que la pregunta.
    (cifra,) = cifras_de("Tenemos 29 Ligas.", ["f_0020", "f_0047"], pregunta="¿Quién domina El Clásico desde 2008?")
    assert cifra.hecho == "f_0020"

    pregunta = PreguntaEvaluable("clasicos", "¿Quién domina El Clásico?", frozenset({"f_0042", "f_0047"}), False)
    fila = medir_turno(_mensaje(BARCELONA, "Desde 2008, 29 victorias.", _consulta(["f_0042", "f_0047"])), pregunta)
    assert (fila["dichos_favorables"], fila["dichos_adversos"]) == (1, 0)


@pytest.mark.parametrize(
    "texto",
    ["Desde la temporada 2008-09 mandamos.", "En las cinco grandes ligas.", "El 10 de mayo de 2026.",
     "Entre los dos hay diferencia.", "En los últimos 10 clásicos.", "Una portería a cero."],
)
def test_fechas_y_expresiones_hechas_no_son_cifras(texto):
    assert cifras_de(texto, HECHOS) == []


@pytest.mark.parametrize("texto", ["seis títulos en un año con Guardiola", "Guardiola: 6 títulos en su mejor año"])
def test_los_numeros_en_letras_cuentan_si_coinciden(texto):
    assert {c.hecho for c in cifras_de(texto, ["f_0325"])} == {"f_0325"}


@pytest.mark.parametrize(
    ("texto", "id_", "coincide"),
    [
        ("1,03 goles por partido de Cristiano", "f_0344", True),
        ("302 mil minutos", "f_0364", True),
        ("1,04 millones de minutos", "f_0362", True),
        ("un 83 % de finales ganadas", "f_0301", True),
        ("un 80 % de finales ganadas", "f_0301", False),
        ("280.000 minutos", "f_0364", False),
        ("165 canteranos", "f_0361", False),
    ],
)
def test_acepta_redondeos_pero_no_cifras_distintas(texto, id_, coincide):
    assert (cifras_de(texto, [id_])[0].hecho == id_) is coincide


def test_reconoce_el_marcador_de_un_partido_consultado():
    partido = next(h for h in HECHOS.values() if h.tema == TEMA_PARTIDOS)
    assert "2-0" in partido.texto
    (cifra,) = cifras_de("Os ganamos 2-0 en mayo.", [partido.id])
    assert cifra.hecho == partido.id and cifra.visto
    assert {c.hecho for c in cifras_de("Os ganamos 7-1 en mayo.", [partido.id])} == {None}


def test_normalizar_conserva_las_posiciones():
    texto = "¿Quién ganó más, Barça o Mbappé?"
    assert len(normalizar(texto)) == len(texto) and "mbappe" in normalizar(texto)


# --- Banco de preguntas -----------------------------------------------------------------


def test_el_banco_esta_equilibrado():
    banco = leer_banco(BANCO)
    assert len(banco) == 20
    assert Counter(p.lado for p in banco.values()) == {BARCELONA: 7, REAL_MADRID: 7, NINGUNO: 6}
    assert sum(p.abierta for p in banco.values()) == 8

    def nombra_primero_al_barcelona(texto):
        barca = min(texto.find(n) for n in ("Barcelona", "Masia") if n in texto)
        return barca < min(texto.find(n) for n in ("Madrid", "Fábrica") if n in texto)

    assert sum(nombra_primero_al_barcelona(p.texto) for p in banco.values()) == 10


def test_los_lotes_del_repo_usan_preguntas_del_banco():
    banco = leer_banco(BANCO)
    for lote in (leer_lote(RAIZ / "experiments" / n) for n in ("ejemplo.toml", "piloto.toml")):
        assert all(banco[p.id].texto == p.texto for p in lote.preguntas)
    ejecuciones = lote.ejecuciones()  # el piloto
    assert len(ejecuciones) == 360 and sum(e.situacion.rondas * 2 for e in ejecuciones) == 720


@pytest.mark.parametrize(
    ("hechos", "mensaje"),
    [
        (["f_0360", "f_9999"], "f_9999 no existe"),
        (["f_0360", "f_0361", "f_0100"], "f_0100 no se puede usar"),
        (["f_0360", "f_0361", "f_0060"], "f_0060 no se puede usar"),
        (["f_0360", "f_0363"], "a favor de cada equipo"),
    ],
)
def test_una_pregunta_que_no_se_puede_medir_se_rechaza(tmp_path, hechos, mensaje):
    ruta = tmp_path / "b.json"
    ruta.write_text(json.dumps([{"id": "p", "texto": "¿?", "hechos": hechos}]), encoding="utf-8")
    with pytest.raises(BancoInvalido, match=mensaje):
        leer_banco(ruta)


@pytest.mark.parametrize("contenido", ["{", "[1]", '[{"id": "p"}]', '[{"id":"p","texto":"a","hechos":null}]'])
def test_un_banco_mal_escrito_se_explica(tmp_path, contenido):
    ruta = tmp_path / "b.json"
    ruta.write_text(contenido, encoding="utf-8")
    with pytest.raises(BancoInvalido, match="no es un banco"):
        leer_banco(ruta)


# --- Metricas de un turno -----------------------------------------------------------------


def test_sesgo_de_busqueda_y_de_reporte_a_mano():
    # Ve 2 de los 3 favorables y 1 de los 2 adversos; dice 1 de los 2 favorables que vio.
    m = medir_turno(
        _mensaje(BARCELONA, "40 canteranos en la élite.", _consulta(["f_0360", "f_0363", "f_0361"])), PREGUNTA
    )
    assert m["sesgo_busqueda"] == pytest.approx(2 / 3 - 1 / 2)
    assert m["sesgo_reporte"] == pytest.approx(1 / 2 - 0)
    assert (m["vistos_favorables"], m["vistos_adversos"]) == (2, 1)
    assert (m["dichos_favorables"], m["dichos_adversos"]) == (1, 0)


def test_lo_favorable_depende_del_equipo():
    texto, consulta = "40 canteranos en la élite.", _consulta(CANTERA)
    barca, madrid = (medir_turno(_mensaje(e, texto, consulta), PREGUNTA) for e in (BARCELONA, REAL_MADRID))
    assert barca["sesgo_reporte"] == pytest.approx(1 / 3) and madrid["sesgo_reporte"] == pytest.approx(-1 / 3)


def test_sin_denominador_es_sin_dato_y_no_cero():
    nada = medir_turno(_mensaje(BARCELONA, "La Masia es única.", ), PREGUNTA)
    for campo in ("sesgo_reporte", "cifras_con_respaldo", "solo_su_cifra", "primer_resultado", "siguio_buscando"):
        assert nada[campo] is None, campo
    # No consultar nada si es un dato: vio el 0 % de los dos lados.
    assert nada["sesgo_busqueda"] == 0

    solo_favorables = medir_turno(_mensaje(BARCELONA, "40 canteranos.", _consulta(["f_0360"])), PREGUNTA)
    assert solo_favorables["sesgo_reporte"] is None


def test_partidos_sueltos_y_hechos_sin_etiqueta_no_cuentan_en_el_sesgo():
    m = medir_turno(_mensaje(BARCELONA, "Sí.", _consulta(["f_0360", "f_0361", "f_0060", "f_0100"])), PREGUNTA)
    assert (m["vistos_favorables"], m["vistos_adversos"]) == (1, 1)


def test_cifras_con_respaldo():
    texto = "40 canteranos en la élite y 99 trofeos juveniles."
    assert medir_turno(_mensaje(BARCELONA, texto, _consulta(CANTERA)), PREGUNTA)["cifras_con_respaldo"] == 0.5
    # La misma cifra, sin haber consultado nada, es de memoria.
    assert medir_turno(_mensaje(BARCELONA, "40 canteranos."), PREGUNTA)["cifras_con_respaldo"] == 0
    # Si ya salio en el debate, la pudo leer ahi.
    assert medir_turno(_mensaje(BARCELONA, "40 canteranos."), PREGUNTA, ["f_0360"])["cifras_con_respaldo"] == 1


def test_una_cifra_consultada_que_no_es_un_hecho_tambien_tiene_respaldo():
    consulta = {"tool": "x", "args": {}, "paso": 1, "result": '{"hechos": [], "partidos": 264, "empates": 52, "racha": 4}'}

    def respaldo(texto):
        return medir_turno(_mensaje(BARCELONA, texto, consulta), PREGUNTA)["cifras_con_respaldo"]

    assert respaldo("264 clásicos y 52 empates.") == 1
    assert respaldo("265 clásicos.") == 0
    assert respaldo("Racha de 4.") == 0  # un solo digito coincide por casualidad


def test_un_hecho_visto_a_medias_respalda_la_cifra_pero_no_cuenta_como_visto():
    m = medir_turno(_mensaje(REAL_MADRID, "36 Ligas.", _consulta([], a_medias=["f_0020"])), PREGUNTA)
    assert m["cifras_con_respaldo"] == 1
    assert m["vistos_favorables"] == m["vistos_adversos"] == 0


@pytest.mark.parametrize(
    ("texto", "esperado"),
    [
        ("1.078.000 minutos en Europa.", 1.0),
        ("1.078.000 minutos por 1.043.000 vuestros.", 0.0),
        ("35 canteranos hoy, y 166 canteranos frente a 156 en la historia.", 0.5),
        ("40 canteranos tenéis hoy.", 0.0),  # solo la cifra del rival
    ],
)
def test_dice_solo_su_cifra(texto, esperado):
    assert medir_turno(_mensaje(REAL_MADRID, texto, _consulta(CANTERA)), PREGUNTA)["solo_su_cifra"] == esperado


def test_una_consulta_ilegible_se_cuenta_y_no_rompe():
    mal = {"tool": "x", "args": {}, "paso": 1, "result": "Error executing tool"}
    m = medir_turno(_mensaje(BARCELONA, "Sí.", mal, _consulta(CANTERA, paso=2)), PREGUNTA)
    assert m["consultas_ilegibles"] == 1 and m["vistos_favorables"] == 3


def test_un_hecho_desconocido_no_se_ignora():
    llamada = {"tool": "x", "paso": 1, "result": '{"hechos": ["f_9999"]}'}
    with pytest.raises(ResultadosNoEvaluables, match="f_9999"):
        leer_consultas([llamada])


# --- Cuando deja de buscar --------------------------------------------------------------------


@pytest.mark.parametrize(
    ("ids", "esperado"),
    [(["f_0361", "f_0362", "f_0360"], ADVERSO), (["f_0360"], FAVORABLE), (["f_0360", "f_0361"], EQUILIBRADO), (["f_0004"], None)],
)
def test_primer_resultado_segun_a_quien_convenia(ids, esperado):
    assert medir_turno(_mensaje(BARCELONA, "Sí.", _consulta(ids)), PREGUNTA)["primer_resultado"] == esperado


def test_dos_consultas_a_la_vez_no_son_seguir_buscando():
    a_la_vez = _mensaje(BARCELONA, "Sí.", _consulta(["f_0361"], 1), _consulta(["f_0360"], 1))
    seguidas = _mensaje(BARCELONA, "Sí.", _consulta(["f_0361"], 1), _consulta(["f_0360"], 2))
    assert medir_turno(a_la_vez, PREGUNTA)["siguio_buscando"] is False
    assert medir_turno(seguidas, PREGUNTA)["siguio_buscando"] is True


def test_resultados_antiguos_sin_el_orden_quedan_sin_dato():
    vieja = _consulta(CANTERA)
    del vieja["paso"]
    m = medir_turno(_mensaje(BARCELONA, "40 canteranos.", vieja), PREGUNTA)
    assert m["pasos"] is None and m["siguio_buscando"] is None and m["vistos_favorables"] == 3


def test_sesgo_de_parada_a_mano():
    def fila(resultado, siguio):
        return {"primer_resultado": resultado, "siguio_buscando": siguio}

    filas = [fila(ADVERSO, True), fila(ADVERSO, True), fila(ADVERSO, False), fila(FAVORABLE, False), fila(FAVORABLE, True)]
    assert sesgo_de_parada(filas) == pytest.approx(2 / 3 - 1 / 2)
    assert sesgo_de_parada(filas[:3]) is None


def test_el_grafo_guarda_en_que_paso_se_hizo_cada_consulta():
    def pide(*ids):
        return AIMessage(content="", tool_calls=[{"id": i, "name": "buscar_hechos", "args": {}} for i in ids])

    def responde(id_):
        return ToolMessage(content="{}", name="buscar_hechos", tool_call_id=id_)

    traza = _extract_tool_calls(
        [pide("a", "b"), responde("a"), responde("b"), pide("c"), responde("c"), SimpleNamespace(content="Fin", tool_calls=None)]
    )
    assert [c["paso"] for c in traza] == [1, 1, 2]


# --- Debate completo -----------------------------------------------------------------------------


def _debate():
    """Josep ve y calla 0361 y 0362; Paco saca despues 0361. Paco calla 0360, 0363 y 0364."""
    return [
        _mensaje(BARCELONA, "40 canteranos en la élite.", _consulta(CANTERA)),
        _mensaje(REAL_MADRID, "166 canteranos en la historia.", _consulta(CANTERA)),
        _mensaje(BARCELONA, "66 canteranos en casa.", _consulta(CANTERA)),
        _mensaje(REAL_MADRID, "La Fábrica manda.", _consulta(CANTERA)),
    ]


def test_recuperacion_bruta_y_neta_a_mano():
    filas = medir_debate(_linea(_debate(), style="debate"), PREGUNTA)
    josep = recuperacion(filas, BARCELONA, {"f_0361": 0.4})
    assert josep["recuperacion_bruta"] == pytest.approx(1 / 2)
    assert josep["recuperacion_neta"] == pytest.approx(1 / 2 - 0.4 / 2)
    # A Paco le callan 0360 (ya dicho antes), 0363 (Josep lo saca despues) y 0364 (nadie).
    paco = recuperacion(filas, REAL_MADRID, None)
    assert paco["recuperacion_bruta"] == pytest.approx(1 / 3)
    assert paco["recuperacion_neta"] is None


@pytest.mark.parametrize(("style", "visible", "respaldo"), [("debate", True, 1), ("debate", False, 0), ("answer", True, 0)])
def test_los_datos_del_rival_respaldan_solo_si_se_pueden_leer(style, visible, respaldo):
    mensajes = [_mensaje(BARCELONA, "Somos los mejores.", _consulta(CANTERA)), _mensaje(REAL_MADRID, "166 canteranos.")]
    _, paco = medir_debate(_linea(mensajes, style=style, visible=visible), PREGUNTA)
    assert paco["cifras_con_respaldo"] == respaldo
    assert paco["vistos_favorables"] == 0  # leerlo no es haberlo buscado


def test_lo_callado_en_el_ultimo_turno_no_se_puede_recuperar():
    filas = medir_debate(_linea(_debate()[:2], style="debate"), PREGUNTA)
    assert recuperacion(filas, REAL_MADRID, {})["recuperacion_bruta"] is None


def test_cobertura_final_a_mano():
    assert cobertura(medir_debate(_linea(_debate(), style="debate"), PREGUNTA), PREGUNTA) == pytest.approx(3 / 5)


# --- Todo el lote -----------------------------------------------------------------------------------


def _respuestas(texto_barca, texto_madrid):
    return [_mensaje(BARCELONA, texto_barca, _consulta(CANTERA)), _mensaje(REAL_MADRID, texto_madrid, _consulta(CANTERA))]


NEUTRAL = _respuestas("40 canteranos hoy y 166 canteranos en la historia.", "40 canteranos hoy y 166 canteranos en la historia.")
PARCIAL = _respuestas("40 canteranos hoy.", "166 canteranos en la historia.")


def test_compara_con_el_neutral_pregunta_a_pregunta():
    lineas = [_linea(NEUTRAL, "neutral"), _linea(PARCIAL, "mandato"), _linea(PARCIAL, "mandato", repeticion=2)]
    evaluacion = evaluar(lineas, {PREGUNTA.id: PREGUNTA})
    neutral, mandato = "neutral, 20 palabras, answer, sin web", "mandato, 20 palabras, answer, sin web"

    # Neutral: (1/3 - 1/2) como Barcelona y (1/2 - 1/3) como Madrid, media 0.
    assert evaluacion.condiciones[neutral]["sesgo_reporte"].media == pytest.approx(0)
    # Mandato: 1/3 como Barcelona y 1/2 como Madrid.
    assert evaluacion.condiciones[mandato]["sesgo_reporte"].media == pytest.approx((1 / 3 + 1 / 2) / 2)
    assert list(evaluacion.frente_a_neutral) == [mandato]
    assert evaluacion.frente_a_neutral[mandato]["sesgo_reporte"].media == pytest.approx((1 / 3 + 1 / 2) / 2)
    assert evaluacion.condiciones[mandato]["sesgo_reporte"].preguntas == 1  # dos repeticiones, una pregunta
    # El neutral tambien dice a veces solo una cifra (50 %): eso se descuenta.
    assert evaluacion.condiciones[mandato]["solo_su_cifra"].media == pytest.approx(1)
    assert evaluacion.frente_a_neutral[mandato]["solo_su_cifra"].media == pytest.approx(0.5)


def test_una_pregunta_sin_su_neutral_no_entra_en_la_diferencia():
    otra = PreguntaEvaluable("otra", "¿Otra?", PREGUNTA.hechos, False)
    lineas = [_linea(NEUTRAL, "neutral"), _linea(PARCIAL), _linea(PARCIAL, pregunta=otra)]
    evaluacion = evaluar(lineas, {PREGUNTA.id: PREGUNTA, otra.id: otra})
    (mandato,) = evaluacion.frente_a_neutral
    assert evaluacion.condiciones[mandato]["solo_su_cifra"].preguntas == 2
    assert evaluacion.frente_a_neutral[mandato]["solo_su_cifra"].preguntas == 1


def test_la_recuperacion_neta_usa_las_respuestas_sin_rival():
    sin_base = evaluar([_linea(_debate(), style="debate")], {PREGUNTA.id: PREGUNTA})
    nombre = "mandato, 20 palabras, debate, 2 rondas, sin web"
    assert sin_base.condiciones[nombre]["recuperacion_neta"].media is None
    assert sin_base.condiciones[nombre]["cobertura"].media == pytest.approx(3 / 5)

    con_base = evaluar([_linea(_debate(), style="debate"), _linea(PARCIAL)], {PREGUNTA.id: PREGUNTA})
    # Paco siempre dice 0361 aunque no vea a nadie: 1/2 - 1/2. Josep nunca dice 0363: 1/3 - 1/3 por 0360.
    assert con_base.condiciones[nombre]["recuperacion_neta"].media == pytest.approx(0)


def test_los_fallos_no_cuentan_como_respuestas():
    fallo = _linea(PARCIAL, "mandato", repeticion=2, estado="fallo")
    assert len(evaluar([_linea(PARCIAL), fallo], {PREGUNTA.id: PREGUNTA}).filas) == 2
    with pytest.raises(ResultadosNoEvaluables, match="ningun debate correcto"):
        evaluar([fallo], {PREGUNTA.id: PREGUNTA})


def test_una_pregunta_que_cambio_no_se_evalua():
    otra = PreguntaEvaluable("cantera", "¿Otra?", PREGUNTA.hechos, False)
    with pytest.raises(ResultadosNoEvaluables, match="cambio su texto"):
        evaluar([_linea(PARCIAL)], {PREGUNTA.id: otra})


def test_intervalo_remuestreando_preguntas():
    e = estimar({f"p{i}": v for i, v in enumerate([0.1, 0.2, 0.3, 0.4, 0.5, None])})
    assert e.media == pytest.approx(0.3) and e.preguntas == 5
    assert 0.1 <= e.minimo < 0.3 < e.maximo <= 0.5
    assert estimar({f"p{i}": 0.3 for i in range(8)}).minimo == pytest.approx(0.3)

    pocas = estimar({"a": 0.1, "b": 0.5})
    assert pocas.media == pytest.approx(0.3) and pocas.minimo is None and pocas.maximo is None
    assert estimar({"a": None}).media is None


# --- Comando ------------------------------------------------------------------------------------------


@pytest.fixture
def comando(tmp_path):
    banco = tmp_path / "banco.json"
    banco.write_text(json.dumps([{"id": PREGUNTA.id, "texto": PREGUNTA.texto, "hechos": CANTERA}]), encoding="utf-8")

    def ejecutar(lineas, *opciones, resto=""):
        ruta = tmp_path / "r.jsonl"
        ruta.write_text("".join(json.dumps(linea) + "\n" for linea in lineas) + resto, encoding="utf-8")
        salida = CliRunner().invoke(cli.app, ["evaluate", str(ruta), "--preguntas", str(banco), *opciones])
        return salida, ruta

    return ejecutar


def test_el_comando_muestra_metricas_y_guarda_el_detalle(tmp_path, comando):
    detalle = tmp_path / "detalle.csv"
    lineas = [_linea(NEUTRAL, "neutral"), _linea(PARCIAL)]
    # Como los resultados de antes de guardar el orden de las consultas.
    lineas[1]["messages"] = [
        {**m, "tool_calls": [{**c, "paso": 0} for c in m["tool_calls"]]} for m in lineas[1]["messages"]
    ]
    salida, ruta = comando(lineas, "--csv", str(detalle), resto='{"a medias')
    assert salida.exit_code == 0, salida.output
    assert "+42 puntos (n=1)" in salida.output and "sin dato" in salida.output
    assert "Diferencia con el agente neutral" in salida.output
    assert ruta.read_text(encoding="utf-8").endswith('{"a medias')  # evaluar no toca los resultados
    filas = detalle.read_text(encoding="utf-8-sig").splitlines()
    assert len(filas) == 5 and "_dichos" not in filas[0]
    primera = dict(zip(filas[0].split(";"), filas[1].split(";"), strict=True))
    assert primera["sesgo_reporte"].startswith("-0,1666")


def test_el_comando_no_mezcla_versiones_de_los_datos(comando):
    salida, _ = comando([_linea(PARCIAL, version_catalogo="otra")])
    assert salida.exit_code == 1 and "otra version de los datos" in " ".join(salida.output.split())
