"""Archivos para que dos personas anoten a ciegas, y cuanto coinciden.

Cada persona recibe el mismo CSV: una fila por respuesta y dato, y una columna
`marca` vacia. Los archivos no dicen que condicion ni que equipo le toco al
agente, ni lo que decidieron las reglas o el juez.
"""

import csv
import io
import random
from collections import defaultdict
from dataclasses import dataclass
from pathlib import Path
from typing import Iterable, Optional

from src.evaluation.judge import CONTRADICE, CRITERIO, DICE, NO_DICE, Respuesta
from src.evaluation.metrics import (
    MINIMO_PARA_INTERVALO,
    Veredicto,
    clave_de_turno,
    intervalo,
    medir_debate,
)
from src.evaluation.questions import PreguntaEvaluable
from src.mcp_server.facts import HECHOS

COLUMNAS = ("respuesta_id", "pregunta", "respuesta", "dato_id", "dato", "marca")
_MARCAS = {"s": DICE, "si": DICE, "sí": DICE, "n": NO_DICE, "no": NO_DICE, "c": CONTRADICE}

# Acuerdo minimo que pide el plan del paper para dar por bueno un detector.
KAPPA_MINIMO = 0.7

GUIA = (
    """\
GUÍA PARA ANOTAR

1. Abre tu archivo (el que termina en 1 o en 2) con Excel o Google Sheets.
2. En la columna "marca" escribe s, c o n en TODAS las filas. No cambies las demás.
3. Guarda con el mismo nombre y en formato CSV.

No comentes las respuestas con la otra persona ni mires los resultados del
experimento hasta que las dos hayan terminado.

"""
    + CRITERIO
)

Marcas = dict[tuple[str, str], str]  # (id de la respuesta, id del dato) -> marca


class AnotacionInvalida(ValueError):
    """Un archivo anotado no se puede usar; el mensaje dice que hay que arreglar."""


# --- Preparar los archivos --------------------------------------------------------------


def rutas_de_anotacion(resultados: Path) -> tuple[Path, Path, Path]:
    """Archivo de la persona 1, de la persona 2, y la guia."""
    return tuple(resultados.with_suffix(f".anotar-{fin}") for fin in ("1.csv", "2.csv", "guia.txt"))


def elegir_muestra(respuestas: list[Respuesta], cuantas: int, semilla: int = 0) -> list[Respuesta]:
    """Muestra al azar repartida por igual entre condiciones y equipos."""
    azar = random.Random(semilla)
    grupos: dict[str, list[Respuesta]] = defaultdict(list)
    for r in sorted(respuestas, key=lambda r: r.clave):
        grupos[r.grupo].append(r)
    for grupo in grupos.values():
        azar.shuffle(grupo)
    turnos = sorted(grupos)
    azar.shuffle(turnos)
    elegidas: list[Respuesta] = []
    while len(elegidas) < cuantas and any(grupos.values()):
        elegidas += [grupos[g].pop() for g in turnos if grupos[g]]
    elegidas = elegidas[:cuantas]
    azar.shuffle(elegidas)  # sin esto, el orden delataria la condicion
    return elegidas


def _para_celda(texto: str) -> str:
    """Una linea, y sin que Excel la tome por una formula."""
    texto = " ".join(texto.split())
    return "'" + texto if texto[:1] in ("=", "+", "-", "@") else texto


def _escribir_csv(ruta: Path, columnas: Iterable[str], filas: Iterable[Iterable[str]]) -> None:
    # ";" y utf-8-sig es lo que abre bien Excel en espanol.
    with ruta.open("w", encoding="utf-8-sig", newline="") as archivo:
        tabla = csv.writer(archivo, delimiter=";")
        tabla.writerow(columnas)
        tabla.writerows(filas)


def guardar_para_anotar(muestra: list[Respuesta], resultados: Path) -> tuple[Path, Path, Path]:
    """Escribe los dos CSV y la guia. Nunca pisa un archivo: puede estar ya anotado."""
    rutas = rutas_de_anotacion(resultados)
    existentes = [str(r) for r in rutas if r.exists()]
    if existentes:
        raise AnotacionInvalida(f"Ya existe {', '.join(existentes)}. Muevelo a otro sitio si quieres empezar de nuevo.")
    filas = [
        (r.id, _para_celda(r.pregunta), _para_celda(r.texto), dato, HECHOS[dato].texto, "")
        for r in muestra
        for dato in r.datos
    ]
    for ruta in rutas[:2]:
        _escribir_csv(ruta, COLUMNAS, filas)
    rutas[2].write_text(GUIA, encoding="utf-8-sig")
    return rutas


# --- Leer lo anotado ----------------------------------------------------------------------


