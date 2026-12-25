"""FSG-13, FSG-25, SVR-04 and SVR-05: small server fixes from the 12 December review."""

import subprocess
import tempfile
import unittest
from pathlib import Path

from posix_only import needs_symlinks

from loro_api import i18n, preview, turn_changes


def git(root: Path, *args: str) -> None:
    subprocess.run(["git", "-C", str(root), *args], check=True, capture_output=True)


class RestoreSymlinkTest(unittest.TestCase):
    @needs_symlinks()
    def test_restoring_a_deleted_link_removes_the_link_not_its_target(self) -> None:
        with tempfile.TemporaryDirectory() as data_dir, tempfile.TemporaryDirectory() as folder:
            root = Path(folder).resolve()
            git(root, "init", "-q")
            git(root, "config", "user.email", "a@b.c")
            git(root, "config", "user.name", "t")
            (root / "real.txt").write_text("keep\n", encoding="utf-8")
            (root / "old.txt").write_text("x\n", encoding="utf-8")
            git(root, "add", ".")
            git(root, "commit", "-qm", "init")
            zero = turn_changes.snapshot(root)
            assert zero is not None
            (root / "link.txt").symlink_to(root / "real.txt")  # turn one adds a link
            one = turn_changes.snapshot(root)
            assert one is not None
            turn_changes.save(Path(data_dir), "c1", zero[0], zero[1], one[1])
            turn_changes.restore(Path(data_dir), "c1", root, 0)
            self.assertFalse((root / "link.txt").is_symlink())
            self.assertEqual((root / "real.txt").read_text(encoding="utf-8"), "keep\n")


class PreviewDeniedPortsTest(unittest.TestCase):
    def test_debug_and_database_ports_are_denied(self) -> None:
        for port in (9222, 5432, 6379):
            self.assertIn(port, preview.PreviewStore.DENIED_PORTS)
        self.assertNotIn(3000, preview.PreviewStore.DENIED_PORTS)


class TranslationValuesTest(unittest.TestCase):
    def test_a_missing_value_does_not_cut_the_sentence(self) -> None:
        self.assertEqual(i18n.t("a {} b {} c", 1), "a 1 b  c")
        self.assertEqual(i18n.t("a {} b", 1), "a 1 b")


class ClassifyErrorTest(unittest.TestCase):
    def test_a_line_number_or_a_file_name_is_not_a_quota_error(self) -> None:
        from loro_api import quota_errors
        for text in ("Error: parse failure at foo.py line 429", "Command failed\nsrc/quota.ts not found"):
            self.assertNotEqual(quota_errors.classify_error(text), "quota", text)

    def test_real_limit_messages_still_are(self) -> None:
        from loro_api import quota_errors
        for text in ("HTTP 429 Too Many Requests", "status: 429", "You've hit your usage limit", "RESOURCE_EXHAUSTED: quota exceeded"):
            self.assertEqual(quota_errors.classify_error(text), "quota", text)


class DeleteSaysWhereItWentTest(unittest.TestCase):
    def test_without_a_trash_the_answer_says_it_was_permanent(self) -> None:
        from unittest import mock

        from loro_api import workspace
        with tempfile.TemporaryDirectory() as folder:
            target = Path(folder) / "a.txt"
            target.write_text("x", encoding="utf-8")
            with mock.patch.object(workspace, "move_to_trash", return_value=False):
                self.assertFalse(workspace.delete(target))
            self.assertFalse(target.exists())
            other = Path(folder) / "b.txt"
            other.write_text("y", encoding="utf-8")
            with mock.patch.object(workspace, "move_to_trash", return_value=True):
                self.assertTrue(workspace.delete(other))


if __name__ == "__main__":
    unittest.main()
