"""Example connector for an agent that speaks ACP (Agent Client Protocol).

Change the identifier, the name, the program and the arguments to those of your agent.
"""

from loro_api.adapters.acp import AcpAgentAdapter, EngineManifest


class MyAcpAgent(AcpAgentAdapter):
    # "ask" first: every sensitive action asks you for permission. "auto" allows them all.
    manifest = EngineManifest("my-agent", "My ACP agent", default_bin="my-agent", permissions=("ask", "auto"))

    def command(self, binary: str, prompt: str, model: str, mode: str) -> list[str]:
        return [binary, "--acp"]


ADAPTER = MyAcpAgent
