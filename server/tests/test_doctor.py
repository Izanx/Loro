"""`loro doctor` prints a report with nothing private in it."""
from __future__ import annotations

import io
import json
import os
import sys
import tempfile
import unittest
from contextlib import redirect_stdout
from pathlib import Path
from unittest import mock

from loro_api import doctor

SECRET = "tok_ABCDEF1234567890SECRETVALUE"


class DoctorTests(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        self.addCleanup(self.tmp.cleanup)
        self.data = Path(self.tmp.name)
        (self.data / "config.json").write_text(json.dumps({"api_token": SECRET, "port": 9123, "host": "0.0.0.0",
                                                            "allow_remote_terminal": True}), encoding="utf-8")
        (self.data / "loro-api.log").write_text(
            f"2026-12-18 10:00:00 [INFO] all fine\n2026-12-18 10:00:01 [ERROR] could not read {Path.home()}/secret-project/x token={SECRET}\n"
            "2026-12-18 10:00:02 [WARNING] disk almost full\n", encoding="utf-8")
        patcher = mock.patch.dict(os.environ, {"LORO_DATA_DIR": str(self.data)})
        patcher.start()
        self.addCleanup(patcher.stop)

    def _report(self) -> str:
        with mock.patch.object(doctor, "_answers", return_value="no"), mock.patch.object(doctor, "_port_in_use", return_value=False):
            return doctor.render(doctor.collect(network=False))

    def test_the_report_has_the_settings_that_matter_and_no_secret(self) -> None:
        report = self._report()
        self.assertNotIn(SECRET, report)
        self.assertNotIn("api_token", report)
        self.assertIn("9123", report)
        self.assertIn("reachable from other computers", report)  # listening on 0.0.0.0 is called out
        self.assertIn("Remote terminal:", report)
        for heading in ("## Loro", "## Data folder", "## Server", "## Programs", "## Agents"):
            self.assertIn(heading, report)

    def test_the_users_folder_is_replaced_in_paths_and_in_log_lines(self) -> None:
        report = self._report()
        self.assertNotIn(str(Path.home()), report)
        self.assertIn("~/secret-project/x", report)
        self.assertIn("disk almost full", report)  # warnings and errors are shown, plain information is not
        self.assertNotIn("all fine", report)

    def test_the_network_is_only_touched_when_it_is_asked_for(self) -> None:
        with mock.patch.object(doctor, "_github_reachable", return_value="yes (HTTP 200)") as probe, \
                mock.patch.object(doctor, "_port_in_use", return_value=False):
            doctor.collect(network=False)
            probe.assert_not_called()
            sections = dict(doctor.collect(network=True))
            probe.assert_called_once()
        self.assertEqual(sections["Network"], [("Can reach github.com (updates)", "yes (HTTP 200)")])

    def test_json_output_is_valid_and_also_without_secrets(self) -> None:
        out = io.StringIO()
        with mock.patch.object(doctor, "_port_in_use", return_value=False), redirect_stdout(out):
            self.assertEqual(doctor.run(["--json", "--no-network"]), 0)
        parsed = json.loads(out.getvalue())
        self.assertEqual(parsed["Loro"]["Version"], doctor.__version__)
        self.assertNotIn(SECRET, out.getvalue())

    def test_a_missing_data_folder_is_a_normal_report_not_a_crash(self) -> None:
        with mock.patch.dict(os.environ, {"LORO_DATA_DIR": str(self.data / "nowhere")}), \
                mock.patch.object(doctor, "_port_in_use", return_value=False):
            report = doctor.render(doctor.collect(network=False))
        self.assertIn("no (Loro has not run yet)", report)

    def test_tidy_hides_the_user_name_wherever_it_appears(self) -> None:
        with mock.patch.object(Path, "home", return_value=Path("/Users/maria")), mock.patch.dict(os.environ, {"USER": "maria", "USERNAME": "maria"}):
            self.assertEqual(doctor.tidy("/Users/maria/Library/maria-notes"), "~/Library/<user>-notes")

    def test_tidy_hides_other_users_folders_and_emails(self) -> None:
        self.assertEqual(doctor.tidy("Error: /Users/otra/proyecto/x.js y /home/pepe/.config"), "Error: /Users/<user>/proyecto/x.js y /home/<user>/.config")
        self.assertEqual(doctor.tidy(r"C:\Users\Lucia\AppData\x"), r"C:\Users\<user>\AppData\x")
        self.assertEqual(doctor.tidy("login failed for maria.lopez@example.com at 10:00"), "login failed for <email> at 10:00")

    def test_a_program_version_that_fails_is_tidied_too(self) -> None:
        script = "import sys; sys.stderr.write('Error: cannot open /Users/ana/secret/opencode.json\\n')"
        line = doctor._first_line([sys.executable, "-c", script])
        self.assertNotIn("ana", line)
        self.assertIn("<user>", line)

    def test_a_port_that_is_not_a_number_does_not_stop_the_report(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            (Path(tmp) / "config.json").write_text('{"port": "ocho mil"}', encoding="utf-8")
            with mock.patch.dict(os.environ, {"LORO_DATA_DIR": tmp}):
                sections = dict(doctor.collect(network=False))
        self.assertIn("Port", dict(sections["Server"]))


if __name__ == "__main__":
    unittest.main()
