"""«Bots», block 6: ready-made posts. Each is a role, a mandate and what wakes it, in the request's language, and
it is created paused: nothing acts until the owner resumes it."""

import unittest

from asgi_client import arequest
from test_turn_shown_from_start import ServerCase

from loro_api import i18n, team_posts, team_templates, team_triggers


class TemplateListTests(unittest.TestCase):
    def test_the_five_posts_of_the_plan_each_born_paused_with_a_mandate(self) -> None:
        offered = team_templates.offered()
        self.assertEqual([t["id"] for t in offered], ["secretary", "quality", "translations", "security", "release"])
        for template in offered:
            self.assertFalse(template["enabled"], template["id"])
            self.assertEqual(template["template"], template["id"])
            self.assertEqual(team_posts.mandate(template["mandate"]), template["mandate"], template["id"])  # within limits
            self.assertEqual(team_triggers.events_of(template["events"]), template["events"], template["id"])
            self.assertTrue(template["kind"] != "event" or template["events"], template["id"])

    def test_only_what_must_change_files_may_and_none_may_publish(self) -> None:
        writes = {t["id"]: t["mandate"]["write"] for t in team_templates.offered()}
        self.assertEqual(writes, {"secretary": "none", "quality": "none", "translations": "copy", "security": "none",
                                  "release": "copy"})
        self.assertIn("Never tag, push or publish", team_templates.TEMPLATES["release"]["prompt"])

    def test_every_text_has_its_spanish(self) -> None:
        i18n.set_language("es")
        self.addCleanup(i18n.set_language, "es")
        for raw in team_templates.TEMPLATES.values():
            for key in ("name", "description", "prompt"):
                self.assertNotEqual(i18n.t(raw[key]), raw[key], raw[key][:60])


class TemplateRouteTests(ServerCase):
    scenario = "ok"

    async def asyncSetUp(self) -> None:
        await super().asyncSetUp()
        code, _, _ = await arequest(self.app, "POST", "/projects/add", token=self.token, body={"path": str(self.project)})
        self.assertEqual(code, 200)

    async def test_each_template_saves_as_a_paused_post_and_the_clock_does_not_run_it(self) -> None:
        code, body, _ = await arequest(self.app, "GET", "/team/templates", token=self.token)
        self.assertEqual(code, 200)
        for template in body["templates"]:
            fields = {key: template[key] for key in ("name", "template", "prompt", "mode", "kind", "time", "weekday",
                                                       "every", "only_if_changed", "events", "mandate", "report", "enabled")}
            code, task, _ = await arequest(self.app, "POST", "/schedules", token=self.token, body={
                **fields, "project": str(self.project), "engine": "agy"})
            self.assertEqual(code, 200, task)
            self.assertFalse(task["enabled"], template["id"])
            self.assertEqual((task["template"], task["events"]), (template["id"], template["events"]))
        await self.app.state.run_due_tasks()
        self.assertEqual(self.adapter.calls, [])

    async def test_a_post_created_by_hand_starts_active_as_before(self) -> None:
        code, task, _ = await arequest(self.app, "POST", "/schedules", token=self.token, body={
            "prompt": "revisa", "project": str(self.project), "engine": "agy", "kind": "daily", "time": "03:00",
            "name": "Guardián"})
        self.assertEqual(code, 200, task)
        self.assertTrue(task["enabled"])


if __name__ == "__main__":
    unittest.main()
