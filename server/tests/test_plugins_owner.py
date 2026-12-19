"""SVR-16: a connector file is only run when it belongs to the user, nobody else can write it and it is not a link."""

import os
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from posix_only import posix_only

from loro_api import plugins


class ConnectorSafetyTest(unittest.TestCase):
    def test_own_private_file_is_fine(self) -> None:
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "a.py"
            path.write_text("x = 1\n", encoding="utf-8")
            path.chmod(0o600)
            self.assertFalse(plugins._writable_by_others(path))

    @posix_only("group/other permission bits, getuid and unprivileged symlinks")
    def test_group_writable_other_owner_and_links_are_refused(self) -> None:
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "a.py"
            path.write_text("x = 1\n", encoding="utf-8")
            path.chmod(0o620)
            self.assertTrue(plugins._writable_by_others(path))
            path.chmod(0o600)
            with mock.patch("os.getuid", return_value=os.getuid() + 1):
                self.assertTrue(plugins._writable_by_others(path))
            link = Path(folder) / "b.py"
            link.symlink_to(path)
            self.assertTrue(plugins._writable_by_others(link))


if __name__ == "__main__":
    unittest.main()
