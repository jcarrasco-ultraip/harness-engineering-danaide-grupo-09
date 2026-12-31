# MDA-2 — Asignación y reasignación de tickets

[Historia original de MDA-2](https://github.com/deployr-ai/harness-engineering-danaide/issues/6) · [Alcance de la fase 002](../backlog.md#después-de-mda-11--atención-de-tickets)

## Contexto

Según [MDA-1](../001-tickets/spec.md), un ticket nace abierto, en nivel 1
y sin responsable. Puede tener un solo responsable a la vez. Para cambiar
la asignación, tanto quien solicita el cambio como quien recibe el ticket
deben ser agentes de soporte de nivel igual o superior al del ticket.
El solicitante puede elegirse a sí mismo.

Cada cambio se basa en la asignación que vio el solicitante, incluida la
ausencia de responsable. Al aplicar la solicitud se comprueban el estado,
el nivel y la asignación vigentes, también si hubo un cierre o un escalamiento
mientras se procesaba.

Por ejemplo, Ana y Bruno ven el mismo ticket sin asignar y ambos intentan
tomarlo. Si primero se confirma la asignación a Ana, la solicitud de Bruno
se rechaza. Bruno puede solicitar una reasignación una vez que conoce el cambio.

## Historias

- Como agente de soporte, quiero tomar un ticket abierto, asignárselo a un
  compañero o cambiar de responsable para coordinar la atención.
- Como agente de soporte, quiero dejar un ticket abierto sin responsable
  para que otro agente pueda tomarlo sin cambiar su nivel.
- Como cliente o agente de soporte, quiero saber quién tiene a cargo cada
  ticket que puedo consultar.

## Criterios

- **R1.** CUANDO un agente autorizado solicite asignar un ticket abierto
  sin responsable a un agente de nivel compatible, el sistema DEBERÁ
  registrar al agente elegido como responsable, incluso si es el solicitante.
- **R2.** CUANDO un agente autorizado solicite reasignar un ticket abierto
  a otro agente de nivel compatible, el sistema DEBERÁ sustituir al responsable
  actual por el elegido, aunque el solicitante sea un tercero.
- **R3.** CUANDO un agente autorizado solicite quitar al responsable de un
  ticket abierto, el sistema DEBERÁ dejarlo sin asignar.
- **R4.** SI quien solicita un cambio de asignación carece de autenticación
  válida, tiene un rol distinto de soporte o tiene un nivel inferior al
  vigente del ticket, ENTONCES el sistema DEBERÁ denegar el cambio sin
  modificar el ticket.
- **R5.** SI un agente de soporte autenticado solicita cambiar la asignación
  de un ticket inexistente, ENTONCES el sistema DEBERÁ informar que el
  ticket no fue encontrado.
- **R6.** SI el responsable propuesto no existe, no pertenece a soporte o
  tiene un nivel inferior al vigente del ticket, ENTONCES el sistema DEBERÁ
  rechazar la asignación o reasignación sin modificar el ticket.
- **R7.** SI el ticket ya está cerrado al aplicar la solicitud, ENTONCES el
  sistema DEBERÁ rechazar el cambio y conservar la asignación que tenía al
  cierre, incluso si estaba sin asignar.
- **R8.** SI la asignación que vio el solicitante difiere de la vigente al
  aplicar el cambio, ENTONCES el sistema DEBERÁ rechazar la solicitud por
  conflicto sin sobrescribir el cambio ya confirmado.
- **R9.** CUANDO se confirme una asignación, reasignación o desasignación
  manual, el sistema DEBERÁ conservar todos los demás datos del ticket,
  incluidos el nivel, los vencimientos y las marcas de SLA.
- **R10.** CUANDO una persona autorizada consulte el detalle o el listado,
  el sistema DEBERÁ mostrar el identificador del responsable vigente o la
  ausencia de responsable en cada ticket visible según MDA-1.
- **R11.** CUANDO el ticket suba de nivel por [escalamiento manual](../004-escalamiento-manual/spec.md)
  o [automático](../006-sla-vencido/spec.md), el sistema DEBERÁ dejarlo sin
  responsable, incluso si el anterior podía atender el nuevo nivel.
- **R12.** CUANDO se registre un incumplimiento de SLA sin subir el nivel
  del ticket, el sistema DEBERÁ conservar la asignación vigente.

## Fuera de alcance

- Respuestas posteriores e historial de conversación, previstos para MDA-12.
- Filtros por responsable, historial de asignaciones y notas internas.
- Cambios en los permisos de consulta, [primera respuesta](../008-primera-respuesta/spec.md),
  [cierre](../009-cierre-basico/spec.md) o escalamiento.

## Preguntas abiertas

No quedan preguntas funcionales pendientes para esta propuesta.
