"""Construccion del estado inicial del debate.

Responsabilidad del Dev 1: logica de turnos (quien empieza es aleatorio,
luego se respeta el orden) y parametros de la sesion.
"""

import random
from typing import Optional

from src.config.settings import STYLE_DEBATE


def initial_state(
    question: str,
    max_rounds: int = 1,
    style: str = STYLE_DEBATE,
    semilla: Optional[int] = None,
) -> dict:
    """Crea el estado inicial para el grafo de debate.

    El primer equipo en responder se elige al azar; a partir de ahi se
    respeta ese orden (turnos alternados) durante toda la sesion.

    Con `semilla` el orden sale siempre igual. Solo fija quien empieza, no el
    texto que genera el modelo.
    """
    teams = ["barcelona", "real_madrid"]
    rng = random if semilla is None else random.Random(semilla)
    rng.shuffle(teams)
    return {
        "question": question,
        "turn_order": teams,
        "turns_taken": 0,
        "max_turns": max_rounds * 2,
        "style": style,
        "semilla": semilla,
        "messages": [],
    }
