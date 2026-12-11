"""Verifica los criterios de MDA-1 y sus referencias en nombres de pruebas."""

import ast
from pathlib import Path
import re


ROOT = Path(__file__).resolve().parents[1]
EXPECTED = set(range(1, 32))


def main() -> None:
    spec = (ROOT / "specs/001-tickets/spec.md").read_text(encoding="utf-8")
    criteria = [int(number) for number in re.findall(r"^- \*\*R(\d+)\.\*\*", spec, re.M)]
    if set(criteria) != EXPECTED or len(criteria) != len(EXPECTED):
        raise SystemExit("El spec de MDA-1 debe declarar R1–R31 una vez cada uno.")

    covered = set()
    for path in sorted((ROOT / "tests").glob("test_*.py")):
        module = ast.parse(path.read_text(encoding="utf-8"), filename=str(path))
        for node in module.body:
            if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
                prefix = re.match(r"test((?:_r\d+)+)(?:_|$)", node.name)
                if prefix:
                    covered.update(int(number) for number in re.findall(r"\d+", prefix[1]))

    missing = EXPECTED - covered
    if missing:
        requirements = ", ".join(f"R{number}" for number in sorted(missing))
        raise SystemExit(f"Faltan referencias a criterios en nombres de pruebas: {requirements}.")
    print("R1–R31 tienen referencias en nombres de pruebas.")


if __name__ == "__main__":
    main()
