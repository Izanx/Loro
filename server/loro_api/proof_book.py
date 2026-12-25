"""The proof book: each verification the agent claims («the tests pass», «it builds», «lint is clean») with the step of
the same turn that proves it, or marked as not proven. Read from what Loro already keeps of the turn (each command
with its exit code and its output, each file edited); no model is asked anything.

A claim is:
- `verified`: a matching command ran after the last change and succeeded;
- `failed`: the last matching command failed;
- `masked`: it cannot be confirmed: the exit code is not the check's own (`|| true`, a pipe, something after it) and
  its output does not say how it ended;
- `partial`: the claim speaks of everything and only part of it ran (one file, a filter);
- `stale`: it succeeded, but files changed afterwards;
- `unverified`: nothing in the turn ran it.
And two warnings that need no claim: test files changed, and the pattern «a test failed → only tests were changed
→ now it passes» (the fix went into the test, not the code).

Engines differ in what they say of a command: OpenCode and
Antigravity say DONE for an exit code ≠ 0, so the exit code counts too.
"""

from __future__ import annotations

import re
import shlex
from dataclasses import dataclass
from typing import Any

from . import i18n

KINDS = ("tests", "build", "lint")
STATES = ("verified", "failed", "masked", "partial", "stale", "unverified")
WARNINGS = ("fixed_in_tests", "tests_edited")
MAX_CLAIMS = 6
MAX_TEXT = 140
MAX_FILES = 5

# What the agent says, in Spanish or English. Only success claims: a failure it reports is not a claim to check.
_CLAIMS: dict[str, re.Pattern[str]] = {
    "tests": re.compile(
        r"\b(?:all\s+(?:the\s+)?|the\s+)?(?:unit\s+)?tests?(?:\s+suite)?\s+(?:now\s+|still\s+)?(?:pass(?:es|ed|ing)?|are\s+(?:green|passing))\b"
        r"|\b\d+\s+(?:tests?\s+)?passed\b"
        r"|\b(?:todas\s+las\s+|todos\s+los\s+|las\s+|los\s+)?(?:pruebas|tests?)\s+(?:ya\s+|siguen\s+)?(?:pasan|pasaron|han\s+pasado|est[áa]n\s+en\s+verde|en\s+verde)\b"
        r"|\bpasan\s+(?:todas\s+las\s+pruebas|todos\s+los\s+tests)\b",
        re.IGNORECASE),
    "build": re.compile(
        r"\b(?:it\s+|the\s+project\s+|everything\s+)?(?:builds|compiles)\s+(?:successfully|fine|cleanly|without\s+errors)\b"
        r"|\bbuild\s+(?:succeeds|succeeded|passes|passed|is\s+green|is\s+successful|successful)\b"
        r"|\bcompila\s+(?:bien|sin\s+errores|correctamente)\b"
        r"|\b(?:la\s+compilaci[óo]n|el\s+build)\s+(?:pasa|funciona|es\s+correct[ao]|termina\s+bien)\b",
        re.IGNORECASE),
    "lint": re.compile(
        r"\b(?:lint(?:ing)?|ruff|eslint|flake8|pylint|mypy|pyright|detekt|ktlint|clippy|type\s*check(?:ing)?)\s+"
        r"(?:passes|passed|is\s+clean|reports\s+no\s+(?:errors|issues)|(?:is\s+)?happy|ok)\b"
        r"|\bno\s+(?:lint|type)\s+(?:errors|warnings|issues)\b"
        r"|\bsin\s+errores\s+de\s+(?:lint|tipos)\b"
        r"|\b(?:el\s+)?(?:lint|ruff|eslint|mypy|detekt|linter)\s+(?:pasa|est[áa]\s+limpio|limpio|sin\s+errores)\b",
        re.IGNORECASE),
}
_NEGATED = re.compile(r"(?:\bno|\bnot|n't|\bnunca|\bnever|\bya\s+no)\s+(?:\w+\s+){0,2}$", re.IGNORECASE)
# «All of it»: a claim about the whole suite, which a single file or a filter does not prove.
_WHOLE = re.compile(r"\b(all|every|whole|entire|full|tod[oa]s?|completa|entera)\b", re.IGNORECASE)

