"""58: export one orchestration as a clean, self-contained HTML report, and its execution diagram as SVG.

The report is built from the same live view as the «Live» tab (`orchestration_live.build_live`, with every task
and message), plus the whole text of each instruction and report from the orchestration's messages. It is meant
to be read, kept and printed to PDF from the browser or the system: light theme, inline CSS, no scripts, no
external resources, and a Content-Security-Policy that allows none either.

Most of what it shows was written by agents, so every text is escaped (`_e`) and cleaned first (`_scrub`): the
project secrets and the API token are hidden, the home folder becomes `~`, and characters XML does not allow are
dropped (the diagram is also a standalone SVG file).

Labels follow the request's language (`i18n.t`); what the agents and the owner wrote stays as written.
"""

from __future__ import annotations

import html
import re
from collections.abc import Iterable
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from . import engine_manifests, i18n
from .handoff import redact_secrets
from .orchestrator.chains import WAITING_ROLE

# The newest tasks and team messages one export carries: enough for weeks of work and still a readable file
# (decided by the owner on 2026-12-11, see the sprint 7 document, task 58).
MAX_TASKS = 500
MAX_MESSAGES = 2000
# The whole report of an executor or its instruction is kept up to here (a report that long is a log).
FULL_TEXT_LIMIT = 20_000
TASK_TEXT_LIMIT = 4000
# Self-contained: inline styles only, nothing else may load or run (also when the file is opened from disk).
CSP = "default-src 'none'; style-src 'unsafe-inline'; img-src data:; base-uri 'none'; form-action 'none'"

# Light colours good for printing; the lanes match the live graph.
LANE_COLORS = ("#3D7FE0", "#C9821A", "#2E9466", "#C0559E", "#7A66E0", "#D0563F", "#1F98A6", "#8A9A22")
STATE_COLORS = {
    "done": "#107E3E", "done_with_problems": "#B46900", "failed": "#BB0000", "stopped": "#6A7D90",
    "running": "#0070F2", "queued": "#6A7D90", "waiting_answer": "#B46900", "waiting_quota": "#6E4FD8",
}
STATE_WORDS = {
    "queued": i18n.mark("Queued"), "running": i18n.mark("In progress"),
    "waiting_answer": i18n.mark("Waiting for an answer"), "waiting_quota": i18n.mark("Waiting for quota"),
    "done": i18n.mark("Completed"), "done_with_problems": i18n.mark("Done with problems"),
    "failed": i18n.mark("Failed"), "stopped": i18n.mark("Stopped"),
}
ORCHESTRATION_STATES = {
    "running": i18n.mark("The principal is working"), "background": i18n.mark("Working in the background"),
    "waiting_answer": i18n.mark("Waiting for your answer"), "idle": i18n.mark("Finished"),
}
TIMELINE_WORDS = {
    "created": i18n.mark("Delegated"), "started": i18n.mark("Started"),
    "attempt_failed": i18n.mark("Attempt failed"), "finished": i18n.mark("Report delivered"),
    "applied": i18n.mark("Changes applied"), "patch_kept": i18n.mark("Changes kept in a patch"),
    "commits": i18n.mark("Commits"), "scope_warning": i18n.mark("Outside its scope"),
}
MESSAGE_WORDS = {
    "owner": i18n.mark("Your message"), "principal": i18n.mark("Principal"), "question": i18n.mark("Question"),
    "instruction": i18n.mark("Instruction"), "report": i18n.mark("Report"), "failure": i18n.mark("Failure"),
    "review": i18n.mark("Final review"), "not_launched": i18n.mark("Not launched"), "note": i18n.mark("Team note"),
    "warning": i18n.mark("Scope warning"), "substitution": i18n.mark("Substitution"), "error": i18n.mark("Error"),
    "notice": i18n.mark("Notice"),
    # CAP-13: what the team says to each other
    "board_note": i18n.mark("Board note"), "team_question": i18n.mark("Question to the principal"),
    "team_answer": i18n.mark("Principal's answer"), "team_message": i18n.mark("Message from the principal"),
    "owner_card": i18n.mark("Question for you"), "owner_answer": i18n.mark("Your answer"),
    "decision": i18n.mark("Decision without an answer"), "decision_closed": i18n.mark("Decision reviewed"),
    "team_notice": i18n.mark("Team notice"),
}
TEAM_NOTICES = {
    "timeout": i18n.mark("No answer in time: the executor chooses the most prudent option"),
    "owner_timeout": i18n.mark("No answer from you in time: that part stopped"),
    "owner_dismissed": i18n.mark("You left the question for later: that part stopped"),
    "board_closed": i18n.mark("The team board closed for this round"),
}
DECISION_STATES = {"pending_review": i18n.mark("Pending review"), "closed": i18n.mark("Reviewed")}
REPORTED = {"done": i18n.mark("Completed"), "done_with_problems": i18n.mark("Done with problems"),
            "not_done": i18n.mark("Not done")}
_CLOSED = {"done", "done_with_problems", "failed", "stopped"}
# Characters XML 1.0 does not allow (and lone surrogates, which cannot be written as UTF-8).
_INVALID = re.compile("[\x00-\x08\x0b\x0c\x0e-\x1f\x7f\ud800-\udfff￾￿]")
_SLUG = re.compile(r"[^a-z0-9]+")


# ---------- cleaning ----------

