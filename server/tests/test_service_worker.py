"""El service worker no guarda en caché respuestas autenticadas (WEB-01, SEC-10)."""

import unittest
from pathlib import Path

SW = Path(__file__).resolve().parents[1] / "loro_api" / "web" / "sw.js"


class ServiceWorkerCacheTest(unittest.TestCase):
    def test_only_the_shell_is_ever_written_to_the_cache(self) -> None:
        text = SW.read_text(encoding="utf-8")
        self.assertEqual(text.count("cache.put("), 1)
        put_at = text.index("cache.put(")
        self.assertLess(text.index("SHELL_URLS.includes(url.pathname)"), put_at)
        # La rama de navegación no escribe en la caché.
        navigate = text[text.index("else if (req.mode === 'navigate')"):]
        self.assertNotIn("cache.put(", navigate)

    def test_cache_version_was_bumped_so_old_entries_are_deleted(self) -> None:
        self.assertNotIn("loro-shell-v5", SW.read_text(encoding="utf-8"))


if __name__ == "__main__":
    unittest.main()
