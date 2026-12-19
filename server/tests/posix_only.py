"""Skips for tests that rely on something Windows does not have; each says what, so the list can be worked through."""
import sys
import unittest


def posix_only(reason: str):  # noqa: ANN201
    return unittest.skipIf(sys.platform == "win32", f"Windows has no {reason}")


def macos_only(reason: str):  # noqa: ANN201
    return unittest.skipUnless(sys.platform == "darwin", f"only macOS has {reason}")
