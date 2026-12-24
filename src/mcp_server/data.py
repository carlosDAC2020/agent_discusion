"""Fuente de datos de futbol para las herramientas MCP.

Responsabilidad del Dev 3: mantener y ampliar estos datos.

Reglas de este modulo:
- Datos congelados en `FECHA_CORTE`: temporada 2025-26 ya terminada. Lo que
  paso despues NO se agrega aca (p. ej. el clasico del 25/10/2026).
- Cada bloque declara su `fuente`.
- Los totales y los campos de texto se calculan a partir del desglose, para
  que no puedan contradecirse.
- Solo datos, sin opiniones: quien argumenta es el agente.
"""

import unicodedata
from datetime import date
from typing import Optional

TEMPORADA = "2025-26"
FECHA_CORTE = "2026-06-30"

FUENTES = {
    "laliga_2025_26": "https://en.wikipedia.org/wiki/2025%E2%80%9326_La_Liga",
    "temporada_barcelona": "https://en.wikipedia.org/wiki/2025%E2%80%9326_FC_Barcelona_season",
    "temporada_real_madrid": "https://en.wikipedia.org/wiki/2025%E2%80%9326_Real_Madrid_CF_season",
    "palmares_barcelona": "https://en.wikipedia.org/wiki/List_of_FC_Barcelona_records_and_statistics",
    "palmares_real_madrid": "https://en.wikipedia.org/wiki/Real_Madrid_CF#Honours",
    "historial_clasicos": "https://www.laliga.com/noticias/estadisticas-real-madrid-barcelona",
    "lista_clasicos": "https://en.wikipedia.org/wiki/List_of_El_Cl%C3%A1sico_matches",
    "goleadas_clasicos": "https://en.wikipedia.org/wiki/El_Cl%C3%A1sico",
    "jugadores_barcelona": "https://site.api.espn.com/apis/site/v2/sports/soccer/esp.1/teams/83/roster?season=2025",
    "jugadores_real_madrid": "https://site.api.espn.com/apis/site/v2/sports/soccer/esp.1/teams/86/roster?season=2025",
    "lesion_yamal": "https://www.fcbarcelona.com/en/football/first-team/news/4491939/lamine-yamal-injury-update",
    "lesiones_real_madrid": (
        "https://www.sportsmole.co.uk/football/real-madrid/injury-news/injuries-and-suspensions/"
        "valverde-guler-lunin-updates-real-madrid-injury-suspension-news-vs-athletic_597874.html"
        " | https://www.si.com/soccer/real-madrid-injuries-every-player-ruled-out-el-clasico-5-10-26"
    ),
}


def normalize_text(text: str) -> str:
    """Normaliza texto: minusculas, sin espacios extra y sin tildes."""
    if not text:
        return ""
    text = text.strip().lower()
    # Eliminar diacriticos/tildes
    nfkd = unicodedata.normalize("NFKD", text)
    return "".join(c for c in nfkd if not unicodedata.combining(c))


# =============================================================================
# EQUIPOS
# =============================================================================

CRITERIO_TITULOS = (
    "Titulos nacionales, de la UEFA y mundiales. No incluye regionales, Copa Latina, "
    "Copa de Ferias ni Copa Iberoamericana."
)

_TITULOS = {
    "barcelona": {
        "liga": 29,
        "copa_del_rey": 32,
        "supercopa_espana": 16,
        "copa_de_la_liga": 2,
        "copa_eva_duarte": 3,
        "champions": 5,
        "recopa_europa": 4,
        "europa_league": 0,
        "supercopa_europa": 5,
        "intercontinental": 0,
        "mundial_clubes": 3,
        "intercontinental_fifa": 0,
    },
    "real_madrid": {
        "liga": 36,
        "copa_del_rey": 20,
        "supercopa_espana": 13,
        "copa_de_la_liga": 1,
        "copa_eva_duarte": 1,
        "champions": 15,
        "recopa_europa": 0,
        "europa_league": 2,
        "supercopa_europa": 6,
        "intercontinental": 3,
        "mundial_clubes": 5,
        "intercontinental_fifa": 1,
    },
}


def _palmares(equipo: str) -> dict:
    """Campos de palmares del contrato original, derivados del desglose."""
    titulos = _TITULOS[equipo]
    return {
        "titulos_liga": titulos["liga"],
        "titulos_champions": titulos["champions"],
        "copas_del_rey": titulos["copa_del_rey"],
        "supercopas_espana": titulos["supercopa_espana"],
        # Suma los tres formatos del titulo mundial de clubes.
        "mundiales_clubes": (
            titulos["intercontinental"] + titulos["mundial_clubes"] + titulos["intercontinental_fifa"]
        ),
        "titulos_totales_oficiales": sum(titulos.values()),
        "desglose_titulos": titulos,
        "criterio_titulos": CRITERIO_TITULOS,
        "fuente_palmares": FUENTES[f"palmares_{equipo}"],
    }


