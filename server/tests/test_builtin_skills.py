"""Skills bundled with the app: written once, updated with the app while untouched, never forced back."""

import tempfile
import unittest
from pathlib import Path

from loro_api import builtin_skills, skills


def make_source(root: Path, text: str) -> Path:
    source = root / "bundled"
    (source / "loro-para-agentes").mkdir(parents=True, exist_ok=True)
    (source / "loro-para-agentes" / "SKILL.md").write_text(text, encoding="utf-8")
    return source


class BuiltinSkillsTest(unittest.TestCase):
    def setUp(self) -> None:
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.data = self.root / "data"
        self.data.mkdir()
        self.target = self.data / "skills" / "loro-para-agentes" / "SKILL.md"

    def test_first_start_installs_it_and_the_second_does_nothing(self) -> None:
        source = make_source(self.root, "---\nname: loro-para-agentes\ndescription: d\n---\nv1")
        self.assertEqual(builtin_skills.install(self.data, source), ["loro-para-agentes"])
        self.assertIn("v1", self.target.read_text(encoding="utf-8"))
        self.assertEqual(builtin_skills.install(self.data, source), [])

    def test_a_new_app_updates_an_untouched_copy(self) -> None:
        builtin_skills.install(self.data, make_source(self.root, "v1"))
        self.assertEqual(builtin_skills.install(self.data, make_source(self.root, "v2")), ["loro-para-agentes"])
        self.assertEqual(self.target.read_text(encoding="utf-8"), "v2")

    def test_an_edited_copy_is_left_alone(self) -> None:
        builtin_skills.install(self.data, make_source(self.root, "v1"))
        self.target.write_text("my version", encoding="utf-8")
        self.assertEqual(builtin_skills.install(self.data, make_source(self.root, "v2")), [])
        self.assertEqual(self.target.read_text(encoding="utf-8"), "my version")

    def test_a_skill_the_owner_deleted_does_not_come_back(self) -> None:
        builtin_skills.install(self.data, make_source(self.root, "v1"))
        self.target.unlink()
        self.assertEqual(builtin_skills.install(self.data, make_source(self.root, "v2")), [])
        self.assertFalse(self.target.exists())

    def test_a_skill_with_that_name_made_by_the_owner_is_not_replaced(self) -> None:
        self.target.parent.mkdir(parents=True)
        self.target.write_text("owner's", encoding="utf-8")
        self.assertEqual(builtin_skills.install(self.data, make_source(self.root, "v1")), [])
        self.assertEqual(self.target.read_text(encoding="utf-8"), "owner's")

    def test_the_bundled_copy_is_the_one_in_the_repository(self) -> None:
        repo = Path(__file__).resolve().parents[2] / ".agents" / "skills" / "loro-para-agentes" / "SKILL.md"
        if not repo.exists():  # a packaged copy has no .agents folder
            self.skipTest("no repository checkout")
        bundled = builtin_skills.BUILTIN_DIR / "loro-para-agentes" / "SKILL.md"
        self.assertEqual(repo.read_text(encoding="utf-8"), bundled.read_text(encoding="utf-8"),
                         "copy .agents/skills/loro-para-agentes/SKILL.md to server/loro_api/builtin_skills/loro-para-agentes/")

    def test_a_project_skill_hides_a_general_one_with_the_same_name(self) -> None:
        project = self.root / "proj"
        (project / ".agents" / "skills" / "x").mkdir(parents=True)
        (project / ".agents" / "skills" / "x" / "SKILL.md").write_text("---\nname: same\ndescription: p\n---\n", encoding="utf-8")
        general = self.root / "general"
        (general / "same").mkdir(parents=True)
        (general / "same" / "SKILL.md").write_text("---\nname: same\ndescription: g\n---\n", encoding="utf-8")
        found = skills.discover(str(project), [general])
        self.assertEqual([(s.name, s.scope) for s in found], [("same", "project")])


if __name__ == "__main__":
    unittest.main()
