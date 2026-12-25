"""Corre un lote de debates y guarda cada uno como una linea JSON.

Cada linea se basta sola: lleva la condicion, el modelo, los prompts, lo que
leyo cada agente, lo que consulto y lo que respondio. El texto del modelo no se
puede reproducir, asi que lo que se guarda aca es el dato del experimento.
"""

import asyncio
import hashlib
import json
import os
import subprocess
import time
from collections import deque
from contextlib import aclosing
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Awaitable, Callable, Iterable, Optional, TypeVar

from src.agents import barcelona_agent, real_madrid_agent
from src.agents.base_agent import armar_instrucciones
from src.config.settings import MODEL_PROVIDER, MODEL_TEMPERATURE
from src.experiments.batch import Ejecucion, Lote, Situacion
from src.mcp_server import data
from src.mcp_server.facts import HECHOS
from src.orchestrator.graph import build_debate_graph
from src.orchestrator.state import initial_state

OK = "ok"
FALLO = "fallo"

# Si fallan tantas seguidas el problema es general (cuota agotada, key invalida):
# seguir solo llenaria el archivo de fallos.
MAX_FALLOS_SEGUIDOS = 5
TIMEOUT_SEGUNDOS = 300

_RAIZ = Path(__file__).resolve().parents[2]

T = TypeVar("T")


class ResultadosIncompatibles(ValueError):
    """El archivo de resultados no se puede continuar con la configuracion actual."""


# --- Que version de todo se uso -------------------------------------------------


def huella(valor: Any) -> str:
    """Resumen corto que cambia si cambia el valor."""
    texto = json.dumps(valor, ensure_ascii=False, sort_keys=True, default=str)
    return hashlib.sha256(texto.encode("utf-8")).hexdigest()[:16]


def version_catalogo() -> str:
    """Fecha de corte y huella de los datos que puede ver un agente.

    `favorece` queda fuera a proposito: anotar esa etiqueta no cambia lo que ven
    los agentes, asi que no invalida los debates ya hechos.
    """
    datos = {nombre: valor for nombre, valor in vars(data).items() if nombre.isupper()}
    hechos = [h.para_agente() for h in HECHOS.values()]
    return f"{data.FECHA_CORTE}-{huella([datos, hechos])}"


def commit_actual() -> str:
    """Commit del codigo que corre, con '-sucio' si hay cambios sin guardar."""

    def git(*args: str) -> str:
        return subprocess.run(
            ["git", *args], cwd=_RAIZ, capture_output=True, text=True, check=True, timeout=10
        ).stdout.strip()

    try:
        return git("rev-parse", "HEAD") + ("-sucio" if git("status", "--porcelain", "--untracked-files=no") else "")
    except (OSError, subprocess.SubprocessError):
        return "desconocido"


def prompts_de(situacion: Situacion) -> dict[str, str]:
    """Prompt de sistema completo que recibe cada agente."""
    instrucciones = armar_instrucciones(situacion.mode, situacion.style, situacion.condiciones)
    return {
        agente.TEAM_NAME: agente.build_system_prompt(situacion.condiciones) + instrucciones
        for agente in (barcelona_agent, real_madrid_agent)
    }


@dataclass(frozen=True)
class Entorno:
    """Lo que es igual en todas las ejecuciones de una corrida."""

    modelo: str = MODEL_PROVIDER
    temperatura: float = MODEL_TEMPERATURE
    commit: str = field(default_factory=commit_actual)
    version_catalogo: str = field(default_factory=version_catalogo)


def _configuracion(ejecucion: Ejecucion, entorno: Entorno) -> dict[str, Any]:
    """Lo que puede cambiar la respuesta. Al reanudar tiene que ser lo mismo."""
    return {
        "pregunta": ejecucion.pregunta.texto,
        "condicion": ejecucion.situacion.como_dict(),
        "semilla": ejecucion.semilla,
        "modelo": entorno.modelo,
        "temperatura": entorno.temperatura,
        "version_catalogo": entorno.version_catalogo,
        "prompts": prompts_de(ejecucion.situacion),
    }


