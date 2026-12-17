import unittest

from loro_api.engines import TITLE_MAX_CHARS, generate_smart_title
from loro_api.knowledge_context import extract_title, title_request


class AgentTitleTest(unittest.TestCase):
    def test_long_titles_keep_up_to_the_limit(self) -> None:
        title = generate_smart_title("Crea_el_archivo_hola2.txt_con_la_palabra_hola_dentro y más cosas")
        self.assertLessEqual(len(title), TITLE_MAX_CHARS)
        self.assertGreater(len(title), 45 - 1)

    def test_title_block_is_read_and_removed(self) -> None:
        turn = "a" * 32
        answer = f"Hecho.\n\n[[LORO:title turn={turn}]]\nRevisar el login\n[[/LORO]]"
        clean, title = extract_title(answer, turn)
        self.assertEqual(clean, "Hecho.")
        self.assertEqual(title, "Revisar el login")

    def test_title_of_another_turn_is_ignored(self) -> None:
        answer = "Hecho.\n[[LORO:title turn=" + "b" * 32 + "]]\nX\n[[/LORO]]"
        self.assertEqual(extract_title(answer, "a" * 32), (answer, ""))

    def test_request_mentions_the_turn(self) -> None:
        self.assertIn("turn=" + "c" * 32, title_request("c" * 32))


if __name__ == "__main__":
    unittest.main()
