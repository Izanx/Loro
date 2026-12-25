**English** | [Español](README.es.md)

# Your own connectors

A connector adds an agent to Loro with a single `.py` file, without rebuilding anything.

1. Copy [`ejemplo_eco.py`](ejemplo_eco.py) (the echo example) and change the identifier, the name, the program and `command()`.
2. Save it in the `connectors` folder of Loro's data: `~/Library/Application Support/Loro/connectors/` on macOS, `~/.config/loro/connectors/` on Linux, `%APPDATA%\Loro\connectors\` on Windows.
3. Restart the server. The engine shows up next to the others.

## Agents that speak ACP

If your agent speaks [ACP](https://agentclientprotocol.com), use [`ejemplo_acp.py`](ejemplo_acp.py). It shows the answer, the tools and the plan, asks for permission with the same buttons as the other engines and keeps the conversation: it resumes the agent's session and, if it cannot, hands it what was said. Loro does not lend it its files, terminal or MCP tools.

Tested on 2026-12-08 with real agents:

- [`acp_antigravity.py`](acp_antigravity.py): Antigravity (`agy acp`).
- [`acp_opencode.py`](acp_opencode.py): OpenCode 1.19 (`opencode acp`). By default it asks nothing; this connector tells it to ask before editing, running or browsing.

**Permissions depend on the agent:** Loro only decides on what the agent asks it. Before trusting a new one, ask it to create a file and deny it.

**Without writing a connector:** Settings → Engines → «More engines (ACP)», on the web and Android, lists the agents of the [official ACP registry](https://agentclientprotocol.com) whose program runs on its own (Gemini CLI, Qwen Code, GitHub Copilot CLI, Kiro, goose, Cursor, Cline, Kilo, Auggie, Mistral Vibe, Devin, Qoder, Kimi). Loro does not install them: install the one you want following its page and press «Add»; it shows up with the other engines. The list comes with Loro and was taken from the registry on the date it shows; Loro never runs a command sent to it. Those agents are not tested here one by one. Codex and Claude Code need a separate adapter.

**Local models:** to work without quota with Ollama, LM Studio or llama.cpp, set them up as a provider of OpenCode (`~/.config/opencode/opencode.json`, with a `baseURL` on this computer). Their models show in OpenCode's picker with the «Local» badge, and Loro does not count quota for them.

## What it does and does not do

- The basic connector (`ejemplo_eco.py`) runs the program once per message and shows what it prints. It includes stop, a time limit and project secrets, but it does not keep conversations or ask for permissions.
- An ACP connector offers the models its agent tells, with their names; the basic one, none. Neither offers quotas.
- The connector runs inside the server with your permissions: copy only code you understand. It is not loaded if other users can write to it.
- If it fails to load, a notice appears in the logs and the server goes on.
