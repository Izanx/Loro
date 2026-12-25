"""Skips for tests that rely on something Windows does not have; each says what, so the list can be worked through."""
import sys
import unittest


def posix_only(reason: str):  # noqa: ANN201
    return unittest.skipIf(sys.platform == "win32", f"Windows has no {reason}")


def macos_only(reason: str):  # noqa: ANN201
    return unittest.skipUnless(sys.platform == "darwin", f"only macOS has {reason}")


def _can_symlink() -> bool:
    import os
    import tempfile
    with tempfile.TemporaryDirectory() as folder:
        try:
            os.symlink(os.path.join(folder, "a"), os.path.join(folder, "b"))
        except (OSError, NotImplementedError):
            return False
    return True


def needs_symlinks():  # noqa: ANN201
    """Windows only lets a symbolic link be made with Developer Mode or an administrator: without it, skip."""
    return unittest.skipUnless(_can_symlink(), "this account cannot create symbolic links (Windows without Developer Mode)")
