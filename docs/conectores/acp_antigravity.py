"""Antigravity (ACP) a través de ACP. Sirve para probar el protocolo con un agente que ya tienes instalado."""

from loro_api.adapters.acp import AcpAgentAdapter, EngineManifest


class Conector(AcpAgentAdapter):
    manifest = EngineManifest("agy-acp", "Antigravity (ACP)", default_bin="/Applications/Gemini.app/Contents/Helpers/agy", permissions=("ask", "auto"))

    def command(self, binary: str, prompt: str, model: str, mode: str) -> list[str]:
        return [binary, "acp"]


ADAPTER = Conector
