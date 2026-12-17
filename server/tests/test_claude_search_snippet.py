import unittest

from loro_api.adapters.claude import ClaudeAdapter


class SearchSnippetTests(unittest.TestCase):
    def test_the_extract_never_shows_the_hidden_marks_of_a_proposal(self) -> None:
        text = "Hecho, lo dejo anotado.\n[[LORO:memory turn=abc scope=project category=otro]]\nuna regla\n[[/LORO]]"
        session = {"title": "t", "messages": [{"role": "assistant", "text": text}]}
        snippet = ClaudeAdapter._search_snippet("anotado", session)
        self.assertEqual(snippet, "Hecho, lo dejo anotado.")
        self.assertEqual(ClaudeAdapter._search_snippet("regla", session), "")


if __name__ == "__main__":
    unittest.main()
