# MDA-8 — Primera respuesta al cliente

**Historia de origen:** [MDA-8 — Primera respuesta al cliente](../../README.md#mda-8--primera-respuesta-al-cliente).

## Contexto

Al crearse un ticket, el sistema genera un mensaje automático de recepción
visible en su detalle. Un agente de soporte retoma la atención en ese mismo
ticket. MDA-4 usará la fecha de registro del primer mensaje visible en el que un
agente autorizado informe algo concreto sobre el caso. Puede ser una acción que
soporte ya inició, un hallazgo, un paso previsto o un pedido de datos específicos
para continuar la atención.

Por ejemplo, si un agente escribe «Recibimos tu solicitud» a las 10:05 y escribe
«Estamos revisando el error de acceso que reportaste» a las 10:30, la fecha de
primera respuesta para el SLA corresponde al mensaje de las 10:30.

Los niveles de soporte van del 1 al 3, de menor a mayor. Un ticket de nivel 1
admite respuestas de agentes de los niveles 1, 2 y 3. Para un ticket de nivel 2
pueden responder los agentes de los niveles 2 y 3. Para un ticket de nivel 3
pueden responder los agentes de nivel 3.

## Historias

- Como agente de soporte, quiero registrar la primera respuesta en un ticket de
  mi nivel o de un nivel inferior, aunque todavía esté sin asignar.
- Como cliente, quiero ver en el detalle de mi ticket la confirmación de
  recepción y el primer mensaje de soporte que informe sobre mi caso, con su
  fecha de registro.

## Criterios

- **R1.** CUANDO un agente de soporte autenticado de nivel igual o superior al de
  un ticket existente que todavía no tiene primera respuesta envíe un texto
  válido que informe algo concreto sobre el caso, el sistema DEBERÁ registrarlo
  como primera respuesta visible para el cliente, incluso si el ticket está sin
  asignar.
- **R2.** CUANDO se registre la primera respuesta de soporte, el sistema DEBERÁ
  guardar ese instante con zona horaria como fecha de primera respuesta para el SLA.
- **R3.** SI quien intenta registrar la primera respuesta carece de autenticación
  válida, tiene un rol distinto de soporte o es un agente de nivel inferior al
  del ticket, ENTONCES el sistema DEBERÁ denegar el registro.
- **R4.** SI un agente de soporte autenticado intenta registrar una primera
  respuesta con un identificador de ticket inexistente, ENTONCES el sistema
  DEBERÁ informar que el ticket no fue encontrado.
- **R5.** SI un agente autorizado omite el texto, envía un valor que no es texto,
  envía texto vacío o compuesto solo por espacios en blanco, o envía un mensaje
  que se limita a confirmar la recepción, ENTONCES el sistema DEBERÁ rechazar su
  registro como primera respuesta.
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
  que todavía no tiene una respuesta de soporte que informe sobre el caso, el
  sistema DEBERÁ indicar que sigue pendiente la primera respuesta, aunque ya
  exista un acuse automático.
- **R10.** SI un cliente intenta consultar un ticket ajeno, ENTONCES el sistema
  DEBERÁ devolver la misma respuesta que para un ticket inexistente, sin revelar
  el texto, la fecha ni la existencia de una primera respuesta.
- **R11.** CUANDO se cree un ticket, el sistema DEBERÁ generar un mensaje
  automático asociado a ese ticket que confirme al cliente la recepción de su
  solicitud, sin registrar una fecha de primera respuesta para el SLA.
- **R12.** CUANDO una identidad autorizada consulte el detalle de un ticket con
  acuse automático, el sistema DEBERÁ mostrar ese acuse tanto antes como después
  de que soporte registre su primera respuesta.

## Fuera de alcance

- Asignación y reasignación de tickets, registro de acuses escritos por agentes
  y de respuestas posteriores, historial de conversación y notas internas (MDA-2).
- Cálculo de vencimientos y cumplimiento de SLA (MDA-4).

## Preguntas abiertas

No quedan preguntas funcionales pendientes para esta fase.