class _Scrubber:
    """Hides secrets and the home folder in every text of a structure, and drops characters XML refuses."""

    def __init__(self, secrets: dict[str, str] | None, known: Iterable[str], home: str) -> None:
        self.secrets = {name: value for name, value in (secrets or {}).items() if len(value) >= 6}
        self.known = tuple(k for k in known if k)
        self.home = home.rstrip("/") if home and home.rstrip("/") else ""

    def text(self, value: str) -> str:
        for name, secret in self.secrets.items():
            value = value.replace(secret, f"«{name}»")
        value, _ = redact_secrets(value, known_secrets=self.known)
        if self.home:
            value = re.sub(re.escape(self.home) + r"(?![\w.-])", "~", value)
        return _INVALID.sub("", value)

    def __call__(self, value: Any) -> Any:
        if isinstance(value, str):
            return self.text(value)
        if isinstance(value, dict):
            return {key: self(item) for key, item in value.items()}
        if isinstance(value, list):
            return [self(item) for item in value]
        return value


def _e(value: Any) -> str:
    """Escaped for HTML and XML (text and attribute values)."""
    return html.escape(_INVALID.sub("", str(value if value is not None else "")), quote=True)


# ---------- words ----------

def _time(value: Any) -> datetime | None:
    try:
        parsed = datetime.fromisoformat(str(value))
    except (TypeError, ValueError):
        return None
    return parsed if parsed.tzinfo else parsed.replace(tzinfo=UTC)


def _when(value: Any) -> str:
    parsed = _time(value)
    return parsed.astimezone().strftime("%Y-%m-%d %H:%M") if parsed else ""


def _clock(value: Any) -> str:
    parsed = _time(value)
    return parsed.astimezone().strftime("%H:%M") if parsed else ""


def _duration(seconds: Any) -> str:
    try:
        total = max(0, int(seconds or 0))
    except (TypeError, ValueError):
        total = 0
    if total < 60:
        return f"{total} s"
    minutes = round(total / 60)
    return f"{minutes} min" if minutes < 60 else f"{minutes // 60} h {minutes % 60} min"


def _number(value: Any) -> str:
    try:
        text = f"{int(value or 0):,}"
    except (TypeError, ValueError):
        text = "0"
    return text.replace(",", ".") if i18n.language() == "es" else text


def _engine(engine_id: str) -> str:
    return engine_manifests.NAMES.get(engine_id, engine_id)


def _model_line(item: dict[str, Any]) -> str:
    return " · ".join(part for part in (_engine(str(item.get("engine") or "")), str(item.get("model") or "")) if part)


def _clip(text: str, limit: int) -> str:
    text = str(text or "").strip()
    return text if len(text) <= limit else text[:limit].rstrip() + "\n\n" + i18n.t("[…clipped]")


def _quota_words(item: dict[str, Any]) -> str:
    where = " · ".join(part for part in (str(item.get("group") or ""), str(item.get("window") or "")) if part)
    name = _engine(str(item.get("engine") or ""))
    if where:
        return i18n.t("≈{}% of {} quota ({})", item.get("percent", 0), name, where)
    return i18n.t("≈{}% of {} quota", item.get("percent", 0), name)


def _token_words(part: dict[str, Any] | None) -> str:
    part = part or {}
    if part.get("input_tokens") or part.get("output_tokens"):
        return i18n.t("{} tokens (in {} · out {})", _number(part.get("tokens")), _number(part.get("input_tokens")),
                      _number(part.get("output_tokens")))
    return i18n.t("{} tokens", _number(part.get("tokens")))


def slug(title: str) -> str:
    """The file name of an export, without extension."""
    return "loro-" + (_SLUG.sub("-", str(title or "").lower()).strip("-")[:50].strip("-") or "orchestration")


# ---------- what the export reads ----------

def _numbers(tasks: list[dict[str, Any]]) -> dict[str, int]:
    """#1, #2… in the order the tasks were delegated (the diagram and the cards use the same numbers)."""
    return {str(task["id"]): index for index, task in enumerate(tasks, start=1)}


def _full_texts(messages: list[dict[str, Any]]) -> tuple[dict[str, str], dict[str, str], dict[str, Any]]:
    """Whole instruction and last report of each task (the live view clips them), and its `after` (74) if any."""
    instructions: dict[str, str] = {}
    reports: dict[str, str] = {}
    after: dict[str, Any] = {}
    # 74: `after` holds the ids the principal gave the tasks of its turn (`local_id`), not delegation ids. A task
    # waiting to start is saved with the role «waiting» and the delegation id it will start with.
    local: dict[str, str] = {}
    for m in messages:
        meta = m.get("meta") or {}
        did = str(meta.get("delegation_id") or "")
        if m.get("role") in ("delegation", WAITING_ROLE):
            did = did or f"seq-{m.get('seq')}"
            instructions[did] = str(m.get("text") or "")
            if meta.get("local_id"):
                local[str(meta["local_id"])] = did
            if meta.get("after"):
                after[did] = meta["after"]
        elif m.get("role") == "report" and did and not meta.get("review"):
            reports[did] = str(m.get("text") or "")
    for did, wanted in after.items():
        items = wanted if isinstance(wanted, (list, tuple)) else [wanted]
        after[did] = [local.get(str(item), str(item)) for item in items]
    return instructions, reports, after


