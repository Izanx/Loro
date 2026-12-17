"""OpenCode (ACP) a través de ACP. Sirve para probar el protocolo con un agente que ya tienes instalado."""

import json

from loro_api.adapters.acp import AcpAgentAdapter, EngineManifest


class Conector(AcpAgentAdapter):
    manifest = EngineManifest("opencode-acp", "OpenCode (ACP)", default_bin="~/.opencode/bin/opencode", permissions=("ask", "auto"))

    def command(self, binary: str, prompt: str, model: str, mode: str) -> list[str]:
        return [binary, "acp"]

    def extra_environment(self, ask: bool) -> dict[str, str]:
        # OpenCode no pregunta nada por defecto: hay que pedírselo.
        if not ask:
            return {}
        rules = {"permission": {"edit": "ask", "bash": "ask", "webfetch": "ask"}}
        return {"OPENCODE_CONFIG_CONTENT": json.dumps(rules)}


ADAPTER = Conector
