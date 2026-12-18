import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import eval_spec  # noqa: E402

BUENO = """# MDA-9 — Ejemplo

## Criterios

- **R1.** When se crea un ticket, the system shall guardarlo.
- **R2.** Si falta la descripción, entonces el sistema deberá rechazar la creación.

## Fuera de alcance

- Cerrar tickets.

## Preguntas abiertas

Ninguna.
"""


def resultado(texto, cid):
    return {c: (ok, d) for c, ok, d in eval_spec.evaluar(texto)[1]}[cid]


def test_spec_bueno_suma_cien():
    puntaje, _ = eval_spec.evaluar(BUENO)
    assert puntaje == 100


def test_ids_repetidos_y_salteados():
    texto = BUENO + "\n- **R2.** El sistema debe algo más.\n- **R5.** El sistema debe otra cosa.\n"
    ok, detalle = resultado(texto, "ids")
    assert not ok and "repetidos R2" in detalle and "faltan R3, R4" in detalle


def test_criterio_sin_forma_ears():
    texto = BUENO.replace("When se crea un ticket, the system shall guardarlo.", "Crear tickets.")
    ok, detalle = resultado(texto, "ears")
    assert not ok and "R1" in detalle


def test_demasiados_criterios():
    extra = "".join(f"- **R{n}.** El sistema debe hacer {n}.\n" for n in range(3, 15))
    texto = BUENO.replace("\n## Fuera de alcance", extra + "\n## Fuera de alcance")
    ok, detalle = resultado(texto, "tamano")
    assert not ok and "14 criterios" in detalle


def test_secciones_faltantes():
    texto = BUENO.split("## Fuera de alcance")[0]
    assert not resultado(texto, "fuera")[0]
    assert not resultado(texto, "preguntas")[0]


def test_detecta_stack_junto_a_un_codigo_de_estado():
    texto = BUENO.replace("guardarlo.", "guardarlo en PostgreSQL y devolver `201`.")
    ok, detalle = resultado(texto, "stack")
    assert not ok and detalle == "PostgreSQL"


@pytest.mark.parametrize("ejemplo", [
    "<!-- PostgreSQL -->",
    "```text\nPostgreSQL\n```",
    "1. Ejemplo\n    ```text\n    PostgreSQL\n    ```",
    "> ```html\n> <!-- PostgreSQL\n> ```",
])
def test_eval_no_penaliza_stack_en_ejemplos_ni_comentarios(ejemplo):
    texto = f"{BUENO}\n{ejemplo}\n"
    assert resultado(texto, "stack")[0]
    assert eval_spec.evaluar(texto)[0] == 100


def test_acepta_el_formato_y_los_estados_observables_de_la_api():
    texto = BUENO.replace("guardarlo.", "guardarlo y devolver el ticket en JSON con HTTP 201.")
    texto = texto.replace("rechazar la creación.", "rechazar la creación con código de estado `422`.")
    assert resultado(texto, "stack")[0]
    assert eval_spec.evaluar(texto)[0] == 100


def test_numero_suelto_no_es_codigo_de_estado():
    texto = BUENO.replace("guardarlo.", "aceptar un tamaño de página entre 1 y 100.")
    assert resultado(texto, "stack")[0]


def test_main_sale_con_uno_debajo_del_umbral(tmp_path, capsys):
    spec = tmp_path / "spec.md"
    spec.write_text("# Sin nada\n", encoding="utf-8")
    assert eval_spec.main([str(spec)]) == 1
    assert "0/100" in capsys.readouterr().out


def test_main_rechaza_un_spec_con_criterios_y_secciones_solo_en_un_ejemplo(tmp_path, capsys):
    spec = tmp_path / "spec.md"
    spec.write_text(f"# MDA-9\n\n~~~markdown\n{BUENO}~~~\n", encoding="utf-8")
    assert eval_spec.main([str(spec)]) == 1
    assert "0/100" in capsys.readouterr().out


def test_main_reconoce_cerca_en_primera_linea_de_un_spec_con_bom(tmp_path, capsys):
    spec = tmp_path / "spec.md"
    spec.write_text(f"~~~markdown\n{BUENO}~~~\n", encoding="utf-8-sig")
    assert eval_spec.main([str(spec)]) == 1
    assert "0/100" in capsys.readouterr().out


def test_ignora_secciones_de_ejemplo_aunque_haya_criterios_reales():
    criterios, secciones = BUENO.split("## Fuera de alcance", maxsplit=1)
    texto = f"{criterios}<!--\n## Fuera de alcance{secciones}-->\n"
    assert resultado(texto, "ids")[0]
    assert not resultado(texto, "fuera")[0]
    assert not resultado(texto, "preguntas")[0]


def test_secciones_setext_y_criterio_posterior_a_un_titulo_con_backtick_literal():
    texto = BUENO.replace("## Fuera de alcance", "Fuera de alcance\n----------------")
    texto = texto.replace("- **R2.**", "\n### Ejemplo de `\nR2.")
    assert resultado(texto, "fuera")[0]
    assert resultado(texto, "ids") == (True, "R1 a R2")
