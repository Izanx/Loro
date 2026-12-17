"""The prompt library only uses dialog helpers and styles that exist."""

import re
import unittest
from pathlib import Path

STATIC = Path(__file__).resolve().parents[1] / "loro_api" / "web" / "static"


class PromptPanelContractTests(unittest.TestCase):
    def test_uses_existing_dialog_functions_and_styles(self) -> None:
        dialog = (STATIC / "dialog.js").read_text(encoding="utf-8")
        prompts = (STATIC / "prompts.js").read_text(encoding="utf-8")
        # dialog.js also holds LoroToast: only LoroDialog's own exports count.
        own = dialog.split("window.LoroToast", 1)[0]
        exported = set(re.findall(r"\w+", own.rsplit("return {", 1)[1].split("}", 1)[0]))
        styles = set(re.findall(r"^    (\w+):", dialog.split("const ui = {", 1)[1].split("\n  };", 1)[0], re.M))
        self.assertLessEqual(set(re.findall(r"LoroDialog\.(\w+)\b", prompts)) - {"ui"}, exported)
        self.assertLessEqual(set(re.findall(r"\bui\.(\w+)", prompts)), styles)


if __name__ == "__main__":
    unittest.main()