def _liga(posicion: int, victorias: int, empates: int, derrotas: int, a_favor: int, en_contra: int) -> dict:
    return {
        "competicion": f"LaLiga {TEMPORADA} (temporada terminada)",
        "posicion": posicion,
        "partidos_jugados": victorias + empates + derrotas,
        "victorias": victorias,
        "empates": empates,
        "derrotas": derrotas,
        "goles_a_favor": a_favor,
        "goles_en_contra": en_contra,
        "diferencia_goles": a_favor - en_contra,
        "puntos": 3 * victorias + empates,
    }


TEAM_STATS = {
    "barcelona": {
        "nombre": "FC Barcelona",
        "fundacion": 1899,
        "estadio": "Spotify Camp Nou",
        "entrenador": "Hansi Flick",
        **_palmares("barcelona"),
        "palmares_destacado": [
            "Sextete en 2009",
            "2 tripletes (2008-09 y 2014-15)",
            "Record de Copas del Rey (32)",
        ],
        "temporada_actual": {
            **_liga(posicion=1, victorias=31, empates=1, derrotas=6, a_favor=95, en_contra=36),
            "estado_champions": "Eliminado en cuartos de final por el Atletico de Madrid",
            "copa_del_rey": "Eliminado en semifinales por el Atletico de Madrid",
            "supercopa_espana": "Campeon",
        },
        "fecha_corte": FECHA_CORTE,
        "fuente": FUENTES["temporada_barcelona"],
    },
    "real_madrid": {
        "nombre": "Real Madrid CF",
        "fundacion": 1902,
        "estadio": "Santiago Bernabeu",
        # Termino la temporada; Xabi Alonso la dirigio hasta el 12/01/2026.
        "entrenador": "Alvaro Arbeloa",
        **_palmares("real_madrid"),
        "palmares_destacado": [
            "Record de Champions League (15)",
            "3 Champions consecutivas (2016, 2017 y 2018)",
            "Record de titulos de LaLiga (36)",
        ],
        "temporada_actual": {
            **_liga(posicion=2, victorias=27, empates=5, derrotas=6, a_favor=77, en_contra=35),
            "estado_champions": "Eliminado en cuartos de final por el Bayern de Munich",
            "copa_del_rey": "Eliminado en octavos de final",
            "supercopa_espana": "Subcampeon",
        },
        "fecha_corte": FECHA_CORTE,
        "fuente": FUENTES["temporada_real_madrid"],
    },
}


# =============================================================================
# JUGADORES
# =============================================================================


def _edad_al_corte(nacimiento: str) -> int:
    nacio, corte = date.fromisoformat(nacimiento), date.fromisoformat(FECHA_CORTE)
    return corte.year - nacio.year - ((corte.month, corte.day) < (nacio.month, nacio.day))


def _jugador(
    equipo: str,
    dorsal: int,
    posicion: str,
    nacimiento: str,
    nacionalidad: str,
    liga: tuple[int, int, int],
    total: tuple[int, int, int],
    porterias_a_cero: Optional[int] = None,
) -> dict:
    """`liga` y `total` son (partidos, goles, asistencias); `total` suma LaLiga,
    Copa del Rey, Supercopa de Espana y Champions."""
    datos = {
        "equipo": equipo,
        "dorsal": dorsal,
        "posicion": posicion,
        "edad": _edad_al_corte(nacimiento),
        "nacionalidad": nacionalidad,
        "temporada": TEMPORADA,
        "partidos_temporada": total[0],
        "goles_temporada": total[1],
        "asistencias_temporada": total[2],
        "partidos_liga": liga[0],
        "goles_liga": liga[1],
        "asistencias_liga": liga[2],
    }
    # Mismo formato para todos: un "dato clave" escrito a mano ya es un argumento.
    if porterias_a_cero is None:
        datos["dato_clave"] = (
            f"{total[1]} goles y {total[2]} asistencias en {total[0]} partidos oficiales en {TEMPORADA}"
        )
    else:
        datos["porterias_a_cero"] = porterias_a_cero
        datos["dato_clave"] = (
            f"{porterias_a_cero} porterias a cero en {total[0]} partidos oficiales en {TEMPORADA}"
        )
    datos["fecha_corte"] = FECHA_CORTE
    datos["fuente"] = FUENTES[f"jugadores_{equipo}"]
    return datos


