[English](README.md) | **Español**

# Conectores propios

Un conector añade un agente a Loro con un solo archivo `.py`, sin recompilar nada.

1. Copia [`ejemplo_eco.py`](ejemplo_eco.py) y cambia el identificador, el nombre, el programa y `command()`.
2. Guárdalo en la carpeta `connectors` de los datos de Loro (en macOS, `~/Library/Application Support/Loro/connectors/`).
3. Reinicia el servidor. El motor aparece junto a los demás.

## Agentes con ACP

Si tu agente habla [ACP](https://agentclientprotocol.com), usa [`ejemplo_acp.py`](ejemplo_acp.py). Muestra la respuesta, las herramientas y el plan, pide permiso con los mismos botones que los demás motores y mantiene la conversación: retoma la sesión del agente y, si no puede, le pasa lo hablado. Loro no le presta sus archivos, terminal ni herramientas MCP.

Probados el 2026-12-08 con agentes reales:

- [`acp_antigravity.py`](acp_antigravity.py): Antigravity (`agy acp`).
- [`acp_opencode.py`](acp_opencode.py): OpenCode 1.19 (`opencode acp`). Por defecto no pregunta nada; este conector le pide que pregunte antes de editar, ejecutar o navegar.

**Los permisos dependen del agente:** Loro solo decide sobre lo que el agente le consulta. Antes de fiarte de uno nuevo, pídele crear un archivo y deniégalo.

Según su documentación también admiten ACP, sin probar aquí: Gemini CLI (`gemini --acp`) y Kimi CLI (`kimi acp`). Codex y Claude Code necesitan un adaptador aparte.

## Qué hace y qué no

- El conector básico (`ejemplo_eco.py`) ejecuta el programa una vez por mensaje y muestra lo que imprime. Incluye detener, tiempo máximo y secretos del proyecto, pero no guarda conversaciones ni pide permisos.
- Ninguno ofrece modelos ni cuotas.
- El conector corre dentro del servidor con tus permisos: copia solo código que entiendas. No se carga si otros usuarios pueden escribirlo.
- Si falla al cargar, aparece un aviso en los registros y el servidor sigue.
