"""Records what each installed engine writes for the compatibility canary's fixed requests (spends a little quota).

Run it from `server/` when an engine's CLI changes version and Loro has been checked against it:

    ~/.cache/loro-build-venv/bin/python ../scripts/record_canary.py [engine ...]

It writes, for each engine that answered well (Loro understood both requests):
- `server/loro_api/engine_canary_shapes.json`: the shape of its output and the version it was recorded with;
- `server/tests/canary/<engine>-<scenario>.jsonl`: the output itself, without the temporary folder, the home folder,
  ids, times or e-mails, which the tests replay through the adapter.

An engine whose answer Loro did not understand is not recorded: the problems are printed and nothing changes for it.
"""

from __future__ import annotations

import asyncio
import json
import sys
import tempfile
from pathlib import Path

SERVER = Path(__file__).resolve().parent.parent / "server"
sys.path.insert(0, str(SERVER))

from loro_api import engine_canary as canary  # noqa: E402
from loro_api.adapters.registry import create_registry  # noqa: E402
from loro_api.config import ConfigManager  # noqa: E402
from loro_api.day_after import CHEAP_MODELS  # noqa: E402


async def record(engines: list[str]) -> int:
    # A data folder of its own: the real server's settings and data are never read or written. Each CLI is found where
    # it is usually installed, as a new installation would.
    data = Path(tempfile.mkdtemp(prefix="loro-grabar-canario-"))
    cfg = ConfigManager(data).config
    adapters = create_registry(data)
    shapes = canary.known_shapes()
    folder = SERVER / "tests" / "canary"
    folder.mkdir(exist_ok=True)
    failed = 0
    for engine in engines:
        binary = canary.real_binary(engine, cfg)
        if not binary:
            print(f"{engine}: not installed")
            continue
        version = canary.cli_version(binary)
        adapter = adapters.get_adapter(engine)
        readings = [await canary.run_scenario(adapter, cfg, engine, binary, scenario, model=CHEAP_MODELS.get(engine, ""))
                    for scenario in canary.SCENARIOS]
        problems = {r.scenario: canary.understood(r.events, r.token, r.scenario) for r in readings}
        if any(problems.values()):
            failed += 1
            print(f"{engine} {version}: NOT recorded, Loro did not understand it: {problems}")
            continue
        scenarios = {}
        for reading in readings:
            clean = canary.scrub(reading.lines, reading.folder, reading.token)
            (folder / f"{engine}-{reading.scenario}.jsonl").write_text("\n".join(clean) + "\n", encoding="utf-8")
            scenarios[reading.scenario] = canary.shape_of(clean)  # the shape the replay sees, from the clean lines
        shapes[engine] = {"version": version, "scenarios": scenarios}
        print(f"{engine} {version}: recorded")
    canary.SHAPES_FILE.write_text(json.dumps(shapes, indent=1, sort_keys=True) + "\n", encoding="utf-8")
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(asyncio.run(record(sys.argv[1:] or list(canary.ENGINES))))