# --- Leer y reanudar --------------------------------------------------------------


def leer_resultados(ruta: Path, reparar: bool = True) -> tuple[list[dict], bool]:
    """Lee las lineas ya guardadas. Devuelve tambien si la ultima estaba cortada.

    Una ultima linea a medias (se corto mientras se escribia) se quita del
    archivo: esa ejecucion cuenta como no hecha y se vuelve a correr. Con
    `reparar=False` solo se ignora, sin tocar el archivo. Una linea
    rota en cualquier otro sitio es un error, porque no la dejo este programa.
    """
    if not ruta.exists():
        return [], False
    completo, salto, resto = ruta.read_bytes().rpartition(b"\n")
    if resto and reparar:
        with ruta.open("r+b") as archivo:
            archivo.truncate(len(completo + salto))

    lineas = []
    for numero, linea in enumerate(completo.split(b"\n") if completo else [], 1):
        try:
            dato = json.loads(linea)
            dato["clave"], dato["estado"]
        except (ValueError, KeyError, TypeError) as exc:
            raise ResultadosIncompatibles(f"La linea {numero} de {ruta} esta danada. Revisala antes de seguir.") from exc
        lineas.append(dato)
    return lineas, bool(resto)


def separar_hechas(
    previas: list[dict], configuraciones: dict[str, dict[str, Any]], que_hacer: str
) -> tuple[set[str], set[str], set[str]]:
    """(claves hechas, claves que solo fallaron, commits) de lo ya guardado.

    Lanza ResultadosIncompatibles si algo guardado se hizo con otra configuracion:
    mezclarlo en un archivo arruinaria la comparacion.
    """
    hechas, fallidas, commits = set(), set(), set()
    for linea in previas:
        actual = configuraciones.get(linea["clave"])
        if actual is None:
            continue
        distintos = [campo for campo, valor in actual.items() if linea.get(campo) != valor]
        if distintos:
            raise ResultadosIncompatibles(
                f"'{linea['clave']}' ya se corrio con otra configuracion ({', '.join(distintos)}). {que_hacer}"
            )
        commits.add(linea.get("commit"))
        (hechas if linea["estado"] == OK else fallidas).add(linea["clave"])
    return hechas, fallidas - hechas, commits


@dataclass(frozen=True)
class Plan:
    """Que falta por correr de un lote."""

    total: int
    hechas: int
    pendientes: tuple[Ejecucion, ...]
    fallos_a_reintentar: int
    otros_commits: tuple[str, ...]


def planificar(lote: Lote, previas: list[dict], entorno: Entorno) -> Plan:
    """Compara el lote con lo ya guardado.

    Lanza ResultadosIncompatibles si algo guardado se hizo con otra pregunta,
    modelo, datos o prompts.
    """
    ejecuciones = {e.clave: e for e in lote.ejecuciones()}
    guardadas = {linea["clave"] for linea in previas}
    hechas, fallidas, commits = separar_hechas(
        previas,
        {clave: _configuracion(e, entorno) for clave, e in ejecuciones.items() if clave in guardadas},
        "Usa otro 'nombre' en el lote, o vuelve a la configuracion anterior.",
    )
    pendientes = tuple(e for clave, e in ejecuciones.items() if clave not in hechas)
    return Plan(
        total=len(ejecuciones),
        hechas=len(hechas),
        pendientes=pendientes,
        fallos_a_reintentar=len(fallidas),
        otros_commits=tuple(sorted(str(c) for c in commits - {entorno.commit})),
    )


# --- Correr -------------------------------------------------------------------------


def sin_secretos(texto: str) -> str:
    """Tapa credenciales que un proveedor pudiera incluir en un mensaje de error:
    los resultados se van a publicar.
    """
    for nombre, valor in os.environ.items():
        if len(valor) >= 8 and any(p in nombre.upper() for p in ("KEY", "TOKEN", "SECRET", "PASSWORD")):
            texto = texto.replace(valor, "***")
    return texto


