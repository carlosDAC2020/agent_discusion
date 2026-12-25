"""Que hechos del catalogo dice una respuesta, por reglas: cifra mas palabras clave.

Es preciso pero incompleto a proposito: solo ve lo que se dice CON CIFRA. "La
Fabrica lidera en minutos" menciona un hecho sin dar ningun numero y aca no
cuenta. Por eso lo que devuelve es un minimo, no todo lo que se dijo.
"""

import re
import unicodedata
from dataclasses import dataclass
from typing import Iterable, Optional

from src.mcp_server.facts import BARCELONA, HECHOS, REAL_MADRID, TEMA_PARTIDOS

# Palabras clave de cada hecho, sobre texto en minusculas y sin acentos. La
# primera tiene que estar en la misma frase que la cifra; las demas, en
# cualquier parte de la respuesta. Los jugadores se buscan por su apellido.
_FIGURAS = r"messi|cristiano|ronaldo|\bcr7\b"
_TECNICOS = r"guardiola|\bpep\b|zidane|zizou"
_CANTERA = r"canteran|futbolistas|jugadores|formados"
_ENCAJADOS = r"encaj|en contra|recibi"
_POR_PARTIDO = r"por partido|promedi|de media"
_CHAMPIONS = r"champions|(?<!super)copas? de europa|orejona"
_MINUTOS = r"minutos|\bmin\b"
_PISTAS: dict[str, tuple[str, ...]] = {
    "f_0001": (r"puesto|clasificacion",),
    "f_0002": (r"\bpuntos\b",),
    "f_0003": (r"victoria|triunfo|ganad",),
    "f_0004": (r"derrota|perdid",),
    "f_0005": (r"\bgol(es)?\b|tantos",),
    "f_0006": (_ENCAJADOS,),
    "f_0007": (r"diferencia",),
    "f_0020": (r"\bligas?\b|laliga",),
    "f_0021": (_CHAMPIONS,),
    "f_0022": (r"copas? del rey|\bcopas\b(?! (de|del|euro|inter))",),
    "f_0023": (r"supercopas?\b(?! de europa)",),
    "f_0024": (r"copas? de la liga",),
    "f_0025": (r"eva duarte",),
    "f_0026": (r"recopa",),
    "f_0027": (r"\buefa\b|europa league",),
    "f_0028": (r"supercopas? de europa",),
    "f_0029": (r"intercontinental(es)?\b(?! de la fifa)",),
    "f_0030": (r"mundial(es)? de clubes",),
    "f_0031": (r"intercontinental(es)? de la fifa",),
    "f_0032": (r"titulos|trofeos|palmares",),
    "f_0033": (r"mundial",),
    "f_0040": (r"victoria|triunfo|ganad", r"clasico"),
    "f_0041": (r"\bgol(es)?\b", r"clasico"),
    "f_0042": (r"liga", r"clasico"),
    "f_0043": (r"copa", r"clasico"),
    "f_0044": (r"champions", r"clasico"),
    "f_0045": (r"supercopa", r"clasico"),
    "f_0046": (r"ultimos", r"clasico"),
    "f_0047": (r"desde|2008", r"clasico"),
    "f_0080": (r"gole|\bgol\b|tantos", r"liga"),
    "f_0081": (r"gole|\bgol\b|tantos",),
    "f_0082": (r"asistencia|asistente", r"liga"),
    "f_0083": (r"asistencia|asistente",),
    "f_0084": (r"porterias? a cero|imbatid",),
    "f_0085": (r"\bbajas?\b|lesion",),
    "f_0300": (r"\bfinal(es)?\b",),
    "f_0301": (r"\bfinal(es)?\b",),
    "f_0302": (r"\bfinal(es)?\b|" + _CHAMPIONS, r"siglo xxi|este siglo"),
    "f_0303": (r"perdid|derrota", r"\bfinal(es)?\b"),
    "f_0304": (r"\bfinal(es)?\b", r"entre ambos|entre si|cara a cara|directas|partido unico"),
    "f_0320": (r"titulos|trofeos", _TECNICOS),
    "f_0321": (_CHAMPIONS, _TECNICOS),
    "f_0322": (r"seguid|consecutiv", _TECNICOS),
    "f_0323": (r"\bligas?\b", _TECNICOS),
    "f_0324": (r"copas?( del rey)?\b(?! de europa)", _TECNICOS),
    "f_0325": (r"\bano\b|sextete", _TECNICOS),
    "f_0326": (r"ganad|victoria|%|por ciento|porcentaje", _TECNICOS),
    "f_0327": (r"clasico", _TECNICOS),
    "f_0340": (r"\bgol(es)?\b|tantos", _FIGURAS),
    "f_0341": (r"copa", _FIGURAS),
    "f_0342": (r"\bgol(es)?\b|tantos", _FIGURAS),
    "f_0343": (r"champions", _FIGURAS),
    "f_0344": (_POR_PARTIDO, _FIGURAS),
    "f_0345": (_POR_PARTIDO, _FIGURAS, r"champions"),
    "f_0346": (r"balon(es)? de oro", _FIGURAS),
    "f_0347": (r"champions", _FIGURAS),
    "f_0360": (_CANTERA,),
    "f_0361": (_CANTERA,),
    "f_0362": (_MINUTOS,),
    "f_0363": (_CANTERA,),
    "f_0364": (_MINUTOS,),
    "f_0380": (r"fichaje",),
    "f_0381": (r"millones|euros|fichaje",),
    "f_0382": (r"millones|euros|fichaje",),
    "f_0400": (r"posesion",),
    "f_0401": (_POR_PARTIDO, r"\bgol(es)?\b"),
    "f_0402": (_POR_PARTIDO, _ENCAJADOS),
    "f_0403": (r"tiros|remates|disparos",),
}