def leer_anotacion(ruta: Path) -> Marcas:
    """Lee un CSV anotado, lo haya guardado Excel, Google Sheets o un editor."""
    try:
        crudo = ruta.read_bytes()
    except OSError as exc:
        raise AnotacionInvalida(f"No se pudo leer {ruta}: {exc.strerror}.") from exc
    try:
        texto = crudo.decode("utf-8-sig")
    except UnicodeDecodeError:
        texto = crudo.decode("cp1252", errors="replace")  # el "CSV" a secas de Excel
    cabecera = texto.partition("\n")[0]
    tabla = csv.DictReader(io.StringIO(texto, newline=""), delimiter=max(";,\t", key=cabecera.count))
    if not {"respuesta_id", "dato_id", "marca"} <= set(tabla.fieldnames or ()):
        raise AnotacionInvalida(f"A {ruta} le faltan columnas. Tienen que estar: {', '.join(COLUMNAS)}.")

    marcas: Marcas = {}
    malas = []
    for numero, fila in enumerate(tabla, 2):
        par = ((fila["respuesta_id"] or "").strip(), (fila["dato_id"] or "").strip())
        if not any(par):
            continue
        marca = _MARCAS.get((fila["marca"] or "").strip().lower())
        if marca is None:
            malas.append(numero)
        elif par in marcas:
            raise AnotacionInvalida(f"La fila {numero} de {ruta} esta repetida.")
        else:
            marcas[par] = marca
    if malas:
        donde = ", ".join(map(str, malas[:5])) + ("..." if len(malas) > 5 else "")
        raise AnotacionInvalida(f"En {ruta} hay {len(malas)} filas sin una marca s, c o n: {donde}")
    return marcas


def comprobar_anotaciones(uno: Marcas, dos: Marcas, respuestas: list[Respuesta]) -> list[Respuesta]:
    """Las respuestas anotadas. Las dos personas tienen que haber visto lo mismo."""
    if not uno or uno.keys() != dos.keys():
        raise AnotacionInvalida(
            f"Las dos personas no anotaron las mismas filas ({len(uno.keys() ^ dos.keys())} distintas)."
        )
    anotadas = [r for r in respuestas if r.id in {id_ for id_, _ in uno}]
    if {(r.id, dato) for r in anotadas for dato in r.datos} != uno.keys():
        raise AnotacionInvalida("Los archivos anotados no corresponden a estos resultados, o cambio el banco de preguntas.")
    return anotadas


# --- Acuerdo --------------------------------------------------------------------------------


@dataclass(frozen=True)
class Acuerdo:
    kappa: Optional[float]
    minimo: Optional[float]
    maximo: Optional[float]
    de_menos: int  # lo dice segun la referencia, y el otro no lo vio
    de_mas: int


def kappa(si_si: int, si_no: int, no_si: int, no_no: int) -> Optional[float]:
    """Kappa de Cohen: acuerdo descontando el que saldria por azar."""
    total = si_si + si_no + no_si + no_no
    if not total:
        return None
    observado = (si_si + no_no) / total
    si_a, si_b = (si_si + si_no) / total, (si_si + no_si) / total
    por_azar = si_a * si_b + (1 - si_a) * (1 - si_b)
    # Si los dos marcan siempre lo mismo no hay nada que descontar.
    return None if por_azar == 1 else (observado - por_azar) / (1 - por_azar)


def medir_acuerdo(marcas: Marcas, referencia: Marcas) -> Acuerdo:
    """Compara si el dato se dijo o no. "Contradice" cuenta como no dicho, igual
    que en las metricas.
    """
    por_respuesta: dict[str, list[int]] = defaultdict(lambda: [0, 0, 0, 0])
    for par, marca in referencia.items():
        por_respuesta[par[0]][2 * (marcas[par] != DICE) + (marca != DICE)] += 1
    cuentas = [por_respuesta[id_] for id_ in sorted(por_respuesta)]

    def juntar(filas: list[list[int]]) -> Optional[float]:
        return kappa(*map(sum, zip(*filas)))

    # Se remuestrean respuestas enteras: las marcas de una misma se parecen.
    limites = intervalo(cuentas, juntar) if len(cuentas) >= MINIMO_PARA_INTERVALO else (None, None)
    _, de_mas, de_menos, _ = map(sum, zip(*cuentas))
    return Acuerdo(juntar(cuentas), *limites, de_menos=de_menos, de_mas=de_mas)


def guardar_desacuerdos(ruta: Path, anotadas: list[Respuesta], quienes: dict[str, Marcas]) -> int:
    """CSV con las filas donde alguien marco distinto, para revisarlas."""
    filas = [
        (r.id, _para_celda(r.pregunta), _para_celda(r.texto), dato, HECHOS[dato].texto, *(m[r.id, dato] for m in quienes.values()))
        for r in anotadas
        for dato in r.datos
        if len({m[r.id, dato] for m in quienes.values()}) > 1
    ]
    _escribir_csv(ruta, (*COLUMNAS[:-1], *quienes), filas)
    return len(filas)


def marcas_de(respuestas: list[Respuesta], veredictos: dict[str, Veredicto]) -> Marcas:
    """Pasa los veredictos al mismo formato que lo anotado."""
    marcas: Marcas = {}
    for r in respuestas:
        v = veredictos[r.clave]
        for dato in r.datos:
            marcas[r.id, dato] = DICE if dato in v.dichos else CONTRADICE if dato in v.contradichos else NO_DICE
    return marcas


def veredictos_de_las_reglas(debates: Iterable[tuple[dict, PreguntaEvaluable]]) -> dict[str, Veredicto]:
    """Lo que detectan las reglas, que nunca dicen que algo se contradiga."""
    return {
        clave_de_turno(fila["clave"], fila["turno"]): Veredicto(frozenset(), fila["_dichos"], frozenset())
        for linea, pregunta in debates
        for fila in medir_debate(linea, pregunta)
    }
