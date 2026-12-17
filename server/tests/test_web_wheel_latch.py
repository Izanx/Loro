"""Mouse-wheel gestures keep scrolling the element where they started."""

import json
import re
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path

from web_page import WEB

OSASCRIPT = shutil.which("osascript")
WHEEL_LATCH = (WEB / "static" / "wheel-latch.js").read_text(encoding="utf-8")
DOM = """
let clock = 0;
const performance = { now: () => clock };
let listen;
let listenerOptions;
const window = { addEventListener(type, handler, options) {
  if (type !== 'wheel') throw new Error('Expected the wheel listener');
  listen = handler;
  listenerOptions = options;
} };

class Element {
  constructor(parentElement = null, overflow = 'auto') {
    Object.assign(this, {
      parentElement, isConnected: true, scrollTop: 0, scrollLeft: 0,
      clientHeight: 100, scrollHeight: 1000, clientWidth: 240, scrollWidth: 1000,
      style: { overflowX: overflow, overflowY: overflow, direction: 'ltr' },
      marker: null,
    });
  }
  closest(selector) {
    if (this.marker && selector.split(', ').includes(this.marker)) return this;
    return this.parentElement?.closest(selector);
  }
  contains(node) {
    for (let element = node; element; element = element.parentElement) if (element === this) return true;
    return false;
  }
  scrollBy({ left, top }) {
    this.scrollLeft += left;
    this.scrollTop += top;
  }
}

const getComputedStyle = element => element.style;
const root = new Element(null, 'visible');
const document = { scrollingElement: root };
const outer = new Element(root);
const inner = new Element(outer);
const child = new Element(inner, 'visible');

function wheel(target, advance = 0, options = {}) {
  clock += advance;
  let prevented = false;
  listen({
    target, deltaY: 10, deltaX: 0, deltaMode: 0, cancelable: true,
    preventDefault() { prevented = true; },
    ...options,
  });
  return prevented;
}
"""


class WebWheelLatchSourceTests(unittest.TestCase):
    def test_all_three_pages_load_the_script_after_legacy_storage(self) -> None:
        for page in ("chat", "setup", "welcome"):
            with self.subTest(page=page):
                html = (WEB / f"{page}.html").read_text(encoding="utf-8")
                scripts = re.findall(r'<script src="([^"]+)"></script>', html)
                self.assertEqual(scripts[scripts.index("/static/legacy-storage.js") + 1], "/static/wheel-latch.js")


@unittest.skipUnless(OSASCRIPT, "needs a JavaScript engine (macOS)")
class WebWheelLatchTests(unittest.TestCase):
    def run_js(self, scenario: str) -> object:
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "wheel-latch-test.js"
            path.write_text(f"{DOM}\n{WHEEL_LATCH}\n{scenario}", encoding="utf-8")
            result = subprocess.run(
                [OSASCRIPT or "", "-l", "JavaScript", str(path)],
                capture_output=True, text=True, timeout=60, stdin=subprocess.DEVNULL,
            )
        self.assertEqual(result.returncode, 0, result.stderr)
        return json.loads(result.stdout)

    def test_a_fresh_gesture_uses_the_inner_panel_and_keeps_native_scrolling(self) -> None:
        self.assertEqual(self.run_js("""
            JSON.stringify([listenerOptions, wheel(child), wheel(outer, 100),
                            inner.scrollTop, outer.scrollTop]);
        """), [{"capture": True, "passive": False}, False, True, 10, 0])

    def test_a_continuous_gesture_keeps_the_outer_panel_past_the_initial_timeout(self) -> None:
        self.assertEqual(self.run_js("""
            JSON.stringify([wheel(outer), wheel(child, 300), wheel(child, 300),
                            outer.scrollTop, inner.scrollTop]);
        """), [False, True, True, 20, 0])

    def test_a_pause_releases_the_outer_panel(self) -> None:
        self.assertEqual(self.run_js("""
            JSON.stringify([wheel(outer), wheel(child, 400), wheel(outer, 100),
                            outer.scrollTop, inner.scrollTop]);
        """), [False, False, True, 0, 10])

    def test_reaching_an_edge_releases_the_latch(self) -> None:
        self.assertEqual(self.run_js("""
            wheel(outer);
            outer.scrollTop = 900;
            JSON.stringify([wheel(child, 100), wheel(child, 100), outer.scrollTop, inner.scrollTop]);
        """), [False, False, 900, 0])

    def test_zoom_editors_and_opted_out_elements_keep_native_wheel_events(self) -> None:
        self.assertEqual(self.run_js("""
            wheel(outer);
            const zoom = [wheel(child, 10, { ctrlKey: true }), wheel(child, 10, { metaKey: true })];
            const excluded = ['.cm-editor', '.xterm', 'textarea', 'input', '[data-wheel-free]'].map(marker => {
              inner.marker = marker;
              return wheel(child, 10);
            });
            JSON.stringify([zoom, excluded, outer.scrollTop]);
        """), [[False, False], [False] * 5, 0])

    def test_a_dialog_over_the_latched_panel_takes_the_wheel_at_once(self) -> None:
        self.assertEqual(self.run_js("""
            const dialog = new Element(root, 'visible');
            dialog.marker = 'dialog';
            const list = new Element(dialog);
            const row = new Element(list, 'visible');
            wheel(outer);
            JSON.stringify([wheel(row, 100), wheel(row, 100), outer.scrollTop, wheel(child, 100)]);
        """), [False, False, 0, True])

    def test_the_terminal_output_opts_out_of_the_latch(self) -> None:
        source = (WEB / "static" / "terminal-workspace.js").read_text(encoding="utf-8")
        self.assertIn("host.dataset.wheelFree = ''", source)
        self.assertIn("host.dataset.terminalOutput = ''", source)

    def test_line_and_page_deltas_are_scaled_to_pixels(self) -> None:
        self.assertEqual(self.run_js("""
            wheel(outer);
            wheel(child, 100, { deltaMode: 1, deltaY: 3 });
            wheel(child, 100, { deltaMode: 2, deltaY: 2 });
            JSON.stringify(outer.scrollTop);
        """), 248)

    def test_shift_wheel_latches_horizontally(self) -> None:
        self.assertEqual(self.run_js("""
            wheel(outer, 0, { shiftKey: true });
            JSON.stringify([wheel(child, 100, { shiftKey: true, deltaMode: 2, deltaY: 1 }),
                            outer.scrollLeft, outer.scrollTop]);
        """), [True, 100, 0])

    def test_falls_back_to_the_document_when_no_panel_can_scroll(self) -> None:
        self.assertEqual(self.run_js("""
            outer.style.overflowY = 'hidden';
            inner.scrollTop = 900;
            const first = wheel(child);
            inner.scrollTop = 0;
            JSON.stringify([first, wheel(child, 100), root.scrollTop, inner.scrollTop]);
        """), [False, True, 10, 0])

    def test_skips_panels_at_their_edge_and_releases_a_detached_latch(self) -> None:
        self.assertEqual(self.run_js("""
            inner.scrollTop = 900;
            wheel(child);
            const redirected = wheel(root, 100);
            outer.isConnected = false;
            inner.scrollTop = 0;
            JSON.stringify([redirected, wheel(child, 100), outer.scrollTop]);
        """), [True, False, 10])