def _waits_for(task: dict[str, Any], after: Any, numbers: dict[str, int]) -> list[str]:
    """«#2», «#3»: the tasks this one waited for (its queue in the executor and, with 74, its dependencies)."""
    ids: list[str] = []
    if task.get("queued_after"):
        ids.append(str(task["queued_after"]))
    if isinstance(after, (list, tuple)):
        ids += [str(item) for item in after]
    elif after:
        ids.append(str(after))
    out: list[str] = []
    for item in ids:
        label = f"#{numbers[item]}" if item in numbers else item
        if label not in out:
            out.append(label)
    return out


# ---------- the diagram ----------

ROW = 30
LANE = 18
LABEL_GAP = 16
WIDTH = 900
LEGEND_ROW = 22
FONT = "-apple-system, 'Segoe UI', Helvetica, Arial, sans-serif"
BOLD = ' font-weight="600"'
BACKGROUND = '<rect width="100%" height="100%" fill="#FFFFFF"/>'


def _lane_color(lane: int) -> str:
    return LANE_COLORS[lane % len(LANE_COLORS)]


def diagram_rows(tasks: list[dict[str, Any]], lane_of: dict[str, int]) -> list[dict[str, Any]]:
    """The rows of the static diagram, the same as the live graph: a `fork` when a task leaves the principal, a
    `merge` when its report comes back, a `turn` where the owner wrote again and one `now` with what was still open.
    Each row says which lanes pass through it."""
    events = []
    for task in tasks:
        lane = lane_of.get(str(task.get("executor_id") or ""), 0)
        begin = _time(task.get("created_at")) or datetime.min.replace(tzinfo=UTC)
        events.append((begin, 0, "fork", task, lane))
        if task.get("state") in _CLOSED and task.get("ended_at"):
            events.append((_time(task["ended_at"]) or begin, 1, "merge", task, lane))
    events.sort(key=lambda event: (event[0], event[1]))
    open_lanes: dict[str, int] = {}
    rows: list[dict[str, Any]] = []
    batch = None
    for _, _, kind, task, lane in events:
        if kind == "fork" and task.get("batch") != batch:
            batch = task.get("batch")
            rows.append({"kind": "turn", "batch": batch, "through": list(open_lanes.items())})
        if kind == "merge":
            open_lanes.pop(str(task["id"]), None)
        rows.append({"kind": kind, "task": task, "lane": lane, "through": list(open_lanes.items())})
        if kind == "fork":
            open_lanes[str(task["id"])] = lane
    still = [task for task in tasks if str(task["id"]) in open_lanes and task.get("state") not in _CLOSED]
    if still:
        rows.append({"kind": "now", "tasks": still, "through": []})
    return rows


def _row_text(row: dict[str, Any], number: dict[str, int], waits: dict[str, list[str]]) -> list[tuple[str, str, bool]]:
    """Pieces of a row's label: (text, colour, bold)."""
    muted, ink = "#556B82", "#1D2D3E"
    if row["kind"] == "turn":
        return [(i18n.t("Turn {}", row["batch"] or 1), muted, True)]
    if row["kind"] == "now":
        words = " · ".join(f"#{number.get(str(t['id']), '?')} {i18n.t(STATE_WORDS.get(t['state'], t['state']))}"
                           for t in row["tasks"])
        return [(i18n.t("Still open"), muted, True), (" · " + words, ink, False)]
    task = row["task"]
    head = f"#{number.get(str(task['id']), '?')} {task.get('executor_id') or _engine(str(task.get('engine') or ''))}"
    if row["kind"] == "fork":
        extra = []
        if task.get("parallel"):
            extra.append(i18n.t("in parallel"))
        if waits.get(str(task["id"])):
            extra.append(i18n.t("waits for {}", ", ".join(waits[str(task["id"])])))
        title = str(task.get("title") or "")
        title = title if len(title) <= 80 else title[:79].rstrip() + "…"
        rest = " · ".join([title, *extra])
        return [(head, _lane_color(row["lane"]), True), (" " + rest, ink, False), ("  " + _clock(task.get("created_at")), muted, False)]
    files = len(((task.get("report") or {}).get("files")) or [])
    state = i18n.t(STATE_WORDS.get(task["state"], task["state"]))
    rest = state + (" · " + i18n.t("{} file(s)", files) if files else "")
    return [(head, _lane_color(row["lane"]), True), (" " + rest, STATE_COLORS.get(task["state"], ink), False),
            ("  " + _duration(task.get("seconds")) + " · " + _clock(task.get("ended_at")), muted, False)]


