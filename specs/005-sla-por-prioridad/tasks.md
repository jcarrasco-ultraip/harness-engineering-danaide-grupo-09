# Tareas de MDA-4 — SLA por prioridad

[Spec aprobado](spec.md) · [Plan](plan.md) · [PR de fase #37](https://github.com/jcarrasco-ultraip/harness-engineering-danaide-grupo-09/pull/37)

La rama `MDA-4-sla-por-prioridad` parte de `MDA-5-escalamiento-manual`
en `6bf77ff`. El PR de fase apunta a `main` del fork. Antes de integrarlo,
contrastar la rama con MDA-9 y MDA-5 integradas y repetir la regresión
con la operación real de escalamiento.

| Tarea | Base de la rama | Criterios |
| --- | --- | --- |
| T01 — Persistir los vencimientos | Rama de fase | R1–R3 |
| T02 — Evaluar el cumplimiento | Rama de fase, independiente de T01 | R4–R9 |
| T03 — Exponer el SLA en el detalle | Rama de fase con T01 y T02 integradas | R2–R4, R9–R11 |

## T01 — Persistir los vencimientos

- [ ] Crear tickets con las cuatro prioridades y verificar ambos vencimientos
  contra la fecha de alta. Incluir fin de semana y cambio de hora local.
- [ ] Migrar desde la revisión anterior tickets abiertos y cerrados, con y sin
  respuesta. Comparar todos los campos previos y ambos vencimientos. Probar
  también una base vacía y el descenso y nueva aplicación de la migración.
- [ ] Implementar la migración y el modelo según el plan. Comprobar que
  cambiar prioridad y nivel en la base de prueba conserva ambos instantes,
  sin agregar una operación de edición.
- [ ] Revisar las comparaciones de fila completa de MDA-8 y MDA-9, en especial
  `tests/mda_9/test_close.py`. Conservar las aserciones sobre campos originales
  y comprobar que responder o cerrar tampoco modifica los vencimientos.

## T02 — Evaluar el cumplimiento

- [ ] Probar cada métrica con y sin evento un microsegundo antes, en el límite
  y un microsegundo después. Comparar también instantes equivalentes con
  distintos desplazamientos horarios.
- [ ] Probar respuesta tardía con cierre en plazo, respuesta en plazo con
  cierre tardío, y cierre sin respuesta antes, en y después del primer límite.
  Repetir la evaluación más tarde para comprobar que el resultado de cada
  evento registrado se conserva.
- [ ] Implementar la función pura del plan con un único instante de consulta
  explícito para ambas métricas. Verificar que un ticket abierto sin respuesta
  pueda tener un SLA incumplido y el otro pendiente.

## T03 — Exponer el SLA en el detalle

- [ ] Probar el detalle de tickets nuevos y migrados, abiertos y cerrados.
  Verificar los dos vencimientos en UTC y los estados para titular y soporte.
  Incluir acuse sin respuesta y cierre sin respuesta con resolución cumplida.
- [ ] Comparar el 404 de ticket ajeno e inexistente. Verificar 401 y 403 sin
  datos de SLA. Comprobar que la consulta no escriba en la base.
- [ ] Integrar T01 y T02 en la consulta y el modelo de detalle. Actualizar
  OpenAPI, el ejemplo del README y las pruebas de contrato y reinicio afectadas.
  Verificar que alta y listado sigan sin incluir el objeto `sla`.
- [ ] Verificar los dos vencimientos tras el cambio de nivel. Si la operación
  de MDA-5 aún no está en la base, usar una fila escalada en la prueba y
  repetir por API al integrar MDA-5. Ejecutar los controles del plan.

## Evidencia por tarea

Crear una rama y un PR por tarea hacia `MDA-4-sla-por-prioridad`, asignado
a `@jcarrasco-ultraip`. Usar un commit `MDA-4 Tnn: <descripción>` por tarea.
En `tests/mda_4/` nombrar las pruebas `test_r<n>_<comportamiento>`. Escribir
primero las pruebas y registrar el fallo esperado, el resultado tras implementar
y la regresión afectada. Enlazar el spec e indicar dependencias y evidencia
en cada PR. Verificar cobertura de R1 a R11 antes de integrar la fase.