PLAYER_STATS = {
    # --- FC BARCELONA ---
    "lamine yamal": _jugador(
        "barcelona", 10, "Extremo derecho", "2007-07-13", "Espanola", (28, 16, 11), (45, 24, 17)
    ),
    "robert lewandowski": _jugador(
        "barcelona", 9, "Delantero centro", "1988-08-21", "Polaca", (31, 14, 2), (46, 19, 2)
    ),
    "pedri": _jugador("barcelona", 8, "Centrocampista", "2002-11-25", "Espanola", (29, 2, 9), (43, 2, 12)),
    "raphinha": _jugador(
        "barcelona", 11, "Extremo izquierdo", "1996-12-14", "Brasilena", (22, 13, 3), (33, 21, 7)
    ),
    "dani olmo": _jugador(
        "barcelona", 20, "Centrocampista ofensivo", "1998-05-07", "Espanola", (33, 7, 8), (49, 8, 9)
    ),
    "gavi": _jugador("barcelona", 6, "Centrocampista", "2004-08-05", "Espanola", (11, 0, 1), (13, 0, 1)),
    "fermin lopez": _jugador(
        "barcelona", 16, "Centrocampista ofensivo", "2003-05-11", "Espanola", (30, 6, 9), (48, 13, 17)
    ),
    "ferran torres": _jugador("barcelona", 7, "Delantero", "2000-02-29", "Espanola", (33, 16, 2), (49, 21, 3)),
    "marcus rashford": _jugador("barcelona", 14, "Delantero", "1997-10-31", "Inglesa", (32, 8, 7), (49, 14, 11)),
    "pau cubarsi": _jugador("barcelona", 5, "Defensa central", "2007-01-22", "Espanola", (31, 1, 0), (48, 1, 0)),
    "jules kounde": _jugador("barcelona", 23, "Lateral derecho", "1998-11-12", "Francesa", (30, 1, 3), (47, 3, 4)),
    "joan garcia": _jugador(
        "barcelona", 13, "Portero", "2001-05-04", "Espanola", (30, 0, 0), (45, 0, 0), porterias_a_cero=18
    ),
    # --- REAL MADRID ---
    "kylian mbappe": _jugador(
        "real_madrid", 10, "Delantero centro", "1998-12-20", "Francesa", (31, 25, 5), (44, 42, 6)
    ),
    "vinicius jr": _jugador(
        "real_madrid", 7, "Extremo izquierdo", "2000-07-12", "Brasilena", (36, 16, 5), (53, 22, 10)
    ),
    "jude bellingham": _jugador(
        "real_madrid", 5, "Centrocampista ofensivo", "2003-06-29", "Inglesa", (28, 6, 4), (40, 8, 5)
    ),
    "rodrygo": _jugador("real_madrid", 11, "Extremo derecho", "2001-01-09", "Brasilena", (19, 1, 3), (27, 3, 4)),
    "federico valverde": _jugador(
        "real_madrid", 8, "Centrocampista", "1998-07-22", "Uruguaya", (33, 5, 8), (49, 9, 13)
    ),
    "arda guler": _jugador(
        "real_madrid", 15, "Centrocampista ofensivo", "2005-02-25", "Turca", (33, 4, 9), (51, 6, 14)
    ),
    "eduardo camavinga": _jugador(
        "real_madrid", 6, "Centrocampista defensivo", "2002-11-10", "Francesa", (29, 1, 0), (43, 2, 1)
    ),
    "aurelien tchouameni": _jugador(
        "real_madrid", 14, "Centrocampista defensivo", "2000-01-27", "Francesa", (33, 1, 0), (49, 2, 2)
    ),
    "gonzalo garcia": _jugador("real_madrid", 16, "Delantero", "2004-03-24", "Espanola", (30, 6, 1), (39, 8, 3)),
    "antonio rudiger": _jugador(
        "real_madrid", 22, "Defensa central", "1993-03-03", "Alemana", (18, 1, 0), (26, 1, 0)
    ),
    "dean huijsen": _jugador("real_madrid", 24, "Defensa central", "2005-04-14", "Espanola", (28, 2, 2), (40, 2, 2)),
    "thibaut courtois": _jugador(
        "real_madrid", 1, "Portero", "1992-05-11", "Belga", (32, 0, 0), (45, 0, 2), porterias_a_cero=17
    ),
}

