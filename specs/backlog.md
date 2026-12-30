# Backlog de Mesa de Ayuda

Una fase por historia. El orden de la lista indica la prioridad de implementación.
Se toma la primera casilla sin marcar del tramo activo y se prepara su spec antes
de implementar. La casilla se marca en el PR de fase y el cierre se hace efectivo
al integrarlo en `main`, según la [constitución](../constitution.md).

Las historias se enlazan al README, salvo las de la partición de MDA-6,
que se describen en este backlog.

## Tramo activo hasta MDA-10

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

- [x] **004 — MDA-5: Escalar de nivel (1, 2 y 3).**
  [Historia](../README.md#historias-cargadas-en-jira) → [spec](004-escalamiento-manual/spec.md).
  Entregar escalamiento manual entre niveles antes de automatizarlo por SLA.

- [x] **005 — MDA-4: SLA por prioridad.**
  [Historia](../README.md#historias-cargadas-en-jira) → [spec](005-sla-por-prioridad/spec.md).
  Calcular los vencimientos de primera respuesta y resolución por prioridad y
  determinar su cumplimiento con las fechas que registran las fases 008 y 009.

- [ ] **006 — MDA-6: Marcado y escalamiento automático.**
  [Historia](#mda-6--marcado-y-escalamiento-automático) → [spec](006-sla-vencido/spec.md).
  Depende de MDA-1, MDA-4 y MDA-5 integradas. Registrar ambos incumplimientos
  y escalar una sola vez por resolución vencida si el ticket está abierto
  y por debajo del nivel 3. MDA-4 y MDA-5 son independientes entre sí.

- [ ] **010 — MDA-10: Consulta y filtrado de incumplimientos.**
  [Historia](#mda-10--consulta-y-filtrado-de-incumplimientos) → [spec](010-consulta-incumplimientos/spec.md).
  Depende de MDA-1 y MDA-6 integradas. Mostrar las marcas en el detalle y
  el listado y filtrar por ellas con los permisos vigentes.

## Fases diferidas hasta después de MDA-10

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
  Se difiere porque los reportes consumen los resultados del SLA y el escalamiento sin bloquear las fases activas.
  Entregar reportes de tickets abiertos por nivel y cumplimiento de SLA, accesibles
  a operaciones sin exponer descripciones.
  Antes del spec: definir período de consulta, población y cálculo de cumplimiento,
  y tratamiento de tickets todavía abiertos.

## Trazabilidad de la división de MDA-6

El borrador original reunía 19 criterios. La división separa el proceso
que modifica tickets de las consultas que leen sus resultados. Así se puede
verificar el escalamiento sin depender de cambios en la API.

| Criterios del borrador | Destino | Comportamiento |
| --- | --- | --- |
| R1–R8 | MDA-6 R1–R8 | Detección, registro, escalamiento y concurrencia |
| R18–R19 | MDA-6 R9–R10 | Recuperación y aplicación en el mismo ciclo |
| R9 | MDA-10 R1 | Marcas en detalle y listado |
| R10–R11 | MDA-10 R2–R3 | Filtros y validación |
| R12–R17 | MDA-10 R4–R9 | Permisos y aislamiento |

MDA-10 absorbe la antigua T04, incluida la prueba de integración del
listado filtrado con el verificador.

## Historias de la partición

### MDA-6 — Marcado y escalamiento automático

Como responsable de producto, quiero que los incumplimientos se registren
aunque nadie consulte el ticket. Esta propuesta acota el alcance de la
[historia original](https://github.com/deployr-ai/harness-engineering-danaide/issues/10).
Se marcan ambos SLA. Solo la resolución incumplida genera un ascenso automático,
una única vez y siempre que el ticket siga abierto en nivel 1 o 2.

### MDA-10 — Consulta y filtrado de incumplimientos

Como cliente o agente de soporte, quiero ver las dos marcas de MDA-6 en el
detalle y el listado y filtrar por cada una para identificar los tickets
que requieren atención dentro de los que puedo consultar. El detalle mantiene
el cumplimiento calculado por MDA-4. Los filtros usan las marcas ya registradas.
