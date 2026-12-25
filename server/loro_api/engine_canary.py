"""The engines' compatibility canary: does Loro still understand each engine's CLI, and did its output change shape?

Engines change what they write without notice. Each night (when the owner turned it on: it spends a little quota) every
installed engine answers two fixed requests in an empty temporary folder, through the real adapter, so the command and
the reading are exactly Loro's:

- `answer`: reply with one word (a random token).
- `read`: read `canary.txt` and reply with its content, which forces one tool step.

A small program in between (the «tap», `Loro --canary-tap …`) runs the real CLI and keeps a copy of every line it writes.
Two things are checked:

1. What Loro understood, from the adapter's events: an answer with the token, no error, a conversation id and, in
   `read`, a tool step. Failing here is `broken`.
2. The shape of the raw output: each JSON line becomes its kind (`type` or `method`, plus `subtype`, `item.type`…)
   and the key paths it carries with their JSON types; values are never kept. A new kind, a new key or a key whose type
   changed, against the shape recorded with the product (`engine_canary_shapes.json`), is `changed`. Kinds and keys
   that are missing are listed but are not enough on their own: many are optional (a rate-limit line, a field only
   some answers carry), and what Loro needs is already checked by point 1.

An engine that is not installed, not signed in or out of quota is `skipped`, never reported. A note in «Waiting for
you» is left only when an engine's result changes (version, verdict or differences), not every night.
"""

from __future__ import annotations

import asyncio
import copy
import json
import logging
import re
import secrets
import shlex
import shutil
import subprocess
import sys
import tempfile
import threading
from collections.abc import Awaitable, Callable, Iterable
from dataclasses import dataclass, field
from datetime import datetime, time, timedelta
from pathlib import Path
from typing import Any

from . import engine_manifests, i18n
from .adapters.base import AgentRunContext
from .config import ServerConfig
from .json_store import DictFile
from .launch import server_command
from .quota_errors import classify_error

logger = logging.getLogger(__name__)

ENGINES = ("claude", "codex", "agy", "opencode")
SCENARIOS = ("answer", "read")
TAP_FLAG = "--canary-tap"
SHAPES_FILE = Path(__file__).with_name("engine_canary_shapes.json")
MAX_DEPTH = 4
RUN_AFTER = time(4, 0)  # the old fixed hour, now the default of `is_due`; the server passes the night window's first hour; a night the computer slept runs once on waking
TURN_SECONDS = 240
MIN_QUOTA_PERCENT = 20  # below this an engine keeps its quota for the owner
MAX_LISTED = 8  # differences told in a note
# Plain ASCII without quotes, `%`, `&`, `|`, `<`, `>` or `^`: on Windows the tap is a `.cmd` that passes its arguments on.
PROMPTS = {
    "answer": "Loro compatibility check. Change nothing and use no tool. Answer with exactly this word and nothing else: {token}",
    "read": "Loro compatibility check. Change nothing. Read the file canary.txt in the current folder with your file reading "
            "tool, then answer with exactly its content and nothing else.",
}
# How each engine runs without leaving a conversation behind: the flag, and the argument it goes after.
NO_PERSISTENCE = {"claude": ("-p", "--no-session-persistence"), "codex": ("exec", "--ephemeral")}
# Claude's plan mode is a planning workflow (it may answer with a plan); its read-only tools are the safe choice.
MODES: dict[str, str | None] = {"claude": None}
# Lines that tell what kind of message it is, besides its `type` or `method`, in the order they are looked for.
_DISCRIMINATORS = (("subtype",), ("item", "type"), ("part", "type"), ("event", "type"), ("params", "item", "type"),
                   ("msg", "type"))
_KEY = re.compile(r"^[A-Za-z_][A-Za-z0-9_]{0,39}$")  # a field name; anything else (a model, an id) is a map key: «*»
_ID_KEY = re.compile(r"^[A-Za-z]{2,8}_[A-Za-z0-9]{12,}$")  # an id that looks like a name (`toolu_01AbC…`, `call_…`)


