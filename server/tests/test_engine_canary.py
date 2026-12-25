"""The engines' compatibility canary: the shape of an output, what Loro understood, the tap, and the nightly notes."""

from __future__ import annotations

import json
import tempfile
import textwrap
import unittest
from datetime import datetime, time
from pathlib import Path
from typing import Any
from unittest import mock

from fakes import python_program

from loro_api import engine_canary as canary
from loro_api import i18n
from loro_api.adapters.claude import ClaudeAdapter
from loro_api.config import AutomationSettings, ConfigManager

# A stand-in for `claude -p --output-format stream-json`: it answers the token of the prompt, or reads canary.txt with
# its Read tool first. KEY renames the closing line, as a new version of the CLI might.
FAKE_CLAUDE = textwrap.dedent('''
    import json, os, re, sys
    def send(m): print(json.dumps(m), flush=True)
    open(ARGV, "w").write(json.dumps(sys.argv[1:]))
    prompt = sys.stdin.read()
    sid = "11111111-2222-3333-4444-555555555555"
    send({"type": "system", "subtype": "init", "session_id": sid, "model": "claude-haiku", "cwd": os.getcwd()})
    token = (re.findall(r"LORO[0-9A-F]{8}", prompt) or [""])[0]
    if "canary.txt" in prompt:
        path = os.path.join(os.getcwd(), "canary.txt")
        send({"type": "assistant", "session_id": sid, "message": {"id": "m0", "role": "assistant", "content": [
            {"type": "tool_use", "id": "t1", "name": "Read", "input": {"file_path": path}}]}})
        token = open(path).read().strip()
        send({"type": "user", "session_id": sid, "message": {"role": "user", "content": [
            {"type": "tool_result", "tool_use_id": "t1", "content": token}]}})
    send({"type": "stream_event", "session_id": sid, "event": {"type": "content_block_delta", "index": 0,
          "delta": {"type": "text_delta", "text": token}}})
    send({"type": "assistant", "session_id": sid, "message": {"id": "m1", "role": "assistant",
          "content": [{"type": "text", "text": token}]}})
    send({"type": KEY, "subtype": "success", "is_error": False, "result": token, "session_id": sid,
          "usage": {"input_tokens": 3, "output_tokens": 1}})
''')


def fake_claude(folder: Path, key: str = "result") -> Path:
    script = FAKE_CLAUDE.replace("ARGV", repr(str(folder / "argv.json"))).replace("KEY", repr(key))
    return python_program(folder, "claude", script)


class CmdWrapperTest(unittest.TestCase):
    def test_a_plain_path_is_written_in_the_console_code_page_without_chcp(self) -> None:
        data = canary.cmd_wrapper(["C:\\Users\\José\\loro.exe", "--tap"], "cp850")
        self.assertNotIn(b"chcp", data)
        self.assertIn("José".encode("cp850"), data)

    def test_a_path_that_page_lacks_asks_for_utf8_first(self) -> None:
        data = canary.cmd_wrapper(["C:\\Users\\O\u2019Neil\\loro.exe"], "cp850")
        self.assertTrue(data.startswith(b"@chcp 65001 >nul\r\n@"))
        self.assertIn("O\u2019Neil".encode(), data)


