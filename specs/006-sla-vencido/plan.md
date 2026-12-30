# Plan de MDA-6 — SLA vencido y escalamiento automático

[Spec](spec.md) · [Tareas y dependencias](tasks.md)

## Base de integración

Antes de implementar, actualizar la rama de fase con las versiones integradas
de [MDA-4](https://github.com/jcarrasco-ultraip/harness-engineering-danaide-grupo-09/pull/37) y
[MDA-5](https://github.com/jcarrasco-ultraip/harness-engineering-danaide-grupo-09/pull/35). Confirmar la revisión de Alembic,
la firma de `evaluate_sla` y el bloqueo de las operaciones de soporte. Las dependencias
se revisan en sus propios PR.

## Persistencia y detección (R1–R4)

En una migración nueva posterior a `0005_ticket_sla_deadlines` (verificar
la cabecera vigente), agregar a `tickets` los booleanos
`first_response_breach_marked` y `resolution_breach_marked`, obligatorios
con valor predeterminado falso en la base. Reflejarlos en
[Ticket](../../app/models.py). No modificar migraciones anteriores. La primera
verificación procesa los tickets existentes con las mismas reglas que los
nuevos. Marcar durante la migración podría impedir el escalamiento posterior.

En `app/sla_breaches.py`, seleccionar el identificador de cada candidato
y dos indicadores de incumplimiento pendiente, uno por SLA,
en una consulta con un único instante de PostgreSQL (`statement_timestamp()`).
Incluir abiertos y cerrados si se cumple cualquiera de estas condiciones.

| Marca ausente | Condición de detección |
| --- | --- |
| Primera respuesta | Respuesta tardía, o bien respuesta ausente junto con (ticket cerrado o plazo superado). |
| Resolución | Cierre posterior al plazo, o cierre ausente y plazo superado. |

Proyectar cada condición como indicador y combinarlas con OR para seleccionar
los tickets. En cada fila exigir la ausencia de la marca
correspondiente y la condición completa. Una respuesta en plazo sigue
cumplida aunque hoy haya pasado el vencimiento. Usar comparación estricta
para superar el plazo.

Para la primera respuesta ausente, considerar cerrado al ticket si
`status = 'cerrado' OR closed_at IS NOT NULL`, igual que `evaluate_sla` de
MDA-4. Cualquiera de las dos señales basta para detectar el incumplimiento
antes del vencimiento. Para resolución, el evento sigue siendo `closed_at`.
Comparar ambos resultados con MDA-4 en las pruebas de frontera. La consulta
no toma bloqueos de escritura ni lee textos. Registrar el instante de corte
del ciclo para distinguir la detección de la confirmación de cada cambio.
Para probar la igualdad exacta, permitir que las pruebas sustituyan la
expresión del instante de corte por un valor fijo con zona horaria.

## Aplicación por ticket (R2–R8, R10)

1. Abrir una transacción por identificador y leer la fila vigente con
   `SELECT ... FOR UPDATE` en `READ COMMITTED`. Compartir el bloqueo de fila
   con respuesta, cierre y escalamiento manual. El verificador también procesa
   cerrados y no actúa en nombre de un agente.
2. Tras obtener el bloqueo, tomar la hora de PostgreSQL y reevaluar ambos SLA
   con `evaluate_sla`. Calcular qué marcas faltan sobre esa fila. Si no hay
   ninguna nueva, terminar sin escribir.
3. En una sola actualización, activar las marcas nuevas. Solo si la de
   resolución pasa de falso a verdadero en un ticket abierto de nivel 1 o 2,
   sumar un nivel y poner `assignee_id` en nulo. Conservar el resto de la fila.
   La marca de resolución confirmada impide repetir el escalamiento.
4. Confirmar juntos los cambios o revertirlos todos. Mantener el identificador
   pendiente en el ciclo que lo detectó hasta confirmar el resultado. Ante un
   fallo transitorio, reintentar desde la lectura con bloqueo sin esperar
   otra selección periódica. Acotar cada espera y permitir que otros tickets
   avancen. Si se perdió la respuesta a la confirmación, comprobar las marcas
   persistidas antes de actuar para evitar un segundo ascenso (R7).
5. Si se interrumpe el proceso, registrar el ciclo como incompleto cuando
   sea posible. Al reiniciar, reconstruir los pendientes en el primer ciclo
   de recuperación (R9) y aplicarlos en ese mismo ciclo (R10).

Si soporte gana el bloqueo, decidir con su resultado. Si gana el verificador,
soporte vuelve a comprobar estado, nivel, permiso y destino según MDA-5.
No agregar una ruta pública para ejecutar la verificación.

## Ejecución y recuperación (R1, R7, R9, R10)

Agregar a [Compose](../../compose.yaml) el servicio `sla-worker` con la imagen
`runtime`, comando `python -m app.sla_worker`, la conexión de la API y
dependencia de `migrate` finalizado correctamente. Reiniciar ante salida
inesperada. No publicar puertos ni iniciar el proceso desde cada réplica de
la API. El perfil de pruebas ejecuta el verificador explícitamente en
`test` contra `db_test`, sin levantar servicios de desarrollo.

- Ejecutar al arrancar y programar el siguiente intento a los 20 s del
  inicio de la última selección exitosa, con reloj monotónico. Este intervalo
  interno deja margen para cumplir el máximo de 60 s de R1. Presupuestar
  7 s de retraso de planificación y tres intentos de hasta 10 s cada uno,
  con 3 s de reserva. El intervalo incluye el tiempo
  de trabajo del ciclo anterior. Una selección fallida no mueve el corte
  usado para medir el plazo.
- Reservar una conexión para la detección, independiente de los procesos
  que esperan bloqueos. Para R10, aplicar los cambios en el ciclo que
  detectó el incumplimiento, con concurrencia acotada. Si un identificador
  vuelve a aparecer mientras se procesa, pedir
  otra evaluación al terminar el trabajo en curso. Así, un segundo SLA
  detectado tras la lectura bloqueada no se pierde por descartar duplicados.
- Limitar cada intento de detección a 10 s de extremo a extremo, incluida
  la recepción de filas. Como presupuesto inicial, reservar hasta 1 s para
  adquirir conexión, 3 s para conectar y 5 s para ejecutar la consulta.
  Configurar estos límites solo en el verificador. Usar un plazo monotónico
  global y cancelar y descartar la conexión al agotarlo, incluso si se corta
  la comunicación con PostgreSQL. El límite del servidor por sí solo no cubre
  una lectura de red bloqueada.
- Si falla la selección, hacer hasta dos reintentos inmediatos. Limitar
  cada intento al tiempo restante del plazo original. Si se agota el plazo,
  registrar el exceso y continuar la recuperación con esperas de hasta 5 s.
  Dos consultas agotadas con la base disponible siguen sujetas a R1.
  Verificar en cuanto se recupere el acceso. Al reiniciar, reconstruir los
  pendientes desde la base, sin depender de la cola en memoria. Un reintento
  no reinicia el plazo de R1 ni el de R9.
- Medir la detección hasta recibir cada par de ticket y SLA incumplido, por separado
  de la confirmación. Comprobar que entre el corte de la consulta anterior
  y la recepción del resultado actual transcurran como máximo 60 s. En el
  primer ciclo (R9), contar desde la disponibilidad del verificador y de la base,
  incluido el tiempo hasta reconectar. Registrar excesos, conteos y fallos
  sin textos de tickets, credenciales ni parámetros de conexión.
- Para aceptar R1, medir desde cada incumplimiento sintético hasta que su
  indicador esté disponible. La detección de un SLA no acredita la del otro. Si falta alguno o tarda más de 60 s, la
  prueba falla aunque se haya registrado el exceso. Probar el registro de
  demoras por separado con un fallo inducido.

## Entrega a MDA-10

Verificar las dos marcas confirmadas desde otra conexión. Mantener sin
cambios el contrato HTTP de alta, detalle y listado. El nivel y la asignación
ya son observables según MDA-5. [MDA-10](../backlog.md#mda-10--consulta-y-filtrado-de-incumplimientos)
leerá las marcas persistidas sin duplicar el cálculo ni la migración.

## Validación

Usar las pruebas y la evidencia de [cada tarea](tasks.md). Ejecutar desde
la raíz con los datos sintéticos de la base aislada. Retirar el entorno
también ante un fallo.

```sh
docker compose config --quiet
docker compose --project-name mesa-ayuda-mda6 --profile test down
docker compose --project-name mesa-ayuda-mda6 --profile test build test
docker compose --project-name mesa-ayuda-mda6 --profile test run --rm test
docker compose --project-name mesa-ayuda-mda6 --profile test down
ruff check --target-version py312 app tests migrations
python3 scripts/check_mda1_traceability.py
python3 gates/trazabilidad.py
python3 evals/eval_spec.py
```
