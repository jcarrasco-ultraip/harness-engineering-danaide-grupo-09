# MDA-3 — Reglas adicionales de cierre

Historia: [MDA-3 — Cerrar tickets](https://github.com/deployr-ai/harness-engineering-danaide/issues/7) · [MDA-1 — Crear y consultar tickets](https://github.com/deployr-ai/harness-engineering-danaide/issues/5).

## Contexto

El [cierre básico de MDA-9](../009-cierre-basico/spec.md) ya retira el ticket
del trabajo pendiente y registra la fecha de resolución. La historia original
también pide eliminar el nombre y el contacto de quien reportó el problema.
Esta fase incorpora ambos datos al alta y define su eliminación al cerrar.

El alta pasa de cuatro a seis campos obligatorios. A los cuatro de
[MDA-1](../001-tickets/spec.md) se suman `reporter_name` (nombre) y
`reporter_contact` (contacto). Ambos pertenecen a cada ticket. Un mismo
cliente puede tener tickets de distintas personas. El contacto es texto
libre y admite, por ejemplo, un teléfono, un correo o un interno.

La anonimización se limita a estos dos campos. Se conserva `client_id`
para que el cliente pueda seguir consultando sus tickets cerrados.
Rigen los permisos de MDA-1 y las condiciones de cierre de MDA-9.
Puede cerrar un agente de nivel igual o superior, incluso sin asignación,
primera respuesta ni motivo.

## Historias

- Como cliente o agente de soporte, quiero registrar a quién contactar
  por un problema y consultar esos datos mientras el ticket siga abierto.
- Como agente de soporte, quiero que el cierre elimine los datos de contacto
  de quien reportó el problema y conserve el resto del ticket.

## Criterios

- **R1.** CUANDO un cliente o agente de soporte autorizado cree un ticket
  con los seis campos válidos, el sistema DEBERÁ guardar en ese ticket el
  nombre y el contacto informados, sin exigir un formato de contacto específico.
- **R2.** SI en un alta autorizada falta alguno de los dos campos nuevos
  o se recibe `null`, un valor que no sea una cadena, una cadena vacía
  o una cadena compuesta solo por espacios en blanco en cualquiera de ellos,
  ENTONCES el sistema DEBERÁ rechazar el alta con HTTP 422 indicando los
  campos inválidos, sin crear el ticket.
- **R3.** CUANDO soporte o el cliente titular consulte el detalle de un
  ticket abierto, el sistema DEBERÁ mostrar los dos valores registrados
  para ese ticket, incluso después de una reasignación o un escalamiento.
- **R4.** CUANDO se responda a una operación distinta de la consulta
  del detalle, el sistema DEBERÁ omitir ambos campos en la respuesta,
  incluso en el alta, los listados, el historial, los reportes y el cierre.
- **R5.** SI un cliente consulta el detalle de un ticket ajeno, ENTONCES
  el sistema DEBERÁ devolver la misma respuesta que para un ticket inexistente.
- **R6.** CUANDO una solicitud incluya nombre o contacto, el sistema DEBERÁ
  excluir los valores recibidos de los mensajes de error y de los registros
  de la aplicación.
- **R7.** CUANDO se confirme el cierre de un ticket, el sistema DEBERÁ
  eliminar definitivamente el nombre y el contacto almacenados al sustituir
  ambos por `null` en la misma operación que registra el estado cerrado y
  la fecha de resolución.
- **R8.** CUANDO se cierre un ticket, el sistema DEBERÁ conservar todos
  sus demás datos, incluidos el identificador de cliente, la descripción,
  el nivel, el responsable, el acuse, las respuestas, los vencimientos y
  las marcas de SLA.
- **R9.** CUANDO soporte o el cliente titular consulte el detalle de un
  ticket cerrado, el sistema DEBERÁ devolver `reporter_name` y
  `reporter_contact` con valor `null`, incluso después de reiniciar el servicio.
- **R10.** SI se rechaza o falla un cierre, ENTONCES el sistema DEBERÁ
  conservar el estado y los datos del ticket sin cambios atribuibles a
  ese intento.
- **R11.** CUANDO coincidan varios cierres válidos del mismo ticket abierto,
  el sistema DEBERÁ confirmar un único cierre con ambos campos en `null` y
  una única fecha de resolución.
- **R12.** CUANDO se cierre un ticket, el sistema DEBERÁ preservar el nombre
  y el contacto de los demás tickets, aunque compartan cliente o persona
  de contacto.

## Fuera de alcance

- Compatibilidad con altas de cuatro campos y migración de datos históricos.
- Edición de los datos de contacto y validación del medio de contacto.
- Búsqueda o eliminación de datos personales escritos en descripciones o respuestas.
- Reapertura, nuevas condiciones de cierre y cambios en las reglas de SLA.

## Preguntas abiertas

No quedan preguntas funcionales pendientes.
