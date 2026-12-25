"""Each message the app sends carries an id, so a repeated send never runs twice (CONV-03).

The server remembers the most recent ids. A send with a known id is acknowledged as already accepted and
not run again. Memory only: a restart forgets them, which is accepted for a window of minutes.
"""

from __future__ import annotations

from collections import OrderedDict

MAX_REMEMBERED = 500


class SendLedger:
    def __init__(self, limit: int = MAX_REMEMBERED) -> None:
        self._ids: OrderedDict[str, None] = OrderedDict()
        self._limit = limit
        self._reserving: set[str] = set()

    def seen(self, send_id: str) -> bool:
        return send_id in self._ids or send_id in self._reserving

    def reserving(self, send_id: str) -> bool:
        """Take the id while its turn is being reserved; False if another socket already holds it (REV10-M12)."""
        if self.seen(send_id):
            return False
        self._reserving.add(send_id)
        return True

    def done_reserving(self, send_id: str) -> None:
        self._reserving.discard(send_id)

    def claim(self, send_id: str) -> bool:
        """True the first time an id is seen (run it); False if it was already accepted."""
        if send_id in self._ids:
            self._ids.move_to_end(send_id)
            return False
        self._ids[send_id] = None
        while len(self._ids) > self._limit:
            self._ids.popitem(last=False)
        return True
