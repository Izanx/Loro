"""Every fixed text of the translated pages has its English, so a new one is not forgotten (T21)."""

import re
import unittest
from html.parser import HTMLParser
from pathlib import Path

WEB = Path(__file__).resolve().parents[1] / "loro_api/web"
# Names, commands, units and sample values: the same in both languages.
SAME = {
    "Loro", "MCP", "Loro Web", "Loro — Configuración", "Git", "Terminal", "Diffs", "Push", "Commit", "git status", "ls",
    "Live", "Loro Live", "API Token…", "/setup", "· Auto", "Tailscale", "mi-mac.tailnet.ts.net",
    "https://loro.tudominio.com", "https://ntfy.sh/mi-tema", "pypi.org", "~/Projects", "/Users/tu-usuario/Projects",
    "/ruta/fullchain.pem", "/ruta/privkey.pem", "API_KEY", "Español", "English", "Álvaro (ES)", "DEBUG", "INFO",
    "WARNING", "ERROR", "1 MB", "2 MB", "5 MB", "10 MB", "Normal", "Ctrl", "Enter", "Shift",
}


class Texts(HTMLParser):
    def __init__(self) -> None:
        super().__init__()
        self.skipping: list[str] = []
        self.found: set[str] = set()

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        values = dict(attrs)
        if tag in ("script", "style") or "material-symbols-outlined" in (values.get("class") or ""):
            self.skipping.append(tag)
        for name in ("title", "aria-label", "placeholder"):
            self.add(values.get(name) or "")

    def handle_endtag(self, tag: str) -> None:
        if self.skipping and self.skipping[-1] == tag:
            self.skipping.pop()

    def handle_data(self, data: str) -> None:
        if not self.skipping:
            self.add(data)

    def add(self, text: str) -> None:
        text = " ".join(text.split())
        if re.search(r"[A-Za-zÁÉÍÓÚáéíóúñ]{2}", text):
            self.found.add(text)


_SPANISH_LITERAL = re.compile(r"""'[^'\n]*[áéíóúñ¿¡][^'\n]*'|"[^"\n]*[áéíóúñ¿¡][^"\n]*"|`[^`\n]*[áéíóúñ¿¡][^`\n]*`""")
# Proper names, not texts: the theme names.
_SPANISH_OK = ("Drácula Dev", "Rosé Pine", ">Español</option>")


class WebTranslationTests(unittest.TestCase):
    def test_no_fixed_spanish_outside_the_translation_table(self) -> None:
        """WEB84-02: a Spanish literal in a script or page shows in Spanish with the web in English."""
        files = [p for p in (WEB / "static").rglob("*.js") if p.name != "i18n.js" and "vendor" not in p.parts]
        files += [WEB / name for name in ("chat.html", "setup.html", "welcome.html")]
        found = []
        for path in files:
            for number, line in enumerate(path.read_text(encoding="utf-8").splitlines(), 1):
                if line.strip().startswith(("//", "*", "/*")):
                    continue
                for hit in _SPANISH_LITERAL.findall(line):
                    if not any(ok in line for ok in _SPANISH_OK):
                        found.append(f"{path.name}:{number}: {hit[:70]}")
        self.assertEqual(found, [])

    def test_chat_and_settings_texts_are_translated(self) -> None:
        script = (WEB / "static/i18n.js").read_text(encoding="utf-8")
        keys = {m.replace("\\'", "'").replace("\\\\", "\\") for m in re.findall(r"'((?:[^'\\\n]|\\.)*)':", script)}
        for page in ("chat.html", "setup.html"):
            parser = Texts()
            parser.feed((WEB / page).read_text(encoding="utf-8"))
            self.assertEqual(sorted(parser.found - keys - SAME), [], page)
            self.assertIn("/static/i18n.js", (WEB / page).read_text(encoding="utf-8"))


# Visible texts written inside the page's scripts: `>text<` and `title|aria-label|alt|placeholder="text"`
# literals with no value inside. Material icon names (lower case with underscores) are not texts.
_SCRIPT_TEXT = re.compile(
    r'>([^<>${}`\n]*[A-Za-zÁÉÍÓÚáéíóúñ]{3}[^<>${}`\n]*)<|(?:title|aria-label|alt|placeholder)="([^"${}]*[A-Za-zÁÉÍÓÚáéíóúñ]{3}[^"${}]*)"')
_ICON = re.compile(r"[a-z_]+")
_CODE = re.compile(r"[()=|&]")


class ScriptTextTests(unittest.TestCase):
    """ORCA-UIW-07: a text the scripts write into the chat goes through LoroI18n.t; the page's own pass skips the chat."""

    def test_chat_scripts_write_no_fixed_texts(self) -> None:
        page = (WEB / "chat.html").read_text(encoding="utf-8")
        scripts = "\n".join(re.findall(r"<script[^>]*>(.*?)</script>", page, re.S))
        # The page's own script lives in static/chat/, in parts (tarea 19).
        scripts += "\n".join(part.read_text(encoding="utf-8") for part in sorted((WEB / "static/chat").glob("*.js")))
        fixed = set()
        for match in _SCRIPT_TEXT.finditer(scripts):
            text = (match.group(1) or match.group(2) or "").strip()
            if text and not _ICON.fullmatch(text) and not _CODE.search(text) and text not in SAME | {"Diff"}:
                fixed.add(text)
        self.assertEqual(sorted(fixed), [])


class NoSpanishInTheCode(unittest.TestCase):
    def test_visible_texts_written_in_spanish_in_the_scripts_are_translated_from_english(self) -> None:
        """REV10-B14: «Instala {}», «Desde {}»… went out in Spanish whatever the language; only accents were looked for."""
        spanish = re.compile(r"[`'\"](?:Instala |Desde \$|Servidor \(|Skill creada|Se han |Usando \$|Cerrando |Guardando |"
                             r"Cargando |Error al )")
        found = [f"{path.name}: {line.strip()[:80]}" for path in sorted((WEB / "static").rglob("*.js")) if path.name != "i18n.js"  # the dictionary
                 for line in path.read_text(encoding="utf-8").splitlines() if spanish.search(line)]
        self.assertEqual(found, [])


if __name__ == "__main__":
    unittest.main()
