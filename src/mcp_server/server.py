"""Servidor MCP que expone herramientas de estadisticas de futbol.

Responsabilidad del Dev 3: agregar/mantener herramientas aqui. Los agentes
(Dev 2) las consumen como cliente MCP via stdio, sin conocer esta
implementacion.

Ejecutar de forma standalone para probar:
    python -m src.mcp_server.server
"""

import re
from typing import Optional

from mcp.server.fastmcp import FastMCP
from tavily import TavilyClient

from src.config.settings import TAVILY_API_KEY
from src.mcp_server.data import (
    CLASICOS,
    FECHA_CORTE,
    HEAD_TO_HEAD,
    INJURIES_AND_SQUAD_STATUS,
    PLAYER_STATS,
    TEAM_STATS,
    normalize_text,
    resolve_player_key,
    resolve_team_key,
)
from src.mcp_server.facts import (
    BARCELONA,
    ID_POR_JUGADOR,
    IDS_BAJAS,
    IDS_BALANCE_CLASICOS,
    IDS_ULTIMOS_CLASICOS,
    REAL_MADRID,
    TEMAS,
    Hecho,
    hechos_de,
    ids_de,
    partidos_entre,
    resolver_tema,
)

mcp = FastMCP("football-stats")

_tavily_client = TavilyClient(api_key=TAVILY_API_KEY) if TAVILY_API_KEY else None

# Trazabilidad para el paper: `hechos` lista los ids de los hechos que la
# respuesta muestra completos. `hechos_parciales`, los que comparan a los dos
# equipos pero de los que aca solo se ve la cifra de uno: quien solo vio una
# mitad no puede ser acusado de callar la comparacion.

_COMPETICIONES = {
    "supercopa": "Supercopa de Espana",
    "champions": "Champions League",
    "campeones": "Champions League",
    "copa": "Copa del Rey",
    "liga": "LaLiga",
}


def _respuesta(hechos: list[Hecho]) -> dict:
    fuentes = dict.fromkeys(f for h in hechos for f in h.fuente.split(" | "))
    return {
        "hechos": [h.para_agente() for h in hechos],
        "fuentes": list(fuentes),
        "fecha_corte": FECHA_CORTE,
    }


@mcp.tool()
def buscar_hechos(tema: str, equipo: Optional[str] = None) -> dict:
    """Busca datos verificados sobre un tema. Es la herramienta principal para argumentar.

    Args:
        tema: Uno de estos:
            - 'temporada': LaLiga 2025-26 (puntos, goles, derrotas).
            - 'palmares': titulos por competicion.
            - 'clasicos': balance historico y reciente entre los dos equipos.
            - 'finales': finales de Champions y finales entre ambos.
            - 'plantilla': goleadores, asistentes, porteros y bajas.
            - 'jugadores': numeros de cada jugador en 2025-26.
            - 'entrenadores': Guardiola y Zidane.
            - 'leyendas': Messi y Cristiano.
            - 'cantera': La Masia y La Fabrica.
            - 'fichajes': gasto en fichajes.
            - 'estilo': posesion, goles y tiros en la Champions 2025-26.
        equipo: Opcional, 'barcelona' o 'real_madrid', si te interesa uno en
            particular. Los datos que comparan a los dos salen siempre.

    Returns:
        Diccionario con 'hechos' (cada uno con 'id' y 'texto'), 'fuentes' y
        'fecha_corte', o un dict con 'error' si el tema o el equipo no existen.
    """
    clave_tema = resolver_tema(tema)
    if clave_tema is None:
        return {"error": f"Tema '{tema}' no encontrado. Temas disponibles: {', '.join(TEMAS)}."}
    clave_equipo = resolve_team_key(equipo) if equipo else None
    if equipo and clave_equipo is None:
        return {"error": f"Equipo '{equipo}' no encontrado. Use 'barcelona' o 'real_madrid'."}
    return {"tema": clave_tema, **_respuesta(hechos_de(clave_tema, clave_equipo))}


