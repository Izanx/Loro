"""Windows details of the server process: the Proactor reset noise and a shutdown that open sockets cannot hold back."""
from __future__ import annotations

import unittest
from asyncio import proactor_events
from types import SimpleNamespace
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
            patched(SimpleNamespace(), None)  # harmless: no traceback
            calls.append(ValueError)
            with self.assertRaises(ValueError):
                patched(SimpleNamespace(), None)
            cli.silence_proactor_resets()  # a second call must not wrap it again
            self.assertIs(transport._call_connection_lost, patched)

    def test_a_reset_still_closes_the_socket_and_frees_the_server(self) -> None:
        class Sock:
            closed = False

            def close(self) -> None:
                self.closed = True

        class Server:
            detached = 0

            def _detach(self) -> None:
                self.detached += 1

        class Transport:
            _called_connection_lost = False

            def __init__(self) -> None:
                self._sock: Sock | None = Sock()
                self._server: Server | None = Server()

        transport = proactor_events._ProactorBasePipeTransport
        with mock.patch.object(transport, "_call_connection_lost", lambda self, exc: (_ for _ in ()).throw(ConnectionResetError())):
            cli.silence_proactor_resets()
            fake = Transport()
            sock, server = fake._sock, fake._server
            transport._call_connection_lost(fake, None)
        self.assertTrue(sock and sock.closed)
        self.assertEqual(server and server.detached, 1)
        self.assertIsNone(fake._sock)
        self.assertIsNone(fake._server)
        self.assertTrue(fake._called_connection_lost)

    def test_the_server_stops_even_with_open_connections(self) -> None:
        self.assertGreater(GRACEFUL_SHUTDOWN_SECONDS, 0)
        self.assertLess(GRACEFUL_SHUTDOWN_SECONDS, 8)  # the tray gives the old server thread 8 s to end


if __name__ == "__main__":
    unittest.main()
