"""Conector de ejemplo para un agente que habla ACP (Agent Client Protocol).

Cambia el identificador, el nombre, el programa y los argumentos por los de tu agente.
"""

from loro_api.adapters.acp import AcpAgentAdapter, EngineManifest


class MiAgenteAcp(AcpAgentAdapter):
    # "ask" primero: cada acción delicada te pide permiso. "auto" las permite todas.
    manifest = EngineManifest("mi-agente", "Mi agente ACP", default_bin="mi-agente", permissions=("ask", "auto"))

    def command(self, binary: str, prompt: str, model: str, mode: str) -> list[str]:
        return [binary, "--acp"]


ADAPTER = MiAgenteAcp
