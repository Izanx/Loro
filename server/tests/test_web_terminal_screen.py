"""The web terminal is xterm.js: the Loro layer around it (theme, size, links, highlighting) and how it is shipped."""

import json
import re
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path

from web_page import WEB

NODE = shutil.which("node") or ("/opt/homebrew/bin/node" if Path("/opt/homebrew/bin/node").exists() else None)
STATIC = WEB / "static"
VENDOR = STATIC / "vendor" / "xterm"
SERVER = WEB.parent.parent

FAKES = """
const calls = [];
class FakeBuffer {
  constructor(lines) { this.lines = lines; this.type = 'normal'; this.baseY = 0; this.cursorY = lines.length; this.length = lines.length; }
  getLine(at) {
    const line = this.lines[at];
    return line === undefined ? undefined : {
      translateToString: () => line.text,
      getCell: (x) => ({ isFgDefault: () => !line.painted }),
    };
  }
  getNullCell() { return {}; }
}
class FakeTerminal {
  constructor(options) {
    this.options = options; this.rows = 24; this.cols = 80; this.handlers = {}; this.markers = []; this.decorations = [];
    this.buffer = { active: new FakeBuffer([]) }; this.unicode = {}; this.selection = '';
  }
  loadAddon(addon) { addon.terminal = this; }
  open() {}
  onData(handler) { this.handlers.data = handler; }
  onResize(handler) { this.handlers.resize = handler; }
  attachCustomKeyEventHandler(handler) { this.keys = handler; }
  registerLinkProvider(provider) { this.links = provider; }
  registerMarker(offset) {
    const marker = { offset, line: this.buffer.active.baseY + this.buffer.active.cursorY + offset, isDisposed: false, dispose() { this.isDisposed = true; } };
    this.markers.push(marker);
    return marker;
  }
  registerDecoration(options) { this.decorations.push(options); return { dispose: () => { options.disposed = true; } }; }
  write(text, done) { calls.push(['write', text]); done?.(); }
  reset() { calls.push(['reset']); }
  hasSelection() { return this.selection !== ''; }
  getSelection() { return this.selection; }
  clearSelection() { this.selection = ''; }
}
class FakeFit { fit() { calls.push(['fit']); } }
class FakeSearch {
  onDidChangeResults() {}
  findNext(query, options) { calls.push(['next', query, options.incremental]); return true; }
  findPrevious(query) { calls.push(['previous', query]); return true; }
  clearDecorations() { calls.push(['clear-search']); }
}
class FakeUnicode {}
const style = {
  backgroundColor: 'rgb(10, 11, 14)', color: 'rgb(230, 230, 240)', fontFamily: 'Source Code Pro, monospace',
  getPropertyValue: (name) => (name.startsWith('--vt-') ? '#' + String(Number(name.slice(5)) + 100).padStart(6, '0') : ''),
};
const getComputedStyle = () => style;
const navigator = { clipboard: { writeText: (text) => { calls.push(['copy', text]); return Promise.resolve(); } } };
const host = { clientWidth: 800, clientHeight: 400 };
const events = [];
const on = {
  data: (text) => events.push(['data', text]), size: (size) => events.push(['size', size]),
  link: (kind, target) => events.push(['link', kind, target]), results: (index, count) => events.push(['results', index, count]),
};
const make = () => LoroTerminalScreen.create(host, on, {
  Terminal: FakeTerminal, FitAddon: FakeFit, SearchAddon: FakeSearch, Unicode11Addon: FakeUnicode, observe: false,
});
"""