def build_svg(live: dict[str, Any], *, standalone: bool = True, waits: dict[str, list[str]] | None = None) -> str:
    """The execution diagram as SVG: a legend with each participant, then one row per event (see `diagram_rows`).
    `live` must already be scrubbed."""
    participants = live.get("participants") or []
    tasks = live.get("tasks") or []
    lane_of = {str(p.get("id")): int(p.get("lane") or 0) for p in participants}
    number = _numbers(tasks)
    waits = waits if waits is not None else {str(t["id"]): _waits_for(t, None, number) for t in tasks}
    rows = diagram_rows(tasks, lane_of)
    state_of = {str(t["id"]): str(t.get("state") or "") for t in tasks}
    lanes =max(len(participants), 1)
    graph_width = 10 + (lanes - 1) * LANE + 10
    label_x = graph_width + LABEL_GAP

    # Legend: participants in their lane colour, wrapped to the width (text width is estimated, no fonts measured).
    legend: list[str] = []
    x, y = 0, 0
    for p in participants:
        name = i18n.t("Principal") if p.get("role") == "principal" else str(p.get("id") or "")
        words = f"{name} · {_model_line(p)}" if _model_line(p) else name
        width = 22 + int(len(words) * 6.6) + 18
        if x and x + width > WIDTH:
            x, y = 0, y + LEGEND_ROW
        color = _lane_color(int(p.get("lane") or 0))
        legend.append(f'<circle cx="{x + 7}" cy="{y + 11}" r="5" fill="{color}"/>'
                      f'<text x="{x + 18}" y="{y + 15}" fill="#1D2D3E">{_e(words)}</text>')
        x += width
    top = y + LEGEND_ROW + 10

    body: list[str] = []
    for index, row in enumerate(rows):
        y0 = top + index * ROW
        mid = y0 + ROW / 2
        paths = [f'<path d="M10 {y0}V{y0 + ROW}" stroke="{_lane_color(0)}"/>']
        for task_id, lane in row["through"]:
            dash = ' stroke-dasharray="3 3"' if state_of.get(task_id) == "queued" else ""
            paths.append(f'<path d="M{10 + lane * LANE} {y0}V{y0 + ROW}" stroke="{_lane_color(lane)}"{dash}/>')
        dots: list[str] = []
        if row["kind"] in ("fork", "merge"):
            lx = 10 + row["lane"] * LANE
            color = _lane_color(row["lane"])
            if row["kind"] == "fork":
                paths.append(f'<path d="M10 {mid}C10 {mid + ROW / 4} {lx} {mid + ROW / 4} {lx} {y0 + ROW}" stroke="{color}"/>')
                dots.append(f'<circle cx="10" cy="{mid}" r="3.5" fill="{_lane_color(0)}"/>')
            else:
                paths.append(f'<path d="M{lx} {y0}V{mid}" stroke="{color}"/>')
                paths.append(f'<path d="M{lx} {mid}C{lx} {mid + ROW / 4} 10 {mid + ROW / 4} 10 {y0 + ROW}" stroke="{color}"/>')
                dots.append(f'<circle cx="{lx}" cy="{mid}" r="5" fill="{STATE_COLORS.get(row["task"]["state"], "#6A7D90")}"/>')
        elif row["kind"] == "now":
            for task in row["tasks"]:
                lane = lane_of.get(str(task.get("executor_id") or ""), 0)
                lx = 10 + lane * LANE
                paths.append(f'<path d="M{lx} {y0}V{mid}" stroke="{_lane_color(lane)}" stroke-dasharray="3 3"/>')
                dots.append(f'<circle cx="{lx}" cy="{mid}" r="5" fill="#FFFFFF" stroke="{STATE_COLORS.get(task["state"], "#6A7D90")}" stroke-width="2.5"/>')
        else:  # turn: a thin rule across the labels
            paths.append(f'<path d="M{label_x} {mid}H{WIDTH}" stroke="#D9E0E6" stroke-width="1"/>')
        spans = "".join(f'<tspan fill="{color}"{BOLD if bold else ""}>{_e(text)}</tspan>'
                        for text, color, bold in _row_text(row, number, waits))
        body.append(f'<g fill="none" stroke-width="2" stroke-linecap="round">{"".join(paths)}</g>{"".join(dots)}'
                    f'<text x="{label_x}" y="{mid + 4}">{spans}</text>')
    if not rows:
        body.append(f'<text x="0" y="{top + 16}" fill="#556B82">{_e(i18n.t("No tasks were delegated."))}</text>')
    height = top + max(len(rows), 1) * ROW + 8
    title = _e(i18n.t("Execution diagram: {}", live.get("title") or ""))
    head = '<?xml version="1.0" encoding="UTF-8"?>\n' if standalone else ""
    return (f'{head}<svg xmlns="http://www.w3.org/2000/svg" role="img" width="{WIDTH}" height="{height}" '
            f'viewBox="0 0 {WIDTH} {height}" font-family="{_e(FONT)}" font-size="12">'
            f'<title>{title}</title>'
            f'{BACKGROUND if standalone else ""}'
            f'{"".join(legend)}{"".join(body)}</svg>')


# ---------- the report ----------

