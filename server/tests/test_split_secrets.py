"""SVR-02 y SGF-05: los secretos de proyecto no salen partidos en trozos del flujo ni se guardan si no se pueden ocultar."""

import tempfile
import unittest
from pathlib import Path

from loro_api import project_secrets
from loro_api.project_secrets import SplitSecretGuard

SECRETS = {"API_KEY": "sk-live-abcdef123456"}


def stream(guard: SplitSecretGuard, pieces: list[str]) -> str:
    out: list[str] = []
    for piece in pieces:
        out += [e["text"] for e in guard.push({"type": "delta", "text": piece})]
    out += [e["text"] for e in guard.flush()]
    return "".join(out)


class SplitSecretGuardTest(unittest.TestCase):
    def test_a_secret_cut_in_two_deltas_is_hidden(self) -> None:
        text = stream(SplitSecretGuard(SECRETS), ["la clave es sk-li", "ve-abcdef123456 y listo"])
        self.assertNotIn("sk-live", text)
        self.assertNotIn("abcdef123456", text)
        self.assertIn("«API_KEY»", text)
        self.assertTrue(text.startswith("la clave es ") and text.endswith(" y listo"))

    def test_a_secret_cut_in_many_tiny_pieces_is_hidden(self) -> None:
        text = stream(SplitSecretGuard(SECRETS), list("x sk-live-abcdef123456 x"))
        self.assertEqual(text, "x «API_KEY» x")

    def test_ordinary_text_is_not_changed_nor_lost(self) -> None:
        pieces = ["Hola ", "mundo, sk-l", "o que tal"]
        self.assertEqual(stream(SplitSecretGuard(SECRETS), pieces), "".join(pieces))

    def test_only_the_possible_secret_start_is_held_back(self) -> None:
        guard = SplitSecretGuard(SECRETS)
        out = guard.push({"type": "delta", "text": "texto normal sk-li"})
        self.assertEqual(out[0]["text"], "texto normal ")

    def test_other_events_flush_what_was_held_before_them(self) -> None:
        guard = SplitSecretGuard(SECRETS)
        guard.push({"type": "delta", "text": "fin sk-l"})
        out = guard.push({"type": "done", "response": "fin sk-l"})
        self.assertEqual([e["type"] for e in out], ["delta", "done"])
        self.assertEqual(out[0]["text"], "sk-l")

    def test_each_speaker_keeps_its_own_tail(self) -> None:
        guard = SplitSecretGuard(SECRETS)
        guard.push({"type": "delta", "text": "sk-li", "agent_role": "a"})
        out = guard.push({"type": "delta", "text": "hola", "agent_role": "b"})
        self.assertEqual(out[0]["text"], "hola")

    def test_without_secrets_events_pass_untouched(self) -> None:
        event = {"type": "delta", "text": "abc"}
        self.assertEqual(SplitSecretGuard({}).push(event), [event])


class ExportsHideProjectSecretsTest(unittest.TestCase):
    def test_known_secrets_include_the_project_values(self) -> None:
        from loro_api.handoff import redact_secrets

        with tempfile.TemporaryDirectory() as tmp:
            project_secrets.configure(Path(tmp))
            project_secrets.set_secret(tmp, "API_KEY", "sk-live-abcdef123456")
            text, count = redact_secrets("la clave: sk-live-abcdef123456", known_secrets=project_secrets.known_with("tok"))
            self.assertNotIn("sk-live", text)
            self.assertGreaterEqual(count, 1)


class WorktreeKeyTest(unittest.TestCase):
    """ORC-16: only a real worktree of a checkout gets that checkout's secrets."""

    def test_a_forged_git_file_does_not_borrow_another_projects_secrets(self) -> None:
        import subprocess

        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp).resolve()
            repo = root / "repo"
            repo.mkdir()
            run = lambda *a: subprocess.run(["git", "-C", str(repo), *a], check=True, capture_output=True)  # noqa: E731
            run("init", "-q", "-b", "main")
            run("-c", "user.name=t", "-c", "user.email=t@x", "commit", "-q", "--allow-empty", "-m", "base")
            real = root / "wt"
            run("worktree", "add", "-q", str(real))
            hostile = root / "hostile"
            hostile.mkdir()
            (hostile / ".git").write_text(f"gitdir: {repo}/.git/worktrees/wt\n", encoding="utf-8")  # points at the repo's admin folder
            self.assertEqual(project_secrets._key(real), repo)
            self.assertEqual(project_secrets._key(hostile), hostile)


class ShortSecretTest(unittest.TestCase):
    def test_a_value_that_could_not_be_hidden_is_refused(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            project_secrets.configure(Path(tmp))
            with self.assertRaises(ValueError):
                project_secrets.set_secret(tmp, "PIN_CODE", "1234")
            project_secrets.set_secret(tmp, "PIN_CODE", "123456")
            self.assertEqual(project_secrets.values_for(tmp), {"PIN_CODE": "123456"})
            project_secrets.set_secret(tmp, "PIN_CODE", "")  # removing still works


if __name__ == "__main__":
    unittest.main()
