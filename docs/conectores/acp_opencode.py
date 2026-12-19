"""OpenCode through ACP. Useful to try the protocol with an agent you already have installed."""

import json

from loro_api.adapters.acp import AcpAgentAdapter, EngineManifest


class Connector(AcpAgentAdapter):
    manifest = EngineManifest("opencode-acp", "OpenCode (ACP)", default_bin="~/.opencode/bin/opencode", permissions=("ask", "auto"))

    def command(self, binary: str, prompt: str, model: str, mode: str) -> list[str]:
        return [binary, "acp"]

    def extra_environment(self, ask: bool) -> dict[str, str]:
        # OpenCode asks nothing by default: it has to be told to.
        if not ask:
            return {}
        rules = {"permission": {"edit": "ask", "bash": "ask", "webfetch": "ask"}}
        return {"OPENCODE_CONFIG_CONTENT": json.dumps(rules)}


ADAPTER = Connector