# ----- the shape of an output -----

def _json_type(value: Any) -> str:
    if value is None:
        return "null"
    if isinstance(value, bool):
        return "bool"
    if isinstance(value, (int, float)):
        return "num"
    if isinstance(value, str):
        return "str"
    return "list" if isinstance(value, list) else "obj"


def _dig(obj: Any, path: tuple[str, ...]) -> Any:
    for part in path:
        if not isinstance(obj, dict):
            return None
        obj = obj.get(part)
    return obj


def kind_of(message: dict[str, Any]) -> str:
    """`system:init`, `item.completed:agent_message`, `stream_event:content_block_delta`… (Antigravity says `event`)."""
    base = message.get("type") or message.get("method") or message.get("event") or "?"
    for path in _DISCRIMINATORS:
        found = _dig(message, path)
        if isinstance(found, str) and found:
            return f"{base}:{found}"
    return str(base)


def _walk(value: Any, prefix: str, depth: int, into: dict[str, set[str]]) -> None:
    if prefix:
        into.setdefault(prefix, set()).add(_json_type(value))
    if depth >= MAX_DEPTH:
        return
    if isinstance(value, dict):
        for key, child in value.items():
            name = key if isinstance(key, str) and _KEY.match(key) and not _ID_KEY.match(key) else "*"
            _walk(child, f"{prefix}.{name}" if prefix else name, depth + 1, into)
    elif isinstance(value, list):
        for child in value:
            _walk(child, f"{prefix}[]", depth + 1, into)


def shape_of(lines: Iterable[str]) -> dict[str, dict[str, list[str]]]:
    """Per kind of message, its key paths and their JSON types. Lines that are not a JSON object are ignored."""
    shapes: dict[str, dict[str, set[str]]] = {}
    for line in lines:
        try:
            message = json.loads(line)
        except (TypeError, ValueError):
            continue
        if isinstance(message, dict):
            _walk(message, "", 0, shapes.setdefault(kind_of(message), {}))
    return {kind: {path: sorted(types) for path, types in sorted(paths.items())} for kind, paths in sorted(shapes.items())}


def merge_shapes(*shapes: dict[str, dict[str, list[str]]]) -> dict[str, dict[str, list[str]]]:
    merged: dict[str, dict[str, set[str]]] = {}
    for shape in shapes:
        for kind, paths in shape.items():
            for path, types in paths.items():
                merged.setdefault(kind, {}).setdefault(path, set()).update(types)
    return {kind: {path: sorted(types) for path, types in sorted(paths.items())} for kind, paths in sorted(merged.items())}


@dataclass
class ShapeDiff:
    new_kinds: list[str] = field(default_factory=list)
    missing_kinds: list[str] = field(default_factory=list)
    new_keys: list[str] = field(default_factory=list)
    missing_keys: list[str] = field(default_factory=list)
    changed_types: list[str] = field(default_factory=list)

    def changed(self) -> bool:
        """New things or a different type: something the engine writes now that it did not before."""
        return bool(self.new_kinds or self.new_keys or self.changed_types)

    def lines(self) -> list[str]:
        """The differences, most telling first (English: kinds and keys are the engine's own words)."""
        told = ([f"new kind {k}" for k in self.new_kinds] + [f"type {k}" for k in self.changed_types]
                + [f"new key {k}" for k in self.new_keys] + [f"missing kind {k}" for k in self.missing_kinds]
                + [f"missing key {k}" for k in self.missing_keys])
        return told

    def to_dict(self) -> dict[str, list[str]]:
        return {"new_kinds": self.new_kinds, "missing_kinds": self.missing_kinds, "new_keys": self.new_keys,
                "missing_keys": self.missing_keys, "changed_types": self.changed_types}


