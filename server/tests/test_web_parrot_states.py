"""C-73: the chat's avatar is Loro's colour logo (not the one-ink PARROT) and takes its pose from the turn."""

import json
import re
import unittest

from test_web_orchestration_live import OSASCRIPT, run_js
from web_page import WEB, chat_page_source

BRAND = (WEB / "static" / "brand.js").read_text(encoding="utf-8")
CSS = (WEB / "static" / "fonts.css").read_text(encoding="utf-8")
CHAT = chat_page_source()
LOGO = (WEB.parents[2] / "branding" / "loro-cabeza.svg").read_text(encoding="utf-8")
COLOR_PARROT_KT = (WEB.parents[2] / "app" / "src" / "main" / "java" / "dev" / "sergiomoral" / "loro" / "ui" / "components"
                   / "ColorParrot.kt")
STATES = ("thinking", "working", "waiting", "doubt", "listening", "talking", "done", "quota", "error")
LOGO_COLOURS = ("#FBBF24", "#22B45F", "#EF3B36", "#1FB0D2", "#3DD9F5", "#18202A")
# The keyframes of branding/loro-estados.html, copied with the lo- prefix.
KEYFRAMES = ("blink", "slowblink", "look", "scan", "lookup", "breathe", "sway", "fan", "perk", "bob", "hop", "ponder",
             "rock", "tiltq", "lean", "nod", "squint", "talk", "talkup", "spin", "dot", "hgflip", "hgtop", "hgbot", "pop",
             "wave", "twinkle", "zz", "shake")


def _kotlin_string(body: str) -> str:
    return "".join(re.findall(r'"([^"]*)"', body))


def _web_marks() -> dict[str, list[tuple[str, str, float, str]]]:
    block = re.search(r"const PARROT_MARKS = \{(.*?)\n  \};", BRAND, re.S).group(1)
    marks = {}
    for state, parts in re.findall(r"(\w+): \[(.*?)\n    \],", block, re.S):
        marks[state] = [(part, colour, float(stroke), "".join(re.findall(r"'([^']*)'", d)))
                        for part, colour, stroke, d in re.findall(
                            r"\['([\w-]+)', '(#[0-9A-F]{6})', ([\d.]+), ((?:'[^']*'\s*\+?\s*)+)\]", parts)]
    return marks


def _android_marks() -> dict[str, list[tuple[str, str, float, str]]]:
    source = COLOR_PARROT_KT.read_text(encoding="utf-8")
    block = re.search(r"internal val ColorParrotMarks = mapOf\((.*?)\n\)", source, re.S).group(1)
    marks = {}
    for state, parts in re.findall(r"ParrotState\.(\w+) to listOf\((.*?)\n    \),", block, re.S):
        marks[state.lower()] = [(part, f"#{colour}", float(stroke), _kotlin_string(d))
                                for part, colour, stroke, d in re.findall(
                                    r'MarkPart\(\s*"([\w-]+)", 0xFF([0-9A-F]{6}), ([\d.]+)f,\s*((?:"[^"]*"\s*\+?\s*)+),?\s*\)', parts)]
    return marks


def _web_parrot() -> str:
    return re.search(r"const COLOR_PARROT = `(.*?)`;", BRAND, re.S).group(1)