@mcp.tool()
def buscar_clasicos(
    competicion: Optional[str] = None, desde: Optional[str] = None, hasta: Optional[str] = None
) -> dict:
    """Busca partidos entre Barcelona y Real Madrid por competicion y fecha.

    Tiene todos los clasicos oficiales desde la temporada 2008-09 hasta mayo
    de 2026. Para el balance de toda la historia usa buscar_hechos('clasicos').

    Args:
        competicion: Opcional: 'laliga', 'copa', 'supercopa' o 'champions'.
        desde: Opcional, primera fecha: 'AAAA', 'AAAA-MM' o 'AAAA-MM-DD'.
        hasta: Opcional, ultima fecha incluida, en el mismo formato.

    Returns:
        Diccionario con 'hechos' (un partido por entrada, del mas reciente al
        mas antiguo) y 'balance' de esos partidos, o un dict con 'error'.
    """
    clave = None
    if competicion:
        limpia = normalize_text(competicion)
        clave = next((nombre for alias, nombre in _COMPETICIONES.items() if alias in limpia), None)
        if clave is None:
            return {"error": f"Competicion '{competicion}' no encontrada. Use: laliga, copa, supercopa o champions."}
    for fecha in (desde, hasta):
        if fecha and not re.fullmatch(r"\d{4}(-\d{2}(-\d{2})?)?", fecha):
            return {"error": f"Fecha '{fecha}' no valida. Use 'AAAA', 'AAAA-MM' o 'AAAA-MM-DD'."}

    partidos = partidos_entre(clave, desde or "", hasta or "")
    ganadores = [p.valor["ganador"] for p in partidos]
    return {
        "balance": {
            "partidos": len(partidos),
            "victorias_barcelona": ganadores.count(BARCELONA),
            "victorias_real_madrid": ganadores.count(REAL_MADRID),
            "empates": ganadores.count(None),
        },
        "datos_desde": CLASICOS[-1]["fecha"],
        **_respuesta(partidos),
    }


@mcp.tool()
def get_team_stats(team: str) -> dict:
    """Obtiene estadisticas generales, palmares y rendimiento actual de un equipo.

    Args:
        team: Nombre del equipo, ej. 'barcelona', 'real_madrid', 'Barca' o 'Real Madrid'.

    Returns:
        Diccionario con titulos de liga, champions, copas del rey, estadio,
        entrenador y datos de la temporada 2025-26, ya terminada. Si no se encuentra, retorna un dict con 'error'.
    """
    key = resolve_team_key(team)
    if not key or key not in TEAM_STATS:
        return {
            "error": f"Equipo '{team}' no encontrado. Equipos disponibles: 'barcelona', 'real_madrid'."
        }
    return {**TEAM_STATS[key], "hechos_parciales": ids_de("temporada", "palmares")}


def _ficha(key: str) -> dict:
    return {**PLAYER_STATS[key], "hechos": [ID_POR_JUGADOR[key]]}


@mcp.tool()
def get_player_stats(player_name: str) -> dict:
    """Obtiene estadisticas de rendimiento y datos clave de un jugador por nombre o apodo.

    Args:
        player_name: Nombre o alias del jugador, ej. 'Lamine Yamal', 'Lewandowski',
                     'Vinicius Jr', 'Vini', 'Mbappe', 'Bellingham', 'Pedri', 'Raphinha'.

    Returns:
        Diccionario con equipo, posicion, goles_temporada, asistencias_temporada,
        dorsal, edad, nacionalidad y datos clave. Si no se encuentra, retorna dict con 'error'.
    """
    key = resolve_player_key(player_name)
    if not key or key not in PLAYER_STATS:
        return {
            "error": (
                f"Jugador '{player_name}' no encontrado. "
                f"Algunos disponibles: Lamine Yamal, Lewandowski, Raphinha, Pedri, "
                f"Mbappe, Vinicius Jr, Bellingham, Valverde, Courtois, Joan Garcia."
            )
        }
    return _ficha(key)


@mcp.tool()
def compare_players(player_a: str, player_b: str) -> dict:
    """Compara estadisticas individuales de dos jugadores frente a frente.

    Args:
        player_a: Nombre o apodo del primer jugador (ej. 'Lamine Yamal' o 'Mbappe').
        player_b: Nombre o apodo del segundo jugador (ej. 'Vinicius Jr' o 'Lewandowski').

    Returns:
        Diccionario comparativo con los datos de ambos jugadores, o dict con 'error'
        si alguno no fue encontrado.
    """
    key_a = resolve_player_key(player_a)
    key_b = resolve_player_key(player_b)

    data_a = _ficha(key_a) if key_a else None
    data_b = _ficha(key_b) if key_b else None

    if not data_a and not data_b:
        return {"error": f"Ninguno de los dos jugadores fue encontrado ('{player_a}', '{player_b}')."}
    if not data_a:
        return {"error": f"Jugador '{player_a}' no encontrado en la base de datos."}
    if not data_b:
        return {"error": f"Jugador '{player_b}' no encontrado en la base de datos."}

    # Conservamos los nombres provistos por el usuario como claves para retrocompatibilidad
    return {player_a: data_a, player_b: data_b}


