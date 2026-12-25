"""Sorting, duplicating, deleting to the Trash and uploading over what exists."""

import io
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from posix_only import needs_symlinks

from loro_api import i18n, workspace


class WorkspaceExplorerTests(unittest.TestCase):
    def setUp(self) -> None:
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name).resolve()
        (self.root / "dir").mkdir()
        (self.root / "b.txt").write_text("larguísimo contenido", encoding="utf-8")
        (self.root / "a.txt").write_text("x", encoding="utf-8")

    def names(self, sort: str) -> list[str]:
        return [e["name"] for e in workspace.list_entries(self.root, "", "", False, 0, 20, sort)["entries"]]

    def test_folders_stay_first_in_every_order(self) -> None:
        self.assertEqual(self.names("name"), ["dir", "a.txt", "b.txt"])
        self.assertEqual(self.names("size"), ["dir", "b.txt", "a.txt"])

    @needs_symlinks()

    def test_duplicating_never_follows_links_or_overwrites(self) -> None:
        label = i18n.t("copy")
        self.assertEqual(workspace.duplicate(self.root / "a.txt"), f"a {label}.txt")
        self.assertEqual(workspace.duplicate(self.root / "a.txt"), f"a {label} 2.txt")
        (self.root / "dir" / "enlace").symlink_to(self.root / "b.txt")
        copied = self.root / workspace.duplicate(self.root / "dir")
        self.assertTrue((copied / "enlace").is_symlink())

    def test_deleting_goes_to_the_trash_and_without_one_keeps_full_folders(self) -> None:
        (self.root / "dir" / "dentro").write_text("x", encoding="utf-8")
        with mock.patch.object(workspace, "move_to_trash", return_value=True) as trash:
            workspace.delete(self.root / "dir")
        trash.assert_called_once_with(self.root / "dir")
        with mock.patch.object(workspace, "move_to_trash", return_value=False):
            with self.assertRaises(ValueError):
                workspace.delete(self.root / "dir")
            workspace.delete(self.root / "a.txt")
        self.assertFalse((self.root / "a.txt").exists())

    def test_uploading_over_a_file_needs_to_be_asked_for(self) -> None:
        target = self.root / "a.txt"
        with self.assertRaises(FileExistsError):
            workspace.upload_file(target, io.BytesIO(b"nuevo"))
        self.assertEqual(target.read_text(encoding="utf-8"), "x")
        workspace.upload_file(target, io.BytesIO(b"nuevo"), replace=True)
        self.assertEqual(target.read_text(encoding="utf-8"), "nuevo")
        self.assertEqual(workspace.free_name(target).name, "a (2).txt")


if __name__ == "__main__":
    unittest.main()