class WebParrotSourceTests(unittest.TestCase):
    def test_chat_mounts_a_separate_avatar_on_messages_and_welcome(self) -> None:
        self.assertIn('data-chat-avatar="welcome" aria-hidden="true"', CHAT)
        self.assertIn('data-chat-avatar="message" aria-hidden="true"', CHAT)
        self.assertIn("row.lastElementChild.replaceWith(next.lastElementChild)", CHAT)

    def test_the_avatar_is_the_colour_logo_and_not_the_silhouette(self) -> None:
        parrot = _web_parrot()
        for colour in LOGO_COLOURS:
            with self.subTest(colour=colour):
                self.assertIn(f'fill="{colour}"', parrot)
        self.assertNotIn("currentColor", parrot)
        self.assertIn('viewBox="20 20 472 400"', BRAND)
        # Every shape of branding/loro-cabeza.svg is drawn with the same path and colour.
        for d in re.findall(r'\sd="([^"]+)"', LOGO):
            with self.subTest(d=d[:24]):
                self.assertIn(f'd="{d}"', parrot)
        for name in ("ears", "head", "visor", "eyes", "eye-l", "eye-r", "beak", "beak-lower", "beak-upper", "crest",
                     "feather-yellow", "feather-blue", "feather-red", "feather-green"):
            with self.subTest(layer=name):
                self.assertIn(f'class="{name}"', parrot)
        self.assertNotIn(" id=", parrot)  # One per message: ids would clash.

    def test_the_colour_parrot_matches_android(self) -> None:
        if not COLOR_PARROT_KT.exists():
            self.skipTest("The Android sources are not next to the server")
        source = COLOR_PARROT_KT.read_text(encoding="utf-8")
        block = re.search(r"internal val ColorParrotLayers = listOf\((.*?)\n\)", source, re.S).group(1)
        android_paths = [_kotlin_string(d) for d in re.findall(r"ParrotShape\.Svg\(\s*((?:\"[^\"]*\"\s*\+?\s*)+),?\s*\)", block)]
        web_paths = re.findall(r'<path class="[\w-]+"(?: fill="#[0-9A-F]{6}")? d="([^"]+)"', _web_parrot())
        self.assertEqual(9, len(web_paths))
        self.assertEqual(web_paths, android_paths)
        web_colours = set(re.findall(r'fill="(#[0-9A-F]{6})"', _web_parrot()))
        android_colours = {f"#{c}" for c in re.findall(r"0xFF([0-9A-F]{6})", block)}
        self.assertEqual(web_colours, android_colours)

    @unittest.skipUnless(OSASCRIPT, "needs a JavaScript engine (macOS)")
    def test_the_outline_keeps_the_head_visible_on_a_light_page(self) -> None:
        # Stroked copies of head, ears and crest are drawn first, so only the outer half of the line shows.
        self.assertIn("const OUTLINE = { colour: '#18202A', width: 28, opacity: 0.5 };", BRAND)
        script = """
var window = {};
var document = { addEventListener() {} };
var localStorage = { getItem() { return 'loro'; } };
""" + BRAND + """
JSON.stringify(window.LoroStyle.brand(26, 'idle'));
"""
        svg = json.loads(run_js(script))
        outline = re.search(r'<g class="silhouette"([^>]*)>(.*?)</g></g>', svg, re.S)
        self.assertIsNotNone(outline)
        attributes, shapes = outline.groups()
        for attribute in ('fill="none"', 'stroke="#18202A"', 'stroke-width="28"', 'stroke-linejoin="round"', 'opacity="0.5"'):
            self.assertIn(attribute, attributes)
        # Ears (4), head and the four feathers (inside .crest, so they turn with it); no fills and no ids.
        self.assertEqual(9, len(re.findall(r"<(?:path|ellipse) ", shapes)))
        self.assertEqual(4, len(re.findall(r"<path ", shapes.split('<g class="crest">')[1])))
        self.assertNotIn("fill=", shapes)
        self.assertNotIn(" id=", shapes)
        # Under every fill, and with the paths of the logo.
        self.assertLess(svg.index('class="silhouette"'), svg.index('class="ears"'))
        self.assertLess(svg.index('class="silhouette"'), svg.index('class="head"'))
        for d in re.findall(r'<path class="(?:head|ear-[lr]-band|feather-\w+)"(?: fill="#[0-9A-F]{6}")? d="([^"]+)"', svg):
            self.assertIn(f'<path d="{d}"/>', shapes)
        self.assertEqual(1, svg.count('class="silhouette"'))

    def test_the_outline_matches_android(self) -> None:
        if not COLOR_PARROT_KT.exists():
            self.skipTest("The Android sources are not next to the server")
        source = COLOR_PARROT_KT.read_text(encoding="utf-8")
        self.assertIn("PARROT_OUTLINE_ARGB = 0xFF18202A", source)
        self.assertIn("PARROT_OUTLINE_ALPHA = 0.5f", source)
        self.assertIn("PARROT_OUTLINE_WIDTH = 28f", source)
        self.assertIn("ParrotPart.EARS, ParrotPart.HEAD, ParrotPart.CREST", source)

    def test_the_silhouette_stays_for_the_header_and_the_rest(self) -> None:
        silhouette = re.search(r"const PARROT = `(.*?)`;", BRAND, re.S).group(1)
        self.assertIn('fill="currentColor"', silhouette)
        self.assertNotIn("${PARROT}", BRAND.split("const COLOR_PARROT", 1)[1])
        self.assertIn("node.innerHTML = iconMarkup(currentIcon(), Number(node.dataset.brand));", BRAND)

    def test_every_pose_is_available_when_motion_is_reduced(self) -> None:
        static_css = CSS.split("/* The loops of branding/loro-estados.html", 1)[0]
        for state in STATES:
            with self.subTest(state=state):
                self.assertRegex(static_css, rf'\.lo-brand\[data-state="{state}"\] \.lo-parrot [^{{]+ \{{ (transform|fill):')
                self.assertNotIn(f'[data-state="{state}"][data-animated]', static_css)
        self.assertIn('.lo-brand[data-state="error"] .lo-parrot .eyes { fill: #F87171; }', static_css)
        self.assertIn('.lo-brand[data-state="quota"] .lo-parrot .eyes rect { transform: translateY(14px) scaleY(.12); }', static_css)
        self.assertIn('@media (prefers-reduced-motion: reduce) { .lo-brand, .lo-brand * { animation: none !important; } }', CSS)
        self.assertNotIn("settledParrots", CHAT)  # «done» stays: the last answer of a finished chat keeps its pose

    def test_every_pose_has_its_animation_and_done_plays_once(self) -> None:
        loops = CSS.split("/* The loops of branding/loro-estados.html", 1)[1].split("@keyframes", 1)[0]
        rules = [line for line in loops.splitlines() if "animation:" in line]
        self.assertGreaterEqual(len(rules), 30)
        for rule in rules:
            with self.subTest(rule=rule):
                self.assertIn("[data-animated]", rule)
                for name in re.findall(r"animation: (lo-[\w-]+)", rule):
                    self.assertIn(f"@keyframes {name} ", CSS)
        for state in ("idle",) + STATES:
            with self.subTest(state=state):
                self.assertIn(f'.lo-brand[data-state="{state}"][data-animated]', loops)
        for name in KEYFRAMES:
            with self.subTest(keyframes=name):
                self.assertIn(f"@keyframes lo-{name} ", CSS)
        done = [rule for rule in rules if '[data-state="done"]' in rule]
        self.assertTrue(done)
        for rule in done:
            self.assertNotIn("infinite", rule)
        self.assertIn('.lo-brand[data-state="done"][data-animated] .lo-parrot .all { animation: lo-hop 1.8s ease-in-out; }', CSS)

    def test_each_adornment_is_shown_only_in_its_pose(self) -> None:
        for state in STATES:
            if state == "talking":
                continue
            with self.subTest(state=state):
                self.assertIn(f'.lo-brand[data-state="{state}"] [data-mark="{state}"]', CSS)
        self.assertIn(".lo-parrot .lo-mark { display: none; }", CSS)

    def test_adornments_match_android(self) -> None:
        web = _web_marks()
        self.assertEqual(set(web), set(STATES) - {"talking"})
        self.assertEqual(sum(len(parts) for parts in web.values()), 22)
        if not COLOR_PARROT_KT.exists():
            self.skipTest("The Android sources are not next to the server")
        self.assertEqual(web, _android_marks())

