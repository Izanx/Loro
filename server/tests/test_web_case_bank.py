"""The «Automation» section of the settings page: the card of the case bank exists, a change sends only the partial
patch, an older server (no `automation`) hides the section, and every text is translated."""

import re
import unittest
from pathlib import Path

WEB = Path(__file__).resolve().parents[1] / "loro_api/web"
TEXTS = (
    "Automation",
    "What Loro does by itself. Each switch can be turned off.",
    "Keep a record of finished tasks",
    "Loro remembers what was asked, the state of the project before and after, and what you did with the result, "
    "so later it can measure what works. It stays on this computer and uses no AI.",
    "{} tasks kept for this project",
    "Delete them",
    "Delete the record of this project?",
    "The tasks kept for this project and their references in its repository will be deleted. It cannot be undone.",
    "Task record on.",
    "Task record off.",
    "Task record deleted.",
)


def read(name: str) -> str:
    return (WEB / name).read_text(encoding="utf-8")


class WebCaseBankTests(unittest.TestCase):
    def test_the_section_and_its_card_exist_in_the_page_and_the_menu(self) -> None:
        html = read("setup.html")
        for needle in ('data-section="automatizacion"', 'id="cfg-case-bank"', 'id="case-bank-count"', 'id="case-bank-delete"',
                       "/static/setup-automation.js"):
            self.assertIn(needle, html, needle)
        self.assertIn("['automatizacion', 'bolt', LoroI18n.t('Automation')]", read("static/setup-core.js"))

    def test_every_text_is_in_the_page_or_the_code_and_has_its_spanish(self) -> None:
        shown = read("setup.html") + read("static/setup-automation.js") + read("static/setup-core.js")
        dictionary = read("static/i18n.js")
        for text in TEXTS:
            self.assertIn(text.replace("'", "\\'"), shown.replace("’", "'"), text)
            self.assertRegex(dictionary, rf"'{re.escape(text)}': '[^']+'", text)

    def test_changing_the_switch_sends_only_the_partial_patch(self) -> None:
        code = read("static/setup-automation.js")
        self.assertIn("JSON.stringify({ automation: { case_bank: wanted } })", code)
        self.assertIn("method: 'PUT'", code)
        self.assertNotIn("saveConfig(", code)  # not the page's full-save path (`/api/setup/config`)
        self.assertNotIn("JSON.stringify(automation)", code)  # never the whole object

    def test_an_older_server_without_the_object_hides_the_section(self) -> None:
        code = read("static/setup-automation.js")
        self.assertIn("typeof found.case_bank !== 'boolean') return null", code)
        nav = read("static/setup-nav.js")
        self.assertIn("id !== 'automatizacion' || automation !== null", nav)
        self.assertIn("classList.toggle('hidden', automation === null)", code)

    def test_the_count_and_the_delete_button_need_a_project_and_the_delete_asks_first(self) -> None:
        code = read("static/setup-automation.js")
        self.assertIn("kept.classList.toggle('hidden', !caseProject)", code)
        self.assertIn("/cases/summary?project=", code)
        self.assertIn("/cases?project=", code)
        self.assertIn("LoroDialog.confirm", code)
        self.assertLess(code.index("LoroDialog.confirm"), code.index("method: 'DELETE'"))

    def test_a_failed_call_is_told_like_in_the_other_cards(self) -> None:
        code = read("static/setup-automation.js")
        self.assertGreaterEqual(code.count("banner(err.message, false)"), 3)
        self.assertIn("event.target.checked = !wanted", code)  # the switch goes back to what the server has


if __name__ == "__main__":
    unittest.main()
