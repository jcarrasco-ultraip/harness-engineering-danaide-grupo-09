# MDA-7 — Tickets abiertos por nivel

Historia: [MDA-7 original](../../README.md#historias-cargadas-en-jira) y
[alcance de la fase 007](../backlog.md#después-de-mda-10--reportes-para-operaciones).

## Contexto

El reporte muestra la carga actual de todos los clientes en conjunto.
Los tickets nacen abiertos en nivel 1 según [MDA-1](../001-tickets/spec.md).
La primera respuesta y las marcas de incumplimiento por sí solas no los
quitan del recuento. El [cierre](../009-cierre-basico/spec.md) sí los excluye.

Por ejemplo, con un único ticket abierto en nivel 1, las cantidades para
los niveles 1, 2 y 3 son (1, 0, 0). Tras confirmar un escalamiento
[manual](../004-escalamiento-manual/spec.md) o
[automático](../006-sla-vencido/spec.md) al nivel 2, pasan a (0, 1, 0).
Tras el cierre pasan a (0, 0, 0).

Se mantienen los [permisos vigentes](../../constitution.md#seguridad-y-datos).
Operaciones solo accede a agregados. Las denegaciones tienen prioridad
sobre la validación de parámetros, como en [MDA-10](../010-consulta-incumplimientos/spec.md).

## Historias

- Como integrante de operaciones, quiero ver cuántos tickets abiertos hay
  en cada nivel para identificar dónde se concentra el trabajo pendiente.

## Criterios

- **R1.** SI se solicita el reporte sin una sesión válida, el sistema DEBERÁ
  responder HTTP 401 sin datos del reporte, incluso si se envían parámetros.
- **R2.** SI un cliente o agente de soporte autenticado solicita el reporte,
  el sistema DEBERÁ responder HTTP 403 sin datos del reporte, incluso si se
  envían parámetros.
- **R3.** SI operaciones con sesión válida envía algún parámetro de consulta,
  el sistema DEBERÁ responder HTTP 422 sin datos del reporte.
- **R4.** CUANDO operaciones con sesión válida solicite el reporte sin parámetros,
  el sistema DEBERÁ devolver con HTTP 200 el recuento global de tickets abiertos
  de todos los clientes, contando cada uno una sola vez en su nivel vigente.
- **R5.** CUANDO se entregue el reporte, el sistema DEBERÁ mostrar únicamente
  tres pares de nivel y cantidad, uno por cada nivel 1, 2 y 3, con cero
  donde no haya tickets abiertos.
- **R6.** CUANDO se entregue el reporte de R4, el sistema DEBERÁ mostrar
  los tres recuentos correspondientes a un único estado confirmado de los tickets
  en algún momento de la consulta, incluso si durante ella se crean,
  escalan o cierran tickets.
- **R7.** CUANDO se reciba cualquier solicitud de reporte, el sistema DEBERÁ
  procesarla sin modificar tickets, incluso si la solicitud se rechaza o
  hay vencimientos pendientes de verificación.

## Fuera de alcance

- Cumplimiento de SLA por período, cantidades y porcentajes de MDA-11.
- Filtros, históricos, desglose por cliente y datos individuales de tickets,
  incluidas sus descripciones.
- Cambios de permisos sobre tickets, asignación y nuevas reglas de cierre.

## Preguntas abiertas

Ninguna. Pendiente de aprobación del spec por el equipo.
