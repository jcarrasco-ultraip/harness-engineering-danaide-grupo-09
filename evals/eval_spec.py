"""Eval de los specs: una rúbrica que puntúa lo que escribió el agente, no si el código compila.

Uso: python evals/eval_spec.py [ruta ...]
Sin argumentos evalúa cada specs/*/spec.md. Deja una tabla en la salida y, en GitHub Actions, en el
resumen del job. Sale con 1 si algún spec queda debajo del UMBRAL.

Es determinista: mismo spec, mismo puntaje. No reemplaza la revisión de una persona; mide lo que se
puede medir sin leer con criterio (forma, tamaño, secciones, stack). Ajustar al grupo: UMBRAL,
MAX_CRITERIOS, STACK y los pesos de CHEQUEOS.
"""
import os
import re
import sys
from pathlib import Path

UMBRAL = 70  # puntaje mínimo para que el gate pase (0 a 100)
MAX_CRITERIOS = 12  # el mismo tope que usa la skill siguiente-fase para proponer partir la fase

# Lo que la constitución deja fuera del spec: el spec describe comportamiento, no elige stack,
# códigos de estado ni formato de error. Se buscan como palabra entera, sin distinguir mayúsculas.
STACK = [
    "FastAPI", "Flask", "Django", "PostgreSQL", "Postgres", "SQLite", "MySQL", "SQLAlchemy",
    "Alembic", "Pydantic", "Docker", "pytest", "JSON", "HTTP", "JWT", "endpoint",
]
VERBO_HTTP = re.compile(r"\b(?:GET|POST|PUT|PATCH|DELETE)\s+/")
# Un código de estado: entre comillas invertidas o detrás de «código», «status» o «HTTP». Un número
# suelto (por ejemplo, «entre 1 y 100») no cuenta.
CODIGO_HTTP = re.compile(r"`[1-5]\d\d`|\b(?:c[oó]digo(?:\s+de\s+estado)?|status|HTTP)\s+[1-5]\d\d\b", re.I)

# Un criterio es una línea que empieza con R<n> (mismos formatos que verificar_cierre.py).
CRITERIO = re.compile(r"^\s*(?:[-*]\s+)?(?:\*\*)?R(\d+)(?:\*\*|\s*[.:)–—-])", re.M | re.I)
# Forma EARS: el sistema como sujeto y un verbo de obligación, en inglés o en castellano.
SUJETO = re.compile(r"\b(?:the system|el sistema|la api|el servicio)\b", re.I)
OBLIGACION = re.compile(r"\b(?:shall|must|deber[áa]|debe|deben)\b", re.I)
SECCION_FUERA = re.compile(r"^#{2,4}\s.*fuera de alcance", re.M | re.I)
SECCION_PREGUNTAS = re.compile(r"^#{2,4}\s.*preguntas abiertas", re.M | re.I)

# Cada chequeo: (id, descripción, peso). Los pesos suman 100.
CHEQUEOS = [
    ("ids", "Criterios con id R1..Rn, sin repetir ni saltear", 20),
    ("ears", "Cada criterio en forma EARS (el sistema + debe/deberá/shall)", 25),
    ("tamano", f"Como mucho {MAX_CRITERIOS} criterios", 20),
    ("fuera", "Sección «Fuera de alcance»", 10),
    ("preguntas", "Sección «Preguntas abiertas»", 10),
    ("stack", "Sin stack ni detalles de implementación", 15),
]


def criterios(texto):
    """Lista de (numero, texto del criterio). El texto sigue hasta la línea en blanco o el próximo."""
    lineas = texto.splitlines()
    encontrados = []
    for i, linea in enumerate(lineas):
        m = CRITERIO.match(linea)
        if not m:
            continue
        cuerpo = [linea]
        for siguiente in lineas[i + 1:]:
            if not siguiente.strip() or CRITERIO.match(siguiente) or siguiente.startswith("#"):
                break
            cuerpo.append(siguiente)
        encontrados.append((int(m.group(1)), " ".join(s.strip() for s in cuerpo)))
    return encontrados