@unittest.skipUnless(OSASCRIPT, "needs a JavaScript engine (macOS)")
class WebParrotStateTests(unittest.TestCase):
    def test_parrot_state_follows_the_turn_and_only_the_latest_success_celebrates(self) -> None:
        start = CHAT.index("    const stoppedMessageMarks")
        end = CHAT.index("    function renderMessageAvatar", start)
        cases = [
            ({"streaming": True}, True, "thinking"),
            ({"streaming": True, "steps": [{"kind": "thought"}]}, True, "thinking"),
            ({"streaming": True, "steps": [{"kind": "tool"}]}, True, "working"),
            ({"streaming": True, "steps": [{"kind": "event", "icon": "assignment"}]}, True, "working"),
            ({"streaming": True, "checklist": [{"status": "IN_PROGRESS"}]}, True, "working"),
            ({"streaming": True, "text": "Hi", "subagents": [{"done": False}]}, True, "working"),
            ({"streaming": True, "text": "Hi", "steps": [{"kind": "tool", "phase": "RUNNING"}]}, True, "working"),
            ({"streaming": True, "text": "Hi", "steps": [{"kind": "tool", "phase": "DONE"}]}, True, "talking"),
            ({"streaming": True, "text": "⚠️ Draft"}, True, "talking"),
            ({"streaming": True, "pendingPermission": "ask"}, True, "waiting"),
            ({"streaming": True, "permissionRequest": {"resolved": None}}, True, "waiting"),
            ({"streaming": True, "permissionRequest": {"resolved": False}}, True, "thinking"),
            ({"questions": [{"question": "Go on?"}]}, True, "waiting"),
            ({"questions": [{"question": "Go on?"}]}, False, "idle"),
            ({"plan": {"status": "pending"}}, True, "waiting"),
            ({"versions": {"status": "pending"}}, True, "waiting"),
            ({"sandbox": {"state": None}, "turnOutcome": "done"}, True, "waiting"),
            ({"turnOutcome": "done", "text": "Ready"}, True, "done"),
            ({"turnOutcome": "done", "text": "Ready"}, False, "idle"),
            ({"text": "History"}, True, "done"),
            ({"turnOutcome": "cancelled", "text": "Partial", "questions": [{}]}, True, "idle"),
            ({"text": "Partial\n⚠️ interrupted"}, False, "idle"),
            ({"text": "(Cancelled)"}, True, "idle"),
            ({"text": "⚠️ Engine failure"}, False, "error"),
            ({"text": "Partial\n\n⚠️ Engine failure"}, True, "error"),
            ({"turnOutcome": "error", "text": "Engine failure"}, False, "error"),
            ({"turnOutcome": "quota", "text": "⚠️ Engine failure"}, False, "quota"),
            ({"turnOutcome": "done", "text": "Ready\n⚠️ Tests skipped"}, True, "done"),
        ]
        script = CHAT[start:end] + f"""
const cases = {json.dumps(cases)};
JSON.stringify(cases.map(([message, latest]) => messageParrotState(message, latest)));
"""
        self.assertEqual(json.loads(run_js(script)), [state for _, _, state in cases])

    def test_only_the_custom_icon_goes_in_a_bubble(self) -> None:
        script = """
var window = {};
var document = { addEventListener() {} };
var icon = 'loro';
var localStorage = { getItem() { return icon; } };
""" + BRAND + """
function check(kind, state, animated) {
  let bubble;
  const node = {
    dataset: { chatAvatar: kind },
    classList: { toggle(name, on) { if (name === 'lo-avatar-bubble') bubble = on; } },
  };
  window.LoroStyle.updateChatAvatar(node, state, animated);
  return [bubble, node.innerHTML];
}
const message = check('message', 'working', true);
const welcome = check('welcome');
const history = check('message', 'error', false);
icon = 'terminal';
JSON.stringify([message, welcome, history, check('message', 'error', true), check('welcome')]);
"""
        message, welcome, history, custom, custom_welcome = json.loads(run_js(script))
        self.assertFalse(message[0])
        self.assertIn('data-state="working" data-animated', message[1])
        self.assertIn('width:26px', message[1])
        for colour in LOGO_COLOURS:
            self.assertIn(colour, message[1])
            self.assertIn(colour, welcome[1])
        self.assertNotIn('currentColor', message[1])
        self.assertNotIn('currentColor', welcome[1])
        self.assertFalse(welcome[0])
        self.assertIn('data-state="idle" data-animated', welcome[1])
        self.assertIn('width:56px', welcome[1])
        self.assertIn('data-state="error"', history[1])
        self.assertNotIn('data-animated', history[1])
        self.assertIn('class="lo-parrot"', message[1])
        self.assertIn('data-mark="working"', message[1])
        for bubble, html in (custom, custom_welcome):
            self.assertTrue(bubble)
            self.assertIn('terminal', html)
            self.assertNotIn('data-state', html)
            self.assertNotIn('data-animated', html)
            self.assertNotIn('lo-parrot', html)
            self.assertNotIn('#FBBF24', html)

    def test_only_the_message_in_progress_and_the_last_one_loop(self) -> None:
        start = CHAT.index("    const stoppedMessageMarks")
        end = CHAT.index("    function renderMessages(", start)
        script = """
var calls = [];
var LoroStyle = { updateChatAvatar(node, state, animated) { calls.push([state, animated]); } };
""" + CHAT[start:end] + """
const row = () => ({ firstElementChild: {} });
const history = [
  [{ text: 'Old answer' }, false],
  [{ text: '⚠️ Engine failure' }, false],
  [{ streaming: true, text: 'Writing' }, false],
  [{ text: 'Latest answer' }, true],
];
history.forEach(([message, latest]) => renderMessageAvatar(row(), message, latest));
JSON.stringify(calls);
"""
        self.assertEqual(json.loads(run_js(script)),
                         [["idle", False], ["error", False], ["talking", True], ["done", False]])

    def test_a_live_pose_is_held_so_the_gear_does_not_blink(self) -> None:
        start = CHAT.index("    const stoppedMessageMarks")
        end = CHAT.index("    function renderMessages(", start)
        script = """
var calls = [], timers = [], clock = 1000;
var LoroStyle = { updateChatAvatar(node, state, animated) { calls.push(state); } };
var setTimeout = (fn, ms) => { timers.push(ms); return timers.length; };
var clearTimeout = () => {};
var renderMessages = () => {};
Date.now = () => clock;
""" + CHAT[start:end] + """
const row = () => ({ firstElementChild: {} });
const message = { streaming: true, text: 'Hi', steps: [{ kind: 'tool', phase: 'RUNNING' }] };
renderMessageAvatar(row(), message, true);            // working
message.steps = [{ kind: 'tool', phase: 'DONE' }];
clock += 300; renderMessageAvatar(row(), message, true);   // would be talking: held
clock += 1300; renderMessageAvatar(row(), message, true);  // the hold is over
message.streaming = false; message.turnOutcome = 'done';
clock += 10; renderMessageAvatar(row(), message, true);    // an end state is never held
JSON.stringify([calls, timers.length]);
"""
        calls, timers = json.loads(run_js(script))
        self.assertEqual(calls, ["working", "working", "talking", "done"])
        self.assertEqual(timers, 1)

    def test_the_avatar_is_kept_when_only_the_pose_changes(self) -> None:
        script = """
var window = {};
var document = { addEventListener() {} };
var localStorage = { getItem() { return 'loro'; } };
""" + BRAND + """
const attrs = {};
const glyph = { dataset: {}, toggleAttribute(name, on) { attrs[name] = on; } };
let writes = 0;
const node = {
  dataset: { chatAvatar: 'message' },
  classList: { toggle() {} },
  get firstElementChild() { return glyph; },
  set innerHTML(html) { writes++; glyph.dataset.state = /data-state="(\\w+)"/.exec(html)[1]; },
};
window.LoroStyle.updateChatAvatar(node, 'thinking', true);
window.LoroStyle.updateChatAvatar(node, 'talking', true);
window.LoroStyle.updateChatAvatar(node, 'done', false);
JSON.stringify([writes, glyph.dataset.state, attrs['data-animated']]);
"""
        self.assertEqual(json.loads(run_js(script)), [1, "done", False])
