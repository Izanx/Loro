"""`/tests` and `/lint`: which command runs."""

import asyncio
import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from test_terminal_socket import wait_dead

from loro_api import commands
from loro_api.config import ServerConfig


class LocalActionTests(unittest.TestCase):
    def setUp(self) -> None:
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name).resolve()
        (self.root / "gradlew").write_text("", encoding="utf-8")
        (self.root / "app").mkdir()
        (self.root / "app" / "build.gradle.kts").write_text('create("play")', encoding="utf-8")
        (self.root / "server" / "tests").mkdir(parents=True)
        (self.root / "server" / "requirements.txt").write_text("", encoding="utf-8")
        self.ran: list[str] = []

    def execute(self, command: str, saved: dict | None = None) -> dict:
        async def fake(_workdir: str, shell: str, timeout: float = 0) -> tuple[int, str]:
            self.ran.append(shell)
            return 0, "ok"

        with patch.object(commands, "_run_shell_action", fake):
            return asyncio.run(
                commands.execute_local_command(command, "agy", str(self.root), ServerConfig(), saved)
            )

    def test_detected_tests_run_even_with_descriptive_names(self) -> None:
        self.execute("/tests")
        self.assertEqual(len(self.ran), 2)
        self.assertIn("testPlayDebugUnitTest", self.ran[0])
        self.assertIn("unittest", self.ran[1])

    def test_saved_command_wins(self) -> None:
        self.execute("/tests", {"tests": {"command": "make check", "confirm": False}})
        self.assertEqual(self.ran, ["make check"])

    def test_command_that_needs_confirmation_does_not_run(self) -> None:
        result = self.execute("/lint", {"lint": {"command": "make lint", "confirm": True}})
        self.assertEqual(self.ran, [])
        self.assertIn("sin confirmar", result["text"])

    def test_project_without_commands_says_so(self) -> None:
        result = self.execute("/lint")
        self.assertEqual(self.ran, [])
        self.assertIn("No hay comando", result["text"])


@unittest.skipIf(os.name != "posix", "process groups and POSIX shell")
class ShellActionTests(unittest.TestCase):
    def test_timeout_also_stops_what_the_command_started(self) -> None:
        with tempfile.TemporaryDirectory() as folder:
            marker = Path(folder) / "orphan"
            pid_file = Path(folder) / "child.pid"

            async def scenario() -> int:
                code, _ = await commands._run_shell_action(
                    folder, f'(sleep 1; touch "{marker}") & echo $! > "{pid_file}"; wait', timeout=0.3,
                )
                self.assertTrue(await wait_dead(int(pid_file.read_text(encoding="utf-8"))), "the shell action's child survived the timeout")
                return code

            self.assertEqual(asyncio.run(scenario()), 124)
            self.assertFalse(marker.exists())

    def test_long_output_keeps_the_end(self) -> None:
        code, out = asyncio.run(commands._run_shell_action(".", "seq 1 5000; echo FINAL; exit 3"))
        self.assertEqual(code, 3)
        self.assertTrue(out.endswith("FINAL"))


class PromptCommandNameTests(unittest.TestCase):
    def test_prompts_never_repeat_a_command(self) -> None:
        saved = [{"id": str(n), "title": title, "content": "x"}
                 for n, title in enumerate(("Tests", "tests", "Revisar ¿PR? <b>/x", "¿¿"))]
        names = [c["cmd"] for c in commands.list_commands_for_engine("claude", saved)]
        self.assertEqual(len(names), len(set(names)))
        self.assertIn("/tests-prompt", names)
        self.assertIn("/revisar-pr-b-x", names)
        self.assertIn("/prompt", names)


class EngineCommandTests(unittest.TestCase):
    def test_only_the_engine_own_commands_travel_bare(self) -> None:
        self.assertTrue(commands.is_engine_command("claude", "/compact "))
        for name in ("/context", "/cost", "/mcp", "/review 12", "/security-review", "/init"):
            self.assertTrue(commands.is_engine_command("claude", name), name)
        self.assertTrue(commands.is_engine_command("agy", "/plan revisa el inicio"))
        for engine, prompt in (("claude", "explica /compact"), ("claude", "/estado"), ("opencode", "/plan"),
                               ("claude", "/Users/x/archivo.txt"), ("claude", "")):
            self.assertFalse(commands.is_engine_command(engine, prompt), (engine, prompt))


if __name__ == "__main__":
    unittest.main()
