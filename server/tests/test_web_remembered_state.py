"""Sprint 7: five web controls remember what the user left (open, folded, wrapped), in localStorage like the rest."""

import unittest

from web_page import WEB


def static(name: str) -> str:
    return (WEB / "static" / name).read_text(encoding="utf-8")


class WebRememberedStateTests(unittest.TestCase):
    def test_preferences_helper_prefixes_every_key(self) -> None:
        source = (WEB / "static" / "chat" / "01-preferences.js").read_text(encoding="utf-8")
        self.assertIn("localStorage.getItem(`loro_${key}`)", source)
        self.assertIn("localStorage.setItem(`loro_${key}`, String(value))", source)

    def test_archived_list_is_remembered(self) -> None:
        source = (WEB / "static" / "chat" / "05-conversations.js").read_text(encoding="utf-8")
        self.assertIn("let showArchived = getUiPreference('archived_open', 'false') === 'true';", source)
        self.assertIn("setUiPreference('archived_open', showArchived);", source)

    def test_open_folders_of_the_file_tree_are_remembered_per_project(self) -> None:
        source = static("workspace.js")
        self.assertIn("const expandedKey = (project) => `files_expanded_${project}`;", source)
        self.assertIn("JSON.parse(getUiPreference(expandedKey(project), '[]'))", source)
        self.assertIn("setUiPreference(expandedKey(project), JSON.stringify([...model.expanded]));", source)
        # The folders written by each way of opening one, and the restore on the first look at the project.
        self.assertGreaterEqual(source.count("saveExpanded(project, model)"), 4)
        self.assertIn("const folders = readExpanded(selectedProject);", source)
        self.assertIn("expanded: new Set(folders)", source)
        self.assertIn("readOpenFolders().then(render);", source)

    def test_a_folder_gone_is_dropped_when_the_tree_comes_back(self) -> None:
        source = static("workspace.js")
        start = source.index("async function readOpenFolders()")
        body = source[start:source.index("\n  }\n", start)]
        self.assertIn("catch (_) { model.expanded.delete(path); model.children.delete(path); }", body)
        self.assertIn("saveExpanded(project, model);", body)

    def test_changed_file_open_in_a_commit_is_remembered_per_project(self) -> None:
        source = static("repository.js")
        self.assertIn("const fileOpenKey = () => `repo_file_open@${state.workdir}`;", source)
        self.assertIn("const rememberedFile = () => getUiPreference(fileOpenKey(), null);", source)
        self.assertIn("setUiPreference(fileOpenKey(), path || '');", source)
        self.assertIn("rememberFileOpen(state.fileOpen);", source)
        self.assertIn("const remembered = rememberedFile();", source)

    def test_wrap_in_the_diff_dialog_is_remembered(self) -> None:
        source = static("diff-view.js")
        self.assertIn("const wrapOn = getUiPreference('diff_dialog_wrap', '1') === '1';", source)
        self.assertIn("setUiPreference('diff_dialog_wrap', on ? '1' : '0');", source)

    def test_how_to_fix_it_is_remembered_in_updates(self) -> None:
        source = static("updates.js")
        self.assertIn("const HELP_OPEN_KEY = 'loro_updates_help_open';", source)
        self.assertIn("localStorage.getItem(HELP_OPEN_KEY) !== '0'", source)
        self.assertIn("localStorage.setItem(HELP_OPEN_KEY, open ? '1' : '0');", source)
        self.assertIn("data-help-details", source)
        self.assertIn("rememberHelpOpen(event.target.open);", source)

    def test_storage_access_is_guarded(self) -> None:
        # updates.js runs on /setup, which does not load the preferences helper: it wraps storage itself.
        source = static("updates.js")
        self.assertIn("try { return localStorage.getItem(HELP_OPEN_KEY) !== '0'; }", source)
        self.assertIn("try { localStorage.setItem(HELP_OPEN_KEY, open ? '1' : '0'); }", source)


if __name__ == "__main__":
    unittest.main()