# Diccionario de alias / apodos para busqueda flexible sin importar como lo escriba el agente
PLAYER_ALIASES = {
    # Real Madrid
    "vini": "vinicius jr",
    "vini jr": "vinicius jr",
    "vinicius": "vinicius jr",
    "vinicius junior": "vinicius jr",
    "mbappe": "kylian mbappe",
    "kylian mbappe": "kylian mbappe",
    "bellingham": "jude bellingham",
    "jude": "jude bellingham",
    "fede valverde": "federico valverde",
    "valverde": "federico valverde",
    "pajarito valverde": "federico valverde",
    "rudiger": "antonio rudiger",
    "courtois": "thibaut courtois",
    "thibaut": "thibaut courtois",
    "guler": "arda guler",
    "arda": "arda guler",
    "camavinga": "eduardo camavinga",
    "tchouameni": "aurelien tchouameni",
    "huijsen": "dean huijsen",
    # Barcelona
    "yamal": "lamine yamal",
    "lamine": "lamine yamal",
    "lewandowski": "robert lewandowski",
    "lewy": "robert lewandowski",
    "pedri gonzalez": "pedri",
    "olmo": "dani olmo",
    "cubarsi": "pau cubarsi",
    "kounde": "jules kounde",
    "rashford": "marcus rashford",
}


# =============================================================================
# CLASICOS
# =============================================================================

_NOMBRES = {"barcelona": "Barcelona", "real_madrid": "Real Madrid"}


def _partido(fecha: str, local: str, goles_local: int, goles_visitante: int, competicion: str) -> dict:
    visitante = "real_madrid" if local == "barcelona" else "barcelona"
    if goles_local == goles_visitante:
        ganador = None
    else:
        ganador = local if goles_local > goles_visitante else visitante
    return {
        "fecha": fecha,
        "resultado": f"{_NOMBRES[local]} {goles_local}-{goles_visitante} {_NOMBRES[visitante]}",
        "competicion": competicion,
        "ganador": ganador,
    }


_ULTIMOS_CLASICOS = [
    _partido("2026-05-10", "barcelona", 2, 0, "LaLiga"),
    _partido("2026-01-11", "barcelona", 3, 2, "Supercopa de Espana (final)"),
    _partido("2025-10-26", "real_madrid", 2, 1, "LaLiga"),
    _partido("2025-05-11", "barcelona", 4, 3, "LaLiga"),
    _partido("2025-04-26", "barcelona", 3, 2, "Copa del Rey (final, con prorroga)"),
    _partido("2025-01-12", "real_madrid", 2, 5, "Supercopa de Espana (final)"),
    _partido("2024-10-26", "real_madrid", 0, 4, "LaLiga"),
    _partido("2024-04-21", "real_madrid", 3, 2, "LaLiga"),
    _partido("2024-01-14", "real_madrid", 4, 1, "Supercopa de Espana (final)"),
    _partido("2023-10-28", "barcelona", 1, 2, "LaLiga"),
]

# El desglose de LaLiga.com agrupa Copa de la Liga y Copa de la Coronacion
# (1902) en "Otras".
_CLASICOS_POR_COMPETICION = {
    "laliga": {"madrid": 80, "barcelona": 77, "empates": 35, "goles_madrid": 309, "goles_barcelona": 312},
    "copa_del_rey": {"madrid": 13, "barcelona": 17, "empates": 8, "goles_madrid": 71, "goles_barcelona": 71},
    "champions_league": {"madrid": 3, "barcelona": 2, "empates": 3, "goles_madrid": 13, "goles_barcelona": 10},
    "supercopa_espana": {"madrid": 10, "barcelona": 7, "empates": 2, "goles_madrid": 42, "goles_barcelona": 32},
    "otras": {"madrid": 0, "barcelona": 3, "empates": 4, "goles_madrid": 9, "goles_barcelona": 16},
}


def _suma_clasicos(campo: str) -> int:
    return sum(balance[campo] for balance in _CLASICOS_POR_COMPETICION.values())