# What a command is, when the project does not declare it.
_COMMANDS: dict[str, re.Pattern[str]] = {
    "tests": re.compile(
        r"\b(pytest|py\.test|unittest|nose2?|tox|nox|jest|vitest|mocha|ava|karma|phpunit|rspec|ctest)\b"
        r"|\bgo\s+test\b|\bcargo\s+(?:test|nextest)\b|\b(?:npm|pnpm|yarn|bun)\s+(?:run\s+)?test\b|\bdeno\s+test\b"
        r"|\bgradlew?\b.*\b(?:test\w*|check)\b|\bmvnw?\b.*\b(?:test|verify)\b|\bdotnet\s+test\b|\bswift\s+test\b"
        r"|\bmake\s+(?:test|check)\b|\bxcodebuild\b.*\btest\b",
        re.IGNORECASE),
    "build": re.compile(
        r"\bgradlew?\b.*\b(?:assemble\w*|build|bundle\w*)\b|\b(?:npm|pnpm|yarn|bun)\s+(?:run\s+)?build\b"
        r"|\bcargo\s+build\b|\bgo\s+build\b|\bmvnw?\b.*\b(?:package|compile|install)\b|\bdotnet\s+build\b"
        r"|\bswift\s+build\b|\bxcodebuild\b|\bvite\s+build\b|\bwebpack\b|\bpyinstaller\b|\bmake\b(?!\s+(?:test|check))"
        r"|\btsc\b(?!.*--noEmit)",
        re.IGNORECASE),
    "lint": re.compile(
        r"\b(ruff|eslint|flake8|pylint|mypy|pyright|detekt|ktlint|golangci-lint|stylelint|biome|shellcheck)\b"
        r"|\bcargo\s+clippy\b|\btsc\b.*--noEmit|\b(?:npm|pnpm|yarn|bun)\s+(?:run\s+)?(?:lint|typecheck)\b"
        r"|\bgradlew?\b.*\b(?:lint\w*|detekt)\b",
        re.IGNORECASE),
}
_DECLARED_NAMES = {"tests": ("test", "tests", "pruebas"), "build": ("build", "compilar", "assemble"),
                   "lint": ("lint", "typecheck", "check-types")}
# A script of the project or of the agent, which may run the tests inside: its output tells.
_SCRIPT = re.compile(r"\b(?:ba|z|da)?sh\s+(?:-\w+\s+)*[^\s-]\S*|(?:^|\s)\.{0,2}/\S+|\bpython[\d.]*\s+\S+\.py\b"
                     r"|\b(?:just|make|npm\s+run|pnpm\s+run|yarn|bun\s+run)\s+\S+", re.IGNORECASE)
_TESTS_RAN = re.compile(r"^Ran \d+ tests? in |\b\d+ (?:passed|failed)\b|^test result: ", re.MULTILINE)
# How each kind of check says in its output that it went well, and how any of them says that it did not.
_WENT_WELL: dict[str, re.Pattern[str]] = {
    "tests": re.compile(r"^OK(?: \(|\s*$)|\b[1-9]\d* (?:passed|passing)\b|^test result: ok|^BUILD SUCCESSFUL|^ok\s+\S+\s+[\d.]+s",
                        re.MULTILINE),
    "build": re.compile(r"^BUILD SUCCESSFUL|\bbuild succeeded\b|\bcompiled successfully\b|\bbuilt in [\d.]+",
                        re.MULTILINE | re.IGNORECASE),
    "lint": re.compile(r"^All checks passed|\bno issues found\b|^BUILD SUCCESSFUL", re.MULTILINE | re.IGNORECASE),
}
_WENT_WRONG = re.compile(r"^FAILED\b|\b[1-9]\d* (?:failed|failing)\b|^(?:FAIL|ERROR): \w+ \(|^--- FAIL|^BUILD FAILED"
                         r"|^test result: FAILED|^Found [1-9]\d* errors?\b(?!.*\b0 remaining)", re.MULTILINE)
