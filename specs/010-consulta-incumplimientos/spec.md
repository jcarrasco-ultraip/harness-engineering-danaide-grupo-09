# MDA-10 — Consulta y filtrado de incumplimientos

**Historia de origen:** [MDA-10 en el backlog](https://github.com/jcarrasco-ultraip/harness-engineering-danaide-grupo-09/blob/8ca0207138f82463d26d52086854d0a379fe5532/specs/backlog.md#mda-10--consulta-y-filtrado-de-incumplimientos).

## Contexto

[MDA-4](../005-sla-por-prioridad/spec.md) calcula el cumplimiento de cada SLA
al consultar el detalle. [MDA-6](https://github.com/jcarrasco-ultraip/harness-engineering-danaide-grupo-09/blob/8ca0207138f82463d26d52086854d0a379fe5532/specs/006-sla-vencido/spec.md) registra las
marcas de incumplimiento al verificar los tickets. Consultar o filtrar
un ticket no modifica sus marcas, su nivel ni su asignación.

Por ejemplo, si ya venció el plazo de resolución de un ticket abierto y el
verificador aún no lo procesó, el detalle muestra el SLA incumplido y
`resolution_breach_marked=false`. El listado filtrado por `false` lo incluye.
Una vez registrada la marca, el ticket pasa al listado filtrado por `true`
y muestra el nivel resultante del escalamiento, si correspondía.

### Marcas y filtros

Esta fase amplía los parámetros admitidos por [MDA-1](../001-tickets/spec.md)
con dos filtros opcionales, uno por cada marca del detalle y del listado.

| Campo y filtro | Significado de `true` |
| --- | --- |
| `first_response_breach_marked` | Se registró el incumplimiento de primera respuesta. |
| `resolution_breach_marked` | Se registró el incumplimiento de resolución. |

Cada filtro admite una sola vez el texto exacto `true` o `false`. El valor
`false` selecciona tickets sin esa marca, incluidos los que aún esperan
verificación. Omitir el filtro admite ambos valores.

## Historias

- Como cliente o agente de soporte, quiero ver las dos marcas en el detalle
  y el listado y filtrar por cada una para identificar, entre los tickets
  que puedo consultar, cuáles requieren atención.

## Criterios

- **R1.** CUANDO una identidad autorizada consulte el detalle de un ticket
  o el listado, el sistema DEBERÁ mostrar en cada ticket ambas marcas
  como booleanos, sin modificar el ticket. Las marcas, el nivel y la
  asignación corresponden al mismo estado confirmado. El detalle conserva
  el campo `sla` calculado por MDA-4.
- **R2.** CUANDO se filtre el listado por una o ambas [marcas](#marcas-y-filtros),
  el sistema DEBERÁ seleccionar los tickets autorizados que cumplan todos
  los filtros enviados, incluidos los de MDA-1, antes de calcular el total,
  ordenar y paginar. El total y las filas de una misma respuesta corresponden
  al mismo conjunto, aunque cambien las marcas durante la consulta.
- **R3.** SI un listado autorizado incluye al menos un filtro de marca y
  hay errores en los parámetros de consulta, ENTONCES el sistema DEBERÁ
  responder con HTTP 422 e identificar juntos todos los parámetros inválidos,
  incluidos los de MDA-1, sin devolver tickets. Las denegaciones de R4, R5
  y R9 tienen prioridad sobre el 422.

### Ejemplos de validación del listado

| Consulta | Resultado esperado |
| --- | --- |
| `resolution_breach_marked=true&resolution_breach_marked=true` | 422 por repetir el filtro, incluso con valores iguales. |
| `page=0&resolution_breach_marked=1` | 422 por ambos parámetros. |
| `first_response_breach_marked=false&page=0&page_size=101` | 422 por `page` y `page_size`. |
| `client_id=10001&client_id=10002&resolution_breach_marked=TRUE` | 422 por `client_id` repetido y por la marca inválida, sin elegir uno de los clientes. |

Para soporte, un `client_id` inexistente se incluye entre los errores del
422 junto con los demás parámetros inválidos, según MDA-1 y R3.

### Acceso al detalle y al listado

- **R4.** SI se solicita el detalle o el listado sin autenticación válida,
  ENTONCES el sistema DEBERÁ responder con HTTP 401 sin revelar datos de
  tickets, marcas ni totales.
- **R5.** SI una identidad autenticada de operaciones solicita el detalle
  o el listado, ENTONCES el sistema DEBERÁ responder con HTTP 403 sin
  revelar datos de tickets, marcas ni totales.
- **R6.** CUANDO un agente de soporte autenticado consulte el detalle o
  el listado, el sistema DEBERÁ permitirle consultar tickets de cualquier
  cliente, con los filtros solicitados en el listado y sin restricciones
  por nivel de soporte.
- **R7.** CUANDO un cliente autenticado liste tickets con o sin filtros,
  el sistema DEBERÁ incluir únicamente tickets de su cliente tanto en las
  filas como en el total, incluso en páginas vacías.
- **R8.** SI un cliente autenticado consulta el detalle de un ticket ajeno
  o inexistente, ENTONCES el sistema DEBERÁ devolver la misma respuesta
  HTTP 404 en ambos casos, sin revelar la existencia del ticket ni sus marcas.
- **R9.** SI un cliente autenticado envía una sola vez `client_id` con
  un entero decimal positivo distinto del propio, ENTONCES el sistema
  DEBERÁ denegar el listado con HTTP 403, exista o no ese cliente, incluso
  si el número excede el rango admitido o hay un filtro de marca inválido.

## Fuera de alcance

- Cambiar la respuesta de creación de tickets o de otras operaciones de escritura.
- Cambiar los plazos o el cálculo del cumplimiento de MDA-4.
- Modificar el verificador, las reglas de marcado o el escalamiento de MDA-6.
- Incorporar nuevos permisos, reportes de operaciones o notificaciones.

## Preguntas abiertas

No quedan dudas funcionales en el alcance recuperado de la
[división de MDA-6](https://github.com/jcarrasco-ultraip/harness-engineering-danaide-grupo-09/blob/8ca0207138f82463d26d52086854d0a379fe5532/specs/backlog.md#trazabilidad-de-la-división-de-mda-6).