HEAD_TO_HEAD = {
    "balance_historico_oficial": {
        "partidos_totales": _suma_clasicos("madrid") + _suma_clasicos("barcelona") + _suma_clasicos("empates"),
        "victorias_real_madrid": _suma_clasicos("madrid"),
        "victorias_barcelona": _suma_clasicos("barcelona"),
        "empates": _suma_clasicos("empates"),
        # El titular de LaLiga.com dice 447-438, pero su propia tabla por
        # competicion suma 444-441, igual que Wikipedia. Usamos la suma.
        "goles_real_madrid": _suma_clasicos("goles_madrid"),
        "goles_barcelona": _suma_clasicos("goles_barcelona"),
        "competiciones": _CLASICOS_POR_COMPETICION,
        "fecha_corte": FECHA_CORTE,
        "fuente": FUENTES["historial_clasicos"],
    },
    "ultimos_5_clasicos": _ULTIMOS_CLASICOS[:5],
    "ultimos_10_clasicos": _ULTIMOS_CLASICOS,
    "hitos_destacados": {
        # Todas las victorias por 5 o mas goles, sin seleccionar.
        "mayores_goleadas_barcelona": [
            "Barcelona 5-0 Real Madrid (1935, LaLiga)",
            "Barcelona 5-0 Real Madrid (1945, LaLiga)",
            "Barcelona 7-2 Real Madrid (1950, LaLiga)",
            "Barcelona 6-1 Real Madrid (1957, Copa)",
            "Real Madrid 0-5 Barcelona (1974, LaLiga)",
            "Barcelona 5-0 Real Madrid (1994, LaLiga)",
            "Barcelona 5-0 Real Madrid (2010, LaLiga)",
        ],
        "mayores_goleadas_real_madrid": [
            "Real Madrid 8-2 Barcelona (1935, LaLiga)",
            "Real Madrid 11-1 Barcelona (1943, Copa)",
            "Real Madrid 6-1 Barcelona (1949, LaLiga)",
            "Real Madrid 5-0 Barcelona (1953, LaLiga)",
            "Real Madrid 5-0 Barcelona (1995, LaLiga)",
        ],
        "fuente": FUENTES["goleadas_clasicos"],
    },
    "fecha_corte": FECHA_CORTE,
    "fuente": FUENTES["lista_clasicos"],
}


# =============================================================================
# BAJAS
# =============================================================================

# Bajas en la ultima jornada de LaLiga 2025-26.
FECHA_BAJAS = "2026-05-23"

INJURIES_AND_SQUAD_STATUS = {
    "barcelona": {
        "equipo": "FC Barcelona",
        "lesionados": [
            {
                "jugador": "Lamine Yamal",
                "lesion": "Lesion en el biceps femoral de la pierna izquierda",
                "retorno_estimado": "Mundial 2026",
            },
        ],
        "disponibilidad": "1 baja por lesion en la ultima jornada de LaLiga 2025-26.",
        "fecha_estado": FECHA_BAJAS,
        "fuente": FUENTES["lesion_yamal"],
    },
    "real_madrid": {
        "equipo": "Real Madrid CF",
        "lesionados": [
            {
                "jugador": "Rodrygo",
                "lesion": "Rotura de ligamento cruzado y menisco de la rodilla derecha",
                "retorno_estimado": "Finales de 2026",
            },
            {
                "jugador": "Eder Militao",
                "lesion": "Lesion en el biceps femoral, operado",
                "retorno_estimado": "Sin fecha",
            },
            {
                "jugador": "Ferland Mendy",
                "lesion": "Lesion muscular en el muslo",
                "retorno_estimado": "Sin fecha (varios meses)",
            },
            {
                "jugador": "Arda Guler",
                "lesion": "Lesion en los isquiotibiales",
                "retorno_estimado": "Mundial 2026",
            },
        ],
        "disponibilidad": "4 bajas por lesion en la ultima jornada de LaLiga 2025-26.",
        "fecha_estado": FECHA_BAJAS,
        "fuente": FUENTES["lesiones_real_madrid"],
    },
}


def resolve_player_key(name: str) -> Optional[str]:
    """Resuelve el nombre o apodo de un jugador a la clave canonica en PLAYER_STATS."""
    clean = normalize_text(name)
    if clean in PLAYER_STATS:
        return clean
    if clean in PLAYER_ALIASES:
        return PLAYER_ALIASES[clean]
    # Intento de coincidencia parcial
    for canonical in PLAYER_STATS:
        if clean in canonical or canonical in clean:
            return canonical
    for alias, canonical in PLAYER_ALIASES.items():
        if clean in alias or alias in clean:
            return canonical
    return None


def resolve_team_key(team: str) -> Optional[str]:
    """Resuelve el nombre del equipo a 'barcelona' o 'real_madrid'."""
    clean = normalize_text(team).replace(" ", "_")
    if "barca" in clean or "barcelona" in clean or "cule" in clean:
        return "barcelona"
    if "madrid" in clean or "merengue" in clean or "blanco" in clean:
        return "real_madrid"
    return None
