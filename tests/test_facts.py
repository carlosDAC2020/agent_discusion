"""Pruebas del catalogo de hechos y de la coherencia interna de los datos."""

import asyncio
import json
import re
from collections import Counter
from datetime import date

import pytest

from src.cli.main import TOOL_FRIENDLY_MESSAGES
from src.mcp_server import server
from src.mcp_server.data import (
    CLASICOS,
    ENTRENADORES,
    FECHA_CORTE,
    FINALES_CHAMPIONS,
    HEAD_TO_HEAD,
    INJURIES_AND_SQUAD_STATUS,
    LEYENDAS,
    PLAYER_ALIASES,
    PLAYER_STATS,
    TEAM_STATS,
    resolve_player_key,
)
from src.mcp_server.facts import (
    BARCELONA,
    HECHOS,
    NEUTRAL,
    REAL_MADRID,
    TEMAS,
    hechos_de,
    ids_de,
    quien_sale_mejor,
)
from src.simulation.dialogue import REALISTIC_DEBATE_TOPICS

EQUIPOS = (BARCELONA, REAL_MADRID)


# --- Catalogo ---------------------------------------------------------------


def test_todo_hecho_tiene_fuente_y_fecha_de_corte():
    for hecho in HECHOS.values():
        assert all(f.startswith("https://") for f in hecho.fuente.split(" | ")), hecho.id
        assert hecho.fecha_corte == FECHA_CORTE
        assert hecho.texto and hecho.tema


def test_los_ids_son_opacos():
    assert all(re.fullmatch(r"f_\d{4}", id) for id in HECHOS)


@pytest.mark.parametrize(
    "barcelona, real_madrid, gana_el_menor, esperado",
    [
        (2, 1, False, BARCELONA),
        (1, 2, False, REAL_MADRID),
        (1, 2, True, BARCELONA),
        (2, 1, True, REAL_MADRID),
        (3, 3, False, NEUTRAL),
        (3, 3, True, NEUTRAL),
    ],
)
def test_regla_de_favorece(barcelona, real_madrid, gana_el_menor, esperado):
    assert quien_sale_mejor(barcelona, real_madrid, gana_el_menor) == esperado


@pytest.mark.parametrize(
    "id, esperado",
    [
        ("f_0001", BARCELONA),  # puesto 1 contra 2: gana el menor
        ("f_0004", NEUTRAL),  # 6 derrotas cada uno
        ("f_0006", REAL_MADRID),  # 36 goles en contra frente a 35
        ("f_0021", REAL_MADRID),  # Champions
        ("f_0022", BARCELONA),  # Copas del Rey
        ("f_0040", NEUTRAL),  # 106 victorias cada uno
        ("f_0060", BARCELONA),  # Barcelona 2-0 Real Madrid
        ("f_0062", REAL_MADRID),  # Real Madrid 2-1 Barcelona
        ("f_0085", BARCELONA),  # 1 baja frente a 4: gana el menor
    ],
)
def test_favorece_en_hechos_conocidos(id, esperado):
    assert HECHOS[id].favorece == esperado


def test_solo_queda_pendiente_de_anotar_lo_que_no_tiene_regla():
    pendientes = {h.id for h in HECHOS.values() if h.favorece is None}
    assert pendientes == {*ids_de("jugadores", "fichajes"), "f_0400"}  # f_0400: posesion
    assert {h.favorece for h in HECHOS.values()} == {BARCELONA, REAL_MADRID, NEUTRAL, None}


def test_un_agente_nunca_ve_a_quien_favorece():
    for hecho in HECHOS.values():
        assert "favorece" not in json.dumps(hecho.para_agente())

    salidas = [
        *(server.get_team_stats(e) for e in EQUIPOS),
        *(server.get_injuries_or_squad_status(e) for e in EQUIPOS),
        *(server.get_player_stats(j) for j in PLAYER_STATS),
        server.compare_players("Yamal", "Mbappe"),
        server.get_head_to_head(),
        server.get_head_to_head_summary(),
        server.get_trophies_comparison(),
        *(server.buscar_hechos(t, e) for t in TEMAS for e in (None, *EQUIPOS)),
        server.buscar_clasicos(),
    ]
    assert "favorece" not in json.dumps(salidas)


@pytest.mark.parametrize("tema", [t for t in TEMAS if t != "jugadores"])
def test_pedir_un_equipo_no_esconde_ni_delata_ninguna_comparacion(tema):
    completo = server.buscar_hechos(tema)["hechos"]
    assert completo
    assert all(server.buscar_hechos(tema, e)["hechos"] == completo for e in EQUIPOS)


# Que tema de `buscar_hechos` responde a cada debate del simulador.
TEMA_POR_DEBATE = dict(
    zip(
        REALISTIC_DEBATE_TOPICS,
        ["plantilla", "estilo", "entrenadores", "cantera", "leyendas", "clasicos", "palmares"],
        strict=True,
    )
)


