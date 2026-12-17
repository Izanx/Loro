"""58: export of an orchestration as a clean HTML report and its execution diagram as SVG."""

import asyncio
import html
import re
import unittest
import xml.etree.ElementTree as ET
from html.parser import HTMLParser
from typing import Any

import test_background_delegation as bg
from test_orchestration_live import ORCH, PROFILE, T0, history, message

from loro_api import i18n
from loro_api.orchestration_export import build_report, diagram_file, diagram_rows, slug
from loro_api.orchestration_live import build_live

HOSTILE = '<script>alert(1)</script>"><img src=x onerror=alert(2)>\x00\x1b[31m'


class _Tags(HTMLParser):
    """Every tag and attribute name of a page, to prove nothing hostile became markup."""

    def __init__(self) -> None:
        super().__init__()
        self.tags: list[str] = []
        self.attrs: list[str] = []

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        self.tags.append(tag)
        self.attrs += [name for name, _ in attrs]


def report(messages: list[dict[str, Any]] | None = None, **kwargs: Any) -> str:
    messages = messages if messages is not None else history()
    live = build_live(ORCH, PROFILE, messages, now=T0.replace(hour=11), max_tasks=500, max_messages=2000)
    return build_report(ORCH, PROFILE, messages, live, now=T0, **kwargs)


class ReportTests(unittest.TestCase):
    def setUp(self) -> None:
        self.addCleanup(i18n.set_language, "es")

    def test_the_report_has_every_part_and_no_scripts(self) -> None:
        i18n.set_language("en")
        page = report()
        for words in ("Summary", "Execution diagram", "Delegations", "Done means", "Cost", "Timeline",
                      "Arregla el login", "Fix the login", "make test", "src/a.py", "2 commit(s) linked.",
                      "Changes applied to the project.", "in parallel", "waits for #1", "codex-1", "GPT-5",
                      "Waiting for quota", "Completed", "Login"):
            self.assertIn(words.replace("GPT-5", "gpt-5"), page)
        tags = _Tags()
        tags.feed(page)
        self.assertNotIn("script", tags.tags)
        self.assertNotIn("link", tags.tags)
        self.assertNotIn("img", tags.tags)
        self.assertFalse([a for a in tags.attrs if a.startswith("on")])
        self.assertIn("default-src 'none'", html.unescape(page))
        self.assertNotRegex(page, r"(src|href)=\"https?:")

    def test_labels_follow_the_language_and_agent_texts_stay(self) -> None:
        i18n.set_language("es")
        page = report()
        self.assertIn('lang="es"', page)
        self.assertIn("Para darlo por hecho", page)
        self.assertIn("Diagrama de ejecución", page)
        self.assertIn("Fix the login", page)  # what the principal wrote is not translated

    def test_hostile_texts_are_escaped_everywhere(self) -> None:
        messages = [
            message(1, "user", HOSTILE, 0),
            message(2, "delegation", HOSTILE + "\nComprobación: " + HOSTILE, 1, delegation_id="d1",
                    executor_id='x"><svg onload=1>', engine="codex", round=1, area=HOSTILE, scope=[HOSTILE]),
            message(3, "report", HOSTILE, 2, delegation_id="d1", executor_id='x"><svg onload=1>', engine="codex",
                    status="done", files=[HOSTILE], applied=True, error_kind=HOSTILE),
        ]
        orch = {**ORCH, "title": HOSTILE}
        live = build_live(orch, PROFILE, messages, now=T0.replace(hour=11), max_tasks=500, max_messages=2000)
        page = build_report(orch, PROFILE, messages, live, now=T0)
        tags = _Tags()
        tags.feed(page)
        self.assertNotIn("script", tags.tags)
        self.assertNotIn("img", tags.tags)
        self.assertEqual(tags.tags.count("svg"), 1)  # only the diagram itself
        self.assertFalse([a for a in tags.attrs if a.startswith("on")])
        self.assertIn("&lt;script&gt;alert(1)&lt;/script&gt;", page)
        self.assertNotIn("\x00", page)
        self.assertNotIn("\x1b", page)
        svg = diagram_file(live, messages)
        root = ET.fromstring(svg.split("\n", 1)[1])  # well-formed XML even with hostile names
        self.assertFalse([el for el in root.iter() if el.tag.endswith("script")])
        self.assertFalse([k for el in root.iter() for k in el.attrib if k.startswith("on")])

    def test_secrets_token_and_home_are_hidden(self) -> None:
        messages = history()
        messages[0] = message(1, "user", "Usa sk-ant-api03-abcdefghijklmnopqrstuvwxyz0123456789 y TOKEN123456 "
                                         "en /Users/someone/proj y SECRETVALUE99", 0)
        page = report(messages, secrets={"API_KEY": "SECRETVALUE99"}, known=("TOKEN123456",), home="/Users/someone")
        self.assertNotIn("SECRETVALUE99", page)
        self.assertIn("«API_KEY»", page)
        self.assertNotIn("TOKEN123456", page)
        self.assertNotIn("abcdefghijklmnopqrstuvwxyz0123456789", page)
        self.assertNotIn("/Users/someone", page)
        self.assertIn("~/proj", page)

    def test_the_whole_report_text_is_kept(self) -> None:
        messages = history()
        long = "A" * 3000 + " end of the report"
        messages[5] = {**messages[5], "text": long}
        self.assertIn("end of the report", report(messages))

    def test_an_after_dependency_is_shown_when_the_delegation_has_one(self) -> None:
        i18n.set_language("en")
        messages = history()
        messages[2] = {**messages[2], "meta": {**messages[2]["meta"], "after": ["d1"]}}
        page = report(messages)
        self.assertGreaterEqual(page.count("waits for #1"), 2)

    def test_after_names_the_local_ids_of_the_turn(self) -> None:
        """74 saves the ids the principal gave the tasks (`local_id`), not delegation ids."""
        i18n.set_language("en")
        messages = history()
        messages[1] = {**messages[1], "meta": {**messages[1]["meta"], "local_id": "api"}}
        messages[2] = {**messages[2], "meta": {**messages[2]["meta"], "local_id": "tests", "after": ["api"],
                                               "after_titles": ["API"]}}
        page = report(messages)
        self.assertGreaterEqual(page.count("waits for #1"), 2)
        self.assertNotIn("waits for api", page)

    def test_an_empty_orchestration_still_exports(self) -> None:
        i18n.set_language("en")
        page = report([])
        self.assertIn("No tasks were delegated.", page)


