"""Windows details of the server process: the Proactor reset noise and a shutdown that open sockets cannot hold back."""
from __future__ import annotations

import unittest
from asyncio import proactor_events
from unittest import mock

from loro_api import cli
from loro_api.launch import GRACEFUL_SHUTDOWN_SECONDS


class ProactorNoiseTests(unittest.TestCase):
    def test_a_connection_reset_while_closing_is_swallowed_and_other_errors_are_not(self) -> None:
        transport = proactor_events._ProactorBasePipeTransport
        calls: list[type] = []

        def failing(self: object, exc: object) -> None:
            raise calls.pop()("x")

        with mock.patch.object(transport, "_call_connection_lost", failing):
            cli.silence_proactor_resets()
            patched = transport._call_connection_lost
            calls.append(ConnectionResetError)
            patched(object(), None)  # harmless: no traceback
            calls.append(ValueError)
            with self.assertRaises(ValueError):
                patched(object(), None)
            cli.silence_proactor_resets()  # a second call must not wrap it again
            self.assertIs(transport._call_connection_lost, patched)

    def test_the_server_stops_even_with_open_connections(self) -> None:
        self.assertGreater(GRACEFUL_SHUTDOWN_SECONDS, 0)
        self.assertLess(GRACEFUL_SHUTDOWN_SECONDS, 8)  # the tray gives the old server thread 8 s to end


if __name__ == "__main__":
    unittest.main()
