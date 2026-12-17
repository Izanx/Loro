"""The context of a branched conversation: in order, without secrets and bounded (CONV-08)."""

import unittest

from loro_api import branching


class BranchContextTests(unittest.TestCase):
    def test_order_and_secrets(self) -> None:
        text = branching.branch_context([("user", "uno"), ("assistant", "la clave es abc123secreto"), ("system", "no")],
                                        ("abc123secreto",))
        self.assertLess(text.index("uno"), text.index("la clave"))
        self.assertNotIn("abc123secreto", text)
        self.assertNotIn("## system", text)

    def test_the_newest_messages_survive_the_limit(self) -> None:
        old = "viejo " * 10_000
        text = branching.branch_context([("user", old), ("assistant", "lo último")])
        self.assertIn("lo último", text)
        self.assertNotIn("viejo viejo", text)
        self.assertLessEqual(len(text), branching.MAX_CHARS + 200)


if __name__ == "__main__":
    unittest.main()