class DiagramTests(unittest.TestCase):
    def test_rows_fork_merge_turn_and_now(self) -> None:
        live = build_live(ORCH, PROFILE, history(), background=1, now=T0.replace(hour=11))
        lanes = {p["id"]: p["lane"] for p in live["participants"]}
        rows = diagram_rows(live["tasks"], lanes)
        kinds = [row["kind"] for row in rows]
        self.assertEqual(kinds[0], "turn")
        self.assertEqual(kinds.count("fork"), 3)
        self.assertEqual(kinds.count("merge"), 2)  # d1 done, d2 failed; d3 still queued
        self.assertEqual(kinds[-1], "now")

    def test_the_svg_file_is_valid_xml_with_a_title(self) -> None:
        live = build_live(ORCH, PROFILE, history(), now=T0.replace(hour=11))
        svg = diagram_file(live, history())
        self.assertTrue(svg.startswith("<?xml"))
        root = ET.fromstring(svg.split("\n", 1)[1])
        self.assertTrue(root.tag.endswith("svg"))
        self.assertTrue([el for el in root.iter() if el.tag.endswith("title")])

    def test_file_names(self) -> None:
        self.assertEqual(slug("Arregla el Login!"), "loro-arregla-el-login")
        self.assertEqual(slug(""), "loro-orchestration")
        self.assertEqual(slug('../../etc"x'), "loro-etc-x")


class ExportEndpointTests(unittest.IsolatedAsyncioTestCase):
    asyncSetUp = bg.BackgroundDelegationTests.asyncSetUp
    endpoint = bg.BackgroundDelegationTests.endpoint
    turn = bg.BackgroundDelegationTests.turn
    until = bg.BackgroundDelegationTests.until

    async def export(self, oid: str, kind: str) -> Any:
        return await self.endpoint("/orchestrations/{orchestration_id}/export", "GET")(oid, kind)

    async def test_html_and_svg_downloads(self) -> None:
        self.engine.executor_may_finish.set()
        done = (await asyncio.wait_for(self.turn("encarga el informe"), 20))[-1]
        oid = done["orchestration_id"]
        page = await self.export(oid, "html")
        self.assertEqual(page.media_type, "text/html; charset=utf-8")
        self.assertIn("attachment;", page.headers["content-disposition"])
        self.assertRegex(page.headers["content-disposition"], r'filename="loro-[a-z0-9-]+\.html"')
        self.assertIn("default-src 'none'", page.headers["content-security-policy"])
        body = page.body.decode()
        self.assertIn("encarga el informe", body)
        self.assertNotIn(self.cfg.config.api_token, body)
        svg = await self.export(oid, "svg")
        self.assertTrue(svg.media_type.startswith("image/svg+xml"))
        self.assertTrue(re.search(r"\.svg\"$", svg.headers["content-disposition"]))

    async def test_unknown_format_and_orchestration(self) -> None:
        from fastapi import HTTPException
        with self.assertRaises(HTTPException) as caught:
            await self.export("nope", "pdf")
        self.assertEqual(caught.exception.status_code, 400)
        with self.assertRaises(HTTPException) as caught:
            await self.export("nope", "html")
        self.assertEqual(caught.exception.status_code, 404)


if __name__ == "__main__":
    unittest.main()