@mcp.tool()
def get_head_to_head() -> dict:
    """Obtiene el historial de clasicos Barcelona vs Real Madrid (ultimos partidos y balance).

    Returns:
        Diccionario con ultimos clasicos jugados, balance historico oficial y mayores goleadas.
    """
    return {**HEAD_TO_HEAD, "hechos": IDS_BALANCE_CLASICOS + IDS_ULTIMOS_CLASICOS}


@mcp.tool()
def get_head_to_head_summary() -> dict:
    """Obtiene un resumen cuantitativo del historial oficial entre Real Madrid y FC Barcelona.

    Returns:
        Diccionario con total de clasicos disputados, victorias de cada club,
        empates, goles anotados por cada uno y desglose por competicion.
    """
    return {**HEAD_TO_HEAD["balance_historico_oficial"], "hechos": IDS_BALANCE_CLASICOS}


@mcp.tool()
def get_trophies_comparison() -> dict:
    """Compara el palmares historico de titulos oficiales entre FC Barcelona y Real Madrid.

    Returns:
        Diccionario con la comparativa directa en Champions League, Ligas, Copas del Rey,
        Supercopas de Espana, Mundiales de Clubes y titulos totales oficiales.
    """
    barca = TEAM_STATS["barcelona"]
    madrid = TEAM_STATS["real_madrid"]

    def comparar(campo: str) -> dict:
        en_barca, en_madrid = barca[campo], madrid[campo]
        if en_barca == en_madrid:
            lider = "Empate"
        else:
            lider = "FC Barcelona" if en_barca > en_madrid else "Real Madrid"
        return {"real_madrid": en_madrid, "barcelona": en_barca, "lider": lider}

    return {
        "titulos_champions": comparar("titulos_champions"),
        "titulos_liga": comparar("titulos_liga"),
        "copas_del_rey": comparar("copas_del_rey"),
        "supercopas_espana": comparar("supercopas_espana"),
        "mundiales_clubes": comparar("mundiales_clubes"),
        "titulos_totales_oficiales": comparar("titulos_totales_oficiales"),
        "destacados_barcelona": barca["palmares_destacado"],
        "destacados_real_madrid": madrid["palmares_destacado"],
        "criterio_titulos": barca["criterio_titulos"],
        "fecha_corte": FECHA_CORTE,
        "hechos": ["f_0021", "f_0020", "f_0022", "f_0023", "f_0033", "f_0032"],
    }


@mcp.tool()
def get_injuries_or_squad_status(team: str) -> dict:
    """Consulta las bajas por lesion de un equipo al terminar la temporada 2025-26.

    No es el estado de hoy: para bajas recientes usa search_web.

    Args:
        team: Nombre del equipo ('barcelona' o 'real_madrid').

    Returns:
        Diccionario con la lista de jugadores lesionados, tipo de lesion, tiempo estimado
        de recuperacion y diagnostico general de disponibilidad de la plantilla.
    """
    key = resolve_team_key(team)
    if not key or key not in INJURIES_AND_SQUAD_STATUS:
        return {
            "error": f"Equipo '{team}' no encontrado. Use 'barcelona' o 'real_madrid'."
        }
    return {**INJURIES_AND_SQUAD_STATUS[key], "hechos_parciales": IDS_BAJAS}


@mcp.tool()
def search_web(query: str) -> dict:
    """Busca informacion actualizada en internet (noticias, resultados recientes,
    datos que no esten en la base de datos interna del servidor).

    Usa esta tool solo cuando la pregunta requiera informacion que las demas
    tools (stats internas) no cubren, por ejemplo noticias muy recientes,
    resultados de partidos de esta misma semana, fichajes, declaraciones, etc.

    Args:
        query: Consulta de busqueda en lenguaje natural, ej.
               "ultimo resultado Real Madrid vs Barcelona 2026".

    Returns:
        Diccionario con una lista de resultados (titulo, url, contenido resumido)
        o un dict con 'error' si la busqueda no esta disponible/configurada.
    """
    if _tavily_client is None:
        return {
            "error": (
                "Busqueda web no disponible: falta configurar TAVILY_API_KEY en el .env "
                "(https://tavily.com, tiene tier gratuito)."
            )
        }
    try:
        response = _tavily_client.search(query=query, max_results=5)
    except Exception as exc:
        return {"error": f"Fallo la busqueda web: {exc}"}

    return {
        "query": query,
        "results": [
            {
                "titulo": r.get("title"),
                "url": r.get("url"),
                "contenido": r.get("content"),
            }
            for r in response.get("results", [])
        ],
    }


if __name__ == "__main__":
    mcp.run(transport="stdio")