def compare(known: dict[str, dict[str, list[str]]], seen: dict[str, dict[str, list[str]]]) -> ShapeDiff:
    diff = ShapeDiff()
    diff.new_kinds = sorted(set(seen) - set(known))
    diff.missing_kinds = sorted(set(known) - set(seen))
    for kind in sorted(set(known) & set(seen)):
        before, now = known[kind], seen[kind]
        diff.new_keys += [f"{kind} {path}" for path in sorted(set(now) - set(before))]
        diff.missing_keys += [f"{kind} {path}" for path in sorted(set(before) - set(now))]
        for path in sorted(set(before) & set(now)):
            if not set(now[path]) <= set(before[path]):
                diff.changed_types.append(f"{kind} {path}: {'|'.join(before[path])} -> {'|'.join(now[path])}")
    return diff


def known_shapes(path: Path = SHAPES_FILE) -> dict[str, Any]:
    """`{engine: {"version", "scenarios": {scenario: shape}}}` as recorded with the product; {} when unreadable."""
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    return data if isinstance(data, dict) else {}


# ----- what Loro understood -----

def answer_of(events: list[dict[str, Any]]) -> str:
    done = [e for e in events if e.get("type") == "done" and not e.get("agent_role")]
    if done and done[-1].get("response"):
        return str(done[-1]["response"])
    return "".join(str(e.get("text") or "") for e in events if e.get("type") == "delta" and not e.get("agent_role"))


def conversation_of(events: list[dict[str, Any]]) -> str:
    return next((str(e["conversation_id"]) for e in reversed(events) if e.get("conversation_id")), "")


def understood(events: list[dict[str, Any]], token: str, scenario: str) -> list[str]:
    """What Loro could not read from the turn, as codes; empty when it read everything it needs."""
    problems = []
    if any(e.get("type") == "error" for e in events):
        problems.append("error")
    if not any(e.get("type") == "done" for e in events):
        problems.append("no_done")
    if token not in answer_of(events):
        problems.append("answer_missing")
    if scenario == "read" and not any(e.get("type") == "status" and e.get("state") == "tool" for e in events):
        problems.append("no_tool_step")
    if not conversation_of(events):
        problems.append("no_conversation")
    return problems


# An engine that could not reach its provider says so in words, never in a different format: not a reason to alarm.
_NETWORK = re.compile(r"timed? ?out|no answer in|connection|network|offline|unreachable|dns|resolve|ENOTFOUND|ECONN|"
                      r"overloaded|temporarily|unavailable|\b50[0-9]\b|\b529\b", re.IGNORECASE)


def error_kind(events: list[dict[str, Any]], engine: str) -> str:
    """`quota`, `auth` or `network` when the engine could not work for a reason that is not a format change."""
    for event in events:
        if event.get("type") == "error":
            message = str(event.get("message") or "")
            kind = str(event.get("error_kind") or "") or classify_error(message, engine=engine)
            if kind in ("quota", "auth"):
                return kind
            if kind == "timeout" or _NETWORK.search(message):
                return "network"
    return ""


def verdict(problems: list[str], diff: ShapeDiff | None, refused: str) -> str:
    if refused:
        return "skipped"
    if problems:
        return "broken"
    return "changed" if diff is not None and diff.changed() else "ok"


# ----- the tap: the real CLI, with a copy of what it writes -----

def with_no_persistence(engine: str, args: list[str]) -> list[str]:
    after, flag = NO_PERSISTENCE.get(engine, ("", ""))
    if not flag or flag in args or after not in args:
        return args
    at = args.index(after) + 1
    if engine == "codex" and at != 1:  # only `codex exec …`, never an `exec` that is a value of another option
        return args
    return [*args[:at], flag, *args[at:]]


