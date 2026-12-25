"""The test scripts leave no Chrome (or server) running: whole process group, and a sweep of what a cut-off run left."""

import importlib.util
import os
import sys
import time
import unittest
from pathlib import Path

SPEC = importlib.util.spec_from_file_location("chrome_proc", Path(__file__).resolve().parents[2] / "scripts" / "chrome_proc.py")
assert SPEC and SPEC.loader
chrome_proc = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(chrome_proc)


def alive(pid: int) -> bool:
    try:
        os.kill(pid, 0)
    except ProcessLookupError:
        return False
    except PermissionError:
        return True
    return True


@unittest.skipIf(sys.platform == "win32", "process groups are POSIX")
class StopTests(unittest.TestCase):
    def test_stop_ends_the_helpers_too_not_only_the_main_process(self) -> None:
        marker = Path(os.environ.get("TMPDIR", "/tmp")) / f"cp-helper-{os.getpid()}"
        # The «browser» starts a «helper» and waits for it, like Chrome's GPU and renderer processes.
        proc = chrome_proc.start(["/bin/sh", "-c", f"sleep 300 & echo $! > {marker}; wait"])
        for _ in range(100):
            if marker.exists() and marker.read_text().strip():
                break
            time.sleep(0.05)
        helper = int(marker.read_text().strip())
        self.assertTrue(alive(helper))
        chrome_proc.stop(proc)
        time.sleep(0.2)
        self.assertFalse(alive(helper), "the helper must not survive its browser")
        self.assertIsNotNone(proc.poll())
        chrome_proc.stop(proc)  # twice is fine
        marker.unlink(missing_ok=True)

    def test_a_main_process_that_ignores_sigterm_is_killed(self) -> None:
        proc = chrome_proc.start([sys.executable, "-c", "import signal,time;signal.signal(signal.SIGTERM,signal.SIG_IGN);time.sleep(300)"])
        time.sleep(0.5)
        started = time.monotonic()
        chrome_proc.stop(proc, grace=0.5)
        self.assertLess(time.monotonic() - started, 6)
        self.assertIsNotNone(proc.poll())


class SweepTests(unittest.TestCase):
    PS = "\n".join([
        "  100     1 /Applications/Google Chrome.app/Contents/MacOS/Google Chrome --headless=new --user-data-dir=/var/folders/x/loro-chrome-ab12",
        "  101   100 /Applications/Google Chrome.app/Contents/Frameworks/Helper --user-data-dir=/var/folders/x/loro-chrome-ab12 --type=gpu",
        "  200     1 /Applications/Google Chrome.app/Contents/MacOS/Google Chrome --headless=new --user-data-dir=/tmp/nocturna_chrome_zz",
        "  300   555 /Applications/Google Chrome.app/Contents/MacOS/Google Chrome --headless=new --user-data-dir=/var/folders/x/loro-chrome-live",
        "  400     1 /Applications/Google Chrome.app/Contents/MacOS/Google Chrome --user-data-dir=/Users/me/Library/Application Support/Google/Chrome",
        "  500     1 /usr/bin/python3 other.py",
    ])

    def test_only_the_orphans_with_our_profiles_and_their_helpers(self) -> None:
        self.assertEqual(chrome_proc.orphans(self.PS), [100, 101, 200])  # the live one (parent 555) and the owner's Chrome stay

    def test_it_never_includes_itself(self) -> None:
        self.assertNotIn(100, chrome_proc.orphans(self.PS, own_pid=100))


class ProfilesTests(unittest.TestCase):
    def test_profile_folders_carry_the_mark_the_sweep_looks_for(self) -> None:
        folder = Path(chrome_proc.profile_dir())
        self.addCleanup(folder.rmdir)
        self.assertIn(chrome_proc.PROFILE_PREFIX, folder.name)


if __name__ == "__main__":
    unittest.main()
