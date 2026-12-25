"""The web side of the memories that may be outdated and of the «Dead end» category: the labels, the buttons and the calls
exist, every text is translated, and the switch of Automation sends only its own patch and hides itself on an older server."""

import re
import unittest
from pathlib import Path

STATIC = Path(__file__).resolve().parents[1] / "loro_api/web/static"
TEXTS = (
    "Dead end",
    "May be outdated",
    "Changed since: {}",
    "Still valid",
    "To review",
    "Nothing to review.",
    "What was tried · Why it failed · What to do instead",
    "Flag memories that may be outdated",
    "When the files a memory talks about change, Loro stops sending it in full and asks you to check it.",
    "Retire",
    "Review",
)


def read(name: str) -> str:
    return (STATIC / name).read_text(encoding="utf-8")


class WebKnowledgeStaleTests(unittest.TestCase):
    def test_every_text_is_in_the_code_and_has_its_spanish(self) -> None:
        code = read("knowledge.js") + read("setup-automation.js") + read("chat/05-conversations.js") + read("../setup.html")
        dictionary = read("i18n.js")
        for text in TEXTS:
            self.assertIn(text.replace("'", "\\'"), code, text)
            self.assertRegex(dictionary, rf"'{re.escape(text)}': '[^']+'", text)

    def test_the_dead_end_category_has_a_soft_colour_a_help_line_and_an_unknown_one_shows_its_name(self) -> None:
        code = read("knowledge.js")
        self.assertIn("descartado: LoroI18n.t('Dead end')", code)
        self.assertIn("bg-warning/15 text-warning", code)  # a notice, not the red of an error
        self.assertIn("e.category === 'descartado' ? 'warn'", code)
        self.assertIn("CATEGORY_LABELS[id] || String(id || '')", code)
        self.assertIn("form.category.value === 'descartado'", code)
        self.assertIn("HELP_DEAD_END", code)

    def test_a_memory_that_may_be_outdated_says_so_and_offers_the_three_actions(self) -> None:
        code = read("knowledge.js")
        self.assertIn("e.stale ? chip(LoroI18n.t('May be outdated'), 'warn')", code)
        self.assertIn("changedFiles(e.stale_paths)", code)
        self.assertIn("list.slice(0, 3)", code)  # at most three files, then «+N»
        self.assertIn("` +${list.length - 3}`", code)
        self.assertIn("data-confirm=\"${e.id}\"", code)
        self.assertIn("/knowledge/memories/${d.confirm}/confirm", code)
        self.assertIn("e.stale ? LoroI18n.t('Retire') : LoroI18n.t('Delete')", code)

    def test_the_filter_to_review_keeps_its_state_and_the_inbox_row_opens_it(self) -> None:
        code = read("knowledge.js")
        self.assertIn("let toReview = false", code)
        self.assertIn("(!toReview || e.stale)", code)
        self.assertIn("data-review aria-pressed=\"${toReview}\"", code)
        self.assertIn("showToReview", code)
        inbox = read("chat/05-conversations.js")
        self.assertIn("item.kind === 'memories'", inbox)
        self.assertIn("LoroKnowledge.showToReview();", inbox)
        self.assertIn("memories: LoroI18n.t('Review')", inbox)

    def test_the_second_switch_sends_only_its_patch_and_hides_when_the_server_does_not_send_it(self) -> None:
        code = read("setup-automation.js")
        self.assertIn("JSON.stringify({ automation: { stale_memories: wanted } })", code)
        self.assertNotIn("JSON.stringify(automation)", code)
        self.assertIn("typeof found.stale_memories === 'boolean' ? found.stale_memories : null", code)
        self.assertIn("classList.toggle('hidden', automation.stale_memories === null)", code)
        self.assertIn("event.target.checked = !wanted", code)
        html = read("../setup.html")
        self.assertIn('id="cfg-stale-memories"', html)
        self.assertIn('id="stale-memories-row"', html)


if __name__ == "__main__":
    unittest.main()