class ShapeTest(unittest.TestCase):
    def test_kinds_paths_and_types_without_values(self) -> None:
        lines = [json.dumps({"type": "system", "subtype": "init", "session_id": "x", "tools": ["Read"]}),
                 json.dumps({"type": "item.completed", "item": {"type": "agent_message", "text": "hola"}}),
                 json.dumps({"type": "result", "modelUsage": {"claude-haiku-4-5": {"inputTokens": 3}}, "cost": 0.1}),
                 "not json", json.dumps([1, 2])]
        shape = canary.shape_of(lines)
        self.assertEqual(sorted(shape), ["item.completed:agent_message", "result", "system:init"])
        self.assertEqual(shape["system:init"]["tools[]"], ["str"])
        self.assertEqual(shape["result"]["modelUsage.*.inputTokens"], ["num"])  # a model name is a map key, not a field
        self.assertNotIn("hola", json.dumps(shape))

    def test_a_tool_call_id_used_as_a_key_is_a_map_key_so_every_night_looks_the_same(self) -> None:
        def shape(call: str) -> dict[str, dict[str, list[str]]]:
            return canary.shape_of([json.dumps({"type": "assistant", "wire_tool_inputs": {call: {"file_path": "a"}}})])
        first, second = shape("toolu_014X2nrpHWqftXqYzvJTurbe"), shape("call_9fKq2LmZp0aBcDeF")
        self.assertIn("wire_tool_inputs.*.file_path", first["assistant"])
        self.assertFalse(canary.compare(first, second).changed())
        self.assertIn("input_tokens", canary.shape_of([json.dumps({"type": "r", "input_tokens": 1})])["r"])

    def test_new_things_change_it_and_other_values_do_not(self) -> None:
        known = canary.shape_of([json.dumps({"type": "result", "result": "a", "usage": {"input_tokens": 1}})])
        same = canary.shape_of([json.dumps({"type": "result", "result": "other words", "usage": {"input_tokens": 99}})])
        self.assertFalse(canary.compare(known, same).changed())
        renamed = canary.shape_of([json.dumps({"type": "result", "final": "a", "usage": {"input_tokens": 1}})])
        diff = canary.compare(known, renamed)
        self.assertTrue(diff.changed())
        self.assertEqual((diff.new_keys, diff.missing_keys), (["result final"], ["result result"]))
        retyped = canary.compare(known, canary.shape_of([json.dumps({"type": "result", "result": ["a"], "usage": {}})]))
        self.assertEqual(retyped.changed_types, ["result result: str -> list"])
        fewer = canary.compare(known, canary.shape_of([json.dumps({"type": "result", "result": "a"})]))
        self.assertFalse(fewer.changed())  # an optional key that did not come is listed, not reported
        self.assertEqual(fewer.missing_keys, ["result usage", "result usage.input_tokens"])


class VerdictTest(unittest.TestCase):
    def test_what_loro_understood(self) -> None:
        good = [{"type": "init", "conversation_id": "c1"}, {"type": "status", "state": "tool"},
                {"type": "done", "response": "LORO1234ABCD"}]
        self.assertEqual(canary.understood(good, "LORO1234ABCD", "read"), [])
        self.assertEqual(canary.understood(good[:1] + good[2:], "LORO1234ABCD", "read"), ["no_tool_step"])
        self.assertEqual(canary.understood([{"type": "done", "response": "hi"}], "LORO1234ABCD", "answer"),
                         ["answer_missing", "no_conversation"])
        self.assertEqual(canary.verdict(["answer_missing"], None, ""), "broken")
        self.assertEqual(canary.verdict([], None, ""), "ok")

    def test_out_of_quota_or_signed_out_is_skipped_not_broken(self) -> None:
        events = [{"type": "error", "message": "You've hit your usage limit. Resets 7pm."}]
        self.assertEqual(canary.error_kind(events, "claude"), "quota")
        self.assertEqual(canary.verdict(["error", "no_done"], None, "quota"), "skipped")

    def test_no_internet_is_not_a_changed_format(self) -> None:
        for message in ("no answer in 240 s", "Connection reset by peer", "getaddrinfo ENOTFOUND api.example.com",
                        "API Error: 529 overloaded"):
            self.assertEqual(canary.error_kind([{"type": "error", "message": message}], "claude"), "network", message)
        self.assertEqual(canary.error_kind([{"type": "error", "message": "x", "error_kind": "timeout"}], "codex"), "network")
        self.assertEqual(canary.error_kind([{"type": "error", "message": "Claude did not send a result"}], "claude"), "")

    def test_the_cli_runs_without_leaving_a_conversation_when_it_can(self) -> None:
        self.assertEqual(canary.with_no_persistence("claude", ["-p", "--verbose"]),
                         ["-p", "--no-session-persistence", "--verbose"])
        self.assertEqual(canary.with_no_persistence("codex", ["exec", "--json"]), ["exec", "--ephemeral", "--json"])
        self.assertEqual(canary.with_no_persistence("codex", ["app-server"]), ["app-server"])
        self.assertEqual(canary.with_no_persistence("opencode", ["run"]), ["run"])

    def test_the_canary_is_a_switch_off_by_default(self) -> None:
        self.assertIn("engine_canary", AutomationSettings.FLAGS)
        self.assertFalse(AutomationSettings().engine_canary)


