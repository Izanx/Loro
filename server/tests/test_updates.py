import unittest

from loro_api.updates import (
    is_newer,
    latest_engine_version,
    releases_from_tags,
    update_command,
    valid_repository,
)


class UpdateTests(unittest.TestCase):
    def test_releases_come_from_prefixed_tags(self) -> None:
        listing = "a\trefs/tags/server-v2.1.0\nb\trefs/tags/server-v2.10.0^{}\nc\trefs/tags/app-v1.2.0\nd\trefs/tags/otra-v9.9\n"
        self.assertEqual(releases_from_tags(listing), {"server": "2.10.0", "app": "1.2.0", "server_tag": "server-v2.10.0"})

    def test_version_comparison_is_numeric(self) -> None:
        self.assertTrue(is_newer("2.10.0", "2.9.9"))
        self.assertFalse(is_newer("1.0.0", "1.0.0-foss"))
        self.assertFalse(is_newer("", "1.0.0"))

    def test_command_running_addresses_are_rejected(self) -> None:
        for bad in ("ext::sh -c id", "--upload-pack=id", "file:///etc", "http://x/y.git", ""):
            self.assertFalse(valid_repository(bad), bad)
        for good in ("https://github.com/u/Loro.git", "git@github.com:u/Loro.git"):
            self.assertTrue(valid_repository(good), good)

    def test_latest_version_uses_the_right_registry(self) -> None:
        seen: list[str] = []

        def fetch(url: str) -> dict[str, str]:
            seen.append(url)
            return {"version": "1.5.25,454222"}

        self.assertEqual(latest_engine_version("agy", "/x/agy", fetch), "1.5.25")
        latest_engine_version("opencode", "/x/opencode", fetch)
        self.assertIn("formulae.brew.sh/api/cask/antigravity-cli", seen[0])
        # OpenCode asks GitHub first; with no answer there it falls back to the npm package.
        self.assertIn("api.github.com/repos/anomalyco/opencode/releases/latest", seen[1])
        self.assertIn("registry.npmjs.org/opencode-ai", seen[2])

    def test_opencode_latest_is_the_github_release_even_when_npm_stayed_behind(self) -> None:
        def fetch(url: str) -> dict:
            return {"tag_name": "v2.5.0"} if "github" in url else {"version": "1.19.6"}

        self.assertEqual(latest_engine_version("opencode", "/x/opencode", fetch), "2.5.0")
        self.assertEqual(update_command("opencode", "/x/opencode", "2.5.0"), ["/x/opencode", "upgrade", "v2.5.0"])
        self.assertEqual(update_command("opencode", "/x/opencode"), ["/x/opencode", "upgrade"])

    def test_each_engine_has_a_fixed_command(self) -> None:
        self.assertEqual(update_command("opencode", "/x/opencode"), ["/x/opencode", "upgrade"])
        self.assertEqual(update_command("agy", "/x/agy"), ["/x/agy", "update"])


class MajorUpdateTests(unittest.TestCase):
    def test_a_new_first_number_is_a_major_jump(self) -> None:
        from loro_api.updates import is_major_jump

        self.assertTrue(is_major_jump("2.5.0", "1.19.6"))
        self.assertFalse(is_major_jump("1.20.0", "1.19.6"))
        self.assertFalse(is_major_jump("", "1.19.6"))

    def test_a_major_version_nobody_tested_is_blocked_until_listed(self) -> None:
        from loro_api.updates import major_blocked

        self.assertTrue(major_blocked("claude", "3.0.1", "2.1.332"))
        self.assertFalse(major_blocked("claude", "2.2.0", "2.1.332"))  # same major: no block
        self.assertFalse(major_blocked("opencode", "2.5.0", "1.19.6"))  # unlocked on purpose, see TESTED_MAJORS
        self.assertTrue(major_blocked("opencode", "3.0.0", "2.5.0"))
        self.assertTrue(major_blocked("unknown", "2.0.0", "1.0.0"))  # an engine not in the table has no tested major

    def test_an_allowed_major_jump_runs_the_same_opencode_command(self) -> None:
        # 21-dic: `--major` does not exist in any `opencode upgrade`; 1.x on Windows printed its help and failed.
        self.assertEqual(update_command("opencode", "/x/o", "2.5.0", True), ["/x/o", "upgrade", "v2.5.0"])
        self.assertEqual(update_command("opencode", "/x/o", "2.5.0"), ["/x/o", "upgrade", "v2.5.0"])

    def test_the_output_is_read_as_utf8_and_npm_warnings_do_not_hide_a_good_update(self) -> None:
        from unittest import mock

        from loro_api import updates

        out = "\U0001f389 Update ran successfully! Please restart Codex.\n"
        err = ("npm warn cleanup Failed to remove some directories [\n"
               "npm warn cleanup     [Error: EPERM: operation not permitted, unlink 'C:\\npm\\codex.exe'] {\n")
        done = mock.Mock(returncode=0, stdout=out, stderr=err)
        with mock.patch.object(updates.subprocess, "run", return_value=done) as run:
            ok, output = updates.run_engine_update("codex", "/x/codex")
        self.assertTrue(ok)
        self.assertEqual(output, "\U0001f389 Update ran successfully! Please restart Codex.")
        self.assertEqual((run.call_args.kwargs["encoding"], run.call_args.kwargs["errors"]), ("utf-8", "replace"))
        failed = mock.Mock(returncode=1, stdout="", stderr=err)
        with mock.patch.object(updates.subprocess, "run", return_value=failed):
            ok, output = updates.run_engine_update("codex", "/x/codex")
        self.assertFalse(ok)
        self.assertIn("EPERM", output)  # a failure keeps everything that may explain it

    def test_a_failure_the_cli_prints_but_exits_zero_is_a_failure(self) -> None:
        from unittest import mock

        from loro_api import updates

        done = mock.Mock(returncode=0, stdout="\x1b[?25h\n■  Upgrade failed\n████ logo\n", stderr="")
        with mock.patch.object(updates.subprocess, "run", return_value=done):
            ok, output = updates.run_engine_update("opencode", "/x/o", "2.5.0")
        self.assertFalse(ok)
        self.assertIn("Upgrade failed", output)
        self.assertNotIn("\x1b", output)
        self.assertNotIn("█", output)
