"""A repeated send is acknowledged, not run twice (CONV-03)."""

import unittest

from loro_api.sends import SendLedger


class SendLedgerTests(unittest.TestCase):
    def test_the_first_send_runs_and_the_repeat_does_not(self) -> None:
        ledger = SendLedger()
        self.assertTrue(ledger.claim("a1"))
        self.assertFalse(ledger.claim("a1"))
        self.assertTrue(ledger.claim("b2"))

    def test_only_recent_ids_are_kept(self) -> None:
        ledger = SendLedger(limit=2)
        ledger.claim("1")
        ledger.claim("2")
        ledger.claim("3")
        self.assertTrue(ledger.claim("1"), "the oldest id was forgotten, so it counts as new again")
        self.assertFalse(ledger.claim("3"))

    def test_the_same_id_from_another_socket_while_it_is_being_reserved_is_a_repeat(self) -> None:
        """REV10-M12: the phone reconnects and resends while the first send still creates its copy."""
        ledger = SendLedger()
        self.assertTrue(ledger.reserving("a1"))
        self.assertTrue(ledger.seen("a1"))
        self.assertFalse(ledger.reserving("a1"))
        ledger.done_reserving("a1")  # refused or finished without being accepted: it can be sent again
        self.assertTrue(ledger.reserving("a1"))
        ledger.done_reserving("a1")
        ledger.claim("a1")
        self.assertFalse(ledger.reserving("a1"))


if __name__ == "__main__":
    unittest.main()
