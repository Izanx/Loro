"""Every server text written with `i18n.t()` has its Spanish, so a new one is not forgotten."""

import ast
import unittest
from pathlib import Path

from loro_api import i18n

SERVER = Path(__file__).resolve().parents[1] / "loro_api"
# Names that are the same in both languages.
SAME = {"Loro", "OpenCode", "Codex"}


class ServerTextTests(unittest.TestCase):
    def setUp(self) -> None:
        self.addCleanup(i18n.set_language, "es")

    def test_every_text_is_translated(self) -> None:
        missing = set()
        for path in SERVER.rglob("*.py"):
            for node in ast.walk(ast.parse(path.read_text(encoding="utf-8"))):
                if (isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute) and node.func.attr in ("t", "mark")
                        and getattr(node.func.value, "id", "") == "i18n" and isinstance(node.args[0], ast.Constant)):
                    text = node.args[0].value
                    if text not in i18n._server_texts() and text not in SAME:
                        missing.add(text)
        self.assertEqual(missing, set())

    def test_fixed_error_texts_have_their_spanish(self) -> None:
        """`detail="…"` and `raise X("…")` with a plain text are shown to the user: each is in `errors_es.txt`."""
        known = i18n._errors()
        internal = {"Truncated varint", "not 16-bit audio", "unusual sample rate", "voice"}
        missing = set()
        for path in SERVER.rglob("*.py"):
            for node in ast.walk(ast.parse(path.read_text(encoding="utf-8"))):
                texts = []
                if isinstance(node, ast.keyword) and node.arg == "detail" and isinstance(node.value, ast.Constant):
                    texts.append(node.value.value)
                if (isinstance(node, ast.Raise) and isinstance(node.exc, ast.Call) and node.exc.args
                        and isinstance(node.exc.args[0], ast.Constant)):
                    texts.append(node.exc.args[0].value)
                for text in texts:
                    asset = isinstance(text, str) and text.endswith((".html not found", ".png not found", ".js not found", ".webmanifest not found"))
                    if isinstance(text, str) and text not in known and text not in i18n._server_texts() \
                            and text not in internal and not asset:
                        missing.add(text)
        self.assertEqual(missing, set())

    def test_values_are_filled_in_both_languages(self) -> None:
        i18n.set_language("en")
        self.assertEqual(i18n.t("{} is not installed on the server.", "Codex"), "Codex is not installed on the server.")
        i18n.set_language("es")
        self.assertEqual(i18n.t("{} is not installed on the server.", "Codex"), "Codex no está instalado en el servidor.")


if __name__ == "__main__":
    unittest.main()
