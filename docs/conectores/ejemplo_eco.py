"""Conector de ejemplo: responde con lo que le escribes usando el programa `echo`.

Cópialo en la carpeta `connectors` de los datos de Loro y reinicia el servidor.
"""

from loro_api.adapters.cli import CliAgentAdapter, EngineManifest


class EcoAdapter(CliAgentAdapter):
    manifest = EngineManifest("eco", "Eco", default_bin="echo", summary="Repite tu mensaje. Sirve de plantilla.")

    def command(self, binary: str, prompt: str, model: str, mode: str) -> list[str]:
        return [binary, prompt.splitlines()[-1]]


ADAPTER = EcoAdapter