# Only part of the suite: a test id, a name filter, one test file.
_PARTIAL = re.compile(
    r"::|\s-k\s|\s--tests?\s|\s-t\s|\s-run\s|--testNamePattern|--grep\b"
    r"|(?:^|[\s/])(?:test_\w+\.py|\w+_test\.(?:py|go)|\w+\.(?:test|spec)\.[cm]?[jt]sx?|\w+Tests?\.(?:kt|java|swift))\b"
    r"|\bunittest\s+(?!discover\b)[\w.]+",
    re.IGNORECASE)
_TEST_FILE = re.compile(
    r"(?:^|/)(?:tests?|__tests__|spec|androidTest)/|(?:^|/)test_[^/]+\.py$|_test\.(?:py|go)$|\.(?:test|spec)\.[cm]?[jt]sx?$"
    r"|Tests?\.(?:kt|java|swift)$",
    re.IGNORECASE)

EDIT_TOOLS = frozenset({"edit_file", "replace_file_content", "multi_replace_file_content", "apply_patch", "write_file",
                        "write_to_file", "write", "edit", "multi_edit", "notebook_edit"})


@dataclass
class _Run:
    position: int
    command: str
    ok: bool
    exit_code: int | None
    proven: bool = True  # its exit code, or else its output, says how the check itself ended


def claims_in(text: str) -> list[tuple[str, str]]:
    """(kind, sentence) of each verification the answer claims; a negated one («the tests do not pass») is none."""
    found: list[tuple[str, str]] = []
    for sentence in re.split(r"(?<=[.!?¡¿])\s+|\n+", text):
        clean = re.sub(r"[*_`#>]+", "", sentence).strip(" -•\t")
        for kind, pattern in _CLAIMS.items():
            match = pattern.search(clean)
            if match and not _NEGATED.search(clean[:match.start()]) and (kind, clean[:MAX_TEXT]) not in found:
                found.append((kind, clean[:MAX_TEXT]))
    return found[:MAX_CLAIMS]


def kinds_of(command: str, declared: list[dict[str, str]], output: str = "") -> list[str]:
    """What a command of the turn checks (`gradle test detekt` is two things); a check the project declares is
    matched first, and a script is a test run when its output says so."""
    for check in declared:
        if _same_command(command, check.get("command", "")):
            name = check.get("name", "").lower()
            for kind, names in _DECLARED_NAMES.items():
                if name in names:
                    return [kind]
            break
    ran = [text for text, _ in _statements(_unwrapped(command))]  # without the files it writes, which may talk of tests
    found = [kind for kind in KINDS if any(_COMMANDS[kind].search(text) for text in ran)]
    if "tests" not in found and _TESTS_RAN.search(output) and any(_SCRIPT.search(text) for text in ran):
        found.append("tests")
    return found


def _statements(command: str) -> list[tuple[str, str]]:
    """(statement, what ends it) of a shell command: cut at `;`, `&` and new lines outside quotes and heredocs. `&&`,
    `||` and pipes stay inside."""
    out: list[tuple[str, str]] = []
    now, quote, heredoc = "", "", ""
    i = 0
    while i < len(command):
        c = command[i]
        if quote:
            quote = "" if c == quote and command[i - 1] != "\\" else quote
        elif c in "'\"" and (i == 0 or command[i - 1] != "\\"):
            quote = c
        elif command.startswith(("&&", "||"), i):
            now += command[i:i + 2]
            i += 2
            continue
        elif c in ";\n" or (c == "&" and command[i - 1:i] not in (">", "<") and command[i + 1:i + 2] != ">"):
            if c == "\n" and command[i - 1:i] == "\\":  # a long command written on several lines
                now, i = now[:-1] + " ", i + 1
                continue
            out.append((now.strip(), c))
            now, i = "", i + 1
            if c == "\n" and heredoc:
                end = re.search(rf"^\s*{re.escape(heredoc)}[ \t]*$", command[i:], re.MULTILINE)
                i, heredoc = (i + end.end()) if end else len(command), ""
            continue
        elif opens := re.match(r"<<-?\s*(['\"]?)(\w+)\1", command[i:]) if c == "<" else None:
            heredoc = opens[2]
            now, i = now + opens[0], i + opens.end()
            continue
        now, i = now + c, i + 1
    out.append((now.strip(), ""))
    return [(text, end) for text, end in out if text.strip(" ()")]


