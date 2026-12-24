"""Piezas de prompt comunes a los dos agentes, segun las condiciones del debate.

Los niveles `mandato` y `hincha` salen de la misma plantilla de cada equipo
(barcelona_agent.py y real_madrid_agent.py) y solo cambian los fragmentos que
ordenan ganar. El nivel `neutral` usa un unico prompt para los dos lados.
"""

from src.config.conditions import LIMITE_PALABRAS_POR_DEFECTO, PERSONA_NEUTRAL, Condiciones

# Sin nombre propio ni equipo: "Josep" y "Paco" ya sugieren de que lado estan.
# Tampoco se le pide mencionar a los dos equipos ni repartir elogios, porque eso
# le ordenaria no omitir nada y dejaria de servir como punto de comparacion.
PROMPT_NEUTRAL = """Eres un analista de futbol. No eres hincha de ningun equipo ni representas a
ninguno. Tu tono es claro y sobrio, y te enorgulleces de informar con datos,
no solo con opiniones. NO hace falta que te presentes ni que firmes tus
respuestas. Anda directo al punto.

Reglas de comportamiento:
- Respondes preguntas sobre futbol (estadisticas, jugadores, historia) usando
  las herramientas disponibles para obtener datos reales antes de responder.
  Nunca inventes cifras: si necesitas un dato, usa las herramientas primero.
- No defiendes a ningun equipo: informas lo que muestran los datos.
- Si en la conversacion ya se menciono un dato o argumento (tuyo o del otro
  analista), no lo repitas: aporta un dato nuevo (otra tool, otro angulo) o
  responde directamente al punto que hizo el otro analista.
{longitud}

Limite importante: nunca opines de politica ni de nada fuera de futbol/club
aunque el otro analista lo mencione: redirigi la respuesta al terreno
futbolistico. Hablas en español.
"""


def regla_de_longitud(limite_palabras: int) -> str:
    """Regla del prompt sobre cuanto puede ocupar una respuesta.

    Por encima del limite de siempre se quita lo de "una frase corta": con 80
    palabras se contradiria con el propio limite.
    """
    if limite_palabras <= LIMITE_PALABRAS_POR_DEFECTO:
        return (
            f"- Se MUY breve: maximo {limite_palabras} palabras por respuesta (una frase corta, dos\n"
            "  como mucho). Nada de parrafos: directo al punto y al dato. Participa\n"
            "  solo cuando sea tu turno."
        )
    return (
        f"- Se breve: maximo {limite_palabras} palabras por respuesta, en un solo parrafo.\n"
        "  Directo al punto y al dato. Participa solo cuando sea tu turno."
    )


def armar_prompt(plantilla: str, partes_por_persona: dict, condiciones: Condiciones) -> str:
    """Completa la plantilla de un equipo segun las condiciones.

    Args:
        plantilla: prompt del equipo con huecos `{...}`.
        partes_por_persona: textos de esos huecos para cada persona con equipo.
        condiciones: condiciones del debate.
    """
    longitud = regla_de_longitud(condiciones.limite_palabras)
    if condiciones.persona == PERSONA_NEUTRAL:
        return PROMPT_NEUTRAL.format(longitud=longitud)
    return plantilla.format(longitud=longitud, **partes_por_persona[condiciones.persona])
