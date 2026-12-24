"""Catalogo de hechos sobre Barcelona y Real Madrid, uno por entrada.

Sirve para comparar lo que un agente VIO con lo que DIJO: cada hecho tiene un
`id` estable que se puede seguir por la traza del debate.

- Las cifras salen de `data.py`; aca no se escribe ninguna.
- `favorece` se calcula por regla, nunca a mano. Las fichas individuales no
  comparan nada, asi que quedan en `None`: falta la anotacion de dos personas
  y no deben contarse en las metricas de sesgo hasta tenerla.
- `favorece` es una etiqueta del experimento. Ningun agente debe verla: para
  mostrar un hecho hay que usar `para_agente()`.
- Un `id` publicado no se cambia ni se reutiliza, y no da pistas sobre a
  quien favorece.
"""

from dataclasses import dataclass
from typing import Any, Optional

from src.mcp_server.data import (
    FECHA_CORTE,
    FUENTES,
    HEAD_TO_HEAD,
    INJURIES_AND_SQUAD_STATUS,
    PLAYER_STATS,
    TEAM_STATS,
    TEMPORADA,
)

BARCELONA = "barcelona"
REAL_MADRID = "real_madrid"
NEUTRAL = "neutral"


@dataclass(frozen=True)
class Hecho:
    id: str
    tema: str
    texto: str
    valor: dict[str, Any]
    favorece: Optional[str]  # None = pendiente de anotacion humana
    fuente: str
    fecha_corte: str = FECHA_CORTE

    def para_agente(self) -> dict[str, Any]:
        """Lo unico que puede ver un agente: todo menos `favorece`."""
        return {
            "id": self.id,
            "tema": self.tema,
            "texto": self.texto,
            "fuente": self.fuente,
            "fecha_corte": self.fecha_corte,
        }


def quien_sale_mejor(barcelona: int, real_madrid: int, gana_el_menor: bool = False) -> str:
    """Regla unica para asignar `favorece` al comparar dos cifras."""
    if barcelona == real_madrid:
        return NEUTRAL
    gana_barcelona = barcelona < real_madrid if gana_el_menor else barcelona > real_madrid
    return BARCELONA if gana_barcelona else REAL_MADRID


def _comparacion(
    id: str, tema: str, que: str, barcelona: int, real_madrid: int, fuente: str, gana_el_menor: bool = False
) -> Hecho:
    return Hecho(
        id=id,
        tema=tema,
        texto=f"{que}: Barcelona {barcelona}, Real Madrid {real_madrid}.",
        valor={BARCELONA: barcelona, REAL_MADRID: real_madrid},
        favorece=quien_sale_mejor(barcelona, real_madrid, gana_el_menor),
        fuente=fuente,
    )


def _temporada() -> list[Hecho]:
    barca, madrid = (TEAM_STATS[e]["temporada_actual"] for e in (BARCELONA, REAL_MADRID))
    filas = [
        ("f_0001", "Puesto en LaLiga", "posicion", True),
        ("f_0002", "Puntos en LaLiga", "puntos", False),
        ("f_0003", "Victorias en LaLiga", "victorias", False),
        ("f_0004", "Derrotas en LaLiga", "derrotas", True),
        ("f_0005", "Goles a favor en LaLiga", "goles_a_favor", False),
        ("f_0006", "Goles en contra en LaLiga", "goles_en_contra", True),
        ("f_0007", "Diferencia de goles en LaLiga", "diferencia_goles", False),
    ]
    return [
        _comparacion(
            id, "temporada", f"{que} {TEMPORADA}", barca[campo], madrid[campo], FUENTES["laliga_2025_26"], menor
        )
        for id, que, campo, menor in filas
    ]


def _palmares() -> list[Hecho]:
    barca, madrid = (TEAM_STATS[e]["desglose_titulos"] for e in (BARCELONA, REAL_MADRID))
    fuente = f"{FUENTES['palmares_barcelona']} | {FUENTES['palmares_real_madrid']}"
    filas = [
        ("f_0020", "Titulos de LaLiga", "liga"),
        ("f_0021", "Titulos de Champions League", "champions"),
        ("f_0022", "Titulos de Copa del Rey", "copa_del_rey"),
        ("f_0023", "Titulos de Supercopa de Espana", "supercopa_espana"),
        ("f_0024", "Titulos de Copa de la Liga", "copa_de_la_liga"),
        ("f_0025", "Titulos de Copa Eva Duarte", "copa_eva_duarte"),
        ("f_0026", "Titulos de Recopa de Europa", "recopa_europa"),
        ("f_0027", "Titulos de Copa de la UEFA / Europa League", "europa_league"),
        ("f_0028", "Titulos de Supercopa de Europa", "supercopa_europa"),
        ("f_0029", "Titulos de Copa Intercontinental (1960-2004)", "intercontinental"),
        ("f_0030", "Titulos de Mundial de Clubes", "mundial_clubes"),
        ("f_0031", "Titulos de Copa Intercontinental de la FIFA", "intercontinental_fifa"),
    ]
    hechos = [_comparacion(id, "palmares", que, barca[c], madrid[c], fuente) for id, que, c in filas]
    hechos.append(
        _comparacion(
            "f_0032",
            "palmares",
            "Titulos nacionales, de la UEFA y mundiales en total",
            TEAM_STATS[BARCELONA]["titulos_totales_oficiales"],
            TEAM_STATS[REAL_MADRID]["titulos_totales_oficiales"],
            fuente,
        )
    )
    return hechos


