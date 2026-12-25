import os
import tempfile
import time
import unittest
from pathlib import Path
from unittest import mock

from loro_api import terminal_workspace, tls


class SelfSignedCertificateTests(unittest.TestCase):
    def make(self, data: Path, address: str = "192.168.1.5", name: str = "mac.local") -> str:
        with mock.patch.object(tls, "_detect_lan_ip_for_san", return_value=address), \
                mock.patch.object(tls.socket, "gethostname", return_value=name):
            return tls.ensure_self_signed_cert(data, public_url="https://loro.example.com")[2]

    def test_paired_phones_keep_working_when_the_network_changes(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            first = self.make(Path(tmp))
            self.assertEqual(self.make(Path(tmp), address="10.0.0.9"), first)
            self.assertEqual(self.make(Path(tmp), address="", name="otro-nombre"), first)

    def test_a_broken_or_incomplete_pair_is_replaced(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            first = self.make(Path(tmp))
            cert, key = Path(tmp) / "certs" / "loro-selfsigned.crt", Path(tmp) / "certs" / "loro-selfsigned.key"
            if os.name == "posix":
                self.assertEqual(key.stat().st_mode & 0o777, 0o600)
            key.unlink()
            second = self.make(Path(tmp))
            cert.write_text("roto", encoding="utf-8")
            third = self.make(Path(tmp))
            self.assertEqual(len({first, second, third}), 3)

    def test_custom_mode_without_files_does_not_invent_a_certificate(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            self.assertEqual(tls.resolve_tls_materials(tls_mode="custom", data_dir=Path(tmp)), (None, None, ""))
            self.assertEqual(tls.resolve_tls_materials(tls_mode="raro", data_dir=Path(tmp)), (None, None, ""))


@unittest.skipUnless(os.name == "posix" and terminal_workspace.supported(), "needs a POSIX pseudo-terminal")
class TerminalTests(unittest.TestCase):
    def setUp(self) -> None:
        # The shell may still be saving its history while the folder is removed.
        folder = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        self.addCleanup(folder.cleanup)
        self.project = Path(folder.name).resolve()
        self.terminals = terminal_workspace.TerminalWorkspace()
        self.addCleanup(self.terminals.shutdown)
        patcher = mock.patch.dict("os.environ", {"SHELL": "/bin/sh", "HOME": folder.name, "ENV": ""})
        patcher.start()
        self.addCleanup(patcher.stop)

    def wait_for(self, session: terminal_workspace.TerminalSession, text: str) -> str:
        deadline = time.monotonic() + 8
        while time.monotonic() < deadline:
            output = session.read(0)["text"]
            if text in output:
                return output
            time.sleep(0.05)
        self.fail(f"no apareció {text!r}: {session.read(0)['text']!r}")

    def test_commands_run_in_the_project_and_output_resumes_from_the_cursor(self) -> None:
        info = self.terminals.start(self.project, "uno")
        session = self.terminals.get(self.project, info["id"])
        session.write("pwd; echo MARCA-$((1+1))\n")
        self.assertIn(str(self.project), self.wait_for(session, "MARCA-2"))
        cursor = session.read(0)["cursor"]
        session.write("echo DESPUES-$((2+2))\n")
        self.wait_for(session, "DESPUES-4")
        newer = session.read(cursor)
        self.assertNotIn("MARCA-2", newer["text"])
        self.assertIn("DESPUES-4", newer["text"])
        self.assertFalse(newer["reset"])

    def test_a_finished_shell_reports_it_and_rejects_input(self) -> None:
        info = self.terminals.start(self.project, "uno")
        session = self.terminals.get(self.project, info["id"])
        session.write("exit 3\n")
        deadline = time.monotonic() + 8
        while session.returncode is None and time.monotonic() < deadline:
            time.sleep(0.05)
        self.assertEqual(session.returncode, 3)
        with self.assertRaises(ValueError):
            session.write("x\n")

    def test_consoles_are_limited_per_project_and_finished_ones_are_forgotten(self) -> None:
        for n in range(terminal_workspace.MAX_PER_PROJECT):
            self.terminals.start(self.project, f"c{n}")
        with self.assertRaises(ValueError):
            self.terminals.start(self.project, "demasiadas")
        first = self.terminals.list(self.project)[0]["id"]
        session = self.terminals.get(self.project, first)
        session.write("exit 0\n")
        deadline = time.monotonic() + 8
        while session.returncode is None and time.monotonic() < deadline:
            time.sleep(0.05)
        session.ended_at -= terminal_workspace.FINISHED_KEEP_SECONDS + 1  # it ended long ago
        self.terminals.start(self.project, "cabe")  # the finished one made room
        self.assertNotIn(first, [s["id"] for s in self.terminals.list(self.project)])

    def test_a_shell_that_ignores_hangup_is_killed_after_the_grace_period(self) -> None:
        info = self.terminals.start(self.project, "terco")
        session = self.terminals.get(self.project, info["id"])
        session.write("trap '' HUP; echo LISTO\n")
        self.wait_for(session, "LISTO")
        with mock.patch.object(terminal_workspace, "HANGUP_GRACE_SECONDS", 0.2):
            session.stop()
            deadline = time.monotonic() + 8
            while session.returncode is None and time.monotonic() < deadline:
                time.sleep(0.05)
        self.assertIsNotNone(session.returncode)

    def test_another_project_cannot_reach_the_session(self) -> None:
        info = self.terminals.start(self.project, "uno")
        for project, session_id in ((self.project.parent, info["id"]), (self.project, "inventada")):
            with self.assertRaises(FileNotFoundError):
                self.terminals.get(project, session_id)
        self.assertEqual(self.terminals.list(self.project.parent), [])
        self.terminals.close(self.project, info["id"])
        self.assertEqual(self.terminals.list(self.project), [])

    def test_old_output_is_dropped_and_the_client_is_told(self) -> None:
        info = self.terminals.start(self.project, "uno")
        session = self.terminals.get(self.project, info["id"])
        with mock.patch.object(terminal_workspace, "MAX_SCROLLBACK", 50):
            for index in range(20):
                session._append(f"linea {index:02d}\n")
        result = session.read(0)
        self.assertTrue(result["reset"])
        self.assertLessEqual(len(result["text"]), 60)
        self.assertEqual(session.read(result["cursor"])["text"], "")


if __name__ == "__main__":
    unittest.main()
