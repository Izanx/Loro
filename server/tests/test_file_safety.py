"""Everything that writes, restores or hands out the user's files."""

import io
import json
import stat
import tempfile
import unittest
import zipfile
from pathlib import Path
from unittest import mock

from posix_only import needs_symlinks, posix_only

from loro_api import workspace
from loro_api.adapters.codex_changes import CodexChanges, read_rollout_patches
from loro_api.protected_paths import is_protected


def mode(path: Path) -> int:
    return stat.S_IMODE(path.stat().st_mode)


class TempProject(unittest.TestCase):
    def setUp(self) -> None:
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name).resolve()

    def write(self, relative: str, content: str = "hola\n") -> Path:
        path = self.root / relative
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(content, encoding="utf-8")
        return path


class ProtectedPathTests(unittest.TestCase):
    def test_credentials_are_protected_whatever_the_capitals(self) -> None:
        home = Path.home()
        for relative in (".ssh/id_ed25519", ".SSH/id_ed25519", ".Aws/Credentials", "library/keychains/login.keychain-db",
                         ".Codex/AUTH.json", ".NETRC"):
            self.assertTrue(is_protected(home / relative), relative)

    def test_neighbouring_names_are_not_protected(self) -> None:
        home = Path.home()
        for relative in (".sshkeys-doc/readme", "proyecto/.ssh.txt", ".npmrc-ejemplo", "Documentos/notas.md"):
            self.assertFalse(is_protected(home / relative), relative)

    @needs_symlinks()

    def test_a_link_into_a_credential_folder_stays_protected(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            link = Path(tmp) / "inocente"
            link.symlink_to(Path.home() / ".ssh")
            self.assertTrue(is_protected(link / "id_ed25519"))


class WorkspacePathTests(TempProject):
    def test_escapes_are_rejected(self) -> None:
        for relative in ("../fuera", "a/../../fuera", "/etc/passwd"):
            with self.assertRaises(ValueError, msg=relative):
                workspace.workspace_path(self.root, relative)

    def test_git_folder_cannot_be_written_in_any_capitals(self) -> None:
        for relative in (".git/hooks/pre-commit", ".GIT/hooks/pre-commit", "sub/.Git/config"):
            with self.assertRaises(ValueError, msg=relative):
                workspace.workspace_path(self.root, relative, write=True)
        self.assertTrue(workspace.workspace_path(self.root, ".gitignore", write=True))
        self.assertTrue(workspace.workspace_path(self.root, ".github/ci.yml", write=True))

    @needs_symlinks()

    def test_links_leaving_the_project_are_rejected(self) -> None:
        (self.root / "salida").symlink_to(Path.home())
        with self.assertRaises(ValueError):
            workspace.workspace_path(self.root, "salida/.zshrc")
        self.write("real.txt")
        (self.root / "enlace.txt").symlink_to(self.root / "real.txt")
        with self.assertRaises(ValueError):
            workspace.workspace_path(self.root, "enlace.txt", write=True)
        with self.assertRaises(ValueError):
            workspace.workspace_path(self.root, "", write=True)


class WorkspaceFileTests(TempProject):
    @needs_symlinks()
    def test_listing_hides_dot_files_and_links_and_pages(self) -> None:
        self.write("b.txt")
        self.write("A.txt")
        self.write(".env")
        (self.root / "zeta").mkdir()
        (self.root / "link").symlink_to(self.root / "b.txt")
        page = workspace.list_entries(self.root, "", "", False, 0, 2)
        self.assertEqual([e["name"] for e in page["entries"]], ["zeta", "A.txt"])
        self.assertEqual(page["next_offset"], 2)
        rest = workspace.list_entries(self.root, "", "", False, 2, 10)
        self.assertEqual([e["name"] for e in rest["entries"]], ["b.txt"])
        self.assertIsNone(rest["next_offset"])
        self.assertIn(".env", [e["name"] for e in workspace.list_entries(self.root, "", "", True, 0, 20)["entries"]])
        self.assertEqual([e["name"] for e in workspace.list_entries(self.root, "", "a.T", False, 0, 20)["entries"]], ["A.txt"])
        with self.assertRaises(FileNotFoundError):
            workspace.list_entries(self.root, "b.txt", "", False, 0, 5)

    @posix_only("0600 permission bits")
    def test_saving_keeps_permissions_and_detects_conflicts(self) -> None:
        path = self.write("run.sh", "echo 1\n")
        path.chmod(0o755)
        revision = workspace.read_text(path)["revision"]
        new = workspace.save_text(path, "echo 2\n", revision)["revision"]
        self.assertEqual(path.read_text(encoding="utf-8"), "echo 2\n")
        self.assertEqual(mode(path), 0o755)
        with self.assertRaises(workspace.WorkspaceConflict):
            workspace.save_text(path, "echo 3\n", revision)
        self.assertEqual(workspace.read_text(path)["revision"], new)
        self.assertEqual(list(self.root.iterdir()), [path])

    def test_binary_and_non_utf8_files_are_not_edited(self) -> None:
        (self.root / "bin").write_bytes(b"a\0b")
        (self.root / "latin").write_bytes(b"a\xf1o")
        for name in ("bin", "latin"):
            with self.assertRaises(ValueError, msg=name):
                workspace.read_text(self.root / name)

    @posix_only("POSIX permission bits (0o644 / 0o755)")
    def test_upload_creates_a_normal_file_and_never_overwrites(self) -> None:
        target = self.root / "subido.txt"
        workspace.upload_file(target, io.BytesIO(b"uno"))
        self.assertEqual((target.read_bytes(), mode(target)), (b"uno", 0o644))
        with self.assertRaises(FileExistsError):
            workspace.upload_file(target, io.BytesIO(b"dos"))
        self.assertEqual(target.read_bytes(), b"uno")
        self.assertEqual(list(self.root.iterdir()), [target])

    def test_upload_works_on_volumes_without_hard_links(self) -> None:
        target = self.root / "exfat.txt"
        with mock.patch.object(workspace.os, "link", side_effect=OSError(45, "Operation not supported")):
            workspace.upload_file(target, io.BytesIO(b"uno"))
            with self.assertRaises(FileExistsError):
                workspace.upload_file(target, io.BytesIO(b"dos"))
        self.assertEqual(target.read_bytes(), b"uno")
        self.assertEqual(list(self.root.iterdir()), [target])

    def test_upload_over_the_limit_leaves_nothing(self) -> None:
        with self.assertRaises(workspace.WorkspaceTooLarge):
            workspace.upload_file(self.root / "grande", io.BytesIO(b"x" * 20), max_bytes=10)
        self.assertEqual(list(self.root.iterdir()), [])

    @needs_symlinks()

    def test_archive_leaves_out_git_data_and_links(self) -> None:
        self.write("p/a.txt")
        self.write("p/.git/config", "secreto")
        self.write("p/.GIT2/x")
        (self.root / "p" / "fuera").symlink_to(Path.home() / ".zshrc")
        with tempfile.TemporaryDirectory() as out:
            zipped = Path(out) / "a.zip"
            workspace.make_archive(self.root, ["p"], zipped)
            names = set(zipfile.ZipFile(zipped).namelist())
            self.assertIn("p/a.txt", names)
            self.assertFalse([n for n in names if ".git/" in n.lower() or n.endswith("fuera")])
            with self.assertRaises(workspace.WorkspaceTooLarge):
                workspace.make_archive(self.root, ["p"], Path(out) / "b.zip", max_entries=0)
            with self.assertRaises(ValueError):
                workspace.make_archive(self.root, [""], Path(out) / "c.zip")


def change(path: str, kind: str, diff: str, move: str | None = None) -> dict:
    return {"path": path, "kind": {"type": kind, "movePath": move}, "diff": diff}


def turns(*changes: dict) -> list[dict]:
    return [{"items": [{"type": "fileChange", "status": "completed", "id": str(i), "changes": [c]}]}
            for i, c in enumerate(changes)]


class RejectAgentChangesTests(TempProject):
    def reject(self, target: str, *changes: dict) -> None:
        CodexChanges(str(self.root), turns(*changes)).reject(target, set(), set())

    @posix_only("POSIX permission bits (0o644 / 0o755)")
    def test_an_edit_is_undone_and_keeps_permissions(self) -> None:
        path = self.write("a.sh", "uno\nDOS\n")
        path.chmod(0o755)
        self.reject("a.sh", change("a.sh", "update", "@@ -1,2 +1,2 @@\n uno\n-dos\n+DOS\n"))
        self.assertEqual((path.read_text(encoding="utf-8"), mode(path)), ("uno\ndos\n", 0o755))

    def test_a_new_file_is_removed_even_after_being_edited(self) -> None:
        path = self.write("n.txt", "B\n")
        self.reject("n.txt", change("n.txt", "add", "a\n"), change("n.txt", "update", "@@ -1 +1 @@\n-a\n+B\n"))
        self.assertFalse(path.exists())

    def test_a_file_with_windows_line_endings_is_reverted_and_keeps_them(self) -> None:
        path = self.root / "w.txt"
        path.write_bytes(b"uno\r\nDOS\r\n")
        self.reject("w.txt", change("w.txt", "update", "@@ -1,2 +1,2 @@\n uno\n-dos\n+DOS\n"))
        self.assertEqual(path.read_bytes(), b"uno\r\ndos\r\n")
        added = self.root / "n.txt"
        added.write_bytes(b"a\r\n")
        self.reject("n.txt", change("n.txt", "add", "a\n"))
        self.assertFalse(added.exists())

    def test_a_file_with_both_kinds_of_line_ending_never_has_other_lines_changed(self) -> None:
        path = self.root / "m.txt"
        original = b"uno\r\nDOS\nfin\r\n"
        path.write_bytes(original)
        try:
            self.reject("m.txt", change("m.txt", "update", "@@ -1,2 +1,2 @@\n uno\n-dos\n+DOS\n"))
        except ValueError:
            self.assertEqual(path.read_bytes(), original)  # refused, and left as it was
        else:
            self.assertTrue(path.read_bytes().endswith(b"fin\r\n"))  # the lines outside the patch keep their endings

    @posix_only("POSIX permission bits (0o644 / 0o755)")
    def test_a_deleted_file_comes_back_with_its_folder(self) -> None:
        self.reject("borrado/dentro.txt", change("borrado/dentro.txt", "delete", "hola\n"))
        restored = self.root / "borrado" / "dentro.txt"
        self.assertEqual((restored.read_text(encoding="utf-8"), mode(restored)), ("hola\n", 0o644))

    def test_the_users_later_edits_are_never_overwritten(self) -> None:
        path = self.write("a.txt", "otra cosa\n")
        for patch in (change("a.txt", "update", "@@ -1 +1 @@\n-uno\n+dos\n"), change("a.txt", "add", "dos\n"),
                      change("a.txt", "delete", "uno\n")):
            with self.assertRaises(ValueError, msg=patch["kind"]["type"]):
                self.reject("a.txt", patch)
            self.assertEqual(path.read_text(encoding="utf-8"), "otra cosa\n")

    @needs_symlinks()

    def test_outside_paths_links_and_renames_are_refused(self) -> None:
        with self.assertRaises(ValueError):
            self.reject("../fuera.txt", change("../fuera.txt", "add", "x"))
        self.write("real.txt", "x\n")
        (self.root / "l.txt").symlink_to(self.root / "real.txt")
        with self.assertRaises(ValueError):
            self.reject("l.txt", change("l.txt", "add", "x\n"))
        self.assertEqual((self.root / "real.txt").read_text(encoding="utf-8"), "x\n")
        self.write("nuevo.txt")
        with self.assertRaises(ValueError):
            self.reject("viejo.txt", change("viejo.txt", "update", "@@ -1 +1 @@\n-a\n+b\n", "nuevo.txt"))

    def test_review_shows_status_and_hides_what_was_rejected(self) -> None:
        review = CodexChanges(str(self.root), turns(
            change("nuevo.txt", "add", "a\n"), change("viejo.txt", "delete", "b\n"),
            change("m.txt", "update", "@@ -1 +1 @@\n-a\n+b\n"), change("/etc/hosts", "add", "x"),
        ))
        shown = review.review(set(), set(), None)
        self.assertEqual({f["display_path"]: f["status"] for f in shown["files"]},
                         {"nuevo.txt": "A", "viejo.txt": "D", "m.txt": "M"})
        self.assertIn("+b", shown["diff"])
        approved = review.review(review.patch_keys("m.txt"), set(), None)
        self.assertTrue(next(f for f in approved["files"] if f["display_path"] == "m.txt")["approved"])
        left = review.review(set(), review.patch_keys("nuevo.txt"), None)
        self.assertNotIn("nuevo.txt", [f["display_path"] for f in left["files"]])

    def test_rollout_log_keeps_only_applied_patches(self) -> None:
        events = [
            {"type": "event_msg", "payload": {"type": "patch_apply_end", "success": True, "call_id": "1",
                                              "changes": {"a": {"type": "add", "content": "x"}}}},
            {"type": "event_msg", "payload": {"type": "patch_apply_end", "success": False, "call_id": "2",
                                              "changes": {"b": {"type": "add", "content": "x"}}}},
        ]
        log = self.write("rollout.jsonl", "\n".join([json.dumps(e) for e in events] + ['{"FileChange" roto']))
        patches = read_rollout_patches(log)
        self.assertEqual([p["id"] for p in patches], ["1"])
        self.assertEqual(patches[0]["changes"][0]["diff"], "x")


if __name__ == "__main__":
    unittest.main()
