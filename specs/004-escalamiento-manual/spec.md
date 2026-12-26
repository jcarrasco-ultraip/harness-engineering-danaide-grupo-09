# MDA-5 — Escalar de nivel (1, 2 y 3)

**Historia de origen:** [MDA-5 — Escalar de nivel (1, 2 y 3)](../../README.md#historias-cargadas-en-jira).

## Contexto

Los tickets se crean abiertos, sin asignar y en nivel 1 según
[MDA-1](../001-tickets/spec.md). Soporte puede derivar un caso al nivel
siguiente cuando necesita ayuda para resolverlo. El nivel vigente determina
qué agentes pueden registrar la [primera respuesta](../008-primera-respuesta/spec.md)
o [cerrar el ticket](../009-cierre-basico/spec.md).

### Decisiones

1. Aplicar la misma regla de permisos que para responder y cerrar. Un agente
   de nivel 1 puede escalar un ticket de nivel 1 a 2. Si el escalamiento se
   registra primero, ese agente ya no puede responder ni cerrar el ticket,
   aunque haya iniciado la solicitud antes.
2. Permitir solo los pasos de 1 a 2 y de 2 a 3 en tickets abiertos. El agente
   indica el destino para que repetir una solicitud a nivel 2 nunca lleve el
   ticket a nivel 3. El destino se expresa como entero (2 o 3). Se rechazan
   valores como «2» en texto o 2.0 con decimales.
3. No exigir motivo, asignación previa ni primera respuesta.
4. Dejar el ticket sin asignar al escalarlo. Así no queda a cargo de un
   agente que podría carecer de permisos en el nuevo nivel.
5. Mantener los permisos de consulta y mostrar el nivel actualizado en el
   detalle y el listado existentes.

## Historias

- Como agente de soporte, quiero escalar un ticket abierto al siguiente nivel
  para que pueda atenderlo un agente de ese nivel o de uno superior.

## Criterios

- **R1.** CUANDO un agente de soporte autenticado de nivel igual o superior
  al actual del ticket solicite pasar un ticket abierto de 1 a 2 o de 2 a 3,
  el sistema DEBERÁ guardar el nivel solicitado, incluso si el ticket está
  sin asignar o todavía no tiene primera respuesta.
- **R2.** CUANDO se acepte el escalamiento, el sistema DEBERÁ dejar el ticket
  sin asignar y conservar todos los datos ajenos al nivel y la asignación,
  incluidos el estado, la prioridad, el acuse y la primera respuesta con su fecha.
- **R3.** SI quien solicita escalar carece de autenticación válida, tiene un
  rol distinto de soporte o es agente de nivel inferior al actual del ticket,
  ENTONCES el sistema DEBERÁ denegar la operación sin modificar el ticket.
- **R4.** SI un agente de soporte autenticado solicita escalar un ticket
  inexistente al nivel 2 o 3, ENTONCES el sistema DEBERÁ informar que
  el ticket no fue encontrado.
- **R5.** SI un agente autorizado solicita escalar un ticket cerrado o de
  nivel 3, ENTONCES el sistema DEBERÁ rechazar la solicitud sin modificarlo.
- **R6.** SI un agente autorizado omite el destino o envía un valor que no
  sea el número entero del nivel inmediatamente superior, ENTONCES el sistema
  DEBERÁ rechazar la solicitud sin modificar el ticket.
- **R7.** CUANDO coincidan varias solicitudes válidas para escalar el mismo
  ticket al mismo destino, el sistema DEBERÁ aceptar una sola y rechazar
  las demás sin volver a subir el nivel.
- **R8.** CUANDO un ticket escalado aparezca en el detalle o en una página
  del listado según los permisos y filtros de MDA-1, el sistema DEBERÁ
  mostrar su nivel actualizado.
- **R9.** CUANDO se solicite escalar, registrar la primera respuesta o cerrar
  un ticket, el sistema DEBERÁ rechazar la operación sin modificar el ticket
  si al aplicarla el ticket ya está cerrado o su nivel supera el del agente,
  incluso si la solicitud comenzó antes del cambio.

## Fuera de alcance

- Descensos, saltos de nivel y cambios de nivel de los agentes.
- Selección de un nuevo responsable, registro de motivos e historial de escalamiento.
- Cálculo de SLA y escalamiento automático por vencimiento (MDA-4 y MDA-6).

## Preguntas abiertas

No quedan preguntas funcionales pendientes para esta propuesta.