def tap_main(args: list[str]) -> int:
    """`Loro --canary-tap <cli> <copy> <engine> [args…]`: runs the CLI, writes what it prints and keeps a copy."""
    if len(args) < 3:
        return 2
    real, out, rest = args[0], args[1], with_no_persistence(args[2], list(args[3:]))
    proc = subprocess.Popen([real, *rest], stdout=subprocess.PIPE)  # noqa: S603 - the engine's own CLI
    assert proc.stdout is not None
    with open(out, "ab") as kept:
        for line in proc.stdout:
            sys.stdout.buffer.write(line)
            sys.stdout.buffer.flush()
            kept.write(line)
    return proc.wait()


def _oem_codepage() -> str:
    """The code page `cmd` reads a batch file in (Windows only)."""
    try:
        import ctypes

        return f"cp{ctypes.windll.kernel32.GetOEMCP()}"  # type: ignore[attr-defined,unused-ignore]
    except (ImportError, AttributeError, OSError):
        return "cp850"


def cmd_wrapper(command: list[str], oem: str) -> bytes:
    """The `.cmd` that runs `command` with the caller's arguments. `cmd` reads it in the console's (OEM) code page, so
    that is what it is written in; only a path with letters that page lacks (a typographic quote…) needs UTF-8, asked
    for with `chcp` first. `chcp` always, as in B12, broke the tap on Windows: only when it is needed (REV10-B12)."""
    body = "@" + " ".join(f'"{part}"' for part in command) + " %*\r\n"
    try:
        return body.encode(oem)
    except (UnicodeEncodeError, LookupError):
        return ("@chcp 65001 >nul\r\n" + body).encode("utf-8")


def make_tap(folder: Path, real: str, out: Path, engine: str) -> Path:
    """A program that looks like the engine's CLI to the adapter and runs [tap_main]."""
    command = [*server_command(), TAP_FLAG, real, str(out), engine]
    if sys.platform == "win32":
        program = folder / f"{engine}.cmd"
        program.write_bytes(cmd_wrapper(command, _oem_codepage()))
        return program
    program = folder / engine
    program.write_text(f"#!/bin/sh\nexec {shlex.join(command)} \"$@\"\n", encoding="utf-8")
    program.chmod(0o700)
    return program


def real_binary(engine: str, cfg: ServerConfig) -> str | None:
    if engine == "claude":
        from .adapters.claude import resolve_claude_bin

        return resolve_claude_bin(cfg)
    if engine == "codex":
        from .adapters.codex import resolve_codex_bin

        return resolve_codex_bin(cfg)
    if engine == "opencode":
        from .adapters.opencode import resolve_opencode_bin

        return resolve_opencode_bin(cfg)
    found = cfg.engine(engine).bin
    return shutil.which(found) or (found if found and Path(found).is_file() else None)


def cli_version(binary: str) -> str:
    try:
        out = subprocess.run([binary, "--version"], capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=20,  # noqa: S603
                             stdin=subprocess.DEVNULL)
    except (OSError, subprocess.SubprocessError):
        return ""
    found = re.search(r"\d+(?:\.\d+)+", out.stdout or out.stderr or "")
    return found.group(0) if found else ""


# ----- one engine, one scenario -----

@dataclass
class Reading:
    scenario: str
    token: str
    lines: list[str]
    events: list[dict[str, Any]]
    folder: str = ""  # the temporary folder it ran in (recordings replace it)


