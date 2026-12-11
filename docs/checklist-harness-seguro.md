# Checklist de harness seguro

Los controles que el harness del grupo hace cumplir, y dónde está cada uno. Es la plantilla del
enunciado del TFI (§3.2): la completa el grupo, y puede sumar filas.

La columna **Dónde está** apunta a algo concreto del repo: un archivo, un hook, un paso del pipeline,
una configuración del fork. Si un control solo está escrito en el `AGENTS.md`, es una instrucción:
decirlo así en «Cómo lo resolvemos».

| Control | Cómo lo resolvemos | Dónde está |
|---|---|---|
| Contexto que ve el agente | | |
| Secretos fuera del repo | | |
| Datos personales y redacción | | |
| Aislamiento de repositorio y entorno | | |
| Niveles de permiso del agente | | |
| Revisión humana antes del merge | | |
| Hooks y gates en CI | | |
| Eval de la calidad del trabajo del agente | | |

La lente de la ISO/IEC 42001 ayuda a ordenar los controles. El checklist es de buenas prácticas:
queda fuera la política de IA o la auditoría.
