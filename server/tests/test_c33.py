"""C-33: the /status cache is an object (REV-019), the relay marker is translated (REV-043) and the log keeps no content (REV-056)."""

from __future__ import annotations

import unittest

from loro_api import i18n
from loro_api.run_service import audit_fields
from loro_api.server_shared import TtlCache


class TtlCacheTest(unittest.TestCase):
    def test_value_is_fresh_inside_the_window_and_expires_after_it(self) -> None:
        cache: TtlCache[list[str]] = TtlCache(15.0)
        cache.set(100.0, ["a"])
        self.assertEqual(cache.get(114.9), ["a"])
        self.assertIsNone(cache.get(115.0))  # same boundary as the old `(now - t) < TTL` check

    def test_empty_list_is_a_value_not_a_miss(self) -> None:
        cache: TtlCache[list[str]] = TtlCache(15.0)
        cache.set(0.0, [])
        self.assertEqual(cache.get(1.0), [])

    def test_invalidate_drops_the_value_before_it_expires(self) -> None:
        cache: TtlCache[int] = TtlCache(15.0)
        cache.set(0.0, 3)
        cache.invalidate()
        self.assertIsNone(cache.get(1.0))

    def test_empty_cache_misses(self) -> None:
        cache: TtlCache[int] = TtlCache(15.0)
        self.assertIsNone(cache.get(0.0))


class RelayMarkerTest(unittest.TestCase):
    def tearDown(self) -> None:
        i18n.set_language("es")

    def test_marker_follows_the_language(self) -> None:
        i18n.set_language("en")
        self.assertEqual(i18n.t("[Executor report]"), "[Executor report]")
        self.assertEqual(i18n.t("[Executor report — round {} of {}]", 1, 5), "[Executor report — round 1 of 5]")
        i18n.set_language("es")
        self.assertEqual(i18n.t("[Executor report]"), "[Informe del ejecutor]")
        self.assertEqual(i18n.t("[Executor report — round {} of {}]", 1, 5), "[Informe del ejecutor — ronda 1 de 5]")


class AuditFieldsTest(unittest.TestCase):
    def test_texts_are_kept_only_as_their_size(self) -> None:
        secret = "Cambia la clave de la base de datos a hunter2"
        fields = audit_fields({"type": "delegation", "instruction": secret, "message": "hola"})
        dumped = str(fields)
        self.assertNotIn("hunter2", dumped)
        self.assertNotIn("hola", dumped)
        self.assertEqual(fields.get("instruction"), f"<{len(secret)} chars>")


if __name__ == "__main__":
    unittest.main()