STYLE = """
:root { --bg:#f5f6f7; --panel:#fff; --panel2:#f0f3f6; --line:#d9e0e6; --text:#1d2d3e; --mut:#556b82; }
* { box-sizing:border-box; }
body { margin:0; background:var(--bg); color:var(--text);
  font:14px/1.5 -apple-system,BlinkMacSystemFont,"Segoe UI",Roboto,Helvetica,Arial,sans-serif; }
main { max-width:960px; margin:0 auto; padding:0 16px 32px; }
.shell { background:#1d2d3e; color:#fff; border-bottom:3px solid #0070f2; padding:12px 16px; margin-bottom:20px; }
.shell div { max-width:960px; margin:0 auto; display:flex; justify-content:space-between; gap:12px; flex-wrap:wrap; }
.brand { font-size:12px; font-weight:700; letter-spacing:.08em; text-transform:uppercase; color:#9fc5f8; }
.meta { font-size:12px; color:#c8d3de; }
h1 { font-size:22px; margin:4px 0 6px; }
h2 { font-size:12.5px; text-transform:uppercase; letter-spacing:.08em; color:#354a5f; margin:28px 0 10px;
  border-bottom:1px solid var(--line); padding-bottom:6px; }
h3 { font-size:15px; margin:0; }
p { margin:0 0 8px; }
.mut { color:var(--mut); font-size:13px; }
.card { background:var(--panel); border:1px solid var(--line); border-radius:8px; padding:14px; margin-bottom:10px; }
.stats { display:flex; flex-wrap:wrap; gap:8px; margin:12px 0; }
.stat { flex:1 1 120px; background:var(--panel); border:1px solid var(--line); border-radius:8px; padding:8px 12px; }
.stat b { display:block; font-size:18px; } .stat span { font-size:12px; color:var(--mut); }
.kv { display:grid; grid-template-columns:repeat(auto-fit,minmax(200px,1fr)); gap:8px; }
.kv div { background:var(--panel2); border:1px solid var(--line); border-radius:6px; padding:8px 10px; }
.kv span { display:block; font-size:11.5px; color:var(--mut); }
.text { white-space:pre-wrap; overflow-wrap:anywhere; font:12.5px/1.5 ui-monospace,SFMono-Regular,Menlo,monospace;
  background:#f7f9fb; border:1px solid var(--line); border-left:3px solid #0070f2; border-radius:6px; padding:10px;
  margin:6px 0 10px; }
.tag { display:inline-block; font-size:11.5px; padding:1px 8px; border-radius:99px; border:1px solid var(--line);
  background:var(--panel2); font-weight:600; margin:2px 4px 2px 0; }
.who { font-weight:700; }
.head { display:flex; gap:10px; align-items:baseline; flex-wrap:wrap; margin-bottom:6px; }
.head h3 { flex:1 1 300px; }
ul { margin:4px 0 10px; padding-left:20px; } li { margin:2px 0; overflow-wrap:anywhere; }
code { font:12.5px ui-monospace,SFMono-Regular,Menlo,monospace; overflow-wrap:anywhere; }
.diagram { overflow-x:auto; background:#fff; border:1px solid var(--line); border-radius:8px; padding:10px; }
.diagram svg { max-width:100%; height:auto; }
.legend { display:flex; flex-wrap:wrap; gap:4px 14px; font-size:12px; color:var(--mut); margin:8px 0 0; }
.dot { display:inline-block; width:10px; height:10px; border-radius:50%; margin-right:5px; vertical-align:-1px; }
.line { display:grid; grid-template-columns:120px 1fr; gap:10px; padding:6px 0; border-top:1px solid var(--line); }
.line:first-child { border-top:0; }
footer { margin-top:28px; color:var(--mut); font-size:12px; text-align:center; }
@media print { body { background:#fff; } .shell { -webkit-print-color-adjust:exact; print-color-adjust:exact; }
  .card, .stat { break-inside:avoid; } .diagram { overflow:visible; } }
"""


def _state_tag(code: str) -> str:
    color = STATE_COLORS.get(code, "#6A7D90")
    return (f'<span class="tag" style="color:{color};border-color:{color}">'
            f'{_e(i18n.t(STATE_WORDS.get(code, code)))}</span>')


def _kv(label: str, value: str) -> str:
    return f"<div><span>{_e(label)}</span>{_e(value)}</div>" if value else ""


def _first_owner_text(messages: list[dict[str, Any]]) -> str:
    return next((str(m.get("text") or "") for m in messages if m.get("role") == "user"), "")