class TapRunTest(unittest.IsolatedAsyncioTestCase):
    """The whole path: the real Claude adapter, the tap (`main.py --canary-tap`) and a CLI that writes JSON lines."""

    async def readings(self, key: str = "result") -> tuple[list[canary.Reading], Path]:
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        root = Path(tmp.name).resolve()
        binary = fake_claude(root, key)
        cfg = ConfigManager(root / "data").config
        adapter = ClaudeAdapter(root / "data")
        found = [await canary.run_scenario(adapter, cfg, "claude", str(binary), scenario, seconds=60)
                 for scenario in canary.SCENARIOS]
        return found, root

    async def test_a_known_output_is_ok_and_a_simulated_change_is_caught(self) -> None:
        readings, root = await self.readings()
        self.assertIn("--no-session-persistence", json.loads((root / "argv.json").read_text()))
        self.assertTrue(all(r.lines for r in readings))
        known = {"claude": {"version": "1.0", "scenarios": {r.scenario: canary.shape_of(r.lines) for r in readings}}}
        result = canary.judge("claude", "1.0", readings, known)
        self.assertEqual((result["verdict"], result["problems"]), ("ok", []))

        changed, _ = await self.readings(key="final")  # the closing line of a «new version» is called otherwise
        result = canary.judge("claude", "2.0", changed, known)
        self.assertEqual(result["verdict"], "broken")
        self.assertIn("answer:no_done", result["problems"])
        self.assertIn("new kind final:success", result["differences"])

    async def test_a_recording_keeps_nothing_personal(self) -> None:
        readings, _ = await self.readings()
        read = next(r for r in readings if r.scenario == "read")
        clean = "\n".join(canary.scrub(read.lines, read.folder, read.token))
        self.assertNotIn(read.folder, clean)
        self.assertNotIn(str(Path.home()), clean)
        self.assertNotIn("11111111-2222", clean)
        self.assertIn("LORO0CANARY", clean)


