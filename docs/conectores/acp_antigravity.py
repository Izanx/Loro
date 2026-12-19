"""Antigravity through ACP. Useful to try the protocol with an agent you already have installed."""

from loro_api.adapters.acp import AcpAgentAdapter, EngineManifest


class Connector(AcpAgentAdapter):
    manifest = EngineManifest("agy-acp", "Antigravity (ACP)", default_bin="/Applications/Gemini.app/Contents/Helpers/agy", permissions=("ask", "auto"))

    def command(self, binary: str, prompt: str, model: str, mode: str) -> list[str]:
        return [binary, "acp"]


ADAPTER = Connector
