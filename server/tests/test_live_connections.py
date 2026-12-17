"""Revoking a device or replacing the owner's key ends the WebSockets that device still has open (SEG-05)."""

import asyncio
import unittest

from loro_api import middleware


class LiveConnectionTests(unittest.TestCase):
    def setUp(self) -> None:
        middleware._live_sockets.clear()
        self.sent: dict[str, list[dict]] = {"phone": [], "laptop": []}

        def sender(name: str):
            async def send(message: dict) -> None:
                self.sent[name].append(message)
            return send

        self.phone = sender("phone")
        self.laptop = sender("laptop")
        middleware._live_sockets["phone"].add(self.phone)
        middleware._live_sockets["laptop"].add(self.laptop)

    def tearDown(self) -> None:
        middleware._live_sockets.clear()

    def test_revoking_one_device_closes_only_its_sockets(self) -> None:
        closed = asyncio.run(middleware.close_live_connections(["phone"]))
        self.assertEqual(closed, 1)
        self.assertEqual(self.sent["phone"], [{"type": "websocket.close", "code": 4401, "reason": "Acceso revocado"}])
        self.assertEqual(self.sent["laptop"], [])

    def test_closing_everything_reaches_every_socket(self) -> None:
        self.assertEqual(asyncio.run(middleware.close_live_connections(None)), 2)
        self.assertTrue(self.sent["phone"] and self.sent["laptop"])

    def test_a_socket_that_already_went_away_does_not_stop_the_rest(self) -> None:
        async def broken(message: dict) -> None:
            raise RuntimeError("ya cerrado")

        middleware._live_sockets["phone"].add(broken)
        self.assertEqual(asyncio.run(middleware.close_live_connections(["phone"])), 1)
        self.assertEqual(len(self.sent["phone"]), 1)


class EventStreamRevocationTests(unittest.TestCase):
    """Revoking also ends the event streams in flight (SEG-05), and only those."""

    def run_streams(self, revoke: list[str] | None) -> dict[str, bool]:
        async def main() -> dict[str, bool]:
            started: asyncio.Queue[None] = asyncio.Queue()
            release = asyncio.Event()

            async def app(scope, receive, send):
                await send({"type": "http.response.start", "status": 200,
                            "headers": [(b"content-type", b"text/event-stream")]})
                started.put_nowait(None)
                await release.wait()
                await send({"type": "http.response.body", "body": b"data: x\n\n", "more_body": False})

            guard = middleware.BearerAuthMiddleware.__new__(middleware.BearerAuthMiddleware)
            guard.app = app
            got: dict[str, bytes] = {"phone": b"", "master": b""}

            def sender(name):
                async def send(message):
                    got[name] += message.get("body", b"")
                return send

            tasks = [asyncio.create_task(guard._run_revocable(name, {}, None, sender(name))) for name in got]
            for _ in tasks:
                await asyncio.wait_for(started.get(), 5)
            await middleware.close_live_connections(revoke)
            release.set()
            await asyncio.gather(*tasks)
            return {name: bool(body) for name, body in got.items()}

        return asyncio.run(main())

    def test_only_the_revoked_subject_stops_receiving(self) -> None:
        self.assertEqual(self.run_streams(["phone"]), {"phone": False, "master": True})

    def test_closing_everything_stops_every_stream(self) -> None:
        self.assertEqual(self.run_streams(None), {"phone": False, "master": False})

    def test_a_revoked_subject_can_stream_again_afterwards(self) -> None:
        self.run_streams(["master"])
        self.assertEqual(self.run_streams([]), {"phone": True, "master": True})


if __name__ == "__main__":
    unittest.main()