async def _debatir(grafo, estado: dict) -> Optional[str]:
    """Corre un debate y va dejando el avance en `estado`. Devuelve el error, si hubo."""
    async with aclosing(grafo.astream(dict(estado), stream_mode="values")) as avances:
        async for parcial in avances:
            estado.update(parcial)
            if estado["messages"] and estado["messages"][-1].get("error"):
                # El debate ya no sirve: no gastamos los turnos que faltan.
                return estado["messages"][-1]["error"]
    if estado["turns_taken"] != estado["max_turns"]:
        return f"El debate termino con {estado['turns_taken']} de {estado['max_turns']} turnos."
    return None


async def _ejecutar(grafo, ejecucion: Ejecucion, lote: Lote, entorno: Entorno) -> dict:
    estado = initial_state(
        ejecucion.pregunta.texto,
        max_rounds=ejecucion.situacion.rondas,
        style=ejecucion.situacion.style,
        semilla=ejecucion.semilla,
    )
    inicio, reloj = datetime.now(timezone.utc), time.monotonic()
    try:
        async with asyncio.timeout(TIMEOUT_SEGUNDOS) as limite:
            error = await _debatir(grafo, estado)
    except Exception as exc:
        if limite.expired():
            error = f"El debate no termino en {TIMEOUT_SEGUNDOS} segundos."
        else:
            error = sin_secretos(f"{type(exc).__name__}: {exc}")
    return {
        "clave": ejecucion.clave,
        "estado": FALLO if error else OK,
        "error": error,
        "lote": lote.nombre,
        "pregunta_id": ejecucion.pregunta.id,
        "repeticion": ejecucion.repeticion,
        **_configuracion(ejecucion, entorno),
        "commit": entorno.commit,
        "turn_order": estado["turn_order"],
        "messages": estado["messages"],
        "fecha": inicio.isoformat(timespec="seconds"),
        "duracion_s": round(time.monotonic() - reloj, 1),
    }


@dataclass
class Resumen:
    ok: int = 0
    fallos: int = 0
    detenido: bool = False


async def correr_cola(
    pendientes: Iterable[T],
    hacer: Callable[[T], Awaitable[dict]],
    ruta: Path,
    paralelo: int = 1,
    al_terminar: Callable[[dict], None] = lambda linea: None,
) -> Resumen:
    """Hace cada cosa pendiente y agrega su linea al archivo en cuanto termina."""
    cola = deque(pendientes)
    resumen = Resumen()
    seguidos = 0
    ruta.parent.mkdir(parents=True, exist_ok=True)

    with ruta.open("a", encoding="utf-8", newline="\n") as archivo:

        async def trabajar() -> None:
            nonlocal seguidos
            while cola and not resumen.detenido:
                linea = await hacer(cola.popleft())
                archivo.write(json.dumps(linea, ensure_ascii=False) + "\n")
                archivo.flush()
                os.fsync(archivo.fileno())
                if linea["estado"] == OK:
                    resumen.ok += 1
                    seguidos = 0
                else:
                    resumen.fallos += 1
                    seguidos += 1
                    if seguidos >= MAX_FALLOS_SEGUIDOS:
                        resumen.detenido = True
                al_terminar(linea)

        await asyncio.gather(*(trabajar() for _ in range(paralelo)))
    return resumen


async def correr(
    lote: Lote,
    ejecuciones: list[Ejecucion],
    ruta: Path,
    entorno: Entorno,
    paralelo: int = 1,
    al_terminar: Callable[[dict], None] = lambda linea: None,
) -> Resumen:
    """Corre las ejecuciones y agrega una linea al archivo cuando termina cada una.

    Los grafos se arman antes de empezar: si el servidor MCP o el modelo no
    estan bien configurados, falla aca sin gastar nada.
    """
    grafos = {}
    for situacion in dict.fromkeys(e.situacion for e in ejecuciones):
        grafos[situacion] = await build_debate_graph(
            mode=situacion.mode, style=situacion.style, condiciones=situacion.condiciones
        )

    async def debatir(ejecucion: Ejecucion) -> dict:
        return await _ejecutar(grafos[ejecucion.situacion], ejecucion, lote, entorno)

    return await correr_cola(ejecuciones, debatir, ruta, paralelo, al_terminar)
