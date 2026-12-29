# MDA-9 — Cierre básico para el SLA de resolución

**Historia de origen:** [MDA-9 — Cierre básico para el SLA de resolución](../../README.md#mda-9--cierre-básico-para-el-sla-de-resolución).

## Contexto

El cierre registra el instante que MDA-4 usará para medir la resolución.
Si se cierra sin primera respuesta, se registra la fecha de resolución y la
primera respuesta sigue ausente. Una vez cerrado el ticket,
[MDA-8, R6](../008-primera-respuesta/spec.md#criterios) impide responderlo.

### Decisiones

1. Reutilizar la regla de [MDA-8](../008-primera-respuesta/spec.md). Puede
   cerrar un agente del mismo nivel que el ticket o de un nivel superior.
2. Admitir únicamente el paso de abierto a cerrado, sin exigir asignación,
   primera respuesta ni motivo.
3. Usar una única fecha para cierre y resolución, generada por el sistema.
4. Mostrar la fecha en el detalle con los permisos de
   [MDA-1](../001-tickets/spec.md#consulta-por-identificador). Mantener el listado actual.

## Historias

- Como agente de soporte, quiero cerrar un ticket abierto para que quede
  registrada la fecha de resolución que se usará para el SLA.

## Criterios

- **R1.** CUANDO un agente de soporte autenticado de nivel igual o superior al
  del ticket solicite cerrar un ticket abierto, el sistema DEBERÁ cambiar su
  estado a cerrado, incluso si está sin asignar o sin primera respuesta.
- **R2.** CUANDO se cierre el ticket, el sistema DEBERÁ guardar como fecha de
  resolución el instante del cierre generado por el sistema, con zona horaria.
- **R3.** CUANDO se cierre un ticket, el sistema DEBERÁ conservar su nivel,
  asignación, acuse y primera respuesta con su fecha, sin completar datos ausentes.
- **R4.** SI quien solicita el cierre carece de autenticación válida, tiene un
  rol distinto de soporte o es agente de nivel inferior al del ticket, ENTONCES
  el sistema DEBERÁ denegar el cierre sin modificar el ticket.
- **R5.** SI un agente de soporte autenticado solicita cerrar un ticket
  inexistente, ENTONCES el sistema DEBERÁ informar que el ticket no fue encontrado.
- **R6.** SI un agente autorizado solicita cerrar un ticket ya cerrado,
  ENTONCES el sistema DEBERÁ rechazar el cierre y conservar la fecha original.
- **R7.** CUANDO coincidan varias solicitudes válidas de cierre del mismo
  ticket abierto, el sistema DEBERÁ aceptar un único cierre y rechazar los demás
  sin alterar la fecha registrada.
- **R8.** CUANDO una identidad autorizada consulte el detalle de un ticket,
  el sistema DEBERÁ mostrar la fecha de resolución si está cerrado o indicar
  que aún no tiene fecha de resolución si está abierto.
- **R9.** CUANDO coincidan un cierre válido y una primera respuesta válida
  sobre el mismo ticket abierto, el sistema DEBERÁ cerrar el ticket y conservar
  la respuesta solo si se registró antes del cierre. Si el cierre se registra
  primero, la solicitud de respuesta se rechaza según MDA-8, R6.

## Fuera de alcance

- Motivo de cierre, validaciones adicionales y reapertura (MDA-3).
- Cálculo de vencimientos y cumplimiento del SLA (MDA-4).
- Cambios en la asignación, las respuestas y los filtros del listado.

## Preguntas abiertas

No quedan preguntas funcionales pendientes para esta propuesta.