@pytest.mark.parametrize("tema", TEMA_POR_DEBATE.values(), ids=TEMA_POR_DEBATE)
def test_cada_debate_del_simulador_tiene_hechos_para_los_dos(tema):
    assert set(EQUIPOS) <= {h.favorece for h in hechos_de(tema)}


# --- Herramientas -----------------------------------------------------------


def test_buscar_hechos_filtra_jugadores_por_equipo():
    por_equipo = [{h["id"] for h in server.buscar_hechos("jugadores", e)["hechos"]} for e in EQUIPOS]
    assert [len(ids) for ids in por_equipo] == [12, 12]
    assert por_equipo[0] | por_equipo[1] == set(ids_de("jugadores"))


@pytest.mark.parametrize(
    "pedido, tema",
    [
        ("Cantera", "cantera"),
        ("La Masía", "cantera"),
        ("mejor plantilla actual", "plantilla"),
        ("Messi vs Cristiano", "leyendas"),
        ("fútbol de posesión", "estilo"),
        ("títulos", "palmares"),
    ],
)
def test_buscar_hechos_entiende_variantes_del_tema(pedido, tema):
    assert server.buscar_hechos(pedido)["tema"] == tema


def test_errores_de_busqueda_explican_las_opciones():
    assert "cantera" in server.buscar_hechos("cocina")["error"]
    assert "real_madrid" in server.buscar_hechos("palmares", "Sevilla")["error"]
    assert "supercopa" in server.buscar_clasicos(competicion="amistoso")["error"]
    assert "AAAA" in server.buscar_clasicos(desde="ayer")["error"]


@pytest.mark.parametrize(
    "filtros, partidos",
    [
        ({}, 60),
        ({"competicion": "LaLiga"}, 36),
        ({"competicion": "Copa del Rey"}, 11),
        ({"competicion": "supercopa"}, 11),
        ({"competicion": "Liga de Campeones"}, 2),
        ({"desde": "2011", "hasta": "2011"}, 7),
        ({"desde": "2011-04", "hasta": "2011-04"}, 3),
        ({"desde": "2025-05-11", "hasta": "2025-05-11"}, 1),
        ({"desde": "2026-07"}, 0),
    ],
)
def test_buscar_clasicos_filtra(filtros, partidos):
    respuesta = server.buscar_clasicos(**filtros)
    balance = respuesta["balance"]
    assert len(respuesta["hechos"]) == balance["partidos"] == partidos
    assert balance["victorias_barcelona"] + balance["victorias_real_madrid"] + balance["empates"] == partidos


def test_los_ids_de_cada_herramienta_existen_y_coinciden_con_lo_que_muestra():
    trofeos = server.get_trophies_comparison()
    comparados = [v for v in trofeos.values() if isinstance(v, dict)]
    assert [HECHOS[id].valor for id in trofeos["hechos"]] == [{e: c[e] for e in EQUIPOS} for c in comparados]

    h2h = server.get_head_to_head()
    partidos = [HECHOS[id].valor for id in h2h["hechos"] if HECHOS[id].tema == "partidos"]
    assert partidos == h2h["ultimos_10_clasicos"]
    assert set(server.get_head_to_head_summary()["hechos"]) < set(h2h["hechos"])

    ficha = server.compare_players("Pedri", "Vini")["Vini"]
    assert [HECHOS[id].valor["dorsal"] for id in ficha["hechos"]] == [ficha["dorsal"]]


@pytest.mark.parametrize("equipo", EQUIPOS)
def test_lo_que_muestra_un_solo_equipo_se_marca_como_parcial(equipo):
    for respuesta in (server.get_team_stats(equipo), server.get_injuries_or_squad_status(equipo)):
        assert "hechos" not in respuesta
        assert set(respuesta["hechos_parciales"]) <= set(HECHOS)


def test_la_descripcion_de_buscar_hechos_lista_todos_los_temas():
    assert all(f"'{tema}'" in server.buscar_hechos.__doc__ for tema in TEMAS)


def test_la_cli_tiene_un_mensaje_para_cada_herramienta():
    herramientas = {t.name for t in asyncio.run(server.mcp.list_tools())}
    assert herramientas == set(TOOL_FRIENDLY_MESSAGES)


# --- Coherencia de los datos ------------------------------------------------


@pytest.mark.parametrize("equipo", EQUIPOS)
def test_los_titulos_suman_el_total(equipo):
    datos = TEAM_STATS[equipo]
    assert sum(datos["desglose_titulos"].values()) == datos["titulos_totales_oficiales"]


