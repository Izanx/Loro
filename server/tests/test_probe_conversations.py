"""The conversations of the capability probes are Loro's own: the owner's list does not show them."""

import unittest

from loro_api.routes.conversation_list import is_probe_conversation


class ProbeConversationTests(unittest.TestCase):
    def test_a_conversation_in_a_probe_folder_is_not_listed(self) -> None:
        folder = "/private/var/folders/c5/x/T/loro-prueba-2gnedb1n"
        self.assertTrue(is_probe_conversation({"id": "1", "workdir": folder}))
        self.assertTrue(is_probe_conversation({"id": "1", "workdir": folder + "/"}))

    def test_the_owners_conversations_stay(self) -> None:
        self.assertFalse(is_probe_conversation({"id": "1", "workdir": "/Users/yo/proyectos/VoxNode"}))
        self.assertFalse(is_probe_conversation({"id": "1", "workdir": ""}))
        self.assertFalse(is_probe_conversation({"id": "1"}))


if __name__ == "__main__":
    unittest.main()