def menciones_de_stack(texto):
    hallados = []
    for palabra in STACK:
        if re.search(rf"(?<![\w/.-]){re.escape(palabra)}(?![\w-])", texto, re.I):
            hallados.append(palabra)
    if VERBO_HTTP.search(texto):
        hallados.append("rutas HTTP")
    if CODIGO_HTTP.search(texto):
        hallados.append("códigos de estado")
    return hallados


def evaluar(texto):
    """Devuelve (puntaje, resultados) con un resultado por chequeo: (id, ok, detalle)."""
    crits = criterios(texto)
    numeros = [n for n, _ in crits]
    resultados = []

    esperado = list(range(1, len(numeros) + 1))
    repetidos = sorted({n for n in numeros if numeros.count(n) > 1})
    if not numeros:
        resultados.append(("ids", False, "no hay criterios R<n>"))
    elif sorted(numeros) != esperado or repetidos:
        faltan = sorted(set(range(1, max(numeros) + 1)) - set(numeros))
        partes = []
        if repetidos:
            partes.append("repetidos " + ", ".join(f"R{n}" for n in repetidos))
        if faltan:
            partes.append("faltan " + ", ".join(f"R{n}" for n in faltan))
        resultados.append(("ids", False, "; ".join(partes)))
    else:
        resultados.append(("ids", True, f"R1 a R{len(numeros)}"))

    sin_forma = [f"R{n}" for n, t in crits if not (SUJETO.search(t) and OBLIGACION.search(t))]
    if not crits:
        resultados.append(("ears", False, "sin criterios"))
    elif sin_forma:
        resultados.append(("ears", False, "sin forma EARS: " + ", ".join(sin_forma)))
    else:
        resultados.append(("ears", True, "todos"))

    resultados.append(("tamano", 0 < len(crits) <= MAX_CRITERIOS,
                       f"{len(crits)} criterios" + ("" if len(crits) <= MAX_CRITERIOS else ": conviene partir la fase")))
    resultados.append(("fuera", bool(SECCION_FUERA.search(texto)), "presente" if SECCION_FUERA.search(texto) else "falta"))
    resultados.append(("preguntas", bool(SECCION_PREGUNTAS.search(texto)),
                       "presente" if SECCION_PREGUNTAS.search(texto) else "falta"))
    stack = menciones_de_stack(texto)
    resultados.append(("stack", not stack, ", ".join(stack) if stack else "nada"))

    pesos = {cid: peso for cid, _, peso in CHEQUEOS}
    # Sin criterios no hay spec que puntuar, aunque no nombre stack ni le falten secciones.
    puntaje = sum(pesos[cid] for cid, ok, _ in resultados if ok) if crits else 0
    return puntaje, resultados


def tabla(ruta, puntaje, resultados):
    nombres = {cid: desc for cid, desc, _ in CHEQUEOS}
    filas = [f"### {ruta} · {puntaje}/100 {'✅' if puntaje >= UMBRAL else '❌'}", "",
             "| Chequeo | Resultado | Detalle |", "|---|---|---|"]
    for cid, ok, detalle in resultados:
        filas.append(f"| {nombres[cid]} | {'ok' if ok else 'no'} | {detalle} |")
    return "\n".join(filas) + "\n"


def main(argv):
    rutas = [Path(a) for a in argv] or sorted(Path(".").glob("specs/*/spec.md"))
    if not rutas:
        print("Sin specs todavía: nada que evaluar.")
        return 0
    salida, fallan = [], []
    for ruta in rutas:
        puntaje, resultados = evaluar(ruta.read_text(encoding="utf-8", errors="ignore"))
        salida.append(tabla(ruta.as_posix(), puntaje, resultados))
        if puntaje < UMBRAL:
            fallan.append(f"{ruta.as_posix()} ({puntaje})")
    informe = f"## Eval de los specs (umbral {UMBRAL})\n\n" + "\n".join(salida)
    print(informe)
    resumen = os.environ.get("GITHUB_STEP_SUMMARY")
    if resumen:
        with open(resumen, "a", encoding="utf-8") as f:
            f.write(informe)
    if fallan:
        print("Debajo del umbral: " + ", ".join(fallan), file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    sys.exit(main(sys.argv[1:]))