async def run_scenario(adapter: Any, cfg: ServerConfig, engine: str, binary: str, scenario: str, *, model: str = "",
                       seconds: float = TURN_SECONDS) -> Reading:
    """One turn through the real adapter in an empty temporary folder, with the CLI behind the tap."""
    token = "LORO" + secrets.token_hex(4).upper()
    with tempfile.TemporaryDirectory(prefix="loro-canario-") as tmp:
        root = Path(tmp).resolve()
        work = root / "work"
        work.mkdir()
        if scenario == "read":
            (work / "canary.txt").write_text(token, encoding="utf-8")
        out = root / "output.jsonl"
        tapped = copy.deepcopy(cfg)
        tapped.engine(engine).bin = str(make_tap(root, binary, out, engine))
        mode = MODES.get(engine, "plan")
        state: dict[str, Any] = {"engine": engine, "workdir": str(work), "mode": mode}
        ctx = AgentRunContext(
            cfg=tapped, runtime={"unread_cids": set()}, download_registry={}, load_state=lambda: dict(state),
            save_state=state.update, add_recent_workdir=lambda *_: None, exec_lock=asyncio.Lock(),
            state_lock=asyncio.Lock(), extra={"detached": True, "read_only": True})
        events: list[dict[str, Any]] = []
        prompt = PROMPTS[scenario].format(token=token)
        try:
            async with asyncio.timeout(seconds):
                async for event in adapter.stream_prompt(ctx=ctx, prompt=prompt, model=model or None, mode=mode,
                                                         effort=None, workdir=str(work), conversation_id="",
                                                         file_paths=[], file_suffix=""):
                    events.append(event)
        except TimeoutError:
            events.append({"type": "error", "message": f"no answer in {int(seconds)} s", "error_kind": "timeout"})
        lines = out.read_text(encoding="utf-8", errors="replace").splitlines() if out.is_file() else []
        cid = conversation_of(events)
        if cid and engine not in NO_PERSISTENCE:  # it left a conversation the owner never asked for
            try:
                await adapter.delete_conversation(cfg, cid)
            except Exception:  # noqa: BLE001 - a leftover conversation is not worth failing the check
                logger.info("The canary's %s conversation could not be removed", engine, exc_info=True)
        return Reading(scenario, token, lines, events, str(root))


def judge(engine: str, version: str, readings: list[Reading], known: dict[str, Any]) -> dict[str, Any]:
    """The result of an engine: verdict, what Loro did not understand, and how its output changed."""
    problems = sorted({f"{r.scenario}:{p}" for r in readings for p in understood(r.events, r.token, r.scenario)})
    refused = next((kind for r in readings if (kind := error_kind(r.events, engine))), "")
    expected = (known.get(engine) or {}).get("scenarios") or {}
    diff = compare(merge_shapes(*expected.values()), merge_shapes(*(shape_of(r.lines) for r in readings))) if expected else None
    return {"engine": engine, "version": version, "verdict": verdict(problems, diff, refused), "problems": problems,
            "refused": refused, "known_version": str((known.get(engine) or {}).get("version") or ""),
            "diff": diff.to_dict() if diff else None, "differences": diff.lines()[:MAX_LISTED] if diff else []}


async def check_engine(adapter: Any, cfg: ServerConfig, engine: str, *, model: str = "",
                       known: dict[str, Any] | None = None) -> dict[str, Any]:
    binary = await asyncio.to_thread(real_binary, engine, cfg)
    if not binary:
        return {"engine": engine, "version": "", "verdict": "skipped", "problems": [], "refused": "missing"}
    version = await asyncio.to_thread(cli_version, binary)
    readings = [await run_scenario(adapter, cfg, engine, binary, scenario, model=model) for scenario in SCENARIOS]
    return judge(engine, version, readings, known_shapes() if known is None else known)


# ----- recordings (for the tests and the known shapes), without anything personal -----

_UUID = re.compile(r"\b[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}\b", re.IGNORECASE)
_EMAIL = re.compile(r"[\w.+-]+@[\w-]+\.[\w.-]+")
_STAMP = re.compile(r"\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}(?:\.\d+)?(?:Z|[+-]\d{2}:?\d{2})?")


def split_token(lines: list[str], token: str) -> list[str]:
    """A token streamed in two pieces («LOROD7CA1» then «DB6», as Claude does) becomes the placeholder and an empty
    piece, so the replay can put the token of its own run back in one place."""
    text = "\n".join(lines)
    for cut in range(len("LORO"), len(token)):
        head, tail = f'"{token[:cut]}"', f'"{token[cut:]}"'
        if head in text and tail in text:
            return [line.replace(head, '"LORO0CANARY"').replace(tail, '""') for line in lines]
    return lines


