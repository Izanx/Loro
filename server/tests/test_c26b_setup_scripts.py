"""C-26b: the settings page keeps its JavaScript in static/setup-*.js, loaded in order, with nothing left inline."""

import re
import unittest
from pathlib import Path

WEB = Path(__file__).resolve().parents[1] / "loro_api" / "web"
SPEC = Path(__file__).resolve().parents[1] / "loro.spec"


class SetupScriptsTests(unittest.TestCase):
    def setUp(self) -> None:
        self.html = (WEB / "setup.html").read_text(encoding="utf-8")
        self.sources = re.findall(r'<script\b[^>]*\bsrc="([^"]+)"', self.html)

    def test_every_script_it_loads_exists(self) -> None:
        self.assertTrue(self.sources)
        for src in self.sources:
            self.assertTrue(src.startswith("/static/"), src)
            self.assertTrue((WEB / src.lstrip("/")).is_file(), src)

    def test_no_script_is_loaded_twice_and_none_is_left_inline(self) -> None:
        self.assertEqual(len(self.sources), len(set(self.sources)))
        inline = [body for attrs, body in re.findall(r"<script\b([^>]*)>(.*?)</script>", self.html, re.S)
                  if "src=" not in attrs and body.strip()]
        self.assertEqual(inline, [], "the page's JavaScript lives in static/setup-*.js")

    def test_every_setup_file_is_loaded_and_defines_things_once(self) -> None:
        files = sorted(path.name for path in (WEB / "static").glob("setup-*.js"))
        self.assertEqual(sorted(Path(s).name for s in self.sources if Path(s).name.startswith("setup-")), files)
        declared: dict[str, str] = {}
        for name in files:
            text = (WEB / "static" / name).read_text(encoding="utf-8")
            for match in re.finditer(r"^    (?:async )?function (\w+)|^    (?:const|let) (\w+)", text, re.M):
                symbol = match.group(1) or match.group(2)
                self.assertNotIn(symbol, declared, f"{symbol} is in {declared.get(symbol)} and {name}")
                declared[symbol] = name

    def test_they_load_in_order_after_the_shared_scripts_and_start_last(self) -> None:
        names = [Path(s).name for s in self.sources]
        setup = [n for n in names if n.startswith("setup-")]
        self.assertEqual(setup[0], "setup-core.js")
        self.assertEqual(setup[-1], "setup-start.js")
        self.assertLess(names.index("engines-ui.js"), names.index("setup-core.js"))
        self.assertLess(names.index("i18n.js"), names.index("setup-core.js"))
        self.assertLess(names.index("client-log.js"), names.index("setup-core.js"))  # REV-073: failures are reported

    def test_the_app_bundle_packs_the_static_folder(self) -> None:
        self.assertIn('("loro_api/web/static/*", "loro_api/web/static")', SPEC.read_text(encoding="utf-8"))


if __name__ == "__main__":
    unittest.main()