@unittest.skipUnless(NODE, "needs node")
class TerminalScreenTests(unittest.TestCase):
    def run_js(self, scenario: str) -> object:
        source = "\n".join(
            [FAKES, (STATIC / "terminal-view.js").read_text(encoding="utf-8"),
             (STATIC / "terminal-screen.js").read_text(encoding="utf-8"), scenario]
        )
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "terminal-screen-test.js"
            path.write_text(source, encoding="utf-8")
            result = subprocess.run([NODE or "", str(path)], capture_output=True, text=True, timeout=60, stdin=subprocess.DEVNULL)
        self.assertEqual(result.returncode, 0, result.stderr)
        return json.loads(result.stdout)

    def test_the_theme_takes_the_page_colours_and_the_sixteen_palette_entries(self) -> None:
        self.assertEqual(self.run_js("""
            const theme = make().term.options.theme;
            console.log(JSON.stringify([theme.background, theme.foreground, theme.red, theme.brightWhite, theme.cursor,
              make().term.options.fontFamily, make().term.options.allowProposedApi, make().term.unicode.activeVersion]));
        """), ["rgb(10, 11, 14)", "rgb(230, 230, 240)", "#000101", "#000115", "rgb(230, 230, 240)",
               "Source Code Pro, monospace", True, "11"])

    def test_the_addons_also_work_when_they_arrive_as_their_bundle_modules(self) -> None:
        # The xterm addon bundles set window.FitAddon = {FitAddon: class}; the screen must take the class inside.
        self.assertEqual(self.run_js("""
            const screen = LoroTerminalScreen.create(host, on, {
              Terminal: FakeTerminal, FitAddon: { FitAddon: FakeFit }, SearchAddon: { SearchAddon: FakeSearch },
              Unicode11Addon: { Unicode11Addon: FakeUnicode }, observe: false,
            });
            console.log(JSON.stringify([screen.term instanceof FakeTerminal, screen.term.unicode.activeVersion]));
        """), [True, "11"])

    def test_what_is_typed_and_the_size_reach_the_session_within_what_the_server_accepts(self) -> None:
        self.assertEqual(self.run_js("""
            const screen = make();
            screen.term.handlers.data('ls\\r');
            screen.term.rows = 3; screen.term.cols = 900;
            screen.term.handlers.resize();
            screen.term.rows = 40; screen.term.cols = 132;
            screen.term.handlers.resize();
            console.log(JSON.stringify(events));
        """), [["data", "ls\r"], ["size", {"rows": 8, "columns": 500}], ["size", {"rows": 40, "columns": 132}]])

    def test_ctrl_c_copies_a_selection_and_is_the_interrupt_otherwise(self) -> None:
        self.assertEqual(self.run_js("""
            const screen = make();
            const key = { type: 'keydown', ctrlKey: true, metaKey: false, key: 'c' };
            const without = screen.term.keys(key);
            screen.term.selection = 'hello';
            const withSelection = screen.term.keys(key);
            console.log(JSON.stringify([without, withSelection, screen.term.selection, calls.filter(c => c[0] === 'copy')]));
        """), [True, False, "", [["copy", "hello"]]])

    def test_files_and_pages_in_the_output_are_links(self) -> None:
        self.assertEqual(self.run_js("""
            const screen = make();
            screen.term.buffer.active = new FakeBuffer([{ text: 'see src/app.py:12 and https://example.com/x.' }]);
            let links;
            screen.term.links.provideLinks(1, (found) => { links = found; });
            links.forEach(link => link.activate());
            console.log(JSON.stringify([links.map(l => [l.range.start.x, l.range.end.x, l.range.start.y]), events]));
        """), [[[5, 17, 1], [23, 43, 1]], [["link", "file", "src/app.py:12"], ["link", "url", "https://example.com/x"]]])

    def test_error_lines_are_coloured_unless_the_program_painted_them_or_it_is_a_full_screen_program(self) -> None:
        self.assertEqual(self.run_js("""
            const screen = make();
            const lines = [{ text: 'fine' }, { text: 'Error: it broke' }, { text: 'error in red', painted: true }, { text: 'BUILD SUCCESSFUL' }];
            screen.term.buffer.active = new FakeBuffer(lines);
            screen.highlight(true);
            screen.write('x');
            const normal = screen.term.decorations.map(d => [d.width, d.foregroundColor]);
            screen.term.decorations.length = 0;
            screen.term.buffer.active.type = 'alternate';
            screen.write('y');
            console.log(JSON.stringify([normal, screen.term.decorations.length]));
        """), [[[15, "#000101"], [16, "#000102"]], 0])

    def test_switching_the_highlighting_off_removes_what_was_painted(self) -> None:
        self.assertEqual(self.run_js("""
            const screen = make();
            screen.term.buffer.active = new FakeBuffer([{ text: 'Error: x' }]);
            screen.highlight(true);
            screen.write('x');
            screen.highlight(false);
            console.log(JSON.stringify(screen.term.decorations.map(d => d.disposed === true)));
        """), [True])

    def test_an_empty_search_clears_the_marks_and_a_query_searches_in_both_directions(self) -> None:
        self.assertEqual(self.run_js("""
            const screen = make();
            screen.find('');
            screen.find('abc', { incremental: true });
            screen.find('abc', { backwards: true });
            console.log(JSON.stringify([calls.filter(c => c[0] !== 'fit'), events]));
        """), [[["clear-search"], ["next", "abc", True], ["previous", "abc"]], [["results", -1, 0]]])

    def test_output_is_written_as_it_comes_and_reset_clears_the_screen(self) -> None:
        self.assertEqual(self.run_js("""
            const screen = make();
            screen.write('\\x1b[?1049h hi');
            screen.reset();
            console.log(JSON.stringify(calls));
        """), [["write", "\x1b[?1049h hi"], ["reset"]])


class TerminalShippingTests(unittest.TestCase):
    def test_xterm_is_served_from_the_vendor_folder_with_its_licence_and_packaged(self) -> None:
        for name in ("xterm.js", "xterm.css", "addon-fit.js", "addon-search.js", "addon-unicode11.js", "LICENSE"):
            self.assertTrue((VENDOR / name).is_file(), name)
        self.assertIn("xterm", (STATIC / "vendor" / "README.md").read_text(encoding="utf-8"))
        self.assertIn("vendor/xterm/*", (SERVER / "loro.spec").read_text(encoding="utf-8"))

    def test_the_chat_loads_xterm_before_the_screen_and_the_workspace_and_no_longer_the_own_emulator(self) -> None:
        html = (WEB / "chat.html").read_text(encoding="utf-8")
        scripts = re.findall(r'<script src="([^"]+)"></script>', html)
        for name in ("xterm.js", "addon-fit.js", "addon-search.js", "addon-unicode11.js"):
            self.assertLess(scripts.index(f"/static/vendor/xterm/{name}"), scripts.index("/static/terminal-screen.js"))
        self.assertLess(scripts.index("/static/terminal-view.js"), scripts.index("/static/terminal-screen.js"))
        self.assertLess(scripts.index("/static/terminal-screen.js"), scripts.index("/static/terminal-workspace.js"))
        self.assertIn('href="/static/vendor/xterm/xterm.css"', html)
        self.assertNotIn("/static/vt.js", html)
        self.assertFalse((STATIC / "vt.js").exists())

    def test_the_screen_is_not_translated_and_keeps_the_wheel(self) -> None:
        source = (STATIC / "terminal-workspace.js").read_text(encoding="utf-8")
        self.assertIn("host.dataset.noI18n = ''", source)
        self.assertIn("host.dataset.wheelFree = ''", source)
        self.assertIn("/resize`", source)


if __name__ == "__main__":
    unittest.main()
