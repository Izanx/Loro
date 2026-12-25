"""Protected paths, upload limits and path containment (sprint «optimización», A5)."""

from __future__ import annotations

import io
import os
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from posix_only import needs_symlinks

from loro_api import protected_paths, workspace
from loro_api.engines import extract_send_files


class ProtectedPathsTests(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = tempfile.TemporaryDirectory()
        self.home = Path(self.tmp.name).resolve() / "home"
        (self.home / ".ssh").mkdir(parents=True)
        (self.home / ".ssh" / "id_ed25519").write_text("clave privada", encoding="utf-8")
        (self.home / ".aws").mkdir()
        (self.home / ".aws" / "credentials").write_text("secreto", encoding="utf-8")
        (self.home / ".npmrc").write_text("//registry:_authToken=x", encoding="utf-8")
        (self.home / ".codex").mkdir()
        (self.home / ".codex" / "auth.json").write_text('{"token": "secreto"}', encoding="utf-8")
        (self.home / ".local" / "share" / "opencode").mkdir(parents=True)
        (self.home / ".local" / "share" / "opencode" / "auth.json").write_text('{"token": "secreto"}', encoding="utf-8")
        (self.home / "proyecto").mkdir()
        (self.home / "proyecto" / "informe.md").write_text("hola", encoding="utf-8")
        self.data = Path(self.tmp.name).resolve() / "datos"
        (self.data / "worktrees" / "w1").mkdir(parents=True)
        (self.data / "config.json").write_text('{"api_token": "x"}', encoding="utf-8")
        (self.data / "worktrees" / "w1" / "salida.txt").write_text("de un ejecutor", encoding="utf-8")
        self.patches = [mock.patch.dict(os.environ, {"HOME": str(self.home), "USERPROFILE": str(self.home)}),
                        mock.patch.object(protected_paths, "_extra", []), mock.patch.object(protected_paths, "_allowed", [])]
        for patch in self.patches:
            patch.start()
        protected_paths.protect(self.data)
        protected_paths.allow(self.data / "worktrees")

    def tearDown(self) -> None:
        for patch in reversed(self.patches):
            patch.stop()
        self.tmp.cleanup()

    def test_credential_folders_files_and_the_data_dir_are_protected(self) -> None:
        for path in (self.home / ".ssh" / "id_ed25519", self.home / ".aws" / "credentials", self.home / ".npmrc",
                     self.home / ".codex" / "auth.json", self.home / ".local" / "share" / "opencode" / "auth.json",
                     self.data / "config.json"):
            self.assertTrue(protected_paths.is_protected(path), path)

    def test_normal_files_and_the_working_copies_are_not(self) -> None:
        for path in (self.home / "proyecto" / "informe.md", self.data / "worktrees" / "w1" / "salida.txt"):
            self.assertFalse(protected_paths.is_protected(path), path)

    @needs_symlinks()

    def test_a_symlink_or_dotdot_does_not_get_around_it(self) -> None:
        link = self.home / "proyecto" / "inocente.txt"
        link.symlink_to(self.home / ".ssh" / "id_ed25519")
        self.assertTrue(protected_paths.is_protected(link))
        sneaky = self.home / "proyecto" / ".." / ".ssh" / "id_ed25519"
        self.assertTrue(protected_paths.is_protected(sneaky))

    def test_send_file_refuses_protected_paths_and_says_so(self) -> None:
        registry: dict[str, Path] = {}
        text = (f"Aquí tienes.\n[[SEND_FILE:{self.home}/.ssh/id_ed25519]]\n"
                f"[[SEND_FILE:{self.home}/.codex/auth.json]]\n"
                f"[[SEND_FILE:{self.home}/proyecto/informe.md]]")
        cleaned, attachments = extract_send_files(text, registry)
        self.assertEqual([a["name"] for a in attachments], ["informe.md"])
        self.assertEqual([p.name for p in registry.values()], ["informe.md"])
        self.assertIn("No se envió «id_ed25519»", cleaned)
        self.assertIn("No se envió «auth.json»", cleaned)
        self.assertNotIn("SEND_FILE", cleaned)

    def test_only_standalone_markers_outside_code_are_attachments(self) -> None:
        path = self.home / "proyecto" / "informe.md"
        registry: dict[str, Path] = {}
        text = (f"Ejemplo: `[[SEND_FILE:{path}]]`\n"
                f"```text\n[[SEND_FILE:{path}]]\n```\n"
                f"> [[SEND_FILE:{path}]]\n"
                f"[[SEND_FILE:{path}]]")
        cleaned, attachments = extract_send_files(text, registry)
        self.assertEqual(len(attachments), 1)
        self.assertEqual(len(registry), 1)
        self.assertIn(f"Ejemplo: `[[SEND_FILE:{path}]]`", cleaned)
        self.assertIn(f"```text\n[[SEND_FILE:{path}]]\n```", cleaned)
        self.assertIn(f"> [[SEND_FILE:{path}]]", cleaned)

    def test_marker_forms_that_count_and_that_do_not(self) -> None:
        path = self.home / "proyecto" / "informe.md"
        accepted = {"sola": f"[[SEND_FILE:{path}]]", "con sangría de 3": f"   [[SEND_FILE:{path}]]",
                    "viñeta": f"- [[SEND_FILE:{path}]]", "espacios al final": f"[[SEND_FILE:{path}]]   "}
        for name, line in accepted.items():
            cleaned, attachments = extract_send_files(f"Hecho.\n{line}", {})
            self.assertEqual(len(attachments), 1, name)
            self.assertEqual(cleaned, "Hecho.", name)
        refused = {"en una frase": f"Aquí lo tienes [[SEND_FILE:{path}]]", "sangría de 4 (código)": f"    [[SEND_FILE:{path}]]",
                   "en negrita": f"**[[SEND_FILE:{path}]]**", "cita": f"> [[SEND_FILE:{path}]]"}
        for name, line in refused.items():
            cleaned, attachments = extract_send_files(f"Hecho.\n{line}", {})
            self.assertEqual(attachments, [], name)
            self.assertIn("SEND_FILE", cleaned, name)  # stays visible as plain text

    def test_a_missing_file_is_reported_not_swallowed(self) -> None:
        cleaned, attachments = extract_send_files(f"Listo.\n[[SEND_FILE:{self.home}/proyecto/no-existe.md]]", {})
        self.assertEqual(attachments, [])
        self.assertIn("No se envió «no-existe.md»: el archivo no existe", cleaned)

    def test_other_agents_credentials_are_protected_too(self) -> None:
        for relative in (".claude/.credentials.json", ".gemini/oauth_creds.json", ".config/opencode/auth.json"):
            target = self.home / relative
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_text("secreto", encoding="utf-8")
            self.assertTrue(protected_paths.is_protected(target), relative)

    def test_work_folders_of_the_data_dir_stay_reachable_but_the_rest_does_not(self) -> None:
        """Sandbox mode runs the turn in `sandbox_worktrees`: what the agent writes there must be sendable."""
        data = Path(self.tmp.name).resolve() / "datos2"
        for sub in ("worktrees", "sandbox_worktrees", "skills", "sandbox_patches"):
            (data / sub).mkdir(parents=True)
            (data / sub / "x.txt").write_text("x", encoding="utf-8")
        (data / "config.json").write_text("{}", encoding="utf-8")
        protected_paths.protect_data_dir(data)
        for sub in ("worktrees", "sandbox_worktrees", "skills"):
            self.assertFalse(protected_paths.is_protected(data / sub / "x.txt"), sub)  # sandbox_worktrees: before, refused
        self.assertTrue(protected_paths.is_protected(data / "config.json"))
        self.assertTrue(protected_paths.is_protected(data / "sandbox_patches" / "x.txt"))

    def test_is_within_is_not_a_string_prefix(self) -> None:
        brain = self.home / ".gemini" / "brain"
        brain.mkdir(parents=True)
        evil = self.home / ".gemini" / "brain-evil"
        evil.mkdir()
        self.assertTrue(protected_paths.is_within(brain / "a.md", brain))
        self.assertFalse(protected_paths.is_within(evil / "a.md", brain))  # the old startswith() let this through


class UploadLimitTests(unittest.TestCase):
    def test_upload_over_the_limit_is_refused_and_leaves_nothing(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            target = Path(tmp) / "grande.bin"
            with self.assertRaises(workspace.WorkspaceTooLarge):
                workspace.upload_file(target, io.BytesIO(b"x" * 3000), max_bytes=2048)
            self.assertFalse(target.exists())
            self.assertEqual(list(Path(tmp).iterdir()), [])  # no temporary file left behind

    def test_upload_within_the_limit_still_works(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            target = Path(tmp) / "bien.bin"
            workspace.upload_file(target, io.BytesIO(b"x" * 2048), max_bytes=2048)
            self.assertEqual(target.stat().st_size, 2048)

    def test_archive_over_its_limits_is_refused(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp).resolve() / "proyecto"
            root.mkdir()
            for i in range(5):
                (root / f"f{i}.txt").write_text("x" * 100, encoding="utf-8")
            out = Path(tmp) / "a.zip"
            with self.assertRaises(workspace.WorkspaceTooLarge):
                workspace.make_archive(root, [f"f{i}.txt" for i in range(5)], out, max_bytes=250)
            with self.assertRaises(workspace.WorkspaceTooLarge):
                workspace.make_archive(root, [f"f{i}.txt" for i in range(5)], out, max_entries=3)
            workspace.make_archive(root, ["f0.txt", "f1.txt"], out, max_bytes=250)  # within limits
            self.assertTrue(out.exists())


if __name__ == "__main__":
    unittest.main()