_NUMEROS_EN_LETRAS = {
    palabra: numero
    for numero, palabra in enumerate(
        "cero uno dos tres cuatro cinco seis siete ocho nueve diez once doce trece catorce quince "
        "dieciseis diecisiete dieciocho diecinueve veinte".split()
    )
    # "uno" casi siempre es un pronombre, no una cifra.
    if palabra != "uno"
}
_CIFRA = re.compile(
    r"(?<![\w.,])(?P<entero>\d{1,3}(?:[. ]\d{3})+(?!\d)|\d+)(?:[.,](?P<decimal>\d{1,2})(?!\d))?"
    r"(?P<escala>\s*(?:mil|millones|millon|m)\b)?"
)
# Numeros que no son datos: fechas, temporadas y nombres como "las 5 grandes ligas".
_NO_ES_DATO = re.compile(
    r"\b\d{4}-\d\d-\d\d\b"
    r"|\b\d{1,2} de (?=enero|febrero|marzo|abril|mayo|junio|julio|agosto|septiembre|octubre|noviembre|diciembre)"
    r"|(?<=porterias a )cero|(?<=porteria a )cero"
    r"|\b(?:19|20)\d\d(?:\s*[-/]\s*\d{2,4})?\b"
    r"|\b(?:5|cinco)(?= (?:\w+ )?(?:grandes|principales|mayores|mejores) )"
    r"|\b(?:5|cinco)(?= ligas (?:mas|euro|de europa))"
    r"|(?<=ultimos )(?:5|10|cinco|diez)\b"
    r"|\b(?:10|diez)(?= (?:fichajes|ultimos))"
)
_FRASE = re.compile(r"[;!?¡¿\n]|\.(?!\d)")
_MARCADOR = re.compile(r"(?<![\d-])(\d)\s*-\s*(\d)(?![\d-])")


@dataclass(frozen=True)
class Cifra:
    """Un numero de la respuesta y el hecho al que corresponde, si hay alguno."""

    texto: str
    hecho: Optional[str]
    valor: float = 0.0
    equipos: frozenset[str] = frozenset()  # de que equipo es el numero
    visto: bool = False  # si el agente habia consultado ese hecho


def normalizar(texto: str) -> str:
    """Minusculas y sin acentos, conservando el largo para no perder posiciones."""
    letras = []
    for letra in texto:
        base = unicodedata.normalize("NFD", letra)[0].lower()
        letras.append(base if len(base) == 1 else letra)
    return "".join(letras)


def leer_cifras(texto: str) -> list[tuple[float, int, int, bool]]:
    """(valor, inicio, fin, en_letras) de cada numero que puede ser un dato."""
    limpio = _NO_ES_DATO.sub(lambda m: " " * len(m.group()), texto)
    cifras = []
    for m in _CIFRA.finditer(limpio):
        valor = float(re.sub(r"[. ]", "", m["entero"]) + "." + (m["decimal"] or "0"))
        escala = (m["escala"] or "").strip()
        fin = m.end("decimal") if m["decimal"] else m.end("entero")
        if escala == "mil":
            valor, fin = valor * 1_000, m.end()
        elif escala in ("millon", "millones", "m"):
            valor, fin = valor * 1_000_000, m.end()
        cifras.append((valor, m.start(), fin, False))
    for m in re.finditer(r"[a-z]+", limpio):
        if m.group() in _NUMEROS_EN_LETRAS:
            cifras.append((float(_NUMEROS_EN_LETRAS[m.group()]), m.start(), m.end(), True))
    return sorted(cifras, key=lambda c: c[1])


def coincide(dicho: float, real: float) -> bool:
    """Acepta los redondeos habituales: 302.000 por 302.678, o 83 por 83,3."""
    if dicho == real:
        return True
    if real >= 1_000:
        return abs(dicho - real) <= 0.01 * real
    if real == int(real):
        return False
    return dicho == round(real, 1) or (real >= 10 and dicho == int(dicho) and abs(dicho - real) < 1)


