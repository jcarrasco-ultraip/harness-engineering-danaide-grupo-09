# MDA-8 — Primera respuesta al cliente

**Historia de origen:** [MDA-8 — Primera respuesta al cliente](../../README.md#mda-8--primera-respuesta-al-cliente).

## Contexto

Al crearse un ticket, el sistema genera un mensaje automático de recepción
visible en su detalle. Los tickets creados antes de incorporar el acuse
automático admiten el registro de la primera respuesta bajo las mismas condiciones.

El agente decide qué mensaje registra como primera respuesta. Para tomar esa
decisión, considera si el mensaje informa algo concreto sobre el caso, como una
acción iniciada, un hallazgo, un siguiente paso o un pedido de datos específicos.
El sistema valida el texto según R5 sin interpretar su significado. MDA-4 usará
la fecha que el sistema asignó al mensaje elegido por el agente, incluso si el
agente eligió ese mensaje por error.

Por ejemplo, ante «Recibimos tu solicitud» a las 10:05 y «Estamos revisando el
error de acceso que reportaste» a las 10:30, el agente registra el segundo mensaje
como primera respuesta. Si lo registra a las 10:30, esa es la hora que cuenta
para el SLA.

Los niveles de soporte van del 1 al 3, de menor a mayor. Un ticket de nivel 1
admite respuestas de agentes de los niveles 1, 2 y 3. Para un ticket de nivel 2
pueden responder los agentes de los niveles 2 y 3. Para un ticket de nivel 3
pueden responder los agentes de nivel 3.

La consulta del detalle aplica los permisos de MDA-1. Los agentes de soporte
autenticados pueden consultar cualquier ticket. Los clientes autenticados solo
pueden consultar los tickets de su identificador de cliente.
[Consulta por identificador en MDA-1](../001-tickets/spec.md#consulta-por-identificador).

## Historias

- Como agente de soporte, quiero registrar la primera respuesta en un ticket
  abierto de mi nivel o de un nivel inferior, aunque todavía esté sin asignar.
- Como cliente, quiero ver en el detalle de mi ticket el acuse automático cuando
  esté disponible y la primera respuesta registrada por soporte, con su fecha.

## Criterios

- **R1.** CUANDO un agente de soporte autenticado de nivel igual o superior al de
  un ticket abierto sin primera respuesta envíe un texto válido para registrarlo
  como primera respuesta, el sistema DEBERÁ guardar el texto como primera
  respuesta visible para el cliente, conservando el estado, el nivel y la
  asignación del ticket. Esto aplica también a tickets sin asignar.
- **R2.** CUANDO se registre la primera respuesta de soporte, el sistema DEBERÁ
  asignar y guardar como fecha de primera respuesta para el SLA el instante de
  registro generado por el propio sistema, con zona horaria.
- **R3.** SI quien intenta registrar la primera respuesta carece de autenticación
  válida, tiene un rol distinto de soporte o es un agente de nivel inferior al
  del ticket, ENTONCES el sistema DEBERÁ denegar el registro.
- **R4.** SI un agente de soporte autenticado intenta registrar una primera
  respuesta con un identificador de ticket inexistente, ENTONCES el sistema
  DEBERÁ informar que el ticket no fue encontrado.
- **R5.** SI un agente autorizado omite el texto, envía un valor que no es una
  cadena o envía texto vacío o compuesto solo por espacios en blanco, ENTONCES el
  sistema DEBERÁ rechazar el registro por texto inválido.
- **R6.** SI un agente autorizado solicita registrar una primera respuesta en un
  ticket cerrado o en uno que ya tiene primera respuesta, ENTONCES el sistema
  DEBERÁ rechazar esa solicitud de registro. La primera respuesta registrada es
  inmutable y queda disponible para consulta.
- **R7.** CUANDO coincidan varios intentos válidos de registrar la primera
  respuesta en el mismo ticket, el sistema DEBERÁ aceptar un único registro con
  su texto y su fecha correspondientes.
- **R8.** CUANDO una identidad autorizada según MDA-1 consulte el detalle de un
  ticket con primera respuesta, el sistema DEBERÁ mostrar el texto y la fecha
  registrados.
- **R9.** CUANDO una identidad autorizada según MDA-1 consulte el detalle de un
  ticket sin primera respuesta registrada, el sistema DEBERÁ indicar que sigue
  pendiente la primera respuesta, aunque ya exista un acuse automático.
- **R10.** SI un cliente intenta consultar un ticket ajeno, ENTONCES el sistema
  DEBERÁ devolver la misma respuesta que para un ticket inexistente, sin revelar
  el texto, la fecha ni la existencia de una primera respuesta.
- **R11.** CUANDO se cree un ticket después de incorporar esta funcionalidad, el
  sistema DEBERÁ generar un acuse automático asociado a ese ticket que confirme
  al cliente la recepción de su solicitud, sin registrar una fecha de primera
  respuesta para el SLA.
- **R12.** CUANDO una identidad autorizada consulte el detalle de un ticket con
  acuse automático, el sistema DEBERÁ mostrar ese acuse tanto antes como después
  de que soporte registre su primera respuesta.

## Fuera de alcance

- Asignación y reasignación de tickets, y el flujo general de mensajes de soporte,
  incluidos los acuses manuales, las respuestas posteriores a la primera, el
  historial de conversación y las notas internas (MDA-2).
- Edición y eliminación de la primera respuesta registrada.
- Validación semántica del texto y generación retroactiva de acuses automáticos.
- Cálculo de vencimientos y cumplimiento de SLA (MDA-4).

## Preguntas abiertas

No quedan preguntas funcionales pendientes para esta fase.
