"""Review SEC-04: with TLS asked for and no certificate, the server does not open the network in plain HTTP."""

from __future__ import annotations

import unittest

from loro_api import tls
from loro_api.tls import listen_host


class ListenHostTests(unittest.TestCase):
    def test_no_certificate_keeps_the_server_on_this_computer(self) -> None:
        self.assertEqual(listen_host("0.0.0.0", "self_signed", None), "127.0.0.1")
        self.assertEqual(listen_host("192.168.1.20", "custom", ""), "127.0.0.1")

    def test_a_certificate_or_an_explicit_off_changes_nothing(self) -> None:
        self.assertEqual(listen_host("0.0.0.0", "self_signed", "/data/cert.pem"), "0.0.0.0")
        self.assertEqual(listen_host("0.0.0.0", "off", None), "0.0.0.0")  # the owner chose plain HTTP

    def test_the_fallback_is_remembered_so_the_setup_page_and_the_tray_can_say_so(self) -> None:
        # SEC-04: the owner is told, not only the log.
        self.assertEqual(listen_host("0.0.0.0", "self_signed", None), "127.0.0.1")
        self.assertEqual(tls.fallback_host(), "0.0.0.0")
        self.assertEqual(listen_host("0.0.0.0", "self_signed", "/cert.pem"), "0.0.0.0")
        self.assertEqual(tls.fallback_host(), "")

    def test_this_computer_is_never_moved(self) -> None:
        self.assertEqual(listen_host("127.0.0.1", "self_signed", None), "127.0.0.1")
        self.assertEqual(listen_host("::1", "custom", None), "::1")


if __name__ == "__main__":
    unittest.main()
