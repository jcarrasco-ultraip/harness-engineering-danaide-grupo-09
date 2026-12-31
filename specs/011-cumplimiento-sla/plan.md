# Plan de MDA-11 — Cumplimiento de SLA

[Spec aprobado](spec.md) · [Tareas y validación por criterio](tasks.md) · [PR de fase #62](https://github.com/jcarrasco-ultraip/harness-engineering-danaide-grupo-09/pull/62)

## Base y dependencias

El spec se aprobó en `4b8a7f0`. MDA-10 (#54, con #55, #56 y #58) y
el replanning (#57) ya se integraron en `main` (`f99ef49`). El
[backlog](../backlog.md#después-de-mda-10--reportes-para-operaciones)
ubica MDA-11 después de MDA-7.

La rama `MDA-11-cumplimiento-sla` parte de `8e363e6` de
`MDA-7-reportes-abiertos`, destino provisional de #62. A la fecha del
plan, MDA-7 avanzó a `a334a2d`. Su [PR #59](https://github.com/jcarrasco-ultraip/harness-engineering-danaide-grupo-09/pull/59)
sigue abierto. La consulta y el cálculo pueden prepararse en paralelo
con lo que ya aporta `main`. La publicación HTTP requiere el router y la
autorización de [#60](https://github.com/jcarrasco-ultraip/harness-engineering-danaide-grupo-09/pull/60)
incorporados a la base. [#61](https://github.com/jcarrasco-ultraip/harness-engineering-danaide-grupo-09/pull/61)
depende de #60 y cubre la regresión de MDA-7. El cierre de MDA-11 requiere
que #59 esté integrado en `main`.

## Contrato HTTP y permisos (R1–R4, R11)

Agregar al router de MDA-7 en `app/reports.py` la consulta
`GET /reports/sla-compliance?created_from=2026-03-01&created_to=2026-03-31`.
Publicar en OpenAPI los dos parámetros obligatorios, el esquema Bearer,
la respuesta y los errores. Aplicar este orden antes de consultar tickets.

1. Reutilizar la sesión de MDA-1 y `require_operations_access` de MDA-7.
   Una sesión ausente o inválida produce 401 con `WWW-Authenticate: Bearer`
   y código `authentication_required`. Cliente y soporte reciben 403 con
   código `forbidden`, aunque el período sea inválido.
2. Examinar todos los pares de consulta, incluidas las repeticiones.
   Exigir exclusivamente una aparición de cada límite en formato literal
   `AAAA-MM-DD`, con fechas de calendario válidas. Verificar
   `created_from ≤ created_to < hoy en UTC` antes de sumar un día.
   Tomar una sola referencia de tiempo por consulta. Admitir un día único.
3. Devolver 422 mediante el manejador de [app/main.py](../../app/main.py)
   con ubicación fija `["query"]` y mensaje fijo para el período inválido.
   Excluir de los errores los nombres y valores recibidos y los agregados.

Para el ejemplo de cinco tickets del spec, devolver HTTP 200 con
`Cache-Control: no-store` y este cuerpo exacto.

```json
{
  "first_response": {
    "met": 2, "breached": 2, "pending": 1, "denominator": 4, "compliance_percentage": 50
  },
  "resolution": {
    "met": 1, "breached": 2, "pending": 2, "denominator": 3, "compliance_percentage": 33.33
  }
}
```

Definir un esquema cerrado con ambos grupos obligatorios. Cada grupo
contiene cuatro enteros no negativos y un porcentaje numérico de 0 a 100
o `null`. Conservar la clave de porcentaje cuando su valor sea nulo.

## Lectura y evaluación histórica (R5, R6, R12)

- Convertir los límites a medianoches UTC. El inicio incluye el primer
  día y el corte es la medianoche siguiente al último día solicitado.
  Usar una sola consulta de SQLAlchemy con
  `inicio <= created_at AND created_at < corte` para todos los clientes.
- Usar el motor de [app/database.py](../../app/database.py) disponible en
  `request.state.database` y una transacción de solo lectura. Leer por
  lotes desde un único resultado las columnas `first_response_due_at`,
  `resolution_due_at`, `first_response_at` y `closed_at`. El esquema y
  los vencimientos persistidos ya cubren el reporte.
- Para cada fila, conservar solo los eventos estrictamente anteriores al
  corte. Pasar los demás como ausentes a
  [evaluate_sla](../../app/sla.py) con `evaluated_at=corte` e
  `is_closed` derivado del cierre conservado. Así, un cierre posterior
  sin respuesta no anticipa un incumplimiento al mes anterior.
- Reutilizar la comparación de MDA-4. Un evento en su vencimiento y
  anterior al corte cumple. Un plazo que vence exactamente al corte sin
  evento sigue pendiente. Un cierre anterior al corte sin respuesta
  incumple primera respuesta desde el cierre. El acuse, las marcas de
  MDA-6, los filtros de MDA-10 y el estado actual quedan fuera del cálculo.

## Agregación (R7–R10)

La lectura de T01 entrega un iterable de `SlaEvaluation` de MDA-4.
T02 lo consume una vez dentro de la transacción y acumula tres contadores
por grupo, inicializados en cero. Cada fila suma una unidad por grupo
según su estado. La suma de los tres contadores coincide en ambos grupos.

Calcular por separado `denominator = met + breached`. Si es cero,
devolver `null` en `compliance_percentage`, aun si hay pendientes.
En otro caso calcular `100 × met / denominator` con aritmética decimal
y redondear una sola vez a dos decimales con `ROUND_HALF_UP`.
Serializar el porcentaje como número JSON. Por ejemplo, 1 de 32 da
3,125 % y se informa como 3,13 %. Con cero cumplidos y un incumplido
se informa 0 %.

## Validación y actualización de la base

Seguir las [normas de pruebas](../../docs/testing.md) y los casos de
[tareas](tasks.md). Validar el cálculo aislado con resultados esperados
independientes, la lectura en PostgreSQL y el contrato por HTTP. Comparar
el informe del mismo período antes y después de eventos posteriores al
corte. Verificar que la consulta, incluso rechazada, preserve todas las
filas. Usar datos sintéticos y el perfil de pruebas aislado.

1. Actualizar con `git fetch origin` y revisar #59, #60 y #61.
   Mientras #59 siga abierto, sincronizar la fase con la rama de MDA-7
   cuando contenga #60 y registrar el nuevo SHA común. Verificar con
   `git diff --stat origin/MDA-7-reportes-abiertos...HEAD` el alcance propio.
2. Tras la integración de #59, actualizar las referencias y comprobar
   la ascendencia con `git merge-base --is-ancestor <base-mda7> origin/main`.
   Si se conserva, sincronizar con `origin/main`. Ante squash o rebase,
   reaplicar únicamente los commits propios desde la última base común
   registrada. Revisar el enlace de MDA-11 y las casillas del backlog.
3. Cambiar el destino de #62 a `main`. Comparar `git log origin/main..HEAD`
   y `git diff --stat origin/main...HEAD`. Repetir `git diff --check origin/main...HEAD`,
   `python3 evals/eval_spec.py`, `python3 gates/trazabilidad.py`, Ruff,
   Compose y la suite completa según [AGENTS.md](../../AGENTS.md#cómo-se-corre).
   Registrar resultados y SHA en #62. Requerir CI aprobada y revisión de
   otro integrante antes de integrar. Reservar la casilla para el cierre
   verificado de la fase.
