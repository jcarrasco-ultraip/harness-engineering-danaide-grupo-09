# Backlog de Mesa de Ayuda

Una fase por historia. El orden de la lista indica la prioridad de implementación.
Se toma la primera casilla sin marcar del tramo activo y se prepara su spec antes
de implementar. La casilla se marca cuando el merge del PR cierra la fase, según
la [constitución](../constitution.md).

Las historias se enlazan a su sección en el README.

## Tramo activo hasta MDA-6

- [x] **001 — MDA-1: Crear y consultar tickets.**
  [Historia](../README.md#historias-cargadas-en-jira) ·
  [Spec](001-tickets/spec.md).
  Entregar autenticación con credenciales sintéticas, permisos por rol, creación,
  consulta por identificador y listado con filtros, orden y paginación. Usar
  clientes y categorías sintéticos precargados. No administrar usuarios ni
  catálogos.
  Integrada mediante el [PR #22](https://github.com/jcarrasco-ultraip/harness-engineering-danaide-grupo-09/pull/22)
  el 11 de diciembre de 2026. Ver la
  [regularización excepcional del cierre](001-tickets/tasks.md#regularización-excepcional-del-cierre).

- [x] **008 — MDA-8: Primera respuesta al cliente.**
  [Historia](../README.md#mda-8--primera-respuesta-al-cliente) → [spec](008-primera-respuesta/spec.md).
  Recorte de MDA-2. Permitir que soporte registre en un ticket existente la
  primera respuesta visible para el cliente y su fecha, incluso si el ticket
  todavía está sin asignar.
  Integrada mediante el [PR #26](https://github.com/jcarrasco-ultraip/harness-engineering-danaide-grupo-09/pull/26)
  el 28 de diciembre de 2026.

- [x] **009 — MDA-9: Cierre básico para el SLA de resolución.**
  [Historia](../README.md#mda-9--cierre-básico-para-el-sla-de-resolución) → [spec](009-cierre-basico/spec.md).
  Recorte de MDA-3. Permitir que soporte cierre un ticket abierto y registre la
  fecha de cierre como fecha de resolución para el SLA.
  Integrada en la rama de fase de MDA-5 desde `MDA-9-cierre-basico` (`8bfac03`).
  El merge a `main` se sigue en el [PR #36](https://github.com/jcarrasco-ultraip/harness-engineering-danaide-grupo-09/pull/36).

- [ ] **004 — MDA-5: Escalar de nivel (1, 2 y 3).**
  [Historia](../README.md#historias-cargadas-en-jira) → [spec](004-escalamiento-manual/spec.md).
  Entregar escalamiento manual entre niveles antes de automatizarlo por SLA.

- [ ] **005 — MDA-4: SLA por prioridad.**
  [Historia](../README.md#historias-cargadas-en-jira).
  Calcular los vencimientos de primera respuesta y resolución por prioridad y
  determinar su cumplimiento con las fechas que registran las fases 008 y 009.
  Antes del spec: definir duraciones, horario corrido o hábil, inicio, pausas,
  criterio de cumplimiento, efecto de los cambios de prioridad y tratamiento de
  los tickets ya creados.

- [ ] **006 — MDA-6: SLA vencido: marcar el ticket y escalarlo.**
  [Historia](../README.md#historias-cargadas-en-jira).
  Depende de MDA-1, MDA-4 y MDA-5. Detectar y marcar ambos tipos de vencimiento
  y escalar según las reglas de MDA-5. MDA-4 y MDA-5 son independientes entre sí
  y ambas deben estar integradas antes de MDA-6.
  Antes del spec: definir frecuencia, tratamiento de ambos vencimientos, prevención
  de escalados repetidos y comportamiento de tickets cerrados o en nivel 3.

## Fases diferidas hasta después de MDA-6

- [ ] **002 — MDA-2: Asignar y responder tickets.**
  [Historia](../README.md#historias-cargadas-en-jira).
  Se difiere porque el SLA solo requiere la primera respuesta válida, que entrega la fase 008.
  Entregar asignación, reasignación y el resto del flujo de respuestas.
  Antes del spec: definir quién asigna y reasigna, quién puede responder, la
  visibilidad de las respuestas y si hacen falta notas internas.

- [ ] **003 — MDA-3: Cerrar tickets.**
  [Historia](../README.md#historias-cargadas-en-jira).
  Se difiere porque el SLA de resolución usa el cierre básico y su fecha, que entrega la fase 009.
  Completar las reglas del flujo de cierre. Antes del spec: definir si se exige
  motivo, qué validaciones adicionales aplican y si se admite reapertura.

- [ ] **007 — MDA-7: Reportes para operaciones.**
  [Historia](../README.md#historias-cargadas-en-jira).
  Se difiere porque los reportes consumen los resultados del SLA y el escalamiento sin bloquear MDA-6.
  Entregar reportes de tickets abiertos por nivel y cumplimiento de SLA, accesibles
  a operaciones sin exponer descripciones.
  Antes del spec: definir período de consulta, población y cálculo de cumplimiento,
  y tratamiento de tickets todavía abiertos.
