# MDA-11 — Cumplimiento de SLA

Historia original de [MDA-7](https://github.com/deployr-ai/harness-engineering-danaide/issues/11)
y [propuesta de alcance de MDA-11](https://github.com/jcarrasco-ultraip/harness-engineering-danaide-grupo-09/pull/57).

## Contexto

Operaciones necesita comparar el cumplimiento de primera respuesta y
resolución de los tickets creados en un período. El reporte se incorpora
como segunda entrega de los reportes para operaciones, después de
[MDA-7 — Tickets abiertos por nivel](../007-reportes-abiertos/spec.md),
según la propuesta de orden y alcance del PR #57.

Se mantienen los [permisos vigentes](../../constitution.md#seguridad-y-datos).
El reporte sigue las reglas de [MDA-4](../005-sla-por-prioridad/spec.md),
con la primera respuesta de soporte de [MDA-8](../008-primera-respuesta/spec.md)
y el cierre de [MDA-9](../009-cierre-basico/spec.md).

### Período y corte

El período exige una fecha inicial y una fecha final en formato
`AAAA-MM-DD`. Ambas fechas son días calendario UTC y se incluyen completas.
El sistema considera los tickets creados desde las 00:00 UTC de la fecha
inicial, inclusive, hasta las 00:00 UTC del día siguiente a la fecha final,
exclusive. Ese último instante es el corte de evaluación.

Una consulta puede abarcar un solo día. Se requiere un período ya terminado
al momento de consultar. Son inválidas las fechas inexistentes o invertidas,
los límites omitidos, vacíos o repetidos y los parámetros adicionales.

Por ejemplo, del 1 al 31 de marzo el reporte incluye tickets creados
desde el 1 de marzo a las 00:00 UTC. Una creación del 1 de abril a las
00:00 UTC ya pertenece al día siguiente.

### Estado de cada SLA al corte

Se evalúa cada SLA con sus fechas registradas al corte. Una primera
respuesta o un cierre que ocurra en el instante de corte o después queda
fuera de esta evaluación. Para clasificar un SLA se aplica la primera regla
que corresponda.

| Situación al corte | Estado |
| --- | --- |
| El evento correspondiente ocurrió dentro de plazo, incluido el instante del vencimiento. | Cumplido |
| El evento correspondiente ocurrió después de su plazo y antes del corte. | Incumplido |
| Es el SLA de primera respuesta y el ticket se cerró antes del corte sin primera respuesta. | Incumplido |
| Falta el evento y su plazo venció antes del corte. | Incumplido |
| Falta el evento y su vencimiento coincide con el corte o es posterior. | Pendiente |

El acuse automático queda fuera de la medición. Las fechas y los vencimientos
de MDA-4 determinan el estado con independencia de las marcas del verificador
o del estado actual del ticket.

Por ejemplo, si un ticket creado el último día de marzo recibió respuesta
a tiempo y su resolución vencía el 1 de abril, en marzo cuenta como
primera respuesta cumplida y resolución pendiente. Un cierre registrado
el 1 de abril conserva ese resultado en consultas posteriores de marzo.

### Contenido del reporte

El reporte contiene dos grupos, primera respuesta y resolución. Cada grupo
contiene las cantidades de cumplidos, incumplidos y pendientes, el denominador
y el porcentaje. Las cantidades y el denominador son enteros no negativos.
El denominador es propio de cada grupo.

| SLA | Cumplidos | Incumplidos | Pendientes | Denominador | Porcentaje |
| --- | ---: | ---: | ---: | ---: | ---: |
| Primera respuesta | 2 | 2 | 1 | 4 | 50 |
| Resolución | 1 | 2 | 2 | 3 | 33,33 |

En este ejemplo ambos grupos clasifican los mismos cinco tickets.

## Historias

- Como integrante de operaciones, quiero consultar cantidades y porcentajes
  de cumplimiento por período para comparar primera respuesta y resolución
  al cierre de ese período.

## Criterios

- **R1.** SI se solicita el reporte sin una sesión válida, ENTONCES el
  sistema DEBERÁ responder HTTP 401 sin datos del reporte, incluso si
  el período solicitado es inválido.
- **R2.** SI un cliente o agente de soporte autenticado solicita el
  reporte, ENTONCES el sistema DEBERÁ responder HTTP 403 sin datos del
  reporte, incluso si el período solicitado es inválido.
- **R3.** SI operaciones con sesión válida envía un período ausente o
  inválido según las reglas del período, ENTONCES el sistema DEBERÁ
  responder HTTP 422 sin datos del reporte ni valores de entrada.
- **R4.** CUANDO operaciones con sesión válida solicite un período
  válido, el sistema DEBERÁ devolver HTTP 200 con los dos grupos del
  reporte, incluso si el período está vacío.
- **R5.** CUANDO se genere el reporte, el sistema DEBERÁ incluir en ambos
  grupos los tickets de todos los clientes cuya creación pertenezca al
  período, sean abiertos o cerrados al corte.
- **R6.** CUANDO se evalúe un SLA de un ticket incluido, el sistema DEBERÁ
  clasificarlo con las reglas de estado al corte, aunque después se
  registre la respuesta, el cierre o una marca.
- **R7.** CUANDO se agreguen los resultados, el sistema DEBERÁ contar cada
  ticket incluido exactamente una vez en su estado de primera respuesta
  y una vez en su estado de resolución, con cero en los estados vacíos.
- **R8.** CUANDO se calcule el denominador de un grupo, el sistema DEBERÁ
  sumar únicamente sus cumplidos e incumplidos.
- **R9.** CUANDO el denominador de un grupo sea positivo, el sistema DEBERÁ
  informar `100 × cumplidos / denominador` como número redondeado
  al centésimo más próximo, hacia arriba en caso de empate.
- **R10.** SI el denominador de un grupo es cero, ENTONCES el sistema
  DEBERÁ informar `null` como porcentaje de ese grupo.
- **R11.** CUANDO se entregue el reporte, el sistema DEBERÁ devolver
  únicamente los grupos y sus agregados definidos en el contenido del
  reporte, sin identificadores, descripciones ni datos individuales.
- **R12.** CUANDO se procese una solicitud de reporte, el sistema DEBERÁ
  conservar los tickets sin modificaciones, incluidos las marcas,
  el nivel y la asignación.

## Fuera de alcance

- Desgloses por cliente, prioridad, nivel de soporte o categoría.
- Exportaciones, alertas y reportes individuales.
- Cambios a los permisos, los plazos, el cálculo de MDA-4, las marcas
  y el escalamiento, o el reporte de tickets abiertos por nivel.

## Preguntas abiertas

Las reglas del reporte se acordaron durante la preparación. El spec espera
aprobación y la propuesta de orden y alcance de #57 espera acuerdo del equipo.
