# MDA-4 — SLA por prioridad

**Historia de origen:** [MDA-4 — Vencimientos de primera respuesta y de resolución](https://github.com/deployr-ai/harness-engineering-danaide/issues/8).

## Contexto

Cada ticket tiene dos plazos independientes. Ambos empiezan en el instante
de creación y corren las 24 horas, incluidos fines de semana y feriados,
sin pausas. La prioridad al crear el ticket determina los dos plazos.

| Prioridad | Primera respuesta | Resolución |
| --- | ---: | ---: |
| Urgente | 15 min | 4 h |
| Alta | 1 h | 8 h |
| Media | 4 h | 24 h |
| Baja | 8 h | 72 h |

La primera respuesta corresponde al registro de soporte de
[MDA-8](../008-primera-respuesta/spec.md). El acuse automático no cuenta.
La resolución corresponde al cierre de [MDA-9](../009-cierre-basico/spec.md).
Las comparaciones usan instantes con zona horaria. Una respuesta ausente
puede figurar como pendiente de registro en el detalle de MDA-8 aunque
su SLA ya esté incumplido.

Por ejemplo, un ticket de prioridad Alta creado el viernes a las 22:00 UTC
tiene como vencimientos el viernes a las 23:00 UTC y el sábado a las 06:00 UTC.
Si se cierra a las 22:30 UTC del viernes sin respuesta, la primera respuesta
queda incumplida y la resolución cumplida.

## Historias

- Como responsable de producto, quiero que cada prioridad tenga plazos de
  primera respuesta y resolución y que cada ticket muestre ambos vencimientos
  para saber cuándo se vence cada compromiso.
- Como cliente o agente de soporte, quiero consultar en el detalle de un
  ticket autorizado si cada compromiso está pendiente, cumplido o incumplido.

## Criterios

- **R1.** CUANDO se cree un ticket, el sistema DEBERÁ calcular cada vencimiento
  sumando al instante de creación el plazo corrido de la tabla para su prioridad.
- **R2.** CUANDO se evalúe un ticket abierto o cerrado creado antes de incorporar los SLA, el
  sistema DEBERÁ aplicar las mismas reglas desde su creación original, usando
  la prioridad de creación y las fechas de respuesta y cierre que tenga registradas.
- **R3.** SI cambia la prioridad o el nivel de soporte del ticket, ENTONCES
  el sistema DEBERÁ conservar ambos vencimientos originales.
- **R4.** CUANDO se consulte un ticket, el sistema DEBERÁ evaluar ambos SLA
  de forma independiente en un mismo instante, tomando como eventos la
  primera respuesta de soporte y el cierre, respectivamente, sin contar
  el acuse automático.
- **R5.** SI el evento correspondiente ocurrió antes del vencimiento o
  exactamente en ese instante, ENTONCES el sistema DEBERÁ mostrar ese SLA
  como **cumplido**, incluso en consultas posteriores al vencimiento.
- **R6.** SI el evento correspondiente ocurrió después del vencimiento,
  ENTONCES el sistema DEBERÁ mostrar ese SLA como **incumplido**.
- **R7.** MIENTRAS el ticket siga abierto y falte el evento correspondiente,
  el sistema DEBERÁ mostrar ese SLA como **pendiente** hasta el instante
  de vencimiento inclusive.
- **R8.** SI al consultar el ticket ya pasó el vencimiento y falta el evento
  correspondiente, ENTONCES el sistema DEBERÁ mostrar ese SLA como **incumplido**.
- **R9.** SI el ticket se cierra sin primera respuesta, ENTONCES el sistema
  DEBERÁ mostrar el SLA de primera respuesta como **incumplido** desde el
  cierre, aunque todavía quede plazo, sin registrar una respuesta ficticia.
- **R10.** CUANDO un cliente consulte el detalle de un ticket propio o un
  agente de soporte consulte el de cualquier ticket, con autenticación válida,
  el sistema DEBERÁ mostrar el vencimiento con zona horaria y el estado de
  cumplimiento de cada SLA por separado.
- **R11.** SI la consulta del detalle carece de autorización según
  [MDA-1](../001-tickets/spec.md#consulta-por-identificador), ENTONCES el
  sistema DEBERÁ mantener la denegación sin revelar datos de SLA ni distinguir
  para un cliente entre un ticket ajeno y uno inexistente.

## Fuera de alcance

- Plazos manuales por ticket, calendarios hábiles y pausas.
- Incorporar la edición de prioridad o modificar el listado de tickets.
- Marcar tickets y escalarlos automáticamente por vencimiento (MDA-6).
- Reportes de cumplimiento para operaciones (MDA-7).

## Preguntas abiertas

No quedan preguntas funcionales pendientes para esta propuesta.
