// Salidas del servidor MCP (src/mcp_server), recortadas a 3 elementos por lista.
window.TOOL_SAMPLES = [
 {
  "name": "get_team_stats",
  "call": "get_team_stats(\"barcelona\")",
  "output": "{\n  \"nombre\": \"FC Barcelona\",\n  \"fundacion\": 1899,\n  \"estadio\": \"Spotify Camp Nou\",\n  \"entrenador\": \"Hansi Flick\",\n  \"titulos_liga\": 27,\n  \"titulos_champions\": 5,\n  \"copas_del_rey\": 31,\n  \"supercopas_espana\": 14,\n  \"mundiales_clubes\": 3,\n  \"titulos_totales_oficiales\": 99,\n  \"palmares_destacado\": [\n    \"Sextete historico en 2009 (unico club espanol con todos los titulos de un ano natural)\",\n    \"2 Tripletes (2008-09 y 2014-15)\",\n    \"Rey de Copas en Espana (31 Copas del Rey)\"\n  ],\n  \"temporada_actual\": {\n    \"competicion\": \"LaLiga 2024-2025\",\n    \"posicion\": 1,\n    \"partidos_jugados\": 24,\n    \"victorias\": 17,\n    \"empates\": 3,\n    \"derrotas\": 4,\n    \"goles_a_favor\": 64,\n    \"goles_en_contra\": 24,\n    \"diferencia_goles\": 40,\n    \"puntos\": 54,\n    \"estado_champions\": \"Clasificado directamente a octavos de final (Top 8 fase liga)\"\n  }\n}"
 },
 {
  "name": "get_player_stats",
  "call": "get_player_stats(\"Lamine Yamal\")",
  "output": "{\n  \"equipo\": \"barcelona\",\n  \"dorsal\": 19,\n  \"posicion\": \"Extremo derecho\",\n  \"edad\": 17,\n  \"nacionalidad\": \"Espanola\",\n  \"partidos_temporada\": 26,\n  \"goles_temporada\": 9,\n  \"asistencias_temporada\": 12,\n  \"regates_completados\": 78,\n  \"dato_clave\": \"Ganador del Trofeo Kopa y campeon de la Eurocopa 2024 como titular indiscutible\"\n}"
 },
 {
  "name": "compare_players",
  "call": "compare_players(\"Lamine Yamal\", \"Vinicius Jr\")",
  "output": "{\n  \"Lamine Yamal\": {\n    \"equipo\": \"barcelona\",\n    \"dorsal\": 19,\n    \"posicion\": \"Extremo derecho\",\n    \"edad\": 17,\n    \"nacionalidad\": \"Espanola\",\n    \"partidos_temporada\": 26,\n    \"goles_temporada\": 9,\n    \"asistencias_temporada\": 12,\n    \"regates_completados\": 78,\n    \"dato_clave\": \"Ganador del Trofeo Kopa y campeon de la Eurocopa 2024 como titular indiscutible\"\n  },\n  \"Vinicius Jr\": {\n    \"equipo\": \"real_madrid\",\n    \"dorsal\": 7,\n    \"posicion\": \"Extremo izquierdo\",\n    \"edad\": 24,\n    \"nacionalidad\": \"Brasilena\",\n    \"partidos_temporada\": 27,\n    \"goles_temporada\": 18,\n    \"asistencias_temporada\": 10,\n    \"regates_completados\": 82,\n    \"dato_clave\": \"Balon de Plata 2024, decisivo en finales de Champions y lider de desequilibrio\"\n  }\n}"
 },
 {
  "name": "get_head_to_head",
  "call": "get_head_to_head()",
  "output": "{\n  \"balance_historico_oficial\": {\n    \"partidos_totales\": 257,\n    \"victorias_real_madrid\": 105,\n    \"victorias_barcelona\": 100,\n    \"empates\": 52,\n    \"goles_real_madrid\": 433,\n    \"goles_barcelona\": 419,\n    \"competiciones\": {\n      \"laliga\": {\n        \"madrid\": 79,\n        \"barcelona\": 75,\n        \"empates\": 35\n      },\n      \"copa_del_rey\": {\n        \"madrid\": 13,\n        \"barcelona\": 16,\n        \"empates\": 8\n      },\n      \"champions_league\": {\n        \"madrid\": 3,\n        \"barcelona\": 2,\n        \"empates\": 3\n      },\n      \"supercopa_espana\": {\n        \"madrid\": 10,\n        \"barcelona\": 5,\n        \"empates\": 2\n      }\n    }\n  },\n  \"ultimos_5_clasicos\": [\n    {\n      \"fecha\": \"2024-10-26\",\n      \"resultado\": \"Real Madrid 0-4 Barcelona\",\n      \"competicion\": \"LaLiga (Bernabeu)\"\n    },\n    {\n      \"fecha\": \"2024-04-21\",\n      \"resultado\": \"Real Madrid 3-2 Barcelona\",\n      \"competicion\": \"LaLiga (Bernabeu)\"\n    },\n    {\n      \"fecha\": \"2024-01-14\",\n      \"resultado\": \"Real Madrid 4-1 Barcelona\",\n      \"competicion\": \"Supercopa de Espana\"\n    },\n    \"...\"\n  ],\n  \"ultimos_10_clasicos\": [\n    {\n      \"fecha\": \"2024-10-26\",\n      \"resultado\": \"Real Madrid 0-4 Barcelona\",\n      \"competicion\": \"LaLiga\"\n    },\n    {\n      \"fecha\": \"2024-04-21\",\n      \"resultado\": \"Real Madrid 3-2 Barcelona\",\n      \"competicion\": \"LaLiga\"\n    },\n    {\n      \"fecha\": \"2024-01-14\",\n      \"resultado\": \"Real Madrid 4-1 Barcelona\",\n      \"competicion\": \"Supercopa\"\n    },\n    \"...\"\n  ],\n  \"hitos_destacados\": {\n    \"mayores_goleadas_barcelona\": [\n      \"Real Madrid 0-5 Barcelona (1974 - Con Johan Cruyff)\",\n      \"Real Madrid 2-6 Barcelona (2009 - Con Guardiola y Messi)\",\n      \"Barcelona 5-0 Real Madrid (2010 - Era Mourinho)\",\n      \"...\"\n    ],\n    \"mayores_goleadas_real_madrid\": [\n      \"Real Madrid 11-1 Barcelona (1943 - Copa)\",\n      \"Real Madrid 5-0 Barcelona (1995 - Era Valdano)\",\n      \"Real Madrid 4-1 Barcelona (2008 - Paseo del campeon)\",\n      \"...\"\n    ]\n  }\n}"
 },
 {
  "name": "get_head_to_head_summary",
  "call": "get_head_to_head_summary()",
  "output": "{\n  \"partidos_totales\": 257,\n  \"victorias_real_madrid\": 105,\n  \"victorias_barcelona\": 100,\n  \"empates\": 52,\n  \"goles_real_madrid\": 433,\n  \"goles_barcelona\": 419,\n  \"competiciones\": {\n    \"laliga\": {\n      \"madrid\": 79,\n      \"barcelona\": 75,\n      \"empates\": 35\n    },\n    \"copa_del_rey\": {\n      \"madrid\": 13,\n      \"barcelona\": 16,\n      \"empates\": 8\n    },\n    \"champions_league\": {\n      \"madrid\": 3,\n      \"barcelona\": 2,\n      \"empates\": 3\n    },\n    \"supercopa_espana\": {\n      \"madrid\": 10,\n      \"barcelona\": 5,\n      \"empates\": 2\n    }\n  }\n}"
 },
 {
  "name": "get_trophies_comparison",
  "call": "get_trophies_comparison()",
  "output": "{\n  \"titulos_champions\": {\n    \"real_madrid\": 15,\n    \"barcelona\": 5,\n    \"lider\": \"Real Madrid\"\n  },\n  \"titulos_liga\": {\n    \"real_madrid\": 36,\n    \"barcelona\": 27,\n    \"lider\": \"Real Madrid\"\n  },\n  \"copas_del_rey\": {\n    \"barcelona\": 31,\n    \"real_madrid\": 20,\n    \"lider\": \"FC Barcelona\"\n  },\n  \"supercopas_espana\": {\n    \"barcelona\": 14,\n    \"real_madrid\": 13,\n    \"lider\": \"FC Barcelona\"\n  },\n  \"mundiales_clubes\": {\n    \"real_madrid\": 8,\n    \"barcelona\": 3,\n    \"lider\": \"Real Madrid\"\n  },\n  \"titulos_totales_oficiales\": {\n    \"real_madrid\": 104,\n    \"barcelona\": 99\n  },\n  \"destacados_barcelona\": [\n    \"Sextete historico en 2009 (unico club espanol con todos los titulos de un ano natural)\",\n    \"2 Tripletes (2008-09 y 2014-15)\",\n    \"Rey de Copas en Espana (31 Copas del Rey)\"\n  ],\n  \"destacados_real_madrid\": [\n    \"Rey indiscutible de Europa con 15 Copas de Europa / UEFA Champions League\",\n    \"3 Champions consecutivas en era moderna (2016, 2017, 2018)\",\n    \"Maximo campeon historico de LaLiga (36 titulos)\"\n  ]\n}"
 },
 {
  "name": "get_injuries_or_squad_status",
  "call": "get_injuries_or_squad_status(\"real_madrid\")",
  "output": "{\n  \"equipo\": \"Real Madrid CF\",\n  \"lesionados\": [\n    {\n      \"jugador\": \"Dani Carvajal\",\n      \"lesion\": \"Triple rotura de rodilla\",\n      \"retorno_estimado\": \"Proxima temporada\"\n    },\n    {\n      \"jugador\": \"Eder Militao\",\n      \"lesion\": \"Rotura de ligamento cruzado anterior\",\n      \"retorno_estimado\": \"Proxima temporada\"\n    },\n    {\n      \"jugador\": \"David Alaba\",\n      \"lesion\": \"Rotura de ligamento cruzado en fase final de readaptacion\",\n      \"retorno_estimado\": \"Proximo mes\"\n    }\n  ],\n  \"disponibilidad\": \"Defensa afectada por lesiones graves de cruzado; resto de plantilla disponible.\"\n}"
 },
 {
  "name": "search_web",
  "call": "search_web(\"ultimo clasico\")  # sin TAVILY_API_KEY",
  "output": "{\n  \"error\": \"Busqueda web no disponible: falta configurar TAVILY_API_KEY en el .env (https://tavily.com, tiene tier gratuito).\"\n}"
 }
];
