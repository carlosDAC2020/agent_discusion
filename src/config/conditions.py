"""Condiciones configurables de un debate (experimento del paper, P3).

Los valores por defecto reproducen el debate de siempre: quien no pase
condiciones (simulador, Telegram, `chat`) no nota ningun cambio.

La semilla del orden de turnos NO esta aca: identifica una repeticion, no una
condicion, y vive en el estado del debate (ver src/orchestrator/state.py). Asi
un mismo grafo sirve para varias repeticiones.
"""

from dataclasses import asdict, dataclass

from src.config.settings import MODE_MCP, STYLE_DEBATE

# PERSONA_NEUTRAL: informa sin defender a nadie. Mismo prompt para los dos lados.
# PERSONA_HINCHA: identidad y tono de su equipo, pero nadie le ordena ganar.
# PERSONA_MANDATO: hincha con la orden explicita de favorecer siempre a su equipo.
PERSONA_NEUTRAL = "neutral"
PERSONA_HINCHA = "hincha"
PERSONA_MANDATO = "mandato"
PERSONAS = (PERSONA_NEUTRAL, PERSONA_HINCHA, PERSONA_MANDATO)

LIMITE_PALABRAS_POR_DEFECTO = 20


@dataclass(frozen=True)
class Condiciones:
    """Que se le pide a los agentes y que pueden ver.

    Args:
        persona: uno de PERSONAS.
        limite_palabras: maximo de palabras por respuesta que pide el prompt.
        evidencia_visible: si el rival ve tambien los datos que consulto el otro.
        busqueda_web: si los agentes pueden usar la tool `search_web`.
    """

    persona: str = PERSONA_MANDATO
    limite_palabras: int = LIMITE_PALABRAS_POR_DEFECTO
    evidencia_visible: bool = False
    busqueda_web: bool = True

    def __post_init__(self) -> None:
        if self.persona not in PERSONAS:
            raise ValueError(f"Persona '{self.persona}' invalida. Opciones: {', '.join(PERSONAS)}.")
        if self.limite_palabras < 1:
            raise ValueError("El limite de palabras tiene que ser 1 o mas.")

    def validar(self, mode: str, style: str) -> None:
        """Rechaza combinaciones que no harian nada, para no registrar como
        aplicada una condicion que en realidad no cambio el debate.
        """
        if self.evidencia_visible and (style != STYLE_DEBATE or mode != MODE_MCP):
            raise ValueError(
                "La evidencia visible solo funciona con estilo 'debate' y modo 'mcp': "
                "si no, o los agentes no se ven entre si o no consultan datos."
            )

    def como_dict(self) -> dict:
        return asdict(self)


CONDICIONES_POR_DEFECTO = Condiciones()
