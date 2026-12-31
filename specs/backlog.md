# Backlog de Mesa de Ayuda

Una fase por historia. El orden de la lista indica la prioridad de implementación.
Se toma la primera casilla sin marcar del tramo activo y se prepara su spec antes
de implementar. La casilla se marca en el PR de fase y el cierre se hace efectivo
al integrarlo en `main`, según la [constitución](../constitution.md).

Las historias originales se enlazan al README. Las divisiones se describen
en este backlog. Cuando todas las fases de un tramo estén integradas en
`main`, el siguiente tramo pasa a ser el activo. La numeración identifica
las fases y no determina su prioridad.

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

- [x] **006 — MDA-6: Marcado y escalamiento automático.**
  [Historia](#mda-6--marcado-y-escalamiento-automático) → [spec](006-sla-vencido/spec.md).
  Depende de MDA-1, MDA-4 y MDA-5 integradas. Registrar ambos incumplimientos
  y escalar una sola vez por resolución vencida si el ticket está abierto
  y por debajo del nivel 3. MDA-4 y MDA-5 son independientes entre sí.

- [x] **010 — MDA-10: Consulta y filtrado de incumplimientos.**
  [Historia](#mda-10--consulta-y-filtrado-de-incumplimientos) → [spec](010-consulta-incumplimientos/spec.md).
  Depende de MDA-1 y MDA-6 integradas. Mostrar las marcas en el detalle y
  el listado y filtrar por ellas con los permisos vigentes.

## Después de MDA-10 — Reportes para operaciones

MDA-7 se divide en dos entregas para que operaciones pueda consultar la carga
actual mientras se acuerda cómo medir el cumplimiento. MDA-11 implementa el segundo
reporte de MDA-7 y conserva sus permisos según la [constitución](../constitution.md#seguridad-y-datos).
Ambos reportes son exclusivos de operaciones y solo exponen datos agregados,
sin descripciones.

- [x] **007 — MDA-7: Tickets abiertos por nivel.**
  [Historia original](../README.md#historias-cargadas-en-jira) → [spec](007-reportes-abiertos/spec.md).
  Como integrante de operaciones, quiero ver cuántos tickets están abiertos
  en cada nivel de soporte (1, 2 y 3), incluidos los niveles con cero tickets,
  para identificar dónde se concentra el trabajo pendiente.

- [x] **011 — MDA-11: Cumplimiento de SLA.**
  [Historia](#mda-11--cumplimiento-de-sla) → [spec](011-cumplimiento-sla/spec.md).
  Antes del spec, acordar qué fecha determina la inclusión, los denominadores,
  el tratamiento de tickets abiertos y SLA pendientes y qué mostrar sin datos.
  Se propone usar el cálculo de MDA-4 para evitar que el resultado
  dependa del último ciclo del verificador de MDA-6.

## Después de MDA-11 — Atención de tickets

MDA-8 ya cubre el acuse automático y la primera respuesta. Este tramo de
MDA-2 abarca la gestión del responsable y las respuestas posteriores.
Los acuses manuales y las notas internas quedan como [mejoras propuestas](#mejoras-propuestas-fuera-del-alcance-acordado).

- [x] **002 — MDA-2: Asignación y reasignación de tickets.**
  [Historia original](../README.md#historias-cargadas-en-jira) → [spec](002-asignacion-tickets/spec.md).
  Como agente de soporte, quiero asignar y reasignar tickets y consultar
  quién está a cargo. Antes del spec, acordar quién puede hacerlo, qué
  niveles son compatibles y cómo resolver cambios simultáneos. Verificar
  que el ascenso manual o automático deje el ticket sin asignar y que
  el marcado sin ascenso conserve al responsable.

- [x] **012 — MDA-12: Respuestas posteriores e historial.**
  [Historia](#mda-12--respuestas-posteriores-e-historial) → [spec](012-respuestas-historial/spec.md).
  Acordar quién puede responder según el nivel y la asignación, y qué puede
  ver cada rol. Preservar el aislamiento entre clientes y la primera
  respuesta con su fecha de SLA según MDA-8. Acordar cómo mostrar las
  primeras respuestas históricas cuyo autor no se registró, sin atribuirlas
  al responsable actual.

- [ ] **003 — MDA-3: Reglas adicionales de cierre.**
  [Historia original](../README.md#historias-cargadas-en-jira).
  Revisar con producto si MDA-9 ya satisface la historia. Acordar si
  hace falta motivo, respuesta previa, restricciones
  por responsable o información adicional a la fecha de resolución que
  el cliente ya puede consultar.
  Si el cierre básico alcanza, documentar qué cubre MDA-9 y proponer al
  equipo retirar esta casilla en un PR de backlog. Solo con su acuerdo
  se retirará la fase, sin marcarla como implementada ni duplicar MDA-9.

Al completar el tramo, validar el recorrido desde la creación y asignación
hasta la primera respuesta, el vencimiento de resolución, el escalamiento
automático sin responsable, la nueva asignación, la respuesta posterior
y el cierre. Verificar que el ticket cambie de nivel en el recuento de
abiertos y deje de contarse al cerrar. Comprobar por separado el efecto
de cada SLA en los agregados del período según las reglas de MDA-11.

## Mejoras propuestas, fuera del alcance acordado

Estas ideas requieren validación de producto. No tienen prioridad, clave
ni fase asignada y no bloquean el cierre de los tramos anteriores.

- Filtrar tickets por responsable o buscar los que están sin asignar.
- Registrar un historial de asignaciones, escalamientos y cierres con autor y fecha.
- Permitir que soporte envíe un acuse manual de recepción, separado de la
  primera respuesta y sin efecto sobre su SLA.
- Permitir notas internas de soporte con visibilidad restringida.
- Reabrir tickets una vez definido el efecto sobre resolución, SLA, marcas,
  escalamiento único y reportes históricos.
- Enviar notificaciones.
- Administrar usuarios y catálogos.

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

## Historias propuestas para después de MDA-10

MDA-11 y MDA-12 son claves locales propuestas para identificar estos recortes.

### MDA-11 — Cumplimiento de SLA

[Historia de origen (MDA-7)](../README.md#historias-cargadas-en-jira).

Como integrante de operaciones, quiero consultar cantidades y porcentajes
de cumplimiento por período, separados para primera respuesta y resolución.

### MDA-12 — Respuestas posteriores e historial

[Historia de origen (MDA-2)](../README.md#historias-cargadas-en-jira).

Como agente de soporte, quiero continuar la atención de un ticket abierto
y consultar el historial en orden cronológico, con fecha para cada respuesta
y autor para las respuestas nuevas.
Como cliente, quiero consultar las respuestas visibles de mis tickets.