def _task_card(task: dict[str, Any], number: int, lane: int, instruction: str, report_text: str,
               waits: list[str]) -> str:
    color = _lane_color(lane)
    facts = [
        f'<span class="who" style="color:{color}">{_e(task.get("executor_id") or "")}</span> {_e(_model_line(task))}',
        _e(i18n.t("Round {}", task["round"])) if task.get("round") else "",
        _e(i18n.t("in parallel")) if task.get("parallel") else "",
        _e(i18n.t("waits for {}", ", ".join(waits))) if waits else "",
        f"{_e(i18n.t('Area'))}: {_e(task['area'])}" if task.get("area") else "",
    ]
    parts = [f'<article class="card"><div class="head"><h3>#{number} {_e(task.get("title") or "")}</h3>'
             f'{_state_tag(str(task.get("state") or ""))}</div>',
             f'<p class="mut">{" · ".join(f for f in facts if f)}</p>']
    times = [
        i18n.t("Delegated at {}", _when(task.get("created_at"))) if task.get("created_at") else "",
        i18n.t("Ended at {}", _when(task.get("ended_at"))) if task.get("ended_at") else "",
        i18n.t("Took {}", _duration(task.get("seconds"))) if task.get("seconds") and task.get("ended_at") else "",
        i18n.t("{} attempts", task["attempts"]) if int(task.get("attempts") or 0) > 1 else "",
    ]
    if any(times):
        parts.append(f'<p class="mut">{_e(" · ".join(t for t in times if t))}</p>')
    if task.get("scope"):
        parts.append(f'<p class="mut">{_e(i18n.t("Scope"))}: {", ".join(f"<code>{_e(s)}</code>" for s in task["scope"])}</p>')
    # CAP-9 «Done means».
    parts.append(f"<p><b>{_e(i18n.t('Done means'))}</b></p>")
    if task.get("verification") or task.get("constraints"):
        items = []
        if task.get("verification"):
            items.append(f"<li>{_e(i18n.t('Check:'))} <code>{_e(task['verification'])}</code></li>")
        if task.get("constraints"):
            items.append(f"<li>{_e(i18n.t('Do not touch:'))} {_e(task['constraints'])}</li>")
        parts.append(f"<ul>{''.join(items)}</ul>")
    else:
        parts.append(f'<p class="mut">{_e(i18n.t("No check was asked for this task."))}</p>')
    parts.append(f"<p><b>{_e(i18n.t('Instruction'))}</b></p>"
                 f'<div class="text">{_e(_clip(instruction or task.get("instruction") or "", FULL_TEXT_LIMIT))}</div>')
    report = task.get("report")
    if report:
        status = str(task.get("status") or "")
        parts.append(f"<p><b>{_e(i18n.t('Report'))}</b>"
                     + (f' <span class="mut">· {_e(i18n.t("Status reported: {}", i18n.t(REPORTED.get(status, status))))}</span>'
                        if status else "")
                     + "</p>")
        parts.append(f'<div class="text">{_e(_clip(report_text or report.get("text") or "", FULL_TEXT_LIMIT))}</div>')
        outcome = [
            i18n.t("Changes applied to the project.") if report.get("applied") else
            i18n.t("Changes kept in a patch.") if report.get("patch") else "",
            i18n.t("{} commit(s) linked.", report["commits"]) if report.get("commits") else "",
            i18n.t("{} file(s) in conflict.", len(report["conflicts"])) if report.get("conflicts") else "",
            i18n.t("Error: {}", report["error_kind"]) if report.get("error_kind") else "",
        ]
        if any(outcome):
            parts.append(f'<p class="mut">{_e(" ".join(o for o in outcome if o))}</p>')
        if report.get("files"):
            parts.append(f"<p><b>{_e(i18n.t('Files changed'))}</b></p><ul>"
                         + "".join(f"<li><code>{_e(f)}</code></li>" for f in report["files"]) + "</ul>")
        if report.get("conflicts"):
            parts.append(f"<p><b>{_e(i18n.t('Files in conflict'))}</b></p><ul>"
                         + "".join(f"<li><code>{_e(f)}</code></li>" for f in report["conflicts"]) + "</ul>")
    else:
        parts.append(f'<p class="mut">{_e(i18n.t("No report yet."))}</p>')
    cost = task.get("cost") or {}
    if cost.get("tokens") or cost.get("quota") or cost.get("stopped_by_budget"):
        words = [_token_words(cost) if cost.get("tokens") else "", *(_quota_words(q) for q in cost.get("quota") or [])]
        if cost.get("stopped_by_budget"):
            words.append(i18n.t("Stopped by the quota budget."))
        parts.append(f"<p><b>{_e(i18n.t('Cost'))}</b></p><p>{_e(' · '.join(w for w in words if w))}</p>")
    if task.get("notes"):
        parts.append(f"<p><b>{_e(i18n.t('Team board notes'))}</b></p><ul>"
                     + "".join(f'<li>{_e(n.get("text"))} <span class="mut">{_e(_clock(n.get("at")))}</span></li>'
                               for n in task["notes"]) + "</ul>")
    if task.get("timeline"):
        items = []
        for event in task["timeline"]:
            label = i18n.t(TIMELINE_WORDS.get(str(event.get("kind") or ""), str(event.get("kind") or "")))
            detail = str(event.get("detail") or "")
            if event.get("kind") == "finished":
                detail = i18n.t(REPORTED.get(detail, STATE_WORDS.get(detail, detail)))
            elif event.get("kind") == "applied":
                detail = i18n.t("{} file(s)", detail)
            items.append(f'<li>{_e(_clock(event.get("at")))} · {_e(label)}{" · " + _e(detail) if detail else ""}</li>')
        parts.append(f"<p><b>{_e(i18n.t('Timeline'))}</b></p><ul>{''.join(items)}</ul>")
    parts.append("</article>")
    return "".join(parts)


def _cost_section(cost: dict[str, Any]) -> str:
    if not cost or (not cost.get("tokens") and not cost.get("quota")):
        return f'<p class="mut">{_e(i18n.t("No token or quota readings were kept for this orchestration."))}</p>'
    lines = [f"<p>{_e(_token_words(cost))}</p>"]
    if cost.get("quota"):
        lines.append(f"<p>{_e(' · '.join(_quota_words(q) for q in cost['quota']))}</p>")
    people = []
    if (cost.get("principal") or {}).get("tokens"):
        principal = cost["principal"]
        people.append(f"<li><b>{_e(i18n.t('Principal'))}</b>: "
                      f"{_e(' · '.join([_token_words(principal), *(_quota_words(q) for q in principal.get('quota') or [])]))}</li>")
    for row in cost.get("executors") or []:
        words = [i18n.t("{} tokens in {} task(s)", _number(row.get("tokens")), row.get("tasks", 0)),
                 *(_quota_words(q) for q in row.get("quota") or [])]
        people.append(f"<li><b>{_e(row.get('id'))}</b> ({_e(_engine(str(row.get('engine') or '')))}): {_e(' · '.join(words))}</li>")
    if cost.get("other_tokens"):
        people.append(f"<li><b>{_e(i18n.t('Final review'))}</b>: {_e(i18n.t('{} tokens', _number(cost['other_tokens'])))}</li>")
    if cost.get("team_tokens"):  # CAP-13: the principal's consultations, counted apart
        people.append(f"<li><b>{_e(i18n.t('Team consultations'))}</b>: {_e(i18n.t('{} tokens', _number(cost['team_tokens'])))}</li>")
    if people:
        lines.append(f"<ul>{''.join(people)}</ul>")
    budget = cost.get("budget") or {}
    caps = [i18n.t("Cap per task: {}%", budget["task_cap_percent"]) if budget.get("task_cap_percent") else "",
            i18n.t("Cap per orchestration: {}%", budget["orchestration_cap_percent"])
            if budget.get("orchestration_cap_percent") else ""]
    if any(caps):
        lines.append(f'<p class="mut">{_e(" · ".join(c for c in caps if c))}</p>')
    lines.append(f'<p class="mut">{_e(i18n.t("Approximate: quota readings come in steps and include anything else the account did meanwhile."))}</p>')
    return f'<div class="card">{"".join(lines)}</div>'