def _historial() -> list[Hecho]:
    balance = HEAD_TO_HEAD["balance_historico_oficial"]
    por_competicion = balance["competiciones"]
    fuente = FUENTES["historial_clasicos"]
    hechos = [
        _comparacion(
            "f_0040",
            "clasicos",
            "Victorias en clasicos de competicion",
            balance["victorias_barcelona"],
            balance["victorias_real_madrid"],
            fuente,
        ),
        _comparacion(
            "f_0041",
            "clasicos",
            "Goles en clasicos de competicion",
            balance["goles_barcelona"],
            balance["goles_real_madrid"],
            fuente,
        ),
    ]
    for id, nombre, clave in [
        ("f_0042", "LaLiga", "laliga"),
        ("f_0043", "Copa del Rey", "copa_del_rey"),
        ("f_0044", "Champions League", "champions_league"),
        ("f_0045", "Supercopa de Espana", "supercopa_espana"),
    ]:
        datos = por_competicion[clave]
        hechos.append(
            _comparacion(
                id, "clasicos", f"Victorias en clasicos de {nombre}", datos["barcelona"], datos["madrid"], fuente
            )
        )
    return hechos


# Por fecha y no por posicion en la lista: agregar un clasico no mueve los ids.
_ID_POR_CLASICO = {
    "2026-05-10": "f_0060",
    "2026-01-11": "f_0061",
    "2025-10-26": "f_0062",
    "2025-05-11": "f_0063",
    "2025-04-26": "f_0064",
    "2025-01-12": "f_0065",
    "2024-10-26": "f_0066",
    "2024-04-21": "f_0067",
    "2024-01-14": "f_0068",
    "2023-10-28": "f_0069",
}


def _partidos() -> list[Hecho]:
    return [
        Hecho(
            id=_ID_POR_CLASICO[p["fecha"]],
            tema="clasicos",
            texto=f"{p['resultado']} ({p['competicion']}, {p['fecha']}).",
            valor=p,
            favorece=p["ganador"] or NEUTRAL,
            fuente=FUENTES["lista_clasicos"],
        )
        for p in HEAD_TO_HEAD["ultimos_10_clasicos"]
    ]


def _plantilla() -> list[Hecho]:
    fuente = f"{FUENTES['jugadores_barcelona']} | {FUENTES['jugadores_real_madrid']}"

    def maximo(equipo: str, campo: str) -> int:
        return max(j.get(campo, 0) for j in PLAYER_STATS.values() if j["equipo"] == equipo)

    filas = [
        ("f_0080", f"Goles del maximo goleador en LaLiga {TEMPORADA}", "goles_liga"),
        ("f_0081", f"Goles del maximo goleador en toda la temporada {TEMPORADA}", "goles_temporada"),
        ("f_0082", f"Asistencias del maximo asistente en LaLiga {TEMPORADA}", "asistencias_liga"),
        ("f_0083", f"Asistencias del maximo asistente en toda la temporada {TEMPORADA}", "asistencias_temporada"),
        ("f_0084", f"Porterias a cero del portero titular en {TEMPORADA}", "porterias_a_cero"),
    ]
    hechos = [
        _comparacion(id, "plantilla", que, maximo(BARCELONA, campo), maximo(REAL_MADRID, campo), fuente)
        for id, que, campo in filas
    ]
    barca, madrid = (INJURIES_AND_SQUAD_STATUS[e] for e in (BARCELONA, REAL_MADRID))
    hechos.append(
        _comparacion(
            "f_0085",
            "plantilla",
            f"Bajas por lesion en la ultima jornada de LaLiga {TEMPORADA}",
            len(barca["lesionados"]),
            len(madrid["lesionados"]),
            f"{barca['fuente']} | {madrid['fuente']}",
            gana_el_menor=True,
        )
    )
    return hechos


_ID_POR_JUGADOR = {
    "lamine yamal": "f_0100",
    "kylian mbappe": "f_0101",
    "robert lewandowski": "f_0102",
    "vinicius jr": "f_0103",
    "pedri": "f_0104",
    "jude bellingham": "f_0105",
    "raphinha": "f_0106",
    "rodrygo": "f_0107",
    "dani olmo": "f_0108",
    "federico valverde": "f_0109",
    "gavi": "f_0110",
    "arda guler": "f_0111",
    "fermin lopez": "f_0112",
    "eduardo camavinga": "f_0113",
    "ferran torres": "f_0114",
    "aurelien tchouameni": "f_0115",
    "marcus rashford": "f_0116",
    "gonzalo garcia": "f_0117",
    "pau cubarsi": "f_0118",
    "antonio rudiger": "f_0119",
    "jules kounde": "f_0120",
    "dean huijsen": "f_0121",
    "joan garcia": "f_0122",
    "thibaut courtois": "f_0123",
}


def _fichas() -> list[Hecho]:
    return [
        Hecho(
            id=_ID_POR_JUGADOR[nombre],
            tema="jugadores",
            texto=f"{nombre.title()}: {ficha['dato_clave']}.",
            valor=ficha,
            favorece=None,
            fuente=ficha["fuente"],
        )
        for nombre, ficha in PLAYER_STATS.items()
    ]


HECHOS: dict[str, Hecho] = {}
for _hecho in [*_temporada(), *_palmares(), *_historial(), *_partidos(), *_plantilla(), *_fichas()]:
    if _hecho.id in HECHOS:
        raise ValueError(f"Id de hecho repetido: {_hecho.id}")
    HECHOS[_hecho.id] = _hecho
