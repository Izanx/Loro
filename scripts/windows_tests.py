#!/usr/bin/env python3
"""Run the server tests the way CI does on Windows: everything except what is listed in server/tests/windows_known_failures.txt.

    python scripts/windows_tests.py [-v] [text ...]
    python scripts/windows_tests.py --known     # run only the listed ones and say why each fails

With text arguments only the tests whose id contains one of them run (for example `test_c97 test_task_store`). At the end the ids of
what failed are printed: copy them to the list if they are known failures.

On macOS and Linux nothing is skipped (the list only applies to Windows), so the same command runs the whole suite everywhere.
With `--known`, it says which listed tests now pass: delete those lines.
"""
from __future__ import annotations

import os
import sys
import unittest
from pathlib import Path

SERVER = Path(__file__).resolve().parent.parent / "server"
KNOWN = SERVER / "tests" / "windows_known_failures.txt"


def flatten(suite: unittest.TestSuite):
    for item in suite:
        if isinstance(item, unittest.TestSuite):
            yield from flatten(item)
        else:
            yield item


class NoSymlinkPrivilege(OSError, unittest.SkipTest):
    """Windows only lets administrators (or Developer Mode) make symbolic links. An OSError for the code that catches it
    (Loro falls back to a junction) and a skip for the test that needed the link."""


def skip_tests_that_need_symlinks() -> None:
    import tempfile

    with tempfile.TemporaryDirectory() as tmp:
        try:
            (Path(tmp) / "link").symlink_to(Path(tmp), target_is_directory=True)
            return
        except OSError:
            pass
    real = Path.symlink_to

    def symlink_to(self: Path, target, target_is_directory: bool = False) -> None:  # noqa: ANN001
        try:
            real(self, target, target_is_directory)
        except OSError as exc:
            if getattr(exc, "winerror", 0) != 1314:
                raise
            raise NoSymlinkPrivilege(*exc.args) from exc

    Path.symlink_to = symlink_to  # type: ignore[method-assign,assignment]


def main() -> int:
    if sys.platform == "win32" and not sys.flags.utf8_mode:
        # Windows decodes what a child process prints (node, git) with the ANSI code page unless Python runs in UTF-8 mode:
        # the tests that run JavaScript then read «línea» as mojibake. Start again the way a UTF-8 console would.
        import subprocess

        return subprocess.call([sys.executable, "-X", "utf8", *sys.argv])
    os.chdir(SERVER)
    if sys.platform == "win32":
        skip_tests_that_need_symlinks()
    sys.path.insert(0, str(SERVER))
    known = set()
    if sys.platform == "win32" and KNOWN.is_file():
        known = {line.strip() for line in KNOWN.read_text(encoding="utf-8").splitlines() if line.strip() and not line.startswith("#")}
    tests = list(flatten(unittest.defaultTestLoader.discover("tests")))
    only = [arg for arg in sys.argv[1:] if not arg.startswith("-")]
    if only:
        tests = [test for test in tests if any(text in test.id() for text in only)]
    if "--known" in sys.argv:  # only the listed ones, each failure with its cause in one line (to work through the list)
        listed = unittest.TestSuite(test for test in tests if test.id() in known)
        with open(os.devnull, "w", encoding="utf-8") as quiet:
            result = unittest.TextTestRunner(verbosity=0, stream=quiet).run(listed)
        causes = {test.id(): (text.strip().splitlines() or ["?"])[-1] for test, text in [*result.failures, *result.errors]}
        for test_id in sorted(known):
            print(f"{test_id} :: {causes.get(test_id, 'PASSES NOW')[:230]}")
        return 0
    kept = unittest.TestSuite(test for test in tests if test.id() not in known)
    skipped = len(tests) - kept.countTestCases()
    print(f"{len(tests)} tests found" + (f", {skipped} skipped as known failures on Windows" if known else ""))
    result = unittest.TextTestRunner(verbosity=2 if "-v" in sys.argv else 1).run(kept)
    failed = sorted({test.id() for test, _ in [*result.failures, *result.errors]})
    if failed:
        print("\nFAILED IDS:\n" + "\n".join(failed))
    return 0 if result.wasSuccessful() else 1


if __name__ == "__main__":
    raise SystemExit(main())
