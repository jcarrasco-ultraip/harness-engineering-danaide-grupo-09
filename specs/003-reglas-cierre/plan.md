# Plan de MDA-3 — Reglas adicionales de cierre

[Spec aprobado](spec.md) · [Tareas](tasks.md) · [PR de fase #74](https://github.com/jcarrasco-ultraip/harness-engineering-danaide-grupo-09/pull/74)

## Base e integración

La fase parte de `main` con MDA-2 (#66). MDA-12 (#70) incorpora la autoría
de la primera respuesta y el historial. Integrar MDA-3 después de #70.
Actualizar la rama de fase con `origin/main` tras ese merge y verificar
que las pruebas de MDA-12 usen el alta de seis campos.

La primera entrega incluye la captura y la eliminación al cerrar. Así, desde
que la API admite estos datos, todo cierre confirmado los elimina. Después
pueden avanzar en paralelo la consulta y las pruebas de integridad del cierre.
El recorrido final del [backlog](../backlog.md#después-de-mda-11--atención-de-tickets)
requiere ambas entregas y MDA-12 integrada.

## Datos por ticket

En [Ticket](../../app/models.py) agregar `reporter_name` y `reporter_contact`
como texto anulable. Guardarlos en cada ticket permite cerrar uno sin alterar
otros de la misma persona o cliente. Mantener `client_id` y las identidades
sin cambios.

Crear una revisión Alembic incremental. MDA-12 ya propone
`0007_ticket_responses`. Si T01 empieza antes de #70, usar una clave propia
(`0008_ticket_reporter`) sobre la revisión vigente en la rama. Al sincronizar
con MDA-12, ajustar solo el predecesor de la revisión de MDA-3 aún no integrada
en `main` y probar la cadena definitiva desde una base limpia. Comprobar una
única punta, la generación de SQL sin conexión y la paridad con los modelos.
No modificar revisiones integradas.

Exigir en la base que los dos valores estén presentes juntos o ambos sean
nulos y que un ticket cerrado tenga ambos nulos. La obligatoriedad en el alta
se valida en la API. No rellenar tickets históricos, inventar contactos ni
borrar filas. Las pruebas de migraciones previas conservan su esquema de origen.

## Contratos HTTP

| Operación | Comportamiento |
| --- | --- |
| `POST /tickets` | Agregar ambos campos obligatorios a `TicketCreationRequest`. Guardarlos en el mismo INSERT. Mantener el 201 de MDA-1 sin exponerlos. |
| `GET /tickets/{id}` | Solo `TicketDetailResponse` agrega las dos claves obligatorias. Devuelve sus valores en abiertos y `null` en cerrados. |
| `POST /tickets/{id}/close` | Mantener permisos, errores y respuesta de MDA-9. El 200 solo contiene `status` y `closed_at`. |
| Resto de operaciones | Mantener las proyecciones actuales sin estos campos, incluidos listado, asignación, respuestas, historial y reportes. |

En [app/tickets.py](../../app/tickets.py), validar tras autenticar y autorizar
el rol. Aceptar cadenas estrictas con algún carácter distinto de espacio en
blanco. Validar sin recortar el valor persistido. Admitir texto libre en el
contacto, sin exigir correo ni teléfono. Rechazar caracteres incompatibles
con el almacenamiento de texto, como NUL, con 422. Informar todos los campos
inválidos por su ubicación sin reproducir los valores. Conservar las reglas
de MDA-1 para cliente, categoría, prioridad y descripción.

Para el detalle, agregar las columnas en `get_ticket` y aplicar
`_scope_ticket_query` en la misma consulta. Mantener 401 sin sesión, 403
para operaciones y el mismo 404 para un ticket inexistente o ajeno.
Evitar que los nuevos campos pasen al modelo base compartido con el alta y
el listado. Actualizar OpenAPI y los ejemplos del [README](../../README.md).

## Cierre y confidencialidad

Reutilizar `_lock_open_ticket` dentro de la transacción de `close_ticket`.
Tras adquirir el bloqueo, comprobar nivel y estado. En un único UPDATE por
identificador fijar `status='cerrado'`, `closed_at=clock_timestamp()` y
ambos campos en NULL. Usar la fecha devuelta por RETURNING. No modificar
el responsable, el contenido, el historial ni los datos de SLA.

Un rechazo no escribe. Ante un fallo de persistencia, revertir la operación
completa y devolver un error genérico. Verificar que los valores no aparezcan
en errores, registros de aplicación, parámetros SQL ni trazas de excepciones.
La eliminación se limita a esos campos en el ticket. El texto libre de la
descripción y las respuestas se conserva tal como exige el spec.

## Validación

Usar [PostgreSQL de pruebas](../../docs/testing.md), datos sintéticos y
sesiones por rol. Separar en las pruebas los seis campos de entrada de los
cuatro campos originales que devuelve el alta. Actualizar
`valid_ticket_payload` y [los helpers](../../tests/auth_helpers.py) para que
los tickets abiertos creados por las pruebas tengan datos sintéticos y los
cerrados se preparen con ambos valores nulos. Revisar las expectativas de
fila completa en MDA-2, MDA-5, MDA-6 y MDA-9 y los datos de prueba de MDA-12.
Conservar el alcance de las aserciones existentes.

- Verificar cambios confirmados desde otra conexión. En cierres simultáneos
  usar [el helper de bloqueos](../../tests/ticket_concurrency.py) y esperas
  acotadas. Para comprobar la reversión, provocar un error después del
  UPDATE y antes del commit en una prueba aislada.
- Para el recorrido final, usar un ticket de prioridad Alta y controlar el
  reloj de prueba, sin esperas reales. Tomar como referencia la fecha de
  creación. Registrar la primera respuesta antes de una hora, ejecutar
  el verificador después de ocho horas y cerrar tras el ascenso. Comprobar
  los agregados con un período UTC terminado que incluya la creación y el
  cierre. Controlar el corte como en [MDA-11](../../tests/mda_11/test_sla_compliance_report.py).
- Ejecutar las pruebas focalizadas en serie y la suite completa con cuatro
  procesos en bases aisladas según [AGENTS.md](../../AGENTS.md#cómo-se-corre).
  Comprobar Compose, Ruff, trazabilidad, evaluación de specs y
  `git diff --check`. Registrar resultados, tiempos y SHA en #74.