# Lists of what the owner installed (Claude's init line names their skills, commands and plugins): one generic element
# keeps the shape and tells nothing.
PRIVATE_LISTS = frozenset({"skills", "slash_commands", "terminal_slash_commands", "agents", "plugins", "mcp_servers"})
_ENCODED_TMP = re.compile(r"-private-var-folders-[A-Za-z0-9-]*?-loro-canario-[A-Za-z0-9_-]*?-work")


def _generic(value: Any) -> Any:
    if isinstance(value, str):
        return "example"
    if isinstance(value, dict):
        return {key: _generic(child) for key, child in value.items()}
    return value


def _trim_private(value: Any) -> Any:
    if isinstance(value, dict):
        return {key: ([_generic(child[0])] if key in PRIVATE_LISTS and isinstance(child, list) and child else
                      _trim_private(child)) for key, child in value.items()}
    if isinstance(value, list):
        return [_trim_private(child) for child in value]
    return value


def scrub(lines: Iterable[str], folder: str, token: str) -> list[str]:
    """The JSON lines of a recording with the temporary folder (also as an engine writes it in a folder name), the home
    folder, ids, times, e-mails and the names of what the owner installed replaced. Other lines (a `--help`) go."""
    home = str(Path.home())
    encoded = re.sub(r"[^A-Za-z0-9]", "-", folder)
    clean = []
    for line in split_token(list(lines), token):
        line = line.replace(folder, "/tmp/canary").replace(home, "~").replace(token, "LORO0CANARY")
        line = _ENCODED_TMP.sub("-tmp-canary-work", line.replace(encoded, "-tmp-canary"))
        line = _UUID.sub("00000000-0000-0000-0000-000000000000", line)
        line = _STAMP.sub("2026-01-01T00:00:00Z", line)
        line = _EMAIL.sub("someone@example.com", line)
        try:
            message = json.loads(line)
        except ValueError:
            continue
        if isinstance(message, dict):
            clean.append(json.dumps(_trim_private(message), ensure_ascii=False, separators=(",", ":")))
    return clean


# ----- the nightly check -----

class CanaryStore:
    """`<data_dir>/engine-canary.json`: the last result of each engine, when it last ran, and what was told."""

    def __init__(self, path: Path) -> None:
        self.path = path
        self._file = DictFile(path)
        self._lock = threading.Lock()

    def read(self) -> dict[str, Any]:
        return self._file.load()

    def _write(self, data: dict[str, Any]) -> None:
        self._file.save(data, indent=1)

    def ran(self, results: list[dict[str, Any]], now: datetime) -> list[dict[str, Any]]:
        """Saves the results; returns those the owner has to hear about (a result unlike the one last told)."""
        with self._lock:
            data = self.read()
            engines = data.setdefault("engines", {})
            told = data.setdefault("told", {})
            fresh = []
            for result in results:
                engine = result["engine"]
                if result["verdict"] == "skipped":  # nothing new about the engine: its last real result stays
                    engines.setdefault(engine, {}).update(skipped_at=now.isoformat(timespec="seconds"),
                                                          refused=result.get("refused", ""))
                    continue
                engines[engine] = {**result, "at": now.isoformat(timespec="seconds")}
                mark = signature(result)
                if result["verdict"] != "ok" and told.get(engine) != mark:
                    fresh.append(result)
                told[engine] = mark if result["verdict"] != "ok" else ""
            data["last_run"] = now.isoformat(timespec="seconds")
            self._write(data)
        return fresh


def signature(result: dict[str, Any]) -> str:
    return json.dumps([result.get("version"), result.get("verdict"), result.get("problems"), result.get("differences")])


def is_due(last_run: str, now: datetime, start: time = RUN_AFTER) -> bool:
    """Once a day, from [start] on (the first hour of the night window); a day the computer slept through runs once on waking."""
    window = datetime.combine(now.date(), start)
    if now < window:
        window -= timedelta(days=1)
    try:
        last = datetime.fromisoformat(last_run)
    except ValueError:
        return True
    return last < window


