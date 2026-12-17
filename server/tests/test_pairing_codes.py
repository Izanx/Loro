"""Pairing codes of the settings page (SEG-06): reused while valid, never piling up."""

import tempfile
import unittest
from pathlib import Path

from loro_api.devices import MAX_PAIRING_CODES, DeviceStore


class PairingCodeTests(unittest.TestCase):
    def setUp(self) -> None:
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.store = DeviceStore(Path(tmp.name) / "devices.json")

    def test_opening_the_settings_page_again_reuses_the_code(self) -> None:
        first = self.store.pairing_code_for_setup()
        again = self.store.pairing_code_for_setup()
        self.assertEqual(first["code"], again["code"])
        self.assertEqual(len(self.store._pairing_codes), 1)

    def test_codes_never_pile_up(self) -> None:
        for _ in range(MAX_PAIRING_CODES * 3):
            self.store.create_pairing_code()
        self.assertLessEqual(len(self.store._pairing_codes), MAX_PAIRING_CODES)

    def test_a_used_code_is_not_offered_again(self) -> None:
        code = self.store.pairing_code_for_setup()["code"]
        self.assertIsNotNone(self.store.exchange_pairing_code(code, name="movil"))
        self.assertNotEqual(self.store.pairing_code_for_setup()["code"], code)

    def test_clear_pairing_codes_removes_everything(self) -> None:
        self.store.create_pairing_code()
        self.store.create_pairing_code()
        self.assertEqual(self.store.clear_pairing_codes(), 2)
        self.assertEqual(len(self.store._pairing_codes), 0)

    def test_using_one_code_invalidates_all_others(self) -> None:
        first = self.store.create_pairing_code()
        second = self.store.create_pairing_code()
        self.store.exchange_pairing_code(first["code"], name="movil")
        self.assertIsNone(self.store.exchange_pairing_code(second["code"], name="tablet"))


if __name__ == "__main__":
    unittest.main()
