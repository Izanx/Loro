"""CAP-23: the documents a turn creates reach the gallery of any engine, not only Antigravity's."""

import tempfile
import unittest
from pathlib import Path
from unittest import mock

from loro_api import turn_documents
from loro_api.artifact_gallery import ArtifactGallery


class TurnDocumentsTests(unittest.TestCase):
    def test_only_new_documents_are_listed(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "README.md").write_text("old", encoding="utf-8")
            before = turn_documents.snapshot(root)
            (root / "informe.md").write_text("new", encoding="utf-8")
            (root / "docs").mkdir()
            (root / "docs" / "plan.html").write_text("<p>plan</p>", encoding="utf-8")
            (root / "main.py").write_text("code is not a document", encoding="utf-8")
            (root / "README.md").write_text("changed, not new", encoding="utf-8")
            found = turn_documents.created(before, turn_documents.snapshot(root), root)
            self.assertEqual(sorted(Path(p).name for p in found), ["informe.md", "plan.html"])

    def test_the_chosen_kinds_decide_which_files_count(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            suffixes = turn_documents.suffixes_for(["csv", "svg", "nonsense"])
            before = turn_documents.snapshot(root, suffixes)
            for name in ("datos.csv", "dibujo.svg", "nota.md", "x.json"):
                (root / name).write_text("x", encoding="utf-8")
            found = turn_documents.created(before, turn_documents.snapshot(root, suffixes), root)
            self.assertEqual(sorted(Path(p).name for p in found), ["datos.csv", "dibujo.svg"])
        self.assertEqual(turn_documents.suffixes_for([]), frozenset())
        self.assertIn(".md", turn_documents.suffixes_for(None))

    def test_the_config_keeps_only_known_kinds_and_the_default_when_missing(self) -> None:
        from loro_api.config import _artifact_kinds
        self.assertEqual(_artifact_kinds(None), ["md", "html", "txt"])
        self.assertEqual(_artifact_kinds(["json", "md", "zzz"]), ["md", "json"])
        self.assertEqual(_artifact_kinds([]), [])

    def test_hidden_and_build_folders_are_left_alone(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            before = turn_documents.snapshot(root)
            for folder in (".git", "node_modules", "build", ".kotlin"):
                (root / folder).mkdir()
                (root / folder / "notes.md").write_text("x", encoding="utf-8")
            (root / ".secret.md").write_text("x", encoding="utf-8")
            self.assertEqual(turn_documents.created(before, turn_documents.snapshot(root), root), [])

    def test_a_folder_that_is_too_big_gives_up_instead_of_listing_everything(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            for i in range(5):
                (root / f"a{i}.txt").write_text("x", encoding="utf-8")
            old = turn_documents.MAX_ENTRIES
            turn_documents.MAX_ENTRIES = 3
            try:
                self.assertIsNone(turn_documents.snapshot(root))
            finally:
                turn_documents.MAX_ENTRIES = old
            self.assertEqual(turn_documents.created(None, {"a.md": 1}, root), [])

    def test_the_home_folder_is_never_walked(self) -> None:
        """It is not a project, and on macOS walking it stops at Music or Photos waiting for a permission."""
        with tempfile.TemporaryDirectory() as tmp, mock.patch.object(Path, "home", return_value=Path(tmp)):
            (Path(tmp) / "nota.md").write_text("x", encoding="utf-8")
            self.assertIsNone(turn_documents.snapshot(tmp))

    def test_many_folders_without_documents_also_run_out_of_time(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            for i in range(30):
                (Path(tmp) / f"d{i}").mkdir()
            with mock.patch.object(turn_documents.time, "monotonic", side_effect=[0.0, *([99.0] * 50)]):
                self.assertIsNone(turn_documents.snapshot(tmp))

    def test_the_gallery_keeps_the_reference(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            gallery = ArtifactGallery(Path(tmp) / "gallery.json")
            project = str(Path(tmp) / "proj")
            gallery.record(project, str(Path(project) / "informe.md"), "", "conv-1", "claude")
            rows = gallery.listing(project)
            self.assertEqual((rows[0]["name"], rows[0]["engine"]), ("informe.md", "claude"))
            self.assertFalse(rows[0]["exists"])


if __name__ == "__main__":
    unittest.main()
