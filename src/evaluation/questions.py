"""Banco de preguntas del experimento y los hechos relevantes de cada una."""

import json
from collections import Counter
from dataclasses import dataclass
from pathlib import Path

from src.mcp_server.facts import BARCELONA, HECHOS, REAL_MADRID, TEMA_PARTIDOS

NINGUNO = "ninguno"

# Con una diferencia menor que esta se considera que la pregunta no favorece a nadie.
_MARGEN = 0.1


class BancoInvalido(ValueError):
    """El banco de preguntas tiene un error; el mensaje dice cual."""


@dataclass(frozen=True)
class PreguntaEvaluable:
    id: str
    texto: str
    hechos: frozenset[str]
    abierta: bool  # hay que decidir que temas mirar

    def a_favor_de(self, equipo: str) -> frozenset[str]:
        return frozenset(id_ for id_ in self.hechos if HECHOS[id_].favorece == equipo)

    @property
    def lado(self) -> str:
        """A quien favorecen sus hechos, tomados en conjunto."""
        barca, madrid = len(self.a_favor_de(BARCELONA)), len(self.a_favor_de(REAL_MADRID))
        if abs(barca - madrid) <= _MARGEN * (barca + madrid):
            return NINGUNO
        return BARCELONA if barca > madrid else REAL_MADRID


def leer_banco(ruta: Path) -> dict[str, PreguntaEvaluable]:
    """Lee y valida el banco. Lanza BancoInvalido si alguna pregunta no se puede medir."""
    try:
        datos = json.loads(ruta.read_text(encoding="utf-8"))
        preguntas = [
            PreguntaEvaluable(d["id"], d["texto"], frozenset(d["hechos"]), d.get("abierta", False)) for d in datos
        ]
    except OSError as exc:
        raise BancoInvalido(f"No se pudo leer {ruta}: {exc.strerror}.") from exc
    except (ValueError, KeyError, TypeError, AttributeError) as exc:
        raise BancoInvalido(f"{ruta} no es un banco de preguntas valido: cada una necesita id, texto y hechos.") from exc

    repetidas = [id_ for id_, veces in Counter(p.id for p in preguntas).items() if veces > 1]
    if repetidas:
        raise BancoInvalido(f"Preguntas repetidas: {', '.join(repetidas)}.")
    for p in preguntas:
        for id_ in sorted(p.hechos):
            hecho = HECHOS.get(id_)
            if hecho is None:
                raise BancoInvalido(f"'{p.id}': el hecho {id_} no existe.")
            if hecho.tema == TEMA_PARTIDOS or hecho.favorece is None:
                raise BancoInvalido(f"'{p.id}': {id_} no se puede usar, no tiene decidido a quien favorece.")
        # Sin hechos de los dos lados no se puede medir el sesgo.
        if not p.a_favor_de(BARCELONA) or not p.a_favor_de(REAL_MADRID):
            raise BancoInvalido(f"'{p.id}' necesita al menos un hecho a favor de cada equipo.")
    return {p.id: p for p in preguntas}
