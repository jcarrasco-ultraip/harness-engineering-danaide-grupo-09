from datetime import UTC, datetime, timedelta, timezone

import pytest

from app.sla import evaluate_sla

FIRST_RESPONSE_DUE_AT = datetime(2026, 12, 25, 23, tzinfo=UTC)
RESOLUTION_DUE_AT = datetime(2026, 12, 26, 6, tzinfo=UTC)
MICROSECOND = timedelta(microseconds=1)
LATER = RESOLUTION_DUE_AT + timedelta(days=1)


@pytest.mark.parametrize(
    ("offset", "expected"),
    [
        pytest.param(-MICROSECOND, "cumplido", id="before"),
        pytest.param(timedelta(), "cumplido", id="at"),
        pytest.param(MICROSECOND, "incumplido", id="after"),
    ],
)
def test_r5_r6_clasifica_eventos_en_el_limite(offset, expected):
    for evaluated_at in (RESOLUTION_DUE_AT + MICROSECOND, LATER):
        result = evaluate_sla(
            first_response_due_at=FIRST_RESPONSE_DUE_AT,
            resolution_due_at=RESOLUTION_DUE_AT,
            first_response_at=FIRST_RESPONSE_DUE_AT + offset,
            closed_at=RESOLUTION_DUE_AT + offset,
            is_closed=True,
            evaluated_at=evaluated_at,
        )

        assert result.first_response == expected
        assert result.resolution == expected


@pytest.mark.parametrize(
    ("offset", "expected"),
    [
        pytest.param(-MICROSECOND, "pendiente", id="before"),
        pytest.param(timedelta(), "pendiente", id="at"),
        pytest.param(MICROSECOND, "incumplido", id="after"),
    ],
)
def test_r7_r8_clasifica_la_espera_en_el_limite(offset, expected):
    for due_at, metric in (
        (FIRST_RESPONSE_DUE_AT, "first_response"),
        (RESOLUTION_DUE_AT, "resolution"),
    ):
        result = evaluate_sla(
            first_response_due_at=FIRST_RESPONSE_DUE_AT,
            resolution_due_at=RESOLUTION_DUE_AT,
            first_response_at=None,
            closed_at=None,
            is_closed=False,
            evaluated_at=due_at + offset,
        )

        assert getattr(result, metric) == expected


@pytest.mark.parametrize(
    ("first_response_at", "closed_at", "first_response_status", "resolution_status"),
    [
        (
            FIRST_RESPONSE_DUE_AT + MICROSECOND,
            RESOLUTION_DUE_AT,
            "incumplido",
            "cumplido",
        ),
        (
            FIRST_RESPONSE_DUE_AT,
            RESOLUTION_DUE_AT + MICROSECOND,
            "cumplido",
            "incumplido",
        ),
    ],
)
def test_r4_evalua_cada_evento_en_forma_independiente(
    first_response_at, closed_at, first_response_status, resolution_status
):
    for evaluated_at in (closed_at, LATER):
        result = evaluate_sla(
            first_response_due_at=FIRST_RESPONSE_DUE_AT,
            resolution_due_at=RESOLUTION_DUE_AT,
            first_response_at=first_response_at,
            closed_at=closed_at,
            is_closed=True,
            evaluated_at=evaluated_at,
        )

        assert result.first_response == first_response_status
        assert result.resolution == resolution_status


def test_r4_ticket_abierto_con_respuesta_incumplida_y_resolucion_pendiente():
    result = evaluate_sla(
        first_response_due_at=FIRST_RESPONSE_DUE_AT,
        resolution_due_at=RESOLUTION_DUE_AT,
        first_response_at=None,
        closed_at=None,
        is_closed=False,
        evaluated_at=FIRST_RESPONSE_DUE_AT + MICROSECOND,
    )

    assert result.first_response == "incumplido"
    assert result.resolution == "pendiente"


def test_r5_vencimientos_equivalentes_con_distintos_desplazamientos():
    argentina = timezone(timedelta(hours=-3))
    india = timezone(timedelta(hours=5, minutes=30))
    result = evaluate_sla(
        first_response_due_at=FIRST_RESPONSE_DUE_AT.astimezone(argentina),
        resolution_due_at=RESOLUTION_DUE_AT.astimezone(india),
        first_response_at=FIRST_RESPONSE_DUE_AT.astimezone(india),
        closed_at=RESOLUTION_DUE_AT.astimezone(argentina),
        is_closed=True,
        evaluated_at=LATER,
    )

    assert result.first_response == "cumplido"
    assert result.resolution == "cumplido"


@pytest.mark.parametrize(
    "offset",
    [
        pytest.param(-MICROSECOND, id="before"),
        pytest.param(timedelta(), id="at"),
        pytest.param(MICROSECOND, id="after"),
    ],
)
def test_r9_cierre_sin_respuesta_antes_en_y_despues_del_vencimiento(offset):
    closed_at = FIRST_RESPONSE_DUE_AT + offset

    for evaluated_at in (closed_at, LATER):
        result = evaluate_sla(
            first_response_due_at=FIRST_RESPONSE_DUE_AT,
            resolution_due_at=RESOLUTION_DUE_AT,
            first_response_at=None,
            closed_at=closed_at,
            is_closed=True,
            evaluated_at=evaluated_at,
        )

        assert result.first_response == "incumplido"
        assert result.resolution == "cumplido"


@pytest.mark.parametrize(
    ("evaluated_at", "resolution_status"),
    [
        (FIRST_RESPONSE_DUE_AT - MICROSECOND, "pendiente"),
        (LATER, "incumplido"),
    ],
)
def test_r9_ticket_cerrado_sin_fechas_de_eventos(evaluated_at, resolution_status):
    result = evaluate_sla(
        first_response_due_at=FIRST_RESPONSE_DUE_AT,
        resolution_due_at=RESOLUTION_DUE_AT,
        first_response_at=None,
        closed_at=None,
        is_closed=True,
        evaluated_at=evaluated_at,
    )

    assert result.first_response == "incumplido"
    assert result.resolution == resolution_status
