# Las historias por MCP (GitHub Issues hace de Jira)

En el repo de la cursada, las historias `MDA-1` a `MDA-7` están cargadas como issues. Con el MCP de
GitHub, el agente las lee de ahí en lugar de una copia en el README. En el trabajo real el mismo
patrón apunta a Jira (MCP de Atlassian) o a Figma (MCP de Figma).

## Qué se expone y qué no

- **Solo lectura y solo issues.** La URL `.../mcp/x/issues/readonly` limita el servidor al conjunto
  de herramientas de issues y sin escritura: el agente puede leer historias, no crearlas ni
  cerrarlas.
- Usá un token de solo lectura para los repositorios necesarios. Guardalo fuera del repo en la variable de entorno `GITHUB_ISSUES_TOKEN`.

## Configuración de Codex

En `~/.codex/config.toml`:

```toml
[mcp_servers.github-issues]
url = "https://api.githubcopilot.com/mcp/x/issues/readonly"
bearer_token_env_var = "GITHUB_ISSUES_TOKEN"
```

Verificá la configuración con `codex mcp list`.
