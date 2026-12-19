"""The log file is not kept open between records on Windows, so it can be deleted or rotated by anybody else."""
from __future__ import annotations

import logging
import os
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from loro_api import logging_setup


def _record(text: str) -> logging.LogRecord:
    return logging.LogRecord("loro-api", logging.INFO, __file__, 1, text, None, None)


class ReleasingHandlerTests(unittest.TestCase):
    def _handlers(self, folder: str):
        """One handler of each kind, each on its own file."""
        return [logging_setup.ReleasingFileHandler(Path(folder) / "plain.log", encoding="utf-8"),
                logging_setup.ReleasingRotatingFileHandler(Path(folder) / "rotating.log", maxBytes=10_000, backupCount=1,
                                                           encoding="utf-8")]

    def test_on_windows_the_file_is_closed_after_each_record_and_reopened_for_the_next(self) -> None:
        with tempfile.TemporaryDirectory() as tmp, mock.patch.object(sys, "platform", "win32"):
            for handler in self._handlers(tmp):
                with self.subTest(type(handler).__name__):
                    handler.setFormatter(logging.Formatter("%(message)s"))
                    handler.emit(_record("uno"))
                    self.assertIsNone(handler.stream)  # nobody holds the file
                    handler.emit(_record("dos"))
                    self.assertIsNone(handler.stream)
                    self.assertEqual(Path(handler.baseFilename).read_text(encoding="utf-8").split(), ["uno", "dos"])
                    os.unlink(handler.baseFilename)  # what Windows refuses while the file is open
                    handler.close()

    def test_elsewhere_the_file_stays_open_for_speed(self) -> None:
        with tempfile.TemporaryDirectory() as tmp, mock.patch.object(sys, "platform", "linux"):
            for handler in self._handlers(tmp):
                handler.setFormatter(logging.Formatter("%(message)s"))
                handler.emit(_record("uno"))
                self.assertIsNotNone(handler.stream)
                handler.close()


class OneLogFileTests(unittest.TestCase):
    def tearDown(self) -> None:
        logging_setup._drop_file_handlers(logging.getLogger(), logging.getLogger("uvicorn"), logging.getLogger("loro-api"))

    def test_a_new_data_folder_replaces_the_file_handler_of_the_old_one(self) -> None:
        from loro_api.config import LogSettings

        with tempfile.TemporaryDirectory() as one, tempfile.TemporaryDirectory() as two:
            logging_setup.apply_log_settings(Path(one) / "loro-api.log", LogSettings())
            logging_setup.apply_log_settings(Path(two) / "loro-api.log", LogSettings())
            mine = [h for h in logging.getLogger().handlers if isinstance(h, logging_setup.ReleasingRotatingFileHandler)]
            self.assertEqual([Path(h.baseFilename).parent for h in mine], [Path(two)])

    def test_a_vanished_log_folder_is_not_a_flood_of_tracebacks(self) -> None:
        import io
        from contextlib import redirect_stderr

        with tempfile.TemporaryDirectory() as parent:
            folder = Path(parent) / "gone"
            folder.mkdir()
            handler = logging_setup.ReleasingFileHandler(folder / "x.log", encoding="utf-8", delay=True)
            os.rmdir(folder)  # nothing was opened yet, so the folder can go on every system
            seen = io.StringIO()
            with mock.patch.object(sys, "platform", "win32"), redirect_stderr(seen):
                handler.handle(_record("hola"))  # the file cannot be reopened any more
            self.assertEqual(seen.getvalue(), "")


if __name__ == "__main__":
    unittest.main()
