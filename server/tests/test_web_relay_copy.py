"""REV10-A9: «Continue with another agent» read `forceCopy` from another function and died after preparing the relay."""

import re
import unittest
from pathlib import Path

RELAY = Path(__file__).resolve().parents[1] / "loro_api" / "web" / "static" / "relay.js"


def function_body(source: str, name: str) -> tuple[str, str]:
    match = re.search(rf"\n  function {name}\(([^)]*)\) \{{\n", source)
    assert match is not None
    end = source.index("\n  }\n", match.end())
    return match.group(1), source[match.end():end]


class RelayCopyTests(unittest.TestCase):
    def test_render_form_gets_the_copy_choice_it_uses(self) -> None:
        source = RELAY.read_text(encoding="utf-8")
        params, body = function_body(source, "renderForm")
        self.assertIn("forceCopy", body)
        self.assertIn("forceCopy", params)
        self.assertIn("renderForm(source, targets, preview, reason, forceCopy)", source)


if __name__ == "__main__":
    unittest.main()
