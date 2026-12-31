# MDA-12 — Respuestas posteriores e historial

Historia: [MDA-12 — Respuestas posteriores e historial](../backlog.md#mda-12--respuestas-posteriores-e-historial).

## Contexto

La [primera respuesta](../008-primera-respuesta/spec.md) abre el historial
de respuestas de soporte. Su fecha sigue siendo la única que cuenta para
el SLA de primera respuesta. El acuse automático permanece en el detalle
del ticket y queda fuera de este historial. Hasta que soporte registre la
primera respuesta, el historial está vacío.

Para responder se aplica la regla de nivel de MDA-8. Por ejemplo, en un
ticket de nivel 2 asignado a otro agente, cualquier agente de nivel 2 o 3
puede continuar la atención. La misma regla vale si está sin asignar.
El autor es quien envió cada respuesta, incluso si cambia el responsable.

## Historias

- Como agente de soporte, quiero continuar la atención de un ticket abierto
  y consultar qué respondió cada agente y cuándo.
- Como cliente, quiero leer en orden las respuestas de soporte a mis tickets,
  incluso después del cierre.

## Criterios

- **R1.** CUANDO un agente autenticado de nivel igual o superior al nivel
  vigente de un ticket abierto con primera respuesta envíe un texto válido,
  el sistema DEBERÁ agregarlo al historial con la fecha y hora de registro
  generadas por el sistema con zona horaria y el identificador del agente,
  independientemente de la asignación.
- **R2.** CUANDO se registre una primera respuesta mediante MDA-8 a partir
  de esta fase, el sistema DEBERÁ guardar como autor al agente autenticado
  que la registró.
- **R3.** SI quien intenta agregar una respuesta posterior carece de sesión
  válida, tiene un rol distinto de soporte o tiene nivel inferior al vigente
  del ticket, ENTONCES el sistema DEBERÁ denegar el registro.
- **R4.** SI un agente autenticado intenta responder a un ticket inexistente,
  ENTONCES el sistema DEBERÁ informar que el ticket no fue encontrado.
- **R5.** SI al aplicar una respuesta posterior el ticket ya está cerrado
  o aún carece de primera respuesta, ENTONCES el sistema DEBERÁ rechazar
  el envío sin registrar ningún mensaje.
- **R6.** SI un agente autorizado omite el texto, envía un valor que no es
  una cadena o envía texto vacío o compuesto solo por espacios en blanco,
  ENTONCES el sistema DEBERÁ rechazar el envío por texto inválido.
- **R7.** CUANDO se agregue una respuesta posterior, el sistema DEBERÁ
  conservar los demás datos del ticket, incluidas las respuestas previas,
  la fecha de primera respuesta, la asignación, el nivel y las marcas de SLA.
- **R8.** CUANDO coincidan varias solicitudes válidas de respuesta posterior
  para el mismo ticket, el sistema DEBERÁ conservar una respuesta por cada
  solicitud, incluso si sus fechas coinciden.
- **R9.** CUANDO una persona autorizada consulte el historial de un ticket
  abierto o cerrado, el sistema DEBERÁ presentar las respuestas desde la
  primera hasta la más reciente, con un orden estable entre respuestas
  de igual fecha y hora en sucesivas consultas.
- **R10.** CUANDO un agente de soporte autenticado consulte el historial de
  cualquier ticket, el sistema DEBERÁ mostrar el texto, la fecha y hora y
  el identificador del autor de cada respuesta, con autor `null` para las
  primeras respuestas históricas sin autor registrado.
- **R11.** CUANDO un cliente autenticado consulte el historial de un ticket
  de su propio identificador de cliente según [MDA-1](../001-tickets/spec.md), el sistema DEBERÁ
  mostrar únicamente el texto y la fecha y hora de cada respuesta.
- **R12.** CUANDO se solicite un historial sin permiso de consulta, el
  sistema DEBERÁ aplicar las mismas restricciones que en el detalle de
  MDA-1, con rechazo por sesión ausente o inválida, acceso denegado para
  operaciones y respuesta indistinguible de un ticket inexistente para
  un cliente ajeno.

## Fuera de alcance

- Respuestas de clientes, notas internas, acuses manuales y notificaciones.
- Edición o eliminación de respuestas y reconstrucción de autores históricos.
- Cambios en las reglas de primera respuesta, asignación, cierre, escalamiento
  o cálculo de SLA.

## Preguntas abiertas

No quedan preguntas funcionales pendientes.