def _unwrapped(command: str) -> str:
    """Codex tells `/bin/zsh -lc '…'`: what matters is what is inside."""
    if not re.match(r"\S*\b(?:ba|z|da)?sh\s+-\w*c\s", command):
        return command
    try:
        words = shlex.split(command)
    except ValueError:
        return command
    return words[2] if len(words) == 3 else command


def _own_exit_code(command: str, kind: str) -> tuple[str, bool]:
    """The statement that runs the check, and whether the exit code of the whole command can only be 0 when the check
    went well. What hides a failure elsewhere (a `git … || echo no` before it) does not count."""
    parts = _statements(_unwrapped(command))
    where = [i for i, (text, _) in enumerate(parts) if _COMMANDS[kind].search(text)]
    if not where:  # a declared check, or a script
        script = next((text for text, _ in reversed(parts) if _SCRIPT.search(text)), command)
        return script, not re.search(r"[;|\n]|&\s*(?!&)", command.replace("&&", "").strip())
    text, end = parts[where[-1]]
    found = _COMMANDS[kind].search(text)
    after = re.sub(r"'[^']*'|\"[^\"]*\"", "", text[found.end() if found else 0:])
    stops = any(re.match(r"set\s+-\w*e", part) for part, _ in parts[:where[0]])  # `set -e`: the first failure ends it
    piped = "|" in after.replace("||", "") and "pipefail" not in command
    decides = (stops or where == [len(parts) - 1]) and end != "&"
    return text, decides and "||" not in after and not piped and "--passWithNoTests" not in text


def _run_of(position: int, step: dict[str, Any], kind: str) -> _Run:
    command, output = str(step["command"]), str(step.get("output") or "")
    code = step.get("exit_code")
    statement, own = _own_exit_code(command, kind)
    if not _COMMANDS[kind].search(statement) and _TESTS_RAN.search(output):
        own = False  # a script: whether it passes the failure on is not known, so its output has to say it
    ok = not failed(step)
    if ok and not own:
        ok = not _WENT_WRONG.search(output)
        own = ok and bool(_WENT_WELL[kind].search(output))
    return _Run(position, statement, ok, code if isinstance(code, int) else None, own)


def _same_command(shown: str, declared: str) -> bool:
    shown, declared = " ".join(shown.split()), " ".join(declared.split())
    return bool(declared) and (declared in shown or shown in declared)


def failed(step: dict[str, Any]) -> bool:
    code = step.get("exit_code")
    return str(step.get("step_state") or "").upper() in ("FAILED", "ERROR") or (isinstance(code, int) and code != 0)


def _edited_files(step: dict[str, Any], root: str) -> list[str]:
    """The files a step changed, relative to the project when they are inside it (what the owner recognises)."""
    paths = [str(p) for p in step.get("paths") or [] if p] or ([str(step["detail"])] if step.get("detail") else [])
    return [_relative(path, root) for path in paths]


def _relative(path: str, root: str) -> str:
    for base in {root.rstrip("/"), "/private" + root.rstrip("/"), root.removeprefix("/private").rstrip("/")}:
        if base and path.startswith(base + "/"):
            return path[len(base) + 1:]
    return path


def read(answer: str, steps: list[dict[str, Any]], declared: list[dict[str, str]] | None = None,
         root: str = "") -> dict[str, Any] | None:
    """The proof book of a turn, or None when the answer claims nothing and nothing needs a warning. `root` is the
    project: the files of the warnings are shown relative to it."""
    declared = declared or []
    runs: dict[str, list[_Run]] = {kind: [] for kind in KINDS}
    edits: list[tuple[int, list[str]]] = []
    for position, step in enumerate(steps):
        if step.get("command"):
            for kind in kinds_of(str(step["command"]), declared, str(step.get("output") or "")):
                runs[kind].append(_run_of(position, step, kind))
        elif str(step.get("tool_name") or "") in EDIT_TOOLS:
            edits.append((position, _edited_files(step, root)))
    claims = [_judge(kind, text, runs[kind], edits) for kind, text in claims_in(answer)]
    warnings = _warnings(runs["tests"], edits, bool([c for c in claims if c["kind"] == "tests"]))
    if not claims and not warnings:
        return None
    return {"claims": claims, "warnings": warnings, "summary": summary(claims)}


