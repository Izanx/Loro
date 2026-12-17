"""Tests for B2: scoped on_abandoned cancellation and permission routing to isolated runtimes."""

from __future__ import annotations

import asyncio
import json
import unittest
from unittest.mock import AsyncMock, patch

from loro_api.live_run import LiveRun
from loro_api.server import cancel_runtime_proc, send_permission_decision


class _FakeStdin:
    def __init__(self) -> None:
        self.written: list[bytes] = []

    def write(self, data: bytes) -> None:
        self.written.append(data)

    async def drain(self) -> None:
        return None


class _FakeProc:
    def __init__(self, returncode: int | None = None) -> None:
        self.returncode = returncode


class B2CancellationAndPermissionTests(unittest.TestCase):
    def test_permission_routes_to_matching_isolated_runtime(self) -> None:
        main_stdin = _FakeStdin()
        iso_stdin = _FakeStdin()
        main_rt = {"active_stdin": main_stdin, "pending_permission_id": None, "pending_permission_nonce": None}
        iso_rt = {"active_stdin": iso_stdin, "pending_permission_id": "perm-iso-1", "pending_permission_nonce": "n1"}

        ok_wrong = asyncio.run(send_permission_decision([main_rt, iso_rt], True, "other-id"))
        self.assertFalse(ok_wrong)
        self.assertEqual(iso_stdin.written, [])

        ok = asyncio.run(send_permission_decision([main_rt, iso_rt], True, "perm-iso-1"))
        self.assertTrue(ok)
        self.assertEqual(main_stdin.written, [])
        self.assertEqual(len(iso_stdin.written), 1)
        sent = json.loads(iso_stdin.written[0].decode("utf-8"))
        self.assertEqual(sent["request_id"], "perm-iso-1")
        self.assertTrue(sent["approved"])
        self.assertIsNone(iso_rt["pending_permission_id"])

    def test_abandoned_direct_run_does_not_cancel_orchestrations_or_isolated_children(self) -> None:
        direct_rt = {"active_proc": _FakeProc(), "cancel_requested": False}
        iso_rt = {"active_proc": _FakeProc(), "cancel_requested": False}
        orch_cancel = asyncio.Event()

        async def scenario() -> None:
            terminated = asyncio.Event()

            async def abandoned_events():
                yield {"type": "permission_request", "request_id": "p1"}
                await terminated.wait()

            async def terminate(_proc: object) -> None:
                terminated.set()

            with (
                patch("loro_api.live_run.WATCHDOG_INTERVAL", 0.01),
                patch("loro_api.live_run.ABANDONED_PERMISSION_SECONDS", 0.02),
                patch("loro_api.server_shared.terminate_process_tree", new=AsyncMock(side_effect=terminate)) as term_mock,
            ):
                run = LiveRun(
                    on_abandoned=lambda: cancel_runtime_proc(direct_rt),
                    events=abandoned_events(),
                )
                await asyncio.wait_for(terminated.wait(), 2)
                await asyncio.wait_for(run.wait_finished(), 2)
                term_mock.assert_awaited_once_with(direct_rt["active_proc"])

        asyncio.run(scenario())
        self.assertTrue(direct_rt["cancel_requested"])
        self.assertFalse(iso_rt["cancel_requested"])
        self.assertFalse(orch_cancel.is_set())


if __name__ == "__main__":
    unittest.main()