class NightlyTest(unittest.IsolatedAsyncioTestCase):
    def setUp(self) -> None:
        i18n.set_language("en")
        self.addCleanup(i18n.set_language, "es")
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.data = Path(tmp.name)

    def test_once_a_day_from_four(self) -> None:
        self.assertTrue(canary.is_due("", datetime(2026, 12, 20, 10)))
        self.assertFalse(canary.is_due("2026-12-20T04:30:00", datetime(2026, 12, 20, 23)))
        self.assertFalse(canary.is_due("2026-12-20T04:30:00", datetime(2026, 12, 21, 3)))  # not 04:00 yet
        self.assertTrue(canary.is_due("2026-12-20T04:30:00", datetime(2026, 12, 21, 4, 1)))
        self.assertTrue(canary.is_due("2026-12-18T05:00:00", datetime(2026, 12, 21, 3)))  # it slept: once on waking
        # the owner's night window decides the hour: from 02:00 it is due at 02:30, not before
        self.assertFalse(canary.is_due("2026-12-20T02:30:00", datetime(2026, 12, 21, 1, 59), time(2)))
        self.assertTrue(canary.is_due("2026-12-20T02:30:00", datetime(2026, 12, 21, 2, 30), time(2)))

    async def test_a_change_is_told_once_and_a_skipped_engine_never(self) -> None:
        notes: list[tuple[str, str, str]] = []
        told: list[str] = []
        results = {"claude": {"engine": "claude", "version": "2.0", "verdict": "broken", "problems": ["answer:no_done"],
                              "differences": []},
                   "codex": {"engine": "codex", "version": "", "verdict": "skipped", "problems": [], "refused": "quota"}}

        async def notify(title: str) -> None:
            told.append(title)

        async def quota(_engine: str, _model: str) -> int | None:
            return None

        async def check(_adapter: Any, _cfg: Any, engine: str, **_kwargs: Any) -> dict[str, Any]:
            return results[engine]

        night = canary.Canary(data_dir=self.data, enabled=lambda: True, config=lambda: mock.Mock(automation=AutomationSettings()), adapter=lambda e: e,
                              available=lambda: {"claude", "codex"}, busy=lambda _e: False, quota_remaining=quota,
                              add_result=lambda *note: notes.append(note), notify=notify)
        with mock.patch.object(canary, "check_engine", check):
            self.assertTrue(await night.tick(datetime(2026, 12, 20, 5)))
            self.assertFalse(await night.tick(datetime(2026, 12, 20, 6)))  # already ran today
            await night.run(datetime(2026, 12, 21, 5))  # the same result the next night: no second note
        self.assertEqual(len(notes), 1)
        self.assertEqual(notes[0][0], "Loro no longer understands Claude Code 2.0")
        self.assertEqual(notes[0][2], "claude")
        self.assertEqual(told, [notes[0][0]])
        status = night.status()
        self.assertEqual(status["engines"]["claude"]["verdict"], "broken")
        self.assertEqual(status["engines"]["codex"]["refused"], "quota")

    async def test_low_quota_and_a_busy_engine_are_left_alone(self) -> None:
        async def quota(_engine: str, _model: str) -> int | None:
            return 10

        night = canary.Canary(data_dir=self.data, enabled=lambda: True, config=lambda: mock.Mock(automation=AutomationSettings()), adapter=lambda e: e,
                              available=lambda: {"claude", "codex"}, busy=lambda e: e == "codex", quota_remaining=quota,
                              add_result=lambda *_: None, notify=mock.AsyncMock())
        with mock.patch.object(canary, "check_engine", side_effect=AssertionError("must not run")):
            found = {r["engine"]: r["refused"] for r in await night.run(datetime(2026, 12, 20, 5))}
        self.assertEqual(found, {"claude": "low_quota", "codex": "busy"})

    async def test_off_it_never_runs(self) -> None:
        night = canary.Canary(data_dir=self.data, enabled=lambda: False, config=lambda: mock.Mock(automation=AutomationSettings()), adapter=lambda e: e,
                              available=lambda: {"claude"}, busy=lambda _e: False, quota_remaining=mock.AsyncMock(),
                              add_result=lambda *_: None, notify=mock.AsyncMock())
        self.assertFalse(await night.tick(datetime(2026, 12, 20, 5)))
        self.assertFalse((self.data / "engine-canary.json").exists())


RECORDINGS = Path(__file__).with_name("canary")

# A CLI that writes a recording back, with the token of this run where the recording has its placeholder and this run's
# folder where it has /tmp/canary. Help and version calls (OpenCode reads its flags from `run --help`) print nothing.
REPLAY = textwrap.dedent('''
    import json, os, re, sys
    args = sys.argv[1:]
    if "--help" in args or "--version" in args:
        sys.exit(0)
    token = open("canary.txt").read().strip() if os.path.exists("canary.txt") else ""
    if not token:
        token = (re.findall(r"LORO[0-9A-F]{8}", " ".join(args)) or [""])[0]
    if not token and not sys.stdin.isatty():
        token = (re.findall(r"LORO[0-9A-F]{8}", sys.stdin.read()) or [""])[0]
    for line in open(RECORDING, encoding="utf-8").read().splitlines():
        folder = json.dumps(os.path.dirname(os.getcwd()))[1:-1]  # inside a JSON string: a Windows path needs its backslashes escaped
        print(line.replace("LORO0CANARY", token).replace("/tmp/canary", folder), flush=True)
''')