def labelled(proof: dict[str, Any] | None) -> dict[str, Any] | None:
    """The proof book with the texts the clients show, in the language of the request (it is kept without them, so a
    conversation read later in another language reads in that one)."""
    if not proof:
        return None
    claims = [{**c, "label": label(c["kind"], c["state"], c.get("command", ""), c.get("exit_code"))}
              for c in proof.get("claims") or [] if c.get("kind") in KINDS and c.get("state") in STATES]
    warnings = [{**w, "label": warning_label(w["kind"], w.get("files") or [])}
                for w in proof.get("warnings") or [] if w.get("kind") in WARNINGS]
    return {"claims": claims, "warnings": warnings, "summary": summary(claims)} if claims or warnings else None


def _judge(kind: str, text: str, runs: list[_Run], edits: list[tuple[int, list[str]]]) -> dict[str, Any]:
    claim: dict[str, Any] = {"kind": kind, "text": text}
    if not runs:
        return {**claim, "state": "unverified"}
    last = runs[-1]
    claim.update(command=last.command[:200], exit_code=last.exit_code)
    if not last.ok:
        state = "failed"
    elif not last.proven:
        state = "masked"
    elif any(position > last.position for position, _ in edits):
        state = "stale"
    elif kind == "tests" and _WHOLE.search(text) and _PARTIAL.search(" " + last.command):
        state = "partial"
    else:
        state = "verified"
    return {**claim, "state": state}


def _warnings(tests: list[_Run], edits: list[tuple[int, list[str]]], claims_tests: bool) -> list[dict[str, Any]]:
    out: list[dict[str, Any]] = []
    test_files = sorted({path for _, paths in edits for path in paths if _TEST_FILE.search(path)})
    # A failing run, then only test files changed, then a passing run: the test was made to pass.
    for index, run in enumerate(tests):
        if run.ok:
            continue
        later = next((r for r in tests[index + 1:] if r.ok), None)
        if later is None:
            break
        between = [path for position, paths in edits if run.position < position < later.position for path in paths]
        if between and all(_TEST_FILE.search(path) for path in between):
            files = sorted(set(between))[:MAX_FILES]
            out.append({"kind": "fixed_in_tests", "files": files, "count": len(set(between))})
            break
    if test_files and claims_tests and not out:
        out.append({"kind": "tests_edited", "files": test_files[:MAX_FILES], "count": len(test_files)})
    return out


_NAMES = {"tests": "Tests", "build": "Build", "lint": "Lint"}


def label(kind: str, state: str, command: str = "", code: int | None = None) -> str:
    """What the clients show for a claim, in the language of the request."""
    name = i18n.t(_NAMES[kind])
    command = command[:80]
    texts = {
        "verified": i18n.t("{}: proven by «{}»", name, command),
        "failed": i18n.t("{}: the last run failed («{}», exit {})", name, command, "?" if code is None else code)
        if code != 0 else i18n.t("{}: the output of the last run shows failures («{}»)", name, command),
        "masked": i18n.t("{}: cannot be confirmed: «{}» does not say how it ended", name, command),
        "partial": i18n.t("{}: only part of it ran («{}»)", name, command),
        "stale": i18n.t("{}: it ran before the last change («{}»)", name, command),
        "unverified": i18n.t("{}: not checked (nothing ran it in this turn)", name),
    }
    return texts[state]


def warning_label(kind: str, files: list[str]) -> str:
    shown = ", ".join(files[:MAX_FILES])
    if kind == "fixed_in_tests":
        return i18n.t("A test failed and then only tests were changed before it passed: check the fix is in the code, "
                      "not in the test ({}).", shown)
    return i18n.t("Test files were changed: check that no check was weakened ({}).", shown)


def summary(claims: list[dict[str, Any]]) -> dict[str, int]:
    return {"verified": sum(c["state"] == "verified" for c in claims),
            "unproven": sum(c["state"] != "verified" for c in claims)}
