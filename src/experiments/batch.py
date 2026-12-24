"""Definicion de un lote de debates: que se pregunta, en que condiciones y cuantas veces.

Un lote se escribe en TOML (ver experiments/ejemplo.toml). Aca solo se lee y se
convierte en una lista de ejecuciones; quien las corre es runner.py.
"""

import hashlib
import json
import re
import tomllib
from dataclasses import dataclass
from itertools import product
from pathlib import Path
from typing import Any

from src.config.conditions import Condiciones
from src.config.settings import (
    DEFAULT_ROUNDS_BY_STYLE,
    MODE_MCP,
    MODES,
    STYLE_DEBATE,
    STYLES,
)


class LoteInvalido(ValueError):
    """El archivo del lote tiene un error; el mensaje dice cual."""


@dataclass(frozen=True)
class Pregunta:
    id: str
    texto: str


@dataclass(frozen=True)
class Situacion:
    """Todo lo que define como se debate, salvo la pregunta y la repeticion."""

    condiciones: Condiciones
    mode: str
    style: str
    rondas: int

    @property
    def id(self) -> str:
        c = self.condiciones
        partes = [self.mode, self.style, f"{self.rondas}r", c.persona, f"{c.limite_palabras}p"]
        if c.evidencia_visible:
            partes.append("evidencia")
        if not c.busqueda_web:
            partes.append("sinweb")
        return "-".join(partes)

    def como_dict(self) -> dict:
        return {"mode": self.mode, "style": self.style, "rondas": self.rondas, **self.condiciones.como_dict()}


@dataclass(frozen=True)
class Ejecucion:
    pregunta: Pregunta
    situacion: Situacion
    repeticion: int
    semilla: int

    @property
    def clave(self) -> str:
        """Identifica la ejecucion dentro del lote; sirve para no repetirla."""
        return f"{self.pregunta.id}/{self.situacion.id}/{self.repeticion}"


@dataclass(frozen=True)
class Lote:
    nombre: str
    preguntas: tuple[Pregunta, ...]
    situaciones: tuple[Situacion, ...]
    repeticiones: int
    semilla: int

    def ejecuciones(self) -> list[Ejecucion]:
        """Lista completa, siempre en el mismo orden.

        Las condiciones van en el bucle interior: si el lote se corta a la mitad,
        lo que ya corrio compara las mismas preguntas en todas las condiciones.
        """
        return [
            Ejecucion(pregunta, situacion, repeticion, _semilla_de(self.semilla, pregunta.id, repeticion))
            for repeticion in range(1, self.repeticiones + 1)
            for pregunta in self.preguntas
            for situacion in self.situaciones
        ]


def _semilla_de(base: int, pregunta_id: str, repeticion: int) -> int:
    """Semilla del orden de turnos: no depende de la condicion, para que en todas
    empiece el mismo equipo, ni de la posicion de la pregunta en el archivo.
    """
    texto = f"{base}|{pregunta_id}|{repeticion}"
    return int(hashlib.sha256(texto.encode("utf-8")).hexdigest()[:8], 16)


_ID_VALIDO = re.compile(r"[a-z0-9_-]+")
_CLAVES_LOTE = {"nombre": str, "preguntas": (str, list), "repeticiones": int, "semilla": int, "condiciones": list}
_CLAVES_CONDICION = {
    "mode": str,
    "style": str,
    "rondas": int,
    "persona": str,
    "limite_palabras": int,
    "evidencia_visible": bool,
    "busqueda_web": bool,
}


def _comprobar(datos: dict, tipos: dict, donde: str) -> None:
    """Rechaza claves desconocidas y tipos equivocados.

    Una clave mal escrita se ignoraria en silencio y el lote correria con el
    valor por defecto, asi que es un error y no un aviso.
    """
    for clave, valor in datos.items():
        if clave not in tipos:
            raise LoteInvalido(f"{donde}: '{clave}' no existe. Opciones: {', '.join(tipos)}.")
        tipo = tipos[clave]
        # En Python True tambien es un int.
        if not isinstance(valor, tipo) or (tipo is int and isinstance(valor, bool)):
            raise LoteInvalido(f"{donde}: '{clave}' tiene un valor de tipo incorrecto: {valor!r}.")


