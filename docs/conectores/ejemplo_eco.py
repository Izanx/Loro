"""Example connector: answers with what you write, using the `echo` program.

Copy it to the `connectors` folder of Loro's data and restart the server.
"""

from loro_api.adapters.cli import CliAgentAdapter, EngineManifest


class EcoAdapter(CliAgentAdapter):
    manifest = EngineManifest("eco", "Eco", default_bin="echo", summary="Repeats your message. A template to start from.")

    def command(self, binary: str, prompt: str, model: str, mode: str) -> list[str]:
        return [binary, prompt.splitlines()[-1]]


ADAPTER = EcoAdapter
