"""CAP-16: pull request status, creation and merge go through `gh`; the checks are summed up as passed, failed or pending."""

import json
import os
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from fakes import python_program

from loro_api import pull_requests

PR = {"number": 7, "title": "Add x", "state": "OPEN", "url": "https://github.com/o/r/pull/7", "headRefName": "feat",
      "baseRefName": "main", "mergeable": "MERGEABLE", "isDraft": False,
      "statusCheckRollup": [{"name": "build", "conclusion": "SUCCESS"}, {"name": "lint", "status": "IN_PROGRESS"}]}


def fake_gh(folder: Path, script: str) -> str:
    """A `gh` that runs this Python script (a `.cmd` on Windows, where `#!` lines do nothing)."""
    python_program(folder, "gh", script)
    return str(folder)


# The PATH of a test that must find the fake `gh` and little else (`cmd.exe` on Windows).
SYSTEM_PATH = os.path.join(os.environ.get("SYSTEMROOT", ""), "System32") if sys.platform == "win32" else "/usr/bin:/bin"


def on_github():
    return mock.patch.object(pull_requests, "remote_host", return_value="github.com")


class PullRequestTests(unittest.TestCase):
    def test_checks_are_summed_up(self) -> None:
        summary = pull_requests.summarize(PR)
        self.assertEqual([c["state"] for c in summary["checks"]], ["passed", "pending"])
        self.assertEqual(summary["checks_state"], "pending")
        failed = pull_requests.summarize({**PR, "statusCheckRollup": [{"name": "t", "conclusion": "FAILURE"}, {"name": "b", "state": "SUCCESS"}]})
        self.assertEqual(failed["checks_state"], "failed")
        self.assertEqual(pull_requests.summarize({**PR, "statusCheckRollup": []})["checks_state"], "none")

    def test_without_gh_it_says_how_to_get_it(self) -> None:
        with tempfile.TemporaryDirectory() as tmp, mock.patch.dict(os.environ, {"PATH": tmp}), on_github():
            found = pull_requests.status(Path(tmp))
            self.assertFalse(found["available"])
            self.assertIn("gh", found["message"])

    def test_status_create_and_merge_through_gh(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            bin_dir = fake_gh(Path(tmp), f"""import sys
word = sys.argv[2] if len(sys.argv) > 2 else ""
if word == "view":
    print({json.dumps(json.dumps(PR))})
elif word == "create":
    print("created")
elif word == "merge":
    print("merged " + sys.argv[3])
""")
            with mock.patch.dict(os.environ, {"PATH": bin_dir + os.pathsep + SYSTEM_PATH}), on_github():
                found = pull_requests.status(Path(tmp))
                self.assertEqual((found["available"], found["pr"]["number"], found["pr"]["branch"]), (True, 7, "feat"))
                self.assertEqual(pull_requests.create(Path(tmp), "Add x", "why")["pr"]["number"], 7)
                self.assertEqual(pull_requests.merge(Path(tmp), "squash"), "merged --squash")
                with self.assertRaises(pull_requests.PullRequestError):
                    pull_requests.merge(Path(tmp), "force")

    def test_no_pull_request_yet_is_not_an_error(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            bin_dir = fake_gh(Path(tmp), 'import sys\nsys.stderr.write("no pull requests found for branch feat\\n")\nsys.exit(1)\n')
            with mock.patch.dict(os.environ, {"PATH": bin_dir + os.pathsep + SYSTEM_PATH}), on_github():
                self.assertEqual(pull_requests.status(Path(tmp)), {"available": True, "pr": None})

    def test_another_server_or_no_remote_does_not_ask_for_gh(self) -> None:
        with tempfile.TemporaryDirectory() as tmp, mock.patch.dict(os.environ, {"PATH": tmp}):
            for host in ("gitlab.com", "git.mi-casa.lan"):
                with mock.patch.object(pull_requests, "remote_host", return_value=host):
                    found = pull_requests.status(Path(tmp))
                self.assertFalse(found["available"])
                self.assertIn(host, found["message"])
                self.assertNotIn("gh auth login", found["message"])
            with mock.patch.object(pull_requests, "remote_host", return_value=""):
                found = pull_requests.status(Path(tmp))
                self.assertFalse(found["available"])
                self.assertTrue(found["message"])
                self.assertNotIn("gh auth login", found["message"])

    def test_the_host_comes_from_the_remote_url(self) -> None:
        import subprocess
        for url, host in (("https://github.com/o/r.git", "github.com"), ("git@gitlab.com:o/r.git", "gitlab.com"),
                          ("ssh://git@gitea.local:2222/o/r.git", "gitea.local"), ("https://user@Git.Example.org/o/r", "git.example.org")):
            with tempfile.TemporaryDirectory() as tmp:
                subprocess.run(["git", "init", "-q"], cwd=tmp, check=True)
                subprocess.run(["git", "remote", "add", "origin", url], cwd=tmp, check=True)
                self.assertEqual(pull_requests.remote_host(Path(tmp)), host)
        with tempfile.TemporaryDirectory() as tmp:
            subprocess.run(["git", "init", "-q"], cwd=tmp, check=True)
            self.assertEqual(pull_requests.remote_host(Path(tmp)), "")


if __name__ == "__main__":
    unittest.main()