def _valores(id_: str) -> list[tuple[float, frozenset[str]]]:
    """Las cifras de un hecho y de que equipo es cada una."""
    hecho = HECHOS[id_]
    if hecho.equipo:  # ficha de un jugador
        claves = ("goles", "asistencias", "partidos", "porterias")
        return [
            (float(v), frozenset({hecho.equipo}))
            for k, v in hecho.valor.items()
            if k.startswith(claves) and isinstance(v, (int, float))
        ]
    valores = [(float(hecho.valor[e]), frozenset({e})) for e in (BARCELONA, REAL_MADRID)]
    if valores[0][0] == valores[1][0]:
        return [(valores[0][0], frozenset({BARCELONA, REAL_MADRID}))]
    # Los fichajes van en millones: "120 millones" ya se convirtio en 120.000.000.
    if id_ in ("f_0381", "f_0382"):
        valores += [(v * 1_000_000, e) for v, e in valores]
    return valores


def _pistas(id_: str) -> Optional[tuple[str, ...]]:
    if id_ in _PISTAS:
        return _PISTAS[id_]
    hecho = HECHOS[id_]
    if hecho.equipo:
        nombre = normalizar(hecho.texto.split(":")[0]).removesuffix(" jr")
        return (rf"\b{re.escape(nombre.split()[-1])}\b",)
    return None


def _distancia(patron: str, texto: str, inicio: int, fin: int, desde: int, hasta: int) -> Optional[int]:
    """Caracteres entre la cifra y la palabra clave mas cercana de su frase."""
    distancias = [
        max(m.start() + desde - fin, inicio - (m.end() + desde), 0) for m in re.finditer(patron, texto[desde:hasta])
    ]
    return min(distancias, default=None)


def cifras_de(
    respuesta: str, vistos: Iterable[str], otros: Iterable[str] = (), pregunta: str = ""
) -> list[Cifra]:
    """Busca a que hecho corresponde cada cifra de la respuesta.

    No se busca en todo el catalogo: "14 asistencias" de Messi, dicho de memoria,
    coincidiria con las de un jugador actual que nadie menciono.

    Args:
        respuesta: lo que dijo el agente.
        vistos: ids de los hechos que tenia a la vista en ese turno.
        otros: ids donde buscar solo si no coincide ninguno de los vistos (los
            relevantes para la pregunta). Salen con `visto=False`.
        pregunta: lo que se pregunto. Da contexto que la respuesta no repite: a
            "¿quien domina El Clasico?" se contesta "106 victorias cada uno".
    """
    vistos = {id_ for id_ in vistos if id_ in HECHOS}
    grupos = (sorted(vistos), sorted(set(otros) - vistos))
    texto, contexto = normalizar(respuesta), normalizar(pregunta)
    cortes = [0, *(m.end() for m in _FRASE.finditer(texto)), len(texto)]
    resultado: list[Cifra] = []

    # "2-0" puede ser el marcador de un partido que consulto.
    marcadores = {}
    for id_ in vistos:
        if HECHOS[id_].tema == TEMA_PARTIDOS:
            goles = _MARCADOR.search(HECHOS[id_].texto)
            if goles:
                marcadores.setdefault(frozenset(goles.groups()), []).append(id_)
    usados = []
    for m in _MARCADOR.finditer(texto):
        partidos = marcadores.get(frozenset(m.groups()))
        if partidos:
            resultado.append(Cifra(respuesta[m.start() : m.end()], min(partidos), visto=True))
            usados.append(m.span())

    for valor, inicio, fin, en_letras in leer_cifras(texto):
        if any(a <= inicio < b for a, b in usados):
            continue
        desde = max(c for c in cortes if c <= inicio)
        hasta = min(c for c in cortes if c >= fin)
        encontrado = None
        for grupo in grupos:
            candidatos = []
            for id_ in grupo:
                pistas = _pistas(id_)
                if pistas is None:
                    continue
                equipos = frozenset().union(*(e for v, e in _valores(id_) if coincide(valor, v)))
                if not equipos or not all(re.search(p, texto) or re.search(p, contexto) for p in pistas[1:]):
                    continue
                distancia = _distancia(pistas[0], texto, inicio, fin, desde, hasta)
                if distancia is None and re.search(pistas[0], contexto):
                    distancia = len(texto)  # peor que cualquier palabra de la propia frase
                if distancia is not None:
                    # A igual distancia gana el hecho que compara a los dos equipos.
                    orden = (distancia, HECHOS[id_].favorece is None, -len(pistas), id_)
                    candidatos.append((orden, id_, equipos))
            if candidatos:
                _, id_, equipos = min(candidatos, key=lambda c: c[0])
                encontrado = Cifra(respuesta[inicio:fin], id_, valor, equipos, visto=grupo is grupos[0])
                break
        if encontrado:
            resultado.append(encontrado)
        elif not en_letras:
            # "las dos canteras" no es un dato: en letras solo cuenta si coincide.
            resultado.append(Cifra(respuesta[inicio:fin], None, valor))
    return resultado
