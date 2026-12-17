"""C-19 (REV-018): `SessionStore.load` keeps the parsed `state.json` in memory and only reads it again when it changes."""

from __future__ import annotations

import asyncio
import json
import os
import tempfile
import threading
import unittest
from pathlib import Path
from typing import Any
from unittest import mock

from loro_api.config import ConfigManager
from loro_api.session_store import SessionStore


class _NoProjectUse:
    def touch(self, path: str) -> None:
        pass


class SessionStoreCacheTests(unittest.TestCase):
    def setUp(self) -> None:
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.cfg = ConfigManager(Path(tmp.name))
        self.store = SessionStore(self.cfg, _NoProjectUse())  # type: ignore[arg-type]
        self.path = self.cfg.state_file
        self.path.parent.mkdir(parents=True, exist_ok=True)

    def write_external(self, data: dict[str, Any]) -> None:
        """Another process (or a hand edit) changes the file in place, without going through `save`."""
        before = self.path.stat().st_mtime_ns if self.path.exists() else 0
        self.path.write_text(json.dumps(data), encoding="utf-8")
        # Make sure the clock moved even on a file system with coarse timestamps.
        os.utime(self.path, ns=(before + 1_000_000, before + 1_000_000))

    def count_reads(self) -> mock.MagicMock:
        patcher = mock.patch.object(type(self.path), "read_text", autospec=True, side_effect=Path.read_text)
        reads = patcher.start()
        self.addCleanup(patcher.stop)
        return reads

    def test_repeated_loads_do_not_read_the_disk_again(self) -> None:
        self.write_external({"engine": "claude", "turns": 3})
        reads = self.count_reads()
        for _ in range(5):
            state = self.store.load()
            self.assertEqual((state["engine"], state["turns"]), ("claude", 3))
        self.assertEqual(reads.call_count, 1)

    def test_after_a_save_the_file_is_read_once_and_then_kept(self) -> None:
        state = self.store.load()
        state["turns"] = 7
        state["custom_titles"] = {"c1": "Hola"}
        self.store.save(state)
        reads = self.count_reads()
        again = self.store.load()
        self.assertEqual(again["turns"], 7)
        self.assertEqual(again["custom_titles"], {"c1": "Hola"})
        self.store.load()
        # Read back from the disk once, so a file another process wrote right after the save is never paired with
        # this one's text.
        self.assertEqual(reads.call_count, 1)
        self.assertEqual(json.loads(self.path.read_text(encoding="utf-8"))["turns"], 7)

    def test_saved_value_matches_the_file_exactly(self) -> None:
        state = self.store.load()
        state["recent_workdirs"] = ("/a", "/b")  # JSON keeps no tuples: the cached copy must not either
        self.store.save(state)
        self.assertEqual(self.store.load()["recent_workdirs"], ["/a", "/b"])

    def test_external_change_is_seen(self) -> None:
        self.write_external({"turns": 1})
        self.assertEqual(self.store.load()["turns"], 1)
        self.write_external({"turns": 2})  # same size, edited in place
        self.assertEqual(self.store.load()["turns"], 2)
        self.write_external({"turns": 30, "engine": "codex"})
        self.assertEqual(self.store.load()["engine"], "codex")
        # An atomic replace (what `save` does in another server) gives a new file.
        tmp = self.path.with_name("other.tmp")
        tmp.write_text(json.dumps({"turns": 4}), encoding="utf-8")
        os.replace(tmp, self.path)
        self.assertEqual(self.store.load()["turns"], 4)

    def test_external_change_after_save_is_seen(self) -> None:
        state = self.store.load()
        state["turns"] = 5
        self.store.save(state)
        self.write_external({"turns": 6})
        self.assertEqual(self.store.load()["turns"], 6)

    def test_mutating_the_returned_dict_does_not_change_the_next_load(self) -> None:
        self.write_external({"custom_titles": {"a": "A"}, "conversation_workdirs": {"claude": {"a": "/x"}},
                             "recent_workdirs": ["/x"]})
        first = self.store.load()
        first["custom_titles"]["b"] = "B"
        first["conversation_workdirs"]["claude"]["a"] = "/changed"
        first["recent_workdirs"].append("/y")
        first["turns"] = 99
        second = self.store.load()
        self.assertEqual(second["custom_titles"], {"a": "A"})
        self.assertEqual(second["conversation_workdirs"], {"claude": {"a": "/x"}})
        self.assertEqual(second["recent_workdirs"], ["/x"])
        self.assertEqual(second["turns"], 0)
        self.assertIsNot(first["custom_titles"], second["custom_titles"])

    def test_mutating_after_save_does_not_change_the_next_load(self) -> None:
        state = self.store.load()
        state["custom_titles"] = {"a": "A"}
        self.store.save(state)
        state["custom_titles"]["a"] = "changed without saving"
        self.assertEqual(self.store.load()["custom_titles"], {"a": "A"})

    def test_missing_and_broken_files_give_the_defaults(self) -> None:
        self.assertEqual(self.store.load()["engine"], "agy")
        self.write_external({"engine": "claude"})
        self.assertEqual(self.store.load()["engine"], "claude")
        self.path.unlink()
        self.assertEqual(self.store.load()["engine"], "agy")
        self.path.write_text("{not json", encoding="utf-8")
        with self.assertLogs("loro-api", level="WARNING") as logs:
            self.assertEqual(self.store.load()["engine"], "agy")
            self.assertEqual(self.store.load()["engine"], "agy")
        self.assertEqual(len(logs.records), 1)  # one warning per broken version, not one per request
        self.write_external({"engine": "codex"})
        self.assertEqual(self.store.load()["engine"], "codex")

    def test_defaults_still_follow_the_config(self) -> None:
        self.write_external({"engine": "claude"})
        self.store.load()
        self.cfg.update({"default_workdir": str(self.path.parent)})
        self.assertEqual(self.store.load()["workdir"], str(self.path.parent))

    def test_opencode_accept_edits_still_becomes_plan(self) -> None:
        self.write_external({"engine": "opencode", "mode": "accept-edits"})
        self.assertEqual(self.store.load()["mode"], "plan")
        self.assertEqual(self.store.load()["mode"], "plan")

    def test_concurrent_access_under_the_lock(self) -> None:
        async def bump() -> None:
            async with self.store.lock:
                state = self.store.load()
                await asyncio.sleep(0)
                state["turns"] = state["turns"] + 1
                state.setdefault("custom_titles", {})[f"c{state['turns']}"] = "t"
                self.store.save(state)

        async def readers_and_writers() -> None:
            await asyncio.gather(*(bump() for _ in range(40)))

        errors: list[BaseException] = []

        def read_in_thread() -> None:  # a reader outside the event loop, as `asyncio.to_thread` code may be
            try:
                for _ in range(200):
                    state = self.store.load()
                    state["custom_titles"]["mine"] = "x"
            except BaseException as exc:  # pragma: no cover - reported below
                errors.append(exc)

        thread = threading.Thread(target=read_in_thread)
        thread.start()
        asyncio.run(readers_and_writers())
        thread.join()
        self.assertEqual(errors, [])
        final = self.store.load()
        self.assertEqual(final["turns"], 40)
        self.assertEqual(len(final["custom_titles"]), 40)
        self.assertNotIn("mine", final["custom_titles"])


if __name__ == "__main__":
    unittest.main()
