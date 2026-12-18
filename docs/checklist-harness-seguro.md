# Checklist de harness seguro

Controles e instrucciones del grupo para el apartado §3.2 del TFI.

| Control | Cómo lo resolvemos | Dónde está |
|---|---|---|
| Contexto que ve el agente | El archivo de exclusiones limita qué archivos aparecen en el contexto. El hook de lectura deniega rutas sensibles en los eventos que recibe. | [Exclusiones](../.cursorignore), [hook de lectura](../.cursor/hooks/contexto.py) |
| Secretos fuera del repo | El entorno aporta los secretos de ejecución y Git ignora `.env`. Gitleaks escanea en CI el historial alcanzable desde el commit evaluado y redacta los hallazgos. | [Configuración local](../README.md#desarrollo-local), [exclusiones de Git](../.gitignore), [CI](../.github/workflows/gates.yml) |
| Datos personales y redacción | La constitución exige datos sintéticos. Las pruebas de confidencialidad comprueban que los errores y los logs omitan credenciales y datos privados. | [Seguridad y datos](../constitution.md#seguridad-y-datos), [pruebas](../tests/test_confidentiality.py) |
| Aislamiento de repositorio y entorno | El equipo trabaja en ramas de tarea y de fase del fork. Compose ejecuta las pruebas con un servicio PostgreSQL separado, de almacenamiento temporal. CI obtiene el código con permisos de lectura y sin persistir sus credenciales. | [Forma de trabajo](../constitution.md#forma-de-trabajo), [Compose](../compose.yaml), [CI](../.github/workflows/gates.yml) |
| Niveles de permiso del agente | El hook de terminal aplica `allow`, `ask` o `deny`. El hook de migraciones protege las rutas integradas que informan los eventos de escritura y eliminación. | [Configuración de hooks](../.cursor/hooks.json), [hook de terminal](../.cursor/hooks/comandos.py), [alcance de migraciones](hook-migraciones-inmutables.md) |
| Revisión humana antes del merge | La constitución exige CI aprobada y revisión de otro integrante. El revisor comprueba que las pruebas cubren los criterios y que el cambio respeta el alcance. | [Forma de trabajo](../constitution.md#forma-de-trabajo), [PR #23 del fork](https://github.com/jcarrasco-ultraip/harness-engineering-danaide-grupo-09/pull/23) |
| Hooks y gates en CI | Los hooks actúan en el cliente. CI ejecuta sus regresiones y comprueba el cierre de fases, la trazabilidad, la evaluación de specs, los secretos, el lint y la suite de MDA-1 sobre PostgreSQL aislado. | [Pruebas de hooks](../.cursor/hooks/tests), [workflow de gates](../.github/workflows/gates.yml) |
| Eval de la calidad del trabajo del agente | La rúbrica puntúa los specs con un umbral de 70/100. Revisa IDs, forma EARS, cantidad de criterios, secciones y menciones de stack. La revisión humana comprueba el contenido de los criterios. | [Rúbrica](../evals/eval_spec.py), [pruebas de la eval](../evals/tests/test_eval_spec.py) |

La lente de la ISO/IEC 42001 ayuda a ordenar los controles. El checklist es de buenas prácticas:
queda fuera la política de IA o la auditoría.
