"""CAP-10: questions can be answered in the user's own words, tied to the question («Replying to»)."""

from __future__ import annotations

import json
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path

from web_page import chat_page_source

from loro_api.engines import agy_question_items

OSASCRIPT = shutil.which("osascript")


class AgyQuestionItemsTests(unittest.TestCase):
    def test_normal_chat_questions_accept_an_own_answer(self) -> None:
        items = agy_question_items([
            {"question": "¿Base de datos?", "options": ["SQLite", 2], "is_multi_select": 1},
            {"question": ""},
            "not a question",
        ])
        self.assertEqual(items, [{"question": "¿Base de datos?", "options": ["SQLite", "2"],
                                  "is_multi_select": True, "allow_free_text": True}])

    def test_anything_but_a_list_gives_no_questions(self) -> None:
        self.assertEqual(agy_question_items(None), [])
        self.assertEqual(agy_question_items({"question": "x"}), [])


def _function_source(name: str) -> str:
    lines = chat_page_source().split("\n")
    start = next(i for i, line in enumerate(lines) if line.startswith(f"    function {name}("))
    end = next(i for i in range(start + 1, len(lines)) if lines[i] == "    }")
    return "\n".join(lines[start:end + 1])


@unittest.skipUnless(OSASCRIPT, "needs a JavaScript engine (macOS)")
class WebReplyToTests(unittest.TestCase):
    def run_js(self, body: str) -> object:
        script = "\n".join([
            "var messages = [];",
            "var replyTo = null;",
            _function_source("pendingQuestions"),
            _function_source("questionReplyText"),
            _function_source("activeReplyTo"),
            body,
        ])
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "reply.js"
            path.write_text(script, encoding="utf-8")
            out = subprocess.run([OSASCRIPT or "", "-l", "JavaScript", str(path)], capture_output=True, text=True,
                                 timeout=60, stdin=subprocess.DEVNULL, check=True).stdout
        return json.loads(out)

    def test_answer_goes_next_to_its_question(self) -> None:
        self.assertEqual(self.run_js("JSON.stringify(questionReplyText('¿Base de datos?', 'La que ya hay'))"),
                         "¿Base de datos? → La que ya hay")

    def test_replying_to_lasts_only_while_the_question_waits(self) -> None:
        result = self.run_js("""
            var asking = {role: 'assistant', questions: [{question: 'Q'}]};
            messages = [asking];
            replyTo = {message: asking, question: 'Q'};
            var whileWaiting = !!activeReplyTo();
            messages = [asking, {role: 'user', text: 'otra cosa'}];
            var afterNewTurn = !!activeReplyTo();
            JSON.stringify([whileWaiting, afterNewTurn]);
        """)
        self.assertEqual(result, [True, False])


if __name__ == "__main__":
    unittest.main()