def _leer_preguntas(origen: Any, carpeta: Path) -> tuple[Pregunta, ...]:
    if isinstance(origen, str):
        ruta = carpeta / origen
        try:
            origen = json.loads(ruta.read_text(encoding="utf-8"))
        except OSError as exc:
            raise LoteInvalido(f"No se pudo leer el archivo de preguntas {ruta}: {exc.strerror}.") from exc
        except json.JSONDecodeError as exc:
            raise LoteInvalido(f"{ruta} no es un JSON valido: {exc}.") from exc
    if not isinstance(origen, list) or not origen:
        raise LoteInvalido("Hace falta al menos una pregunta.")

    preguntas = []
    for i, dato in enumerate(origen, 1):
        # Puede traer mas campos (p. ej. los hechos relevantes): aca no se usan.
        if not isinstance(dato, dict) or not all(isinstance(dato.get(k), str) for k in ("id", "texto")):
            raise LoteInvalido(f"La pregunta {i} necesita 'id' y 'texto'.")
        if not _ID_VALIDO.fullmatch(dato["id"]):
            raise LoteInvalido(f"El id '{dato['id']}' solo puede tener minusculas, numeros, '-' y '_'.")
        if not dato["texto"].strip():
            raise LoteInvalido(f"La pregunta '{dato['id']}' esta vacia.")
        preguntas.append(Pregunta(dato["id"], dato["texto"]))
    _sin_repetidos("pregunta", [p.id for p in preguntas])
    return tuple(preguntas)


def _expandir(bloque: Any, numero: int) -> list[Situacion]:
    """Convierte un bloque [[condiciones]] en situaciones: cada clave puede ser un
    valor o una lista, y se combinan todas con todas.
    """
    donde = f"condiciones, bloque {numero}"
    if not isinstance(bloque, dict):
        raise LoteInvalido(f"{donde}: tiene que ser una tabla [[condiciones]].")
    listas = {clave: valor if isinstance(valor, list) else [valor] for clave, valor in bloque.items()}
    for clave, valores in listas.items():
        if not valores:
            raise LoteInvalido(f"{donde}: '{clave}' es una lista vacia.")

    situaciones = []
    for combinacion in product(*listas.values()):
        valores = dict(zip(listas, combinacion))
        _comprobar(valores, _CLAVES_CONDICION, donde)
        mode = valores.pop("mode", MODE_MCP)
        style = valores.pop("style", STYLE_DEBATE)
        if mode not in MODES:
            raise LoteInvalido(f"{donde}: mode '{mode}' invalido. Opciones: {', '.join(MODES)}.")
        if style not in STYLES:
            raise LoteInvalido(f"{donde}: style '{style}' invalido. Opciones: {', '.join(STYLES)}.")
        rondas = valores.pop("rondas", DEFAULT_ROUNDS_BY_STYLE[style])
        if rondas < 1:
            raise LoteInvalido(f"{donde}: 'rondas' tiene que ser 1 o mas.")
        try:
            condiciones = Condiciones(**valores)
            condiciones.validar(mode, style)
        except ValueError as exc:
            raise LoteInvalido(f"{donde}: {exc}") from exc
        situaciones.append(Situacion(condiciones, mode, style, rondas))
    return situaciones


def _sin_repetidos(que: str, ids: list[str]) -> None:
    repetidos = sorted({i for i in ids if ids.count(i) > 1})
    if repetidos:
        raise LoteInvalido(f"Hay {que} repetida: {', '.join(repetidos)}.")


def leer_lote(ruta: Path) -> Lote:
    """Lee un lote de un archivo TOML. Lanza LoteInvalido si algo no cuadra."""
    try:
        datos = tomllib.loads(ruta.read_text(encoding="utf-8"))
    except (tomllib.TOMLDecodeError, UnicodeDecodeError) as exc:
        raise LoteInvalido(f"{ruta} no es un TOML valido: {exc}.") from exc

    _comprobar(datos, _CLAVES_LOTE, str(ruta))
    faltan = [clave for clave in ("nombre", "preguntas", "condiciones") if clave not in datos]
    if faltan:
        raise LoteInvalido(f"{ruta}: falta {', '.join(faltan)}.")
    if not _ID_VALIDO.fullmatch(datos["nombre"]):
        raise LoteInvalido("El nombre del lote solo puede tener minusculas, numeros, '-' y '_'.")
    repeticiones = datos.get("repeticiones", 1)
    if repeticiones < 1:
        raise LoteInvalido("'repeticiones' tiene que ser 1 o mas.")

    situaciones = [s for i, bloque in enumerate(datos["condiciones"], 1) for s in _expandir(bloque, i)]
    if not situaciones:
        raise LoteInvalido("Hace falta al menos un bloque [[condiciones]].")
    _sin_repetidos("condicion", [s.id for s in situaciones])

    return Lote(
        nombre=datos["nombre"],
        preguntas=_leer_preguntas(datos["preguntas"], ruta.parent),
        situaciones=tuple(situaciones),
        repeticiones=repeticiones,
        semilla=datos.get("semilla", 0),
    )