async def replay(recording: Path, engine: str, scenario: str, root: Path) -> canary.Reading:
    from loro_api.adapters.registry import create_registry

    name = f"replay-{engine}-{scenario}"
    folder = root / name
    folder.mkdir()
    binary = python_program(folder, engine, REPLAY.replace("RECORDING", repr(str(recording))))
    cfg = ConfigManager(root / "data").config
    return await canary.run_scenario(create_registry(root / "data").get_adapter(engine), cfg, engine, str(binary), scenario,
                                     seconds=60)


class RecordingsTest(unittest.IsolatedAsyncioTestCase):
    """The real outputs that travel with the tests (`scripts/record_canary.py`): clean, and still understood by Loro."""

    def setUp(self) -> None:
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name).resolve()

    def test_a_token_streamed_in_two_pieces_is_replaced_too(self) -> None:
        lines = ['{"delta": {"text": "LOROD7CA1"}}', '{"delta": {"text": "DB6"}}', '{"result": "LOROD7CA1DB6"}']
        self.assertEqual(canary.scrub(lines, "/nowhere", "LOROD7CA1DB6"),
                         ['{"delta":{"text":"LORO0CANARY"}}', '{"delta":{"text":""}}', '{"result":"LORO0CANARY"}'])

    def test_what_the_owner_installed_and_lines_that_are_not_json_go(self) -> None:
        lines = ['{"type":"system","skills":["mine","private"],"plugins":[{"name":"x","path":"/p"}],"tools":["Read","Grep"]}',
                 "USAGE: opencode run [flags]"]
        self.assertEqual(canary.scrub(lines, "/nowhere", "LORO00000000"),
                         ['{"type":"system","skills":["example"],"plugins":[{"name":"example","path":"example"}],'
                          '"tools":["Read","Grep"]}'])

    def test_no_personal_path_in_the_recordings(self) -> None:
        for path in RECORDINGS.glob("*.jsonl") if RECORDINGS.is_dir() else []:
            text = path.read_text(encoding="utf-8")
            self.assertNotRegex(text, r"/Users/[^/~]|/home/[a-z]|C:\\\\Users\\\\|var-folders", path.name)
            for line in text.splitlines():
                for key, value in json.loads(line).items():
                    if key in canary.PRIVATE_LISTS and isinstance(value, list):
                        self.assertLessEqual(len(value), 1, f"{path.name}: {key} names what the owner installed")

    async def test_a_recording_replays_through_the_adapter(self) -> None:
        """The replay itself, with a recording made here from the fake CLI (the real ones may not be there yet)."""
        found = await canary.run_scenario(ClaudeAdapter(self.root / "data"), ConfigManager(self.root / "data").config,
                                          "claude", str(fake_claude(self.root)), "read", seconds=60)
        recording = self.root / "claude-read.jsonl"
        recording.write_text("\n".join(canary.scrub(found.lines, found.folder, found.token)) + "\n", encoding="utf-8")
        again = await replay(recording, "claude", "read", self.root)
        self.assertEqual(canary.understood(again.events, again.token, "read"), [])
        self.assertFalse(canary.compare(canary.shape_of(found.lines), canary.shape_of(again.lines)).changed())

    async def test_every_real_recording_is_still_understood(self) -> None:
        known = canary.known_shapes()
        for path in sorted(RECORDINGS.glob("*.jsonl")) if RECORDINGS.is_dir() else []:
            engine, _, scenario = path.stem.partition("-")
            with self.subTest(recording=path.name):
                again = await replay(path, engine, scenario, self.root)
                self.assertEqual(canary.understood(again.events, again.token, scenario), [])
                expected = (known.get(engine) or {}).get("scenarios", {}).get(scenario)
                if expected is not None:
                    self.assertFalse(canary.compare(expected, canary.shape_of(again.lines)).changed())


if __name__ == "__main__":
    unittest.main()

