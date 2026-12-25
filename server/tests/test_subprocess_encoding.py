"""21-dic: on Windows, reading a program's output as text without saying how decodes it with the code page (cp1252):
Codex's «🎉» came out as «ðŸŽ‰», and a byte cp1252 does not know (a «ü» from `cmd` in a path) stops the read with an
error. Every call that reads output as text says its encoding: UTF-8 for git, gh, npm, the engines and the agent's
commands; «oem» for Windows' own `cmd` and `winget`; pip's own locale; and none breaks on a byte it does not know (`errors`)."""

import ast
import unittest
from pathlib import Path

PACKAGE = Path(__file__).resolve().parents[1] / "loro_api"


def unsaid() -> list[str]:
    found = []
    for path in sorted(PACKAGE.rglob("*.py")):
        for node in ast.walk(ast.parse(path.read_text(encoding="utf-8"))):
            if not isinstance(node, ast.Call):
                continue
            words = {k.arg: k.value for k in node.keywords if k.arg}
            text = words.get("text", words.get("universal_newlines"))
            if isinstance(text, ast.Constant) and text.value is True and not {"encoding", "errors"} <= words.keys():
                found.append(f"{path.relative_to(PACKAGE)}:{node.lineno}")
    return found


class SubprocessEncodingTests(unittest.TestCase):
    def test_every_text_read_of_a_program_says_its_encoding(self) -> None:
        self.assertEqual(unsaid(), [])


if __name__ == "__main__":
    unittest.main()