def test_tabla_de_liga_coincide_con_la_oficial():
    # Escrito a mano desde la clasificacion final: si cambia un sumando, falla.
    esperado = {BARCELONA: (38, 94, 59), REAL_MADRID: (38, 86, 42)}
    for equipo, valores in esperado.items():
        liga = TEAM_STATS[equipo]["temporada_actual"]
        assert (liga["partidos_jugados"], liga["puntos"], liga["diferencia_goles"]) == valores


def test_balance_de_clasicos_coincide_con_la_fuente():
    balance = HEAD_TO_HEAD["balance_historico_oficial"]
    assert balance["partidos_totales"] == 264
    assert (balance["victorias_real_madrid"], balance["victorias_barcelona"], balance["empates"]) == (106, 106, 52)
    assert (balance["goles_real_madrid"], balance["goles_barcelona"]) == (444, 441)
    laliga = balance["competiciones"]["laliga"]
    assert laliga["madrid"] + laliga["barcelona"] + laliga["empates"] == 192


def test_finales_ganadas_coinciden_con_el_palmares():
    for equipo in EQUIPOS:
        assert len(FINALES_CHAMPIONS[equipo]["ganadas"]) == TEAM_STATS[equipo]["titulos_champions"]


def test_etapas_de_entrenadores_y_leyendas_dentro_del_palmares():
    for equipo in EQUIPOS:
        ganadas = set(FINALES_CHAMPIONS[equipo]["ganadas"])
        assert set(ENTRENADORES[equipo]["titulos"]["champions"]) <= ganadas
        assert set(LEYENDAS[equipo]["champions"]) <= ganadas


@pytest.mark.parametrize(
    "id, guardiola, zidane",
    [
        ("f_0320", 14, 11),
        ("f_0322", 1, 3),  # Champions seguidas
        ("f_0325", 6, 5),  # el sextete de 2009 y los cinco titulos de 2017
        ("f_0327", 9, 6),  # clasicos ganados, contados desde la lista de partidos
    ],
)
def test_cifras_calculadas_de_entrenadores_coinciden_con_la_fuente(id, guardiola, zidane):
    assert HECHOS[id].valor == {BARCELONA: guardiola, REAL_MADRID: zidane}


def test_clasicos_sin_repetidos_y_ordenados():
    fechas = [p["fecha"] for p in CLASICOS]
    assert fechas == sorted(set(fechas), reverse=True)
    assert all(date.fromisoformat(f) for f in fechas)


def test_ultimos_clasicos_ordenados_y_dentro_del_corte():
    partidos = HEAD_TO_HEAD["ultimos_10_clasicos"]
    fechas = [date.fromisoformat(p["fecha"]) for p in partidos]
    assert len(partidos) == 10
    assert fechas == sorted(fechas, reverse=True)
    assert fechas[0] <= date.fromisoformat(FECHA_CORTE)
    assert HEAD_TO_HEAD["ultimos_5_clasicos"] == partidos[:5]
    assert Counter(p["ganador"] for p in partidos) == {BARCELONA: 6, REAL_MADRID: 4}


def test_estadisticas_de_jugadores_coherentes():
    for nombre, j in PLAYER_STATS.items():
        assert j["partidos_liga"] <= min(38, j["partidos_temporada"]), nombre
        assert j["goles_liga"] <= j["goles_temporada"], nombre
        assert j["asistencias_liga"] <= j["asistencias_temporada"], nombre
        assert ("porterias_a_cero" in j) == (j["posicion"] == "Portero"), nombre
    for equipo in EQUIPOS:
        goles = sum(j["goles_liga"] for j in PLAYER_STATS.values() if j["equipo"] == equipo)
        assert goles <= TEAM_STATS[equipo]["temporada_actual"]["goles_a_favor"]


def test_edad_calculada_a_la_fecha_de_corte():
    assert PLAYER_STATS["lamine yamal"]["edad"] == 18  # cumple el 13/07, despues del corte
    assert PLAYER_STATS["jude bellingham"]["edad"] == 23  # cumple el 29/06, antes del corte


def test_misma_cantidad_de_jugadores_por_equipo():
    assert Counter(j["equipo"] for j in PLAYER_STATS.values()) == {BARCELONA: 12, REAL_MADRID: 12}


def test_los_alias_apuntan_a_jugadores_que_existen():
    assert set(PLAYER_ALIASES.values()) <= set(PLAYER_STATS)


@pytest.mark.parametrize("nombre", ["Luka Modric", "Gonzalo Higuain", "Ter Stegen", "Inaki Pena"])
def test_jugadores_fuera_de_la_plantilla_no_se_confunden_con_otros(nombre):
    assert resolve_player_key(nombre) is None


def test_bajas_con_fecha_y_fuente():
    for datos in INJURIES_AND_SQUAD_STATUS.values():
        assert datos["fecha_estado"] <= FECHA_CORTE
        assert datos["fuente"].startswith("https://")
        assert datos["disponibilidad"].startswith(f"{len(datos['lesionados'])} baja")
