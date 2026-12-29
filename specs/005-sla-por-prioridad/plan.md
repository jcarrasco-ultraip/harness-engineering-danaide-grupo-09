# Plan de MDA-4 — SLA por prioridad

[Spec aprobado](spec.md) · [Tareas](tasks.md)

## Vencimientos originales (R1–R3)

Guardar en `tickets` dos instantes con zona horaria, `first_response_due_at`
y `resolution_due_at`. Una consulta posterior necesita conocer el compromiso
original aunque cambie la prioridad. El estado de cumplimiento, en cambio,
puede cambiar solo por el paso del tiempo y se calcula al leer.

1. Agregar las columnas inicialmente anulables en una nueva migración Alembic
   posterior a `0004_ticket_closed_at`. Verificar la revisión vigente antes
   de crearla. Mantener intactas las migraciones anteriores.
2. Definir en la migración una función SQL que reciba creación y prioridad
   y devuelva los dos vencimientos de la [tabla aprobada](spec.md#contexto).
   Sumar minutos u horas transcurridas a `created_at` con precisión de
   microsegundos. Usar 24 y 72 horas incluso al cruzar cambios de hora local.
3. Aplicar esa función a todas las filas existentes, abiertas y cerradas.
   La API anterior no permite editar la prioridad, por lo que la registrada
   representa la de creación. Conservar las fechas y los valores ausentes.
   Exigir ambos vencimientos con `NOT NULL` tras completar las filas.
4. Para las altas, invocar la misma función desde un disparador PostgreSQL
   `BEFORE INSERT` sobre `tickets`, con la fecha asignada por la base y la
   prioridad de la fila. Así también quedan cubiertas las inserciones directas
   de las pruebas. El disparador solo se ejecuta al insertar. Las actualizaciones
   de prioridad, nivel, respuesta o cierre mantienen los vencimientos.
5. Reflejar ambas columnas en [Ticket](../../app/models.py) como fechas con
   zona horaria generadas por el servidor. En el descenso de versión retirar
   el disparador, sus funciones y las dos columnas sin alterar los demás datos.

## Evaluación por consulta (R4–R9)

En [app/tickets.py](../../app/tickets.py), ampliar solo la consulta de detalle
con ambos vencimientos y una lectura de `statement_timestamp()` de PostgreSQL.
Usar la misma fila y el mismo instante para las dos evaluaciones. En
`app/sla.py`, una función pura recibe las fechas y el instante de consulta.
Comparar instantes en UTC sin redondear. Para cada métrica aplicar la primera
fila que corresponda.

| Condición | Estado |
| --- | --- |
| Evento registrado hasta el vencimiento inclusive | `cumplido` |
| Evento registrado después del vencimiento | `incumplido` |
| Falta la primera respuesta y el ticket ya cerró, solo para esa métrica | `incumplido` |
| Sin evento y consulta hasta el vencimiento inclusive | `pendiente` |
| Sin evento y consulta posterior al vencimiento | `incumplido` |

Los eventos son `first_response_at` y `closed_at`, respectivamente. El acuse
no interviene. Leer el detalle conserva la fila intacta, incluso cuando
cambia el resultado. El marcado y el escalamiento automático quedan para MDA-6.

## Contrato del detalle (R10–R11)

Agregar únicamente a `TicketDetailResponse` un objeto obligatorio `sla`.
Cada métrica expone `due_at` en UTC y `status` con los tres valores de la
tabla. Documentar ambos en OpenAPI. Ejemplo del fragmento para un ticket
Alta creado el viernes a las 22:00 UTC y cerrado media hora después sin respuesta.

```json
{
  "sla": {
    "first_response": {"due_at": "2026-12-25T23:00:00Z", "status": "incumplido"},
    "resolution": {"due_at": "2026-12-26T06:00:00Z", "status": "cumplido"}
  }
}
```

En ese caso, el campo existente `first_response` sigue en `null`. Conservar
la sesión y el filtro por cliente de `GET /tickets/{id}`. Solo el titular
y soporte reciben el detalle. Mantener 401 para sesión ausente o inválida,
403 para operaciones y el mismo 404 para ticket ajeno e inexistente del
cliente. Conservar los contratos de alta, listado, respuesta y cierre.

## Validación

Usar datos sintéticos en PostgreSQL aislado. Probar los límites con instantes
fijos en la función pura, sin esperas reales. En integración contrastar los
vencimientos con valores esperados independientes de la función SQL. Verificar
que las pruebas de migración anteriores sigan cubriendo su revisión original
y que las de API usen el esquema actualizado. Ejecutar desde la raíz y bajar
el entorno también ante fallos.

```sh
docker compose --project-name mesa-ayuda-mda4 --profile test down
docker compose --project-name mesa-ayuda-mda4 --profile test run --build --rm test
docker compose --project-name mesa-ayuda-mda4 --profile test down
ruff check --target-version py312 app tests migrations
python3 scripts/check_mda1_traceability.py
python3 gates/trazabilidad.py
python3 evals/eval_spec.py
```
