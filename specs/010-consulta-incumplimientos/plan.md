# Plan de MDA-10 — Consulta y filtrado de incumplimientos

[Spec aprobado](spec.md) · [Tareas](tasks.md) · [Historia](../backlog.md#mda-10--consulta-y-filtrado-de-incumplimientos)

## Base y alcance

La rama de fase incorpora la [división del backlog](../backlog.md#trazabilidad-de-la-división-de-mda-6),
[MDA-6](../006-sla-vencido/spec.md) y sus tareas T01–T03. Antes de integrar
MDA-10 en `main`, sincronizar la rama con el resultado definitivo de MDA-6
y comprobar que el PR solo aporte cambios propios de MDA-10.

La migración 0006 ya aporta `first_response_breach_marked` y
`resolution_breach_marked`. El verificador es responsable de registrarlas.
Las consultas leen esos valores incluso si el [SLA calculado](../005-sla-por-prioridad/spec.md)
ya indica incumplimiento. Se conservan el esquema, las escrituras, el cálculo
de plazos y las reglas de escalamiento.

## Contrato de lectura (R1)

En [app/tickets.py](../../app/tickets.py), extender la proyección de detalle
y listado para leer ambas marcas junto con el nivel y la asignación de la
misma fila. Introducir un modelo de lectura derivado de `TicketResponse`
con los dos booleanos obligatorios, sin valores por defecto que oculten una
columna ausente. Usarlo en `TicketListResponse.items` y como base de
`TicketDetailResponse`. Conservar el objeto `sla` solo en el detalle y
`TicketResponse` para el alta. Ningún GET ejecuta el verificador.

Actualizar OpenAPI y las comparaciones completas de JSON de detalle, listado,
paginación y reinicio. Revisar las expectativas heredadas de MDA-4, MDA-5,
MDA-8 y MDA-9 que usan el alta como referencia. Verificar las cuatro
combinaciones de marcas, incluido un ticket cerrado y un vencimiento todavía
sin verificar. Comparar el estado antes y después de leer.

## Autorización y validación (R3–R9)

Mantener la autorización de [MDA-1](../001-tickets/spec.md) en las dos rutas.
Aplicar estas reglas en orden antes de devolver datos.

1. Exigir sesión válida (401) y denegar operaciones (403), incluso con una
   consulta inválida. Restringir el detalle por cliente antes de resolver
   la existencia del ticket. Para el titular, un ticket ajeno y uno inexistente
   producen el mismo 404. Soporte puede consultar cualquier nivel.
2. Leer los pares originales con `request.query_params.multi_items()` antes
   de la conversión escalar. Si un cliente envía un único `client_id`
   decimal positivo ajeno, responder 403 sin consultar su existencia, incluso
   fuera de rango. Si se repite, registrar el error sin elegir un valor.
3. Para listados con marcas, adaptar la validación que hoy termina al detectar
   nombres desconocidos o repetidos. Acumular también errores de valores,
   referencias de soporte, fechas, orden y paginación. Reutilizar los
   validadores existentes sin que FastAPI descarte duplicados o interrumpa
   la validación ante un `client_id` mal formado. Emitir un único 422 en
   el formato actual con todos los parámetros afectados y sin tickets.
   Conservar el comportamiento previo cuando se omiten ambas marcas.

## Selección y paginación (R2, R6, R7)

Cada marca acepta una sola aparición de `true` o `false` en minúsculas.
Documentar en OpenAPI los dos valores literales y en el README ejemplos
de uso. Distinguir la ausencia de un filtro de su valor falso.

Partir de `_scope_ticket_query`. Combinar mediante AND los predicados de
marca presentes y los filtros existentes antes de contar y paginar.
Mantener el orden y desempate de MDA-1. Reutilizar la consulta filtrada
y la misma transacción de solo lectura `REPEATABLE READ` para el total y
la página. Una página fuera de rango conserva el total autorizado.

## Validación de integración

Usar PostgreSQL aislado y datos sintéticos. Coordinar dos conexiones para
confirmar un cambio de marca después del conteo y antes de leer las filas.
Exigir una vista coherente en la respuesta en curso y el cambio en la
siguiente consulta. Usar sincronización explícita en lugar de pausas fijas.

Para la prueba heredada de la antigua T04, preparar un ticket abierto,
asignado, de nivel 1 y con ambos plazos vencidos. Sin verificador de fondo,
comprobar que el detalle indica incumplimiento y el filtro por marcas falsas
lo incluye. Ejecutar `python -m app.sla_worker --once` con la base de pruebas.
Comprobar ambas marcas, nivel 2 y asignación vacía en detalle y listado
filtrado por ambas marcas verdaderas. Verificar que sale del filtro anterior.
Repetir el ciclo y descartar un segundo ascenso. Incluir otro ticket vencido
sin consultas previas para comprobar que el cambio es independiente de la API.

Seguir [AGENTS.md](../../AGENTS.md) para Compose, pytest y Ruff. Ejecutar
la regresión afectada por tarea y la suite completa al integrar. Adjuntar
al PR los resultados y la trazabilidad de R1–R9.
