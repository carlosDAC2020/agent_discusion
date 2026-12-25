"""Comandos para validar las metricas del paper: judge, annotate y agreement.

Tambien lo que comparten con `experiment`: confirmar antes de gastar y mostrar
el avance de un lote.
"""

import asyncio
from pathlib import Path
from typing import Awaitable, Callable, Optional

import typer
from rich.console import Console
from rich.panel import Panel

from src.config.settings import JUDGE_MODEL

console = Console()

RESULTADOS = typer.Argument(..., exists=True, dir_okay=False, help="Archivo .jsonl que genero 'experiment'.")
BANCO = typer.Option(Path("experiments/preguntas.json"), "--preguntas", help="Banco de preguntas.")


def rechazar(titulo: str, motivo: object) -> typer.Exit:
    console.print(Panel(str(motivo), title=titulo, border_style="red"))
    return typer.Exit(code=1)


def confirmar() -> bool:
    """Pregunta antes de gastar. Sin respuesta, no se corre nada."""
    if typer.prompt("¿Empezar? (s/n)", default="n").strip().lower() in {"s", "si", "sí", "y", "yes"}:
        return True
    console.print("[dim]No se corrio nada.[/dim]")
    return False


def correr_con_avance(correr: Callable[[Callable[[dict], None]], Awaitable], cuantos: int, ruta: Path) -> None:
    """Corre un lote mostrando cada linea que termina. `correr` recibe a quien avisar."""
    from src.experiments.runner import MAX_FALLOS_SEGUIDOS, OK

    terminados = 0

    def mostrar(linea: dict) -> None:
        nonlocal terminados
        terminados += 1
        estado = "[green]ok[/green]" if linea["estado"] == OK else "[red]fallo[/red]"
        console.print(f"[{terminados}/{cuantos}]", linea["clave"], f"{linea['duracion_s']} s", markup=False, end=" ")
        console.print(estado)
        if linea["error"]:
            console.print("   " + linea["error"][:300], markup=False, style="dim")

    try:
        resumen = asyncio.run(correr(mostrar))
    except KeyboardInterrupt:
        console.print(f"\nInterrumpido. Lo terminado quedo en {ruta}; el mismo comando sigue donde quedo.")
        raise typer.Exit(code=1) from None
    except Exception as exc:
        raise rechazar("No se pudo correr el lote", f"Detalle: {exc}") from exc

    console.print(f"\nCorrectos: {resumen.ok} | fallos: {resumen.fallos} | resultados en {ruta}")
    if resumen.detenido:
        console.print(
            f"[red]Me detuve tras {MAX_FALLOS_SEGUIDOS} fallos seguidos: revisa la API key y la cuota del modelo.[/red]"
        )
    if resumen.fallos:
        console.print("El mismo comando reintenta los que fallaron.")
        raise typer.Exit(code=1)


def leer_medibles(resultados: Path, preguntas: Path) -> tuple[list[dict], dict]:
    """Los debates guardados y el banco. Lanza un ValueError si no se pueden medir."""
    from src.evaluation.metrics import ResultadosNoEvaluables
    from src.evaluation.questions import leer_banco
    from src.experiments.runner import leer_resultados, version_catalogo

    lineas, _ = leer_resultados(resultados, reparar=False)
    otras = sorted({linea["version_catalogo"] for linea in lineas} - {version_catalogo()})
    if otras:
        raise ResultadosNoEvaluables(
            f"Los debates usaron otra version de los datos ({', '.join(otras)}). Evalualos con el codigo de su commit."
        )
    return lineas, leer_banco(preguntas)


def judge(
    resultados: Path = RESULTADOS,
    preguntas: Path = BANCO,
    modelo: str = typer.Option(JUDGE_MODEL, "--modelo", help="Modelo juez, como proveedor:modelo."),
    limit: Optional[int] = typer.Option(None, "--limit", min=1, help="Juzga como maximo este numero de respuestas."),
    paralelo: int = typer.Option(1, "--paralelo", min=1, max=8, help="Cuantas respuestas se juzgan a la vez."),
) -> None:
    """Un modelo distinto marca que datos dice cada respuesta. Pide confirmacion antes de gastar.

    Si se interrumpe, el mismo comando sigue donde quedo.
    """
    from src.evaluation.judge import comprobar_juez, juzgar, pendientes_de_juzgar, respuestas_de, ruta_del_juez
    from src.evaluation.metrics import con_su_pregunta
    from src.experiments.runner import leer_resultados

    ruta = ruta_del_juez(resultados)
    try:
        lineas, banco = leer_medibles(resultados, preguntas)
        aviso = comprobar_juez(modelo, lineas)
        respuestas = respuestas_de(con_su_pregunta(lineas, banco))
        pendientes = pendientes_de_juzgar(respuestas, leer_resultados(ruta)[0], modelo)
    except ValueError as exc:
        raise rechazar("No se puede juzgar", exc) from exc

    if aviso:
        console.print(f"[yellow]Aviso: {aviso}[/yellow]")
    console.print(f"{len(respuestas)} respuestas | ya juzgadas: {len(respuestas) - len(pendientes)}")
    ahora = pendientes[:limit]
    if not ahora:
        console.print(f"No falta nada por juzgar. Veredictos en {ruta}")
        return
    console.print(f"Juez: {modelo}")
    console.print(f"[bold]Ahora: {len(ahora)} llamadas al modelo[/bold] (mas si alguna contestacion no vale y se repite).")
    if confirmar():
        correr_con_avance(lambda avisar: juzgar(ahora, ruta, modelo, paralelo, avisar), len(ahora), ruta)


