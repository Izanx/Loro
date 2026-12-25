"""Models that run on this computer, reached through OpenCode (Ollama, LM Studio, llama.cpp…) (block 12).

Loro does not run models itself: whoever wants local models sets them up in OpenCode and Loro uses them as one more
engine. It recognises them to say so («Local» on the model) and to expect no quota from them. A model is local when
its provider (the part before the first «/» of its id) is a known local one, or when OpenCode's configuration points
that provider at this computer (`options.baseURL` on localhost).
"""

from __future__ import annotations

import json
import os
import re
from pathlib import Path
from typing import Any
from urllib.parse import urlparse

KNOWN_LOCAL = frozenset({"ollama", "lmstudio", "lm-studio", "llama.cpp", "llamacpp", "llama-cpp", "local", "localai",
                         "vllm", "jan", "mlx", "osaurus"})
_LOCAL_HOSTS = frozenset({"localhost", "127.0.0.1", "::1", "0.0.0.0", "host.docker.internal"})
_COMMENTS = re.compile(r'("(?:\\.|[^"\\])*")|//[^\n]*|/\*.*?\*/', re.DOTALL)
_TRAILING_COMMA = re.compile(r'("(?:\\.|[^"\\])*")|,(\s*[}\]])')


def parse_jsonc(text: str) -> Any:
    """JSON with comments and trailing commas, as OpenCode writes it. Strings are kept as they are."""
    text = _COMMENTS.sub(lambda m: m.group(1) or "", text)
    text = _TRAILING_COMMA.sub(lambda m: m.group(1) or m.group(2), text)
    return json.loads(text)


def config_files(project: str | Path | None = None) -> list[Path]:
    """OpenCode's global configuration, the one named by OPENCODE_CONFIG and the project's own."""
    home = Path(os.environ.get("XDG_CONFIG_HOME") or Path.home() / ".config") / "opencode"
    found = [home / "opencode.json", home / "opencode.jsonc"]
    if os.environ.get("OPENCODE_CONFIG"):
        found.append(Path(os.environ["OPENCODE_CONFIG"]).expanduser())
    if project:
        found += [Path(project) / "opencode.json", Path(project) / "opencode.jsonc"]
    return found


def _is_local_url(url: str) -> bool:
    host = (urlparse(url).hostname or "").lower()
    return host in _LOCAL_HOSTS or host.startswith("127.") or host.endswith(".local")


def configured_local(files: list[Path]) -> set[str]:
    """The providers that OpenCode's configuration points at this computer. A file that cannot be read says nothing."""
    local: set[str] = set()
    for path in files:
        try:
            data = parse_jsonc(path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            continue
        providers = data.get("provider") if isinstance(data, dict) else None
        if not isinstance(providers, dict):
            continue
        for name, entry in providers.items():
            options = entry.get("options") if isinstance(entry, dict) else None
            url = (options.get("baseURL") or options.get("baseUrl")) if isinstance(options, dict) else None
            if isinstance(url, str) and _is_local_url(url):
                local.add(str(name).lower())
    return local


# Providers seen pointing at this computer in any project opened since the server started: a project's own
# `opencode.json` may add one, and the quota checks (which do not know the project) must still treat it as local.
_seen_local: set[str] = set()


def local_providers(project: str | Path | None = None) -> set[str]:
    """The providers that run on this computer for that project (global configuration and its own), remembered."""
    found = configured_local(config_files(project))
    _seen_local.update(found)
    return found | _seen_local


def provider_of(model_id: str) -> str:
    return model_id.split("/", 1)[0].lower() if "/" in model_id else ""


def is_local(model_id: str, configured: set[str] | None = None) -> bool:
    provider = provider_of(model_id)
    return bool(provider) and (provider in KNOWN_LOCAL or provider in (configured or set()))


def mark(models: list[dict[str, Any]], configured: set[str]) -> list[dict[str, Any]]:
    """The same list, with `local: true` on the models that run on this computer."""
    return [{**item, "local": True} if is_local(str(item.get("id") or ""), configured) else item for item in models]
