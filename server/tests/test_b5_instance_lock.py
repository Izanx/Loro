"""Tests for B5: single-instance data_dir lock and safe tray restart."""

from __future__ import annotations

import sys
import tempfile
import threading
import types
import unittest
from pathlib import Path
from unittest.mock import MagicMock, patch

from loro_api.config import ConfigManager, acquire_data_dir_lock

try:
    from loro_api.tray import TrayController
except Exception as exc:  # pystray needs a screen: a headless Linux machine (like CI) has none
    raise unittest.SkipTest(f"the tray needs a display: {exc}") from exc


class B5InstanceLockTests(unittest.TestCase):
    def test_data_dir_lock_prevents_second_instance_and_releases(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            data_dir = Path(tmp)
            h1 = acquire_data_dir_lock(data_dir)
            try:
                with self.assertRaises(RuntimeError):
                    acquire_data_dir_lock(data_dir)
            finally:
                h1.close()

            h2 = acquire_data_dir_lock(data_dir)
            h2.close()

    def test_tray_restart_aborts_when_previous_thread_stays_alive(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            mgr = ConfigManager(Path(tmp))
            tray = TrayController(mgr)
            blocker = threading.Event()
            stuck = threading.Thread(target=blocker.wait, args=(2.0,), daemon=True)
            stuck.start()
            try:
                tray._server_thread = stuck
                fake_icon = MagicMock()
                tray.icon = fake_icon
                with patch.object(tray, "_start_server") as start_mock:
                    stopped = tray._stop_server(timeout=0.05)
                    self.assertFalse(stopped)
                    start_mock.assert_not_called()
                    fake_icon.notify.assert_called_once()

                workers = []
                real_thread = threading.Thread

                def worker_thread(*args, **kwargs):
                    worker = real_thread(*args, **kwargs)
                    workers.append(worker)
                    return worker

                with (
                    patch.object(threading, "Thread", side_effect=worker_thread),
                    patch.object(tray, "_stop_server", return_value=False),
                    patch.object(tray, "_start_server") as start_mock,
                ):
                    tray.restart_server()
                    [worker] = workers
                    worker.join(timeout=1)
                    self.assertFalse(worker.is_alive())
                    start_mock.assert_not_called()
            finally:
                blocker.set()
                stuck.join(timeout=1.0)

    def test_windows_nt_lock_failure_raises_runtime_error(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            fake_msvcrt = types.SimpleNamespace(
                LK_NBLCK=1,
                locking=MagicMock(side_effect=OSError("locked")),
            )
            with patch.dict(sys.modules, {"msvcrt": fake_msvcrt}):
                with self.assertRaises(RuntimeError):
                    acquire_data_dir_lock(Path(tmp), os_name="nt")
                fake_msvcrt.locking.assert_called_once()


if __name__ == "__main__":
    unittest.main()