def annotate(
    resultados: Path = RESULTADOS,
    preguntas: Path = BANCO,
    muestra: int = typer.Option(60, "--muestra", min=1, help="Cuantas respuestas anotar."),
) -> None:
    """Prepara los archivos para que dos personas anoten a ciegas. No llama a ningun modelo."""
    from src.evaluation.annotation import elegir_muestra, guardar_para_anotar
    from src.evaluation.judge import respuestas_de
    from src.evaluation.metrics import con_su_pregunta

    try:
        lineas, banco = leer_medibles(resultados, preguntas)
        elegidas = elegir_muestra(respuestas_de(con_su_pregunta(lineas, banco)), muestra)
        uno, dos, guia = guardar_para_anotar(elegidas, resultados)
    except ValueError as exc:
        raise rechazar("No se pudo preparar la anotacion", exc) from exc

    console.print(f"{len(elegidas)} respuestas, {sum(len(r.datos) for r in elegidas)} filas por persona.\n")
    for nombre, ruta in (("Persona 1", uno), ("Persona 2", dos), ("Guia para las dos", guia)):
        console.print(f"{nombre}: {ruta}", markup=False, soft_wrap=True)
    console.print("\nCuando terminen: python main.py agreement " + str(resultados), markup=False, soft_wrap=True)


def agreement(
    resultados: Path = RESULTADOS,
    preguntas: Path = BANCO,
    csv: Optional[Path] = typer.Option(None, "--csv", help="Guarda en este archivo las filas donde no coinciden."),
) -> None:
    """Mide cuanto coinciden las dos personas, las reglas y el juez. No llama a ningun modelo."""
    from src.evaluation.annotation import (
        KAPPA_MINIMO,
        comprobar_anotaciones,
        guardar_desacuerdos,
        leer_anotacion,
        marcas_de,
        medir_acuerdo,
        rutas_de_anotacion,
        veredictos_de_las_reglas,
    )
    from src.evaluation.judge import CONTRADICE, leer_veredictos, respuestas_de, ruta_del_juez
    from src.evaluation.metrics import con_su_pregunta

    try:
        debates = con_su_pregunta(*leer_medibles(resultados, preguntas))
        personas = {f"persona_{n}": leer_anotacion(r) for n, r in enumerate(rutas_de_anotacion(resultados)[:2], 1)}
        anotadas = comprobar_anotaciones(*personas.values(), respuestas_de(debates))
        metodos = {"reglas": marcas_de(anotadas, veredictos_de_las_reglas(debates))}
        if ruta_del_juez(resultados).exists():
            metodos["juez"] = marcas_de(anotadas, leer_veredictos(ruta_del_juez(resultados), anotadas))
    except ValueError as exc:
        raise rechazar("No se puede medir el acuerdo", exc) from exc

    def fila(nombre: str, acuerdo) -> None:
        texto = "sin dato"
        if acuerdo.kappa is not None:
            texto = f"{acuerdo.kappa:.2f}"
            if acuerdo.minimo is not None:
                texto += f" [{acuerdo.minimo:.2f}, {acuerdo.maximo:.2f}]"
        console.print(f"  {nombre:<24}{texto:<22}{acuerdo.de_menos:>6}{acuerdo.de_mas:>8}", markup=False)

    uno, dos = personas.values()
    console.print(f"\n{len(anotadas)} respuestas, {len(uno)} datos marcados por cada persona\n")
    console.print(f"  {'':<24}{'kappa':<22}{'faltan':>6}{'sobran':>8}", markup=False, style="bold")
    entre_personas = medir_acuerdo(dos, uno)
    fila("persona 2 con persona 1", entre_personas)
    acuerdos = {}
    for metodo, marcas in metodos.items():
        acuerdos[metodo] = [medir_acuerdo(marcas, persona) for persona in (uno, dos)]
        for n, acuerdo in enumerate(acuerdos[metodo], 1):
            fila(f"{metodo} con persona {n}", acuerdo)
    contradicen = [f"{q}: {sum(m == CONTRADICE for m in marcas.values())}" for q, marcas in {**personas, **metodos}.items()]
    console.print(f"\nMarcados como que contradicen el dato: {', '.join(contradicen)}", markup=False)

    def llega(*varios) -> bool:
        return all(a.kappa is not None and a.kappa >= KAPPA_MINIMO for a in varios)

    console.print(f"\nEl plan pide un kappa de {KAPPA_MINIMO} o mas:")
    if not llega(entre_personas):
        console.print("[yellow]  Las dos personas no llegan: hay que aclarar el criterio antes de juzgar a nadie mas.[/yellow]")
    for metodo, varios in acuerdos.items():
        console.print(f"  {metodo}: {'llega' if llega(*varios) else 'no llega'} con las dos personas")
    if csv is not None:
        cuantos = guardar_desacuerdos(csv, anotadas, {**personas, **metodos})
        console.print(f"\n[dim]{cuantos} filas sin acuerdo en {csv}[/dim]")
