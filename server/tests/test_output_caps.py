"""FSG-15, SVR-24: la salida de un comando se lee con tope y el comando se detiene al irse el cliente."""

import asyncio
import sys
import unittest

from loro_api import commands
from loro_api.engine_processes import process_group_kwargs, read_limited

NOISY = "import sys\nfor _ in range(2000):\n    sys.stdout.write('x' * 1000 + '\\n')\nprint('FIN')"


class ReadLimitedTest(unittest.TestCase):
    def run_noisy(self, *, tail: bool) -> bytes:
        async def scenario() -> bytes:
            proc = await asyncio.create_subprocess_exec(
                sys.executable, "-c", NOISY, stdout=asyncio.subprocess.PIPE, **process_group_kwargs())
            assert proc.stdout is not None
            kept, _ = await asyncio.gather(read_limited(proc.stdout, 5000, tail=tail), proc.wait())
            return kept

        return asyncio.run(scenario())

    def test_only_the_beginning_or_the_end_is_kept_and_the_process_is_not_blocked(self) -> None:
        head = self.run_noisy(tail=False)
        self.assertEqual(len(head), 5000)
        self.assertNotIn(b"FIN", head)
        tail = self.run_noisy(tail=True)
        self.assertEqual(len(tail), 5000)
        self.assertTrue(tail.rstrip().endswith(b"FIN"))


class ShellActionTest(unittest.TestCase):
    def test_a_very_verbose_action_still_reports_its_end(self) -> None:
        one_line = "import sys;[sys.stdout.write('x'*1000+chr(10)) for _ in range(2000)];print('FIN')"  # no new lines: cmd.exe cannot take them
        code, text = asyncio.run(commands._run_shell_action(".", f'"{sys.executable}" -c "{one_line}"', timeout=30))
        self.assertEqual(code, 0)
        self.assertTrue(text.endswith("FIN"))
        self.assertLess(len(text), 20000)


if __name__ == "__main__":
    unittest.main()
