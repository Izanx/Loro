"""A run has no total time limit: it only ends when the agent stops writing."""

import asyncio
import unittest

from loro_api.engines import read_run_lines


class _Stream:
    def __init__(self, lines: list[bytes], delay: float = 0.0) -> None:
        self._lines = list(lines)
        self._delay = delay

    async def readline(self) -> bytes:
        await asyncio.sleep(self._delay)  # Simulate delayed output from the engine.
        return self._lines.pop(0) if self._lines else b""


async def _collect(stream: _Stream, silence: float) -> list[bytes]:
    return [line async for line in read_run_lines(stream, silence)]


class RunLimitTests(unittest.TestCase):
    def test_all_lines_arrive_until_the_end(self) -> None:
        lines = asyncio.run(_collect(_Stream([b"a\n", b"b\n"]), 5))
        self.assertEqual(lines, [b"a\n", b"b\n"])

    def test_silence_ends_the_run(self) -> None:
        with self.assertRaises(TimeoutError):
            asyncio.run(_collect(_Stream([b"a\n"], delay=0.5), 0.1))

    def test_a_run_that_keeps_writing_is_never_cut_for_taking_long(self) -> None:
        # Several times longer than the silence limit, and it all arrives. (Margins of ten to one: Windows clocks tick every
        # 15 ms and a busy machine can delay a wake-up by more than a tenth of a second.)
        lines = asyncio.run(_collect(_Stream([b"x\n"] * 60, delay=0.03), 0.5))
        self.assertEqual(len(lines), 60)


if __name__ == "__main__":
    unittest.main()