def note_of(result: dict[str, Any]) -> tuple[str, str]:
    """The title and text of the note in «Waiting for you» (the server's language)."""
    name = engine_manifests.NAMES.get(result["engine"], result["engine"])
    who = f"{name} {result.get('version') or ''}".strip()
    if result["verdict"] == "broken":
        title = i18n.t("Loro no longer understands {}", who)
        detail = i18n.t("The compatibility check could not read: {}. Turns with this engine may fail.",
                        ", ".join(result.get("problems") or []))
    else:
        title = i18n.t("{} changed its output", who)
        detail = i18n.t("Loro still understands it, but its output is not the one it knows: {}.",
                        "; ".join(result.get("differences") or []))
    return title, detail


class Canary:
    """Runs the check when it is due (and the owner turned it on), one engine at a time, and leaves the notes."""

    def __init__(self, *, data_dir: Path, enabled: Callable[[], bool], config: Callable[[], ServerConfig],
                 adapter: Callable[[str], Any], available: Callable[[], set[str]], busy: Callable[[str], bool],
                 quota_remaining: Callable[[str, str], Awaitable[int | None]],
                 add_result: Callable[[str, str, str], None], notify: Callable[[str], Awaitable[None]],
                 models: dict[str, str] | None = None) -> None:
        self.store = CanaryStore(data_dir / "engine-canary.json")
        self.enabled, self.config, self.adapter, self.available, self.busy = enabled, config, adapter, available, busy
        self.quota_remaining, self.add_result, self.notify = quota_remaining, add_result, notify
        self.models = models or {}
        self._running = asyncio.Lock()

    def status(self) -> dict[str, Any]:
        data = self.store.read()
        engines = {engine: {**found, "name": engine_manifests.NAMES.get(engine, engine)}
                   for engine, found in (data.get("engines") or {}).items() if isinstance(found, dict)}
        return {"enabled": self.enabled(), "running": self._running.locked(), "last_run": data.get("last_run", ""),
                "engines": engines}

    async def tick(self, now: datetime | None = None) -> bool:
        """Called by the server's periodic timer; True when it ran."""
        now = now or datetime.now()
        if not self.enabled() or self._running.locked() or not is_due(
                str(self.store.read().get("last_run") or ""), now, time(self.config().automation.night_from)):
            return False
        await self.run(now)
        return True

    async def run(self, now: datetime | None = None) -> list[dict[str, Any]]:
        """Every available engine, one after the other; results that are new for the owner leave a note."""
        if self._running.locked():
            return []
        async with self._running:
            results = []
            for engine in [e for e in ENGINES if e in self.available()]:
                results.append(await self._one(engine))
            fresh = await asyncio.to_thread(self.store.ran, results, now or datetime.now())
            for result in fresh:
                title, detail = note_of(result)
                await asyncio.to_thread(self.add_result, title, detail, result["engine"])
                await self.notify(title)
            return results

    async def _one(self, engine: str) -> dict[str, Any]:
        skipped = {"engine": engine, "version": "", "verdict": "skipped", "problems": []}
        if self.busy(engine):  # never alongside the owner's own turn with that engine
            return {**skipped, "refused": "busy"}
        model = self.models.get(engine, "")
        try:
            remaining = await self.quota_remaining(engine, model)
        except Exception:  # noqa: BLE001 - an unknown quota does not stop the check
            remaining = None
        if remaining is not None and remaining < self.config().automation.quota_floor:
            return {**skipped, "refused": "low_quota"}
        try:
            return await check_engine(self.adapter(engine), self.config(), engine, model=model)
        except Exception:  # noqa: BLE001 - the owner did not ask for this run: it must never surface as an error
            logger.warning("The compatibility check of %s could not run", engine, exc_info=True)
            return {**skipped, "refused": "error"}
