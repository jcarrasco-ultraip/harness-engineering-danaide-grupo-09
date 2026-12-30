# MDA-6 — SLA vencido, marca y escalamiento automático

**Historia de origen:** [MDA-6 — SLA vencido: marcar el ticket y escalarlo](https://github.com/deployr-ai/harness-engineering-danaide/issues/10).

## Contexto

La historia original propone escalar ante cualquier vencimiento. El acuerdo
de producto para esta fase distingue los dos compromisos. Ambos dejan una
marca permanente, pero solo el incumplimiento de resolución puede subir el
nivel del ticket, una sola vez y con independencia de los escalamientos manuales.

[MDA-4](https://github.com/jcarrasco-ultraip/harness-engineering-danaide-grupo-09/pull/37) calcula el cumplimiento al consultar
el detalle. Hasta la próxima verificación puede verse un SLA incumplido sin
marca. Esta fase confirma las marcas y el cambio de nivel juntos. El nivel
ya se consulta según MDA-5. La exposición de las marcas y sus filtros
corresponde a [MDA-10](../backlog.md#mda-10--consulta-y-filtrado-de-incumplimientos).

Por ejemplo, para un ticket urgente creado a las 10:00 UTC sin respuesta ni
cierre, una verificación a las 10:15 todavía encuentra la primera respuesta
pendiente. El ciclo de las 10:16 detecta el incumplimiento y al terminar
deja la marca sin cambiar el nivel 1. Si soporte lo escala a nivel 2 a las
12:00, la verificación de las 14:00 todavía respeta el plazo de resolución.
El ciclo de las 14:01 detecta el segundo incumplimiento y al terminar deja
ambas marcas y el ticket en nivel 3.

## Historias

- Como responsable de producto, quiero que se marquen los incumplimientos y
  se escalen los tickets abiertos con resolución vencida cuando quede un
  nivel disponible, aunque nadie los consulte.

## Criterios

- **R1.** MIENTRAS el verificador esté operativo, el sistema DEBERÁ
  detectar cada incumplimiento de primera respuesta o resolución según
  MDA-4 en un máximo de 60 segundos desde que se produce, incluso sin
  solicitudes de usuarios.
- **R2.** CUANDO detecte uno o ambos SLA incumplidos, el sistema DEBERÁ
  registrar una marca permanente por cada uno, incluso si hubo respuesta
  o cierre tardío antes de la verificación o si el ticket se cerró sin
  primera respuesta cuando aún quedaba plazo.
- **R3.** MIENTRAS un SLA esté pendiente o cumplido según MDA-4, el sistema
  DEBERÁ mantenerlo sin marca, incluso si el evento ocurrió exactamente
  al vencer el plazo.
- **R4.** SI solo se incumplió la primera respuesta, ENTONCES el sistema
  DEBERÁ conservar el nivel y la asignación del ticket al marcarlo.
- **R5.** CUANDO registre por primera vez la marca de resolución en un ticket
  abierto de nivel 1 o 2, el sistema DEBERÁ subirlo de 1 a 2 o de 2 a 3
  según su nivel vigente y dejarlo abierto y sin asignar, incluso si ya
  escaló manualmente o se detectan ambos incumplimientos juntos.
- **R6.** SI al aplicar las marcas el ticket ya está cerrado o en nivel 3,
  ENTONCES el sistema DEBERÁ conservar su estado, nivel y asignación.
- **R7.** Al verificar un ticket, incluso ante fallos, reintentos o concurrencia,
  el sistema DEBERÁ confirmar la marca de resolución y el cambio de nivel
  y asignación que corresponda como un único resultado, sin efectos
  parciales ni más de un escalamiento automático por ticket.
- **R8.** CUANDO coincidan una verificación y una operación de soporte,
  el sistema DEBERÁ aplicar cada operación sobre el resultado de la anterior
  según las reglas de concurrencia de esta fase.

### Recuperación y aplicación de los cambios

- **R9.** CUANDO el verificador se inicie o recupere el acceso a los
  tickets, el sistema DEBERÁ detectar en el primer ciclo todos los
  incumplimientos pendientes dentro de los 60 segundos desde que puede
  consultar los tickets, incluso si la API siguió disponible.
- **R10.** CUANDO un ciclo detecte un incumplimiento, el sistema DEBERÁ
  confirmar las marcas y el escalamiento que correspondan en ese mismo
  ciclo, sin esperar otra verificación ni una consulta de usuario.
  El límite de 60 segundos se mide hasta la detección.

### Reglas de concurrencia

- Si primero se registra el [cierre](https://github.com/jcarrasco-ultraip/harness-engineering-danaide-grupo-09/pull/36), se aplica
  la regla de tickets cerrados. Si primero se registra un escalamiento manual,
  la verificación toma el nivel resultante. Por ejemplo, si soporte sube
  de 1 a 2 y aún falta marcar la resolución incumplida de un ticket abierto,
  el escalamiento automático lo lleva de 2 a 3.
- Si primero se aplica el escalamiento automático, el agente necesita nivel
  suficiente para [responder](../008-primera-respuesta/spec.md), cerrar o
  [escalar](https://github.com/jcarrasco-ultraip/harness-engineering-danaide-grupo-09/pull/35) en el nuevo nivel. Un pedido
  manual al nivel ya alcanzado se rechaza sin volver a escalar.
- La verificación solo puede modificar las marcas y, cuando corresponda,
  el nivel y la asignación. Conserva los vencimientos originales, el acuse,
  la primera respuesta y el cierre con sus fechas.

## Fuera de alcance

- Exponer marcas o agregar filtros en la API (MDA-10).
- Cambiar los plazos o el cálculo del cumplimiento de MDA-4.
- Escalar por primera respuesta, superar el nivel 3 o reasignar a otro agente.
- Notificaciones, historial de escalamiento y reportes de MDA-7.

## Preguntas abiertas

No quedan preguntas funcionales pendientes para esta propuesta.