def _who(value: str) -> str:
    return {"principal": i18n.t("Principal"), "owner": i18n.t("You"), "loro": "Loro",
            "team": i18n.t("Team")}.get(value, value)


def _timeline_section(messages: list[dict[str, Any]], total: int, numbers: dict[str, int]) -> str:
    if not messages:
        return f'<p class="mut">{_e(i18n.t("Nothing was said yet."))}</p>'
    rows = []
    for m in messages:
        kind = i18n.t(MESSAGE_WORDS.get(str(m.get("kind") or ""), str(m.get("kind") or "")))
        task = f" · #{numbers[str(m['task_id'])]}" if m.get("task_id") and str(m["task_id"]) in numbers else ""
        route = f"{_who(str(m.get('from') or ''))} → {_who(str(m.get('to') or ''))}"
        text = str(m.get("text") or "") + ("…" if m.get("truncated") else "")
        if m.get("kind") == "team_notice":
            text = i18n.t(TEAM_NOTICES.get(str(m.get("detail") or ""), str(m.get("detail") or "")))
        elif m.get("kind") == "decision":
            text = i18n.t("{} → {}", m.get("question") or "", text or i18n.t("(not stated)"))
            if m.get("files"):
                text += " · " + ", ".join(str(f) for f in m["files"])
        if m.get("to_owner"):
            kind += " · " + i18n.t("card for you")
        rows.append(f'<div class="line"><div class="mut">{_e(_when(m.get("at")))}</div><div>'
                    f'<b>{_e(kind)}</b>{_e(task)} <span class="mut">· {_e(route)}</span>'
                    f'<div class="text">{_e(text)}</div></div></div>')
    more = (f'<p class="mut">{_e(i18n.t("Last {} of {} messages.", len(messages), total))}</p>'
            if total > len(messages) else "")
    return f'{more}<div class="card">{"".join(rows)}</div>'


def _decisions_section(team: dict[str, Any], numbers: dict[str, int]) -> str:
    """CAP-13: the decisions executors took without an answer, and whether the principal reviewed them."""
    decisions = team.get("decisions") or []
    if not decisions:
        return f'<p class="mut">{_e(i18n.t("The team took no decision without an answer."))}</p>'
    rows = []
    for d in decisions:
        task = f" · #{numbers[str(d['task_id'])]}" if str(d.get("task_id")) in numbers else ""
        state = i18n.t(DECISION_STATES.get(str(d.get("status") or ""), str(d.get("status") or "")))
        chosen = str(d.get("chosen") or "") or i18n.t("(not stated)")
        files = ", ".join(str(f) for f in d.get("files") or [])
        note = f'<div class="mut">{_e(i18n.t("Review: {}", d["note"]))}</div>' if d.get("note") else ""
        rows.append(f'<div class="line"><div class="mut">{_e(_when(d.get("at")))}</div><div>'
                    f'<b>{_e(d.get("executor_id") or "")}</b>{_e(task)} <span class="mut">· {_e(state)}</span>'
                    f'<div class="text">{_e(d.get("question") or "")}</div>'
                    f'<div>{_e(i18n.t("Chosen: {}", chosen))}{_e(" · " + files if files else "")}</div>{note}</div></div>')
    return f'<div class="card">{"".join(rows)}</div>'


