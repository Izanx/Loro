"""The SQL that OpenCodeAdapter sends through `opencode db` keeps a quote of the search or the id inside its literal."""

from __future__ import annotations

import asyncio
import unittest
from unittest import mock

from loro_api.adapters import opencode
from loro_api.adapters.opencode import OpenCodeAdapter
from loro_api.config import ServerConfig


class OpenCodeSqlQuoteTests(unittest.TestCase):
    def run_db(self, call):  # type: ignore[no-untyped-def]
        """Runs `call` with a fake `opencode` and returns the SQL that went to `opencode db`."""
        fake = mock.AsyncMock(return_value=(0, "[]", ""))
        with mock.patch.object(opencode, "resolve_opencode_bin", return_value="/fake/opencode"), \
                mock.patch.object(opencode, "_run_capture", new=fake):
            asyncio.run(call())
        args = fake.call_args.args[1]
        self.assertEqual(args[0], "db")
        return args[1]

    def test_search_with_a_quote_is_escaped_inside_its_literal(self) -> None:
        conversations = [{"id": "ses_1", "title": "Prueba"}]

        def search() -> object:
            return OpenCodeAdapter().search_native_conversations(ServerConfig(), "o'brien", conversations, 5)

        sql = self.run_db(search)
        self.assertIn("lower('o''brien')", sql)
        self.assertNotIn("o'brien", sql)

    def test_a_search_that_tries_to_close_the_literal_stays_inside_it(self) -> None:
        conversations = [{"id": "ses_1", "title": "Prueba"}]

        def search() -> object:
            return OpenCodeAdapter().search_native_conversations(ServerConfig(), "x' or '1'='1", conversations, 5)

        sql = self.run_db(search)
        self.assertIn("lower('x'' or ''1''=''1')", sql)
        self.assertNotIn("lower('x' or", sql)

    def test_session_id_with_a_quote_is_escaped(self) -> None:
        def session() -> object:
            return OpenCodeAdapter()._session_info("/fake/opencode", "ses'1", ServerConfig())

        sql = self.run_db(session)
        self.assertIn("where id = 'ses''1'", sql)
        self.assertNotIn("ses'1", sql)


if __name__ == "__main__":
    unittest.main()
