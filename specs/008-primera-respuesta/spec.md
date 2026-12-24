# MDA-8 — Primera respuesta al cliente

**Historia de origen:** [MDA-8 — Primera respuesta al cliente](../../README.md#mda-8--primera-respuesta-al-cliente).

## Contexto

El SLA de primera respuesta mide cuánto tarda soporte en dar al cliente una
respuesta visible. El primer mensaje escrito por un agente autorizado cuenta desde
el momento en que se registra, aunque sea un acuse de recibo. MDA-4 usará ese
instante para calcular el cumplimiento.

Los niveles de soporte van del 1 al 3, de menor a mayor. Un ticket de nivel 1
admite respuestas de agentes de los niveles 1, 2 y 3. Para un ticket de nivel 2
pueden responder los agentes de los niveles 2 y 3. Para un ticket de nivel 3
pueden responder los agentes de nivel 3.

## Historias

- Como agente de soporte, quiero registrar la primera respuesta en un ticket de
  mi nivel o de un nivel inferior, aunque todavía esté sin asignar.
- Como cliente, quiero ver en el detalle de mi ticket el primer mensaje que me
  envió soporte y cuándo lo registró.

## Criterios

- **R1.** CUANDO un agente de soporte autenticado de nivel igual o superior al de
  un ticket existente envíe un texto válido para un ticket que todavía no tiene
  primera respuesta, el sistema DEBERÁ registrar el texto como primera respuesta
  visible para el cliente, incluso si el texto es un acuse de recibo o el ticket
  está sin asignar.
- **R2.** CUANDO se registre la primera respuesta, el sistema DEBERÁ guardar el
  instante de registro con zona horaria como fecha de primera respuesta para el SLA.
- **R3.** SI quien intenta registrar la primera respuesta carece de autenticación
  válida, tiene un rol distinto de soporte o es un agente de nivel inferior al
  del ticket, ENTONCES el sistema DEBERÁ denegar el registro.
- **R4.** SI un agente de soporte autenticado intenta registrar una primera
  respuesta con un identificador de ticket inexistente, ENTONCES el sistema
  DEBERÁ informar que el ticket no fue encontrado.
- **R5.** SI un agente autorizado omite el texto, envía un valor que no es texto o
  envía texto vacío o compuesto solo por espacios en blanco, ENTONCES el sistema
  DEBERÁ rechazar el registro por texto inválido.
- **R6.** SI un agente autorizado intenta registrar una primera respuesta en un
  ticket que ya la tiene, ENTONCES el sistema DEBERÁ rechazar el intento y
  conservar el texto y la fecha del primer registro.
- **R7.** CUANDO coincidan varios intentos válidos de registrar la primera
  respuesta en el mismo ticket, el sistema DEBERÁ aceptar un único registro con
  su texto y su fecha correspondientes.
- **R8.** CUANDO un agente de soporte autenticado o un cliente autenticado del
  ticket consulte el detalle de un ticket con primera respuesta, el sistema
  DEBERÁ mostrar el texto y la fecha registrados.
- **R9.** CUANDO una identidad autorizada consulte por identificador un ticket
  que todavía no tiene primera respuesta, el sistema DEBERÁ indicar que el ticket
  sigue sin primera respuesta.
- **R10.** SI un cliente intenta consultar un ticket ajeno, ENTONCES el sistema
  DEBERÁ devolver la misma respuesta que para un ticket inexistente, sin revelar
  el texto, la fecha ni la existencia de una primera respuesta.

## Fuera de alcance

- Asignación y reasignación de tickets, registro de respuestas posteriores,
  historial de conversación y notas internas (MDA-2).
- Cálculo de vencimientos y cumplimiento de SLA (MDA-4).

## Preguntas abiertas

No quedan preguntas funcionales pendientes para esta fase.