def build_report(orch: dict[str, Any], profile: dict[str, Any], messages: list[dict[str, Any]],
                 live: dict[str, Any], *, secrets: dict[str, str] | None = None, known: Iterable[str] = (),
                 home: str | None = None, now: datetime | None = None) -> str:
    """The whole report as one HTML page. `live` is `build_live(...)` with large limits; `messages` are the raw
    messages of the orchestration (for the whole texts)."""
    scrub = _Scrubber(secrets, known, str(Path.home()) if home is None else home)
    live, profile, orch = scrub(live), scrub(profile), scrub(orch)
    instructions, report_texts, after = _full_texts(scrub(messages))
    tasks = live.get("tasks") or []
    numbers = _numbers(tasks)
    lane_of = {str(p.get("id")): int(p.get("lane") or 0) for p in live.get("participants") or []}
    waits = {str(t["id"]): _waits_for(t, after.get(str(t["id"])), numbers) for t in tasks}
    summary = live.get("summary") or {}
    now = now or datetime.now(UTC)
    title = str(live.get("title") or orch.get("title") or i18n.t("Orchestration"))
    task_text = _clip(scrub(_first_owner_text(messages)), TASK_TEXT_LIMIT)

    principal = profile.get("principal") or {}
    executors = [w for w in profile.get("executors") or [] if isinstance(w, dict)]
    stats = [
        (summary.get("tasks", 0), i18n.t("Tasks")), (summary.get("done", 0), i18n.t("Completed")),
        (summary.get("done_with_problems", 0), i18n.t("Done with problems")), (summary.get("failed", 0), i18n.t("Failed")),
        (summary.get("stopped", 0), i18n.t("Stopped")), (summary.get("rounds", 0), i18n.t("Rounds")),
        (_duration(summary.get("seconds")), i18n.t("Time")), (_number((live.get("cost") or {}).get("tokens")), i18n.t("Tokens")),
    ]
    config = "".join([
        _kv(i18n.t("Profile"), str(profile.get("name") or "")),
        _kv(i18n.t("Principal"), _model_line(principal)),
        _kv(i18n.t("Executors"), ", ".join(f"{w.get('id')} ({_model_line(w)})" for w in executors if w.get("id"))),
        _kv(i18n.t("Project"), str(orch.get("workdir") or live.get("workdir") or "")),
        _kv(i18n.t("Started"), _when(summary.get("started_at"))),
        _kv(i18n.t("Last activity"), _when(summary.get("last_activity_at"))),
        _kv(i18n.t("Working time"), _duration(summary.get("busy_seconds"))),
        _kv(i18n.t("Turns"), str(summary.get("batches") or "")),
        _kv(i18n.t("Maximum rounds"), str(profile.get("max_rounds") or "")),
        _kv(i18n.t("Status"), i18n.t(ORCHESTRATION_STATES.get(str(live.get("state") or "idle"), str(live.get("state") or "")))),
    ])
    legend = "".join(f'<span><span class="dot" style="background:{color}"></span>{_e(i18n.t(STATE_WORDS[code]))}</span>'
                     for code, color in STATE_COLORS.items() if code in STATE_WORDS)
    shown = (f'<p class="mut">{_e(i18n.t("Last {} of {} tasks.", len(tasks), live.get("tasks_total")))}</p>'
             if int(live.get("tasks_total") or 0) > len(tasks) else "")
    cards = "".join(_task_card(task, numbers[str(task["id"])], lane_of.get(str(task.get("executor_id") or ""), 0),
                               instructions.get(str(task["id"]), ""), report_texts.get(str(task["id"]), ""),
                               waits[str(task["id"])]) for task in tasks)
    return f"""<!doctype html>
<html lang="{_e(i18n.language())}">
<head>
<meta charset="utf-8">
<meta http-equiv="Content-Security-Policy" content="{_e(CSP)}">
<meta name="viewport" content="width=device-width, initial-scale=1">
<meta name="color-scheme" content="light">
<meta name="referrer" content="no-referrer">
<title>{_e(i18n.t("Loro · Orchestration report"))} · {_e(title)}</title>
<style>{STYLE}</style>
</head>
<body>
<header class="shell"><div><span class="brand">{_e(i18n.t("Loro · Orchestration report"))}</span>
<span class="meta">{_e(i18n.t("Exported on {}", _when(now.isoformat())))}</span></div></header>
<main>
<h1>{_e(title)}</h1>
<p class="mut">{_e(i18n.t("Orchestration {}", live.get("orchestration_id") or orch.get("id") or ""))}</p>
<h2>{_e(i18n.t("Summary"))}</h2>
<div class="stats">{"".join(f'<div class="stat"><b>{_e(value)}</b><span>{_e(label)}</span></div>' for value, label in stats)}</div>
<div class="kv">{config}</div>
<h2>{_e(i18n.t("Task"))}</h2>
{f'<div class="text">{_e(task_text)}</div>' if task_text else f'<p class="mut">{_e(i18n.t("No message from you yet."))}</p>'}
<h2>{_e(i18n.t("Execution diagram"))}</h2>
<div class="diagram">{build_svg(live, standalone=False, waits=waits)}</div>
<div class="legend">{legend}</div>
<h2>{_e(i18n.t("Delegations"))}</h2>
{shown}{cards or f'<p class="mut">{_e(i18n.t("No tasks were delegated."))}</p>'}
<h2>{_e(i18n.t("Team decisions"))}</h2>
{_decisions_section(live.get("team") or {}, numbers)}
<h2>{_e(i18n.t("Cost"))}</h2>
{_cost_section(live.get("cost") or {})}
<h2>{_e(i18n.t("Timeline"))}</h2>
{_timeline_section(live.get("messages") or [], int(live.get("messages_total") or 0), numbers)}
<footer>{_e(i18n.t("Exported from Loro. Texts written by the agents are shown as they wrote them; secrets are hidden."))}</footer>
</main>
</body>
</html>
"""


def diagram_file(live: dict[str, Any], messages: list[dict[str, Any]], *, secrets: dict[str, str] | None = None,
                 known: Iterable[str] = (), home: str | None = None) -> str:
    """The diagram alone, as a standalone SVG file."""
    scrub = _Scrubber(secrets, known, str(Path.home()) if home is None else home)
    live = scrub(live)
    _, _, after = _full_texts(scrub(messages))
    tasks = live.get("tasks") or []
    numbers = _numbers(tasks)
    waits = {str(t["id"]): _waits_for(t, after.get(str(t["id"])), numbers) for t in tasks}
    return build_svg(live, standalone=True, waits=waits)
