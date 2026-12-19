"""Example connector: answers with what you write, using Python itself (so it works on macOS, Linux and Windows).

Copy it to the `connectors` folder of Loro's data and restart the server.
"""

import sys

from loro_api.adapters.cli import CliAgentAdapter, EngineManifest


class EcoAdapter(CliAgentAdapter):
    manifest = EngineManifest("eco", "Eco", default_bin=sys.executable, summary="Repeats your message. A template to start from.")

    def command(self, binary: str, prompt: str, model: str, mode: str) -> list[str]:
        return [binary, "-c", "import sys; print(sys.argv[1])", prompt.splitlines()[-1]]


ADAPTER = EcoAdapter
