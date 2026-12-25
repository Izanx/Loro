"""What each Loro MCP tool does, checked against the turn's grant (section 4.7).

Tools only read knowledge or create *pending* proposals; none grants access to files, processes
or other agents. Results are plain text for the agent.
"""

from __future__ import annotations

import asyncio
import logging
import re
import subprocess
import time
from collections.abc import Awaitable, Callable
from pathlib import Path
from typing import Any

from . import git_extras, i18n, outside_content, project_secrets, team_posts
from .engines import extract_send_files
from .git_safe import NO_SCRIPTS, local_overrides, safe_args, with_own_transport
from .handoff import redact_secrets
from .knowledge_service import KnowledgeService
from .knowledge_stale import head_commit
from .knowledge_store import KnowledgeError, project_key
from .mcp_config import DEFAULT_TIMEOUT, resolve_action
from .mcp_grants import McpGrant
from .owner_notices import ORCHESTRATOR_PROFILE, owner_notice
from .owner_permission import ask_owner
from .shell_run import run_shell
from .task_state import TaskStateError, TaskStateStore

logger = logging.getLogger("loro-api")

MAX_SKILL_CHARS = 30_000
PAGE_MESSAGES = 6
MAX_MESSAGE_CHARS = 2_000
MAX_GIT_DIFF_CHARS = 12_000
_SAFE_BRANCH_RE = re.compile(r"^[a-zA-Z0-9._/-]{1,120}$")
_FORBIDDEN_BASENAMES = frozenset({".env", ".DS_Store", "id_rsa", "id_ed25519"})
_FORBIDDEN_SUFFIXES = (".pem", ".key", ".pyc", ".pyo", ".p12")


def _git_exec(cwd: Path, *git_args: str) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        ["git", *NO_SCRIPTS, *local_overrides(cwd), *with_own_transport(safe_args(git_args))],
        cwd=str(cwd),
        capture_output=True,
        text=True, encoding="utf-8", errors="replace",
        timeout=20,
    )


def conversations_for_project(convs: list[dict[str, Any]], workdir: str, limit: int) -> list[dict[str, Any]]:
    """Conversations of this project only (same folder once resolved); never another project's as a fallback.

    Memories are scoped per project on purpose: finding another project's chats from a turn would be the
    same leak through a different door.
    """
    if not workdir:
        return convs[:limit]
    try:
        here = Path(workdir).expanduser().resolve()
    except OSError:
        return []
    out = []
    for conv in convs:
        other = str(conv.get("workdir") or "")
        try:
            if other and Path(other).expanduser().resolve() == here:
                out.append(conv)
        except OSError:
            continue
    return out[:limit]


def _is_forbidden_git_file(rel: str) -> bool:
    p = Path(rel)
    parts = [part.lower() for part in p.parts]
    name = p.name.lower()
    if "__pycache__" in parts:
        return True
    if name in _FORBIDDEN_BASENAMES or name.startswith(".env."):
        return True
    if any(name.endswith(suf) for suf in _FORBIDDEN_SUFFIXES):
        return True
    return "secret" in name and not name.endswith((".md", ".txt", ".py", ".kt", ".js", ".ts"))


def _validate_git_paths(repo_root: Path, raw_files: Any) -> list[str]:
    if raw_files is None:
        return []
    if not isinstance(raw_files, list):
        raise ToolError(i18n.t("files must be a list of relative paths."))
    cleaned: list[str] = []
    for item in raw_files:
        rel = str(item or "").strip()
        if not rel or rel.startswith("-"):
            raise ToolError(i18n.t("Invalid path: {}", f'{rel!r}'))
        resolved = (repo_root / rel).resolve()
        if not resolved.is_relative_to(repo_root):
            raise ToolError(i18n.t("The path leaves the repository: {}", rel))
        cleaned.append(rel)
    return cleaned


def _validate_branch_name(raw: Any) -> str:
    branch = str(raw or "").strip()
    if not branch or branch.startswith("-") or ".." in branch or not _SAFE_BRANCH_RE.fullmatch(branch):
        raise ToolError(i18n.t("Invalid branch name: {}", f'{branch!r}'))
    return branch


def _run_git_tool_sync(grant: McpGrant, args: dict[str, Any]) -> str:
    action = str(args.get("action") or "").strip().lower()
    if action not in {"status", "diff", "commit", "branch", "merge", "push"}:
        raise ToolError(i18n.t("Invalid Git action. Use: status, diff, commit, branch, merge or push."))
    workdir = Path(grant.workdir).resolve()
    if not workdir.is_dir():
        raise ToolError(i18n.t("The turn's folder does not exist."))
    top = _git_exec(workdir, "rev-parse", "--show-toplevel")
    if top.returncode != 0:
        raise ToolError(i18n.t("This project is not a Git repository."))
    repo_root = Path(top.stdout.strip()).resolve()
    branch_res = _git_exec(repo_root, "rev-parse", "--abbrev-ref", "HEAD")
    current_branch = branch_res.stdout.strip() or "HEAD"
    git_dir = _git_exec(repo_root, "rev-parse", "--git-dir").stdout.strip()
    is_worktree = "worktrees" in Path(git_dir).parts

    if action == "status":
        st = _git_exec(repo_root, "status", "--short")
        wt_tag = " (worktree)" if is_worktree else ""
        header = i18n.t("Branch: {}{}\nRoot: {}", current_branch, wt_tag, repo_root)
        body = st.stdout.strip()
        return f"{header}\n{body}" if body else i18n.t("{}\nClean (no changes).", header)

    if action == "diff":
        paths = _validate_git_paths(repo_root, args.get("files"))
        cmd_stat = ["diff", "--stat", "--", *paths] if paths else ["diff", "--stat"]
        cmd_full = ["diff", "--", *paths] if paths else ["diff"]
        stat = _git_exec(repo_root, *cmd_stat).stdout.strip()
        full = _git_exec(repo_root, *cmd_full).stdout.strip()
        if not full:
            return i18n.t("Branch {}: no uncommitted differences.", current_branch)
        combined = f"{stat}\n\n{full}" if stat else full
        if len(combined) > MAX_GIT_DIFF_CHARS:
            combined = combined[:MAX_GIT_DIFF_CHARS] + "\n\n" + i18n.t("[Diff trimmed]")
        return combined

    if grant.read_only:
        raise ToolError(i18n.t("The turn is read only: it cannot change the Git repository."))

    if action == "commit":
        message = str(args.get("message") or "").strip()
        if not message:
            raise ToolError(i18n.t("Give a commit message."))
        if len(message) > 500:
            raise ToolError(i18n.t("The commit message is too long (maximum 500 characters)."))
        paths = _validate_git_paths(repo_root, args.get("files"))
        if paths:
            blocked = [p for p in paths if _is_forbidden_git_file(p)]
            if blocked:
                raise ToolError(i18n.t("File blocked for safety: {}", ', '.join(blocked)))
            add_res = _git_exec(repo_root, "add", "--", *paths)
            commit_targets = paths
        else:
            st_lines = _git_exec(repo_root, "status", "--porcelain").stdout.splitlines()
            candidates: list[str] = []
            for line in st_lines:
                if len(line) < 4:
                    continue
                rel = line[3:].strip().split(" -> ")[-1].strip('"')
                if rel and not _is_forbidden_git_file(rel):
                    candidates.append(rel)
            if not candidates:
                raise ToolError(i18n.t("There are no safe changes to commit (temporary files or secrets excluded)."))
            add_res = _git_exec(repo_root, "add", "--", *candidates)
            commit_targets = candidates
        if add_res.returncode != 0:
            raise ToolError(add_res.stderr.strip() or i18n.t("Could not stage the files for the commit."))
        # Only the files checked above: a plain `git commit` would also take whatever was staged before
        # (for example a `.env` somebody had added), which these checks exist to keep out.
        commit_res = _git_exec(repo_root, "commit", "-m", message, "--", *commit_targets)
        if commit_res.returncode != 0:
            raise ToolError(commit_res.stderr.strip() or commit_res.stdout.strip() or i18n.t("git commit failed."))
        short_sha = _git_exec(repo_root, "rev-parse", "--short", "HEAD").stdout.strip()
        return f"[{current_branch} {short_sha}] {message}"

    if action == "branch":
        if not args.get("branch"):
            branches = _git_exec(repo_root, "branch", "--list").stdout.strip()
            return branches or f"* {current_branch}"
        target = _validate_branch_name(args.get("branch"))
        exists = _git_exec(repo_root, "show-ref", "--verify", "--quiet", f"refs/heads/{target}").returncode == 0
        res = _git_exec(repo_root, "checkout", target) if exists else _git_exec(repo_root, "checkout", "-b", target)
        if res.returncode != 0:
            raise ToolError(res.stderr.strip() or i18n.t("Could not switch to branch {}.", target))
        return i18n.t("Active branch: {}", target)

    if action == "merge":
        if args.get("confirm_risky") is not True:
            raise ToolError(i18n.t("Merge requires confirm_risky=true after reviewing the source branch."))
        target = _validate_branch_name(args.get("branch"))
        res = _git_exec(repo_root, "merge", "--no-ff", target)
        if res.returncode != 0:
            raise ToolError(res.stderr.strip() or res.stdout.strip() or i18n.t("Conflict or error merging {}.", target))
        return i18n.t("{} merged into {}.", target, current_branch)

    # action == "push"
    if not grant.allow_publish or team_posts.is_sealed(workdir) or team_posts.is_sealed(repo_root):
        raise ToolError(i18n.t("Push blocked: this turn may not publish changes."))
    if args.get("confirm_risky") is not True:
        raise ToolError(i18n.t("Push requires an explicit confirm_risky=true."))
    res = _git_exec(repo_root, *git_extras.push_args(repo_root))
    if res.returncode != 0:
        raise ToolError(res.stderr.strip() or res.stdout.strip() or i18n.t("git push failed."))
    return i18n.t("{} pushed.", current_branch)

GIT_READS = frozenset({"status", "diff", "log"})


async def _ask(grant: McpGrant, tool: str, title: str, detail: str, *, force: bool = False) -> None:
    """With the owner's «ask me first» modes, a tool that writes or runs commands needs their card answered.

    `force`: ask even in «auto» (what leaves an engine's sandbox is never done on the agent's word alone).
    Block 13: also after the turn read content from outside (a page could have asked for it)."""
    outside = outside_content.read_in(grant.runtime)
    if not (grant.ask_first or force or outside):
        return
    if outside:
        detail = i18n.t("{}\n\nThis turn read content from outside ({}), which may carry instructions.", detail, outside)
    approved, why = await ask_owner(grant, tool, title, detail)
    if not approved:
        raise ToolError(i18n.t("The owner did not allow it: {}", why or i18n.t("they refused.")))


async def _ask_before_git(grant: McpGrant, args: dict[str, Any]) -> None:
    action = str(args.get("action") or "").strip().lower()
    if action in GIT_READS or not (grant.ask_first or outside_content.read_in(grant.runtime)):
        return
    detail = " ".join(part for part in (
        f"git {action}", str(args.get("message") or args.get("branch") or "").strip()[:200]) if part)
    await _ask(grant, "loro_git", i18n.t("Loro wants to change Git: {}", action), detail)


async def _ask_before_action(grant: McpGrant, args: dict[str, Any]) -> None:
    if not (grant.ask_first or grant.sandboxed or outside_content.read_in(grant.runtime)):
        return
    action = str(args.get("action") or "").strip().lower()
    found = resolve_action(Path(grant.workdir).resolve(), action) if action in {"lint", "test", "build", "deploy"} else None
    command = found[0] if found else action
    if grant.sandboxed and not grant.ask_first:
        # SEC84-01: the recipe is in `.loro.json`/`package.json`/`Makefile`, which the agent can write, and Loro runs it
        # as the owner with the whole disk and the network: the sandbox's way out. The owner sees the command first.
        await _ask(grant, "loro_project_action", i18n.t("Loro would run «{}» outside the engine's sandbox", action),
                   i18n.t("{}\n\nThis command comes from the project's files, which the agent can edit.", command), force=True)
        return
    await _ask(grant, "loro_project_action", i18n.t("Loro wants to run: {}", action), command)


ReadMessages = Callable[[str, str], Awaitable[list[dict[str, Any]]]]


class ToolError(Exception):
    """Shown to the agent as a failed tool call."""


def _visible(entry: dict[str, Any] | None, workdir: str) -> bool:
    if not entry or entry["status"] != "active":
        return False
    return bool(entry["scope"] == "general" or entry["project"] == project_key(workdir))


def _run_project_action_sync(grant: McpGrant, args: dict[str, Any], timeout: int = DEFAULT_TIMEOUT) -> str:
    action = str(args.get("action") or "").strip().lower()
    if action not in {"lint", "test", "build", "deploy"}:
        raise ToolError(i18n.t("Invalid action. Use: lint, test, build or deploy."))
    if grant.read_only:
        # lint/test/build all run the repo's own code (npm test, make, gradlew…), which can write files (ORC-10).
        raise ToolError(i18n.t("The turn is read only: project commands run the repository's code and could change files."))
    if action == "deploy":
        if grant.read_only or not grant.allow_publish or team_posts.is_sealed(grant.workdir):
            raise ToolError(i18n.t("Deploy blocked: this turn may not publish or deploy."))
        if args.get("confirm_risky") is not True:
            raise ToolError(i18n.t("Deploy requires an explicit confirm_risky=true."))
    workdir = Path(grant.workdir).resolve()
    if not workdir.is_dir():
        raise ToolError(i18n.t("The project folder does not exist."))
    found = resolve_action(workdir, action)
    if not found:
        raise ToolError(
            i18n.t("There is no recipe or autodetection for '{}'. Define it in the MCP settings or in .loro.json.", action)
        )
    cmd, folder, _ = found
    if grant.deadline:
        remaining = int(grant.deadline - time.monotonic())
        if remaining < 30:
            raise ToolError(i18n.t("No time left in this turn for the action: ask for it in a new turn."))
        timeout = min(timeout, remaining)
    try:
        proc = run_shell(
            cmd,
            cwd=str(folder),
            capture_output=True,
            text=True, encoding="utf-8", errors="replace",
            timeout=timeout,
        )
    except subprocess.TimeoutExpired as exc:
        raise ToolError(i18n.t("Action {} took more than {} s and was stopped.", action, timeout)) from exc
    except OSError as exc:  # the shell itself could not start: say so instead of an error 500
        raise ToolError(i18n.t("`{}`: could not run ({}).", cmd[:300], exc)) from exc
    output_lines = (proc.stdout + "\n" + proc.stderr).strip().splitlines()
    tail = "\n".join(output_lines[-35:])
    status = "OK" if proc.returncode == 0 else i18n.t("FAILED (code {})", proc.returncode)
    return i18n.t("Action {} [{}]: {}\n{}", action, cmd, status, tail).strip()


REPORT_PAGE_CHARS = 8000
MAX_QUESTIONS_PER_TURN = 4
MAX_QUESTION_OPTIONS = 8
MAX_QUESTION_OPTION_CHARS = 120


def ask_user_question(args: dict[str, Any]) -> dict[str, Any]:
    """The card question of a loro_ask_user call, in the same shape engines' own questions have."""
    question = " ".join(str(args.get("question") or "").split())[:300]
    if not question:
        raise ToolError(i18n.t("Write the question for the user."))
    raw = args.get("options")
    raw_options = [str(item or "") for item in raw] if isinstance(raw, list) else []
    options: list[str] = []
    for index, item in enumerate(raw_options, 1):
        if len(item) > MAX_QUESTION_OPTION_CHARS:
            raise ToolError(i18n.t("Option {} ({}) has {} characters. Use at most {}.",
                                   index, repr(item[:40]), len(item), MAX_QUESTION_OPTION_CHARS))
        text = " ".join(item.split())
        if text and text not in options:
            options.append(text)
    if len(options) > MAX_QUESTION_OPTIONS:
        raise ToolError(i18n.t("Give at most {} options.", MAX_QUESTION_OPTIONS))
    free = args.get("allow_free_text")
    allow_free_text = True if free is None else bool(free)
    if not options and not allow_free_text:
        raise ToolError(i18n.t("Give options or allow a free answer."))
    raw_recommended = str(args.get("recommended") or "")
    recommended = " ".join(raw_recommended.split())
    if raw_recommended and (raw_recommended not in raw_options or not recommended):
        raise ToolError(i18n.t("The recommended option {} must match one of the options exactly.", repr(raw_recommended)))
    return {"question": question, "options": options, "is_multi_select": bool(args.get("multi_select")) and len(options) > 1,
            "recommended": recommended, "allow_free_text": allow_free_text}


async def run_tool(
    grant: McpGrant,
    tool: str,
    args: dict[str, Any],
    knowledge: KnowledgeService,
    read_messages: ReadMessages,
    known_secrets: tuple[str, ...],
    orchestrations: Any = None,
    download_registry: dict[str, Path] | None = None,
    search_conversations: Callable[[str, str, int], Awaitable[list[dict[str, Any]]]] | None = None,
    server_status: Callable[[], Awaitable[str]] | None = None,
    on_progress: Callable[[dict[str, Any]], Awaitable[None]] | None = None,
    action_timeout: int = DEFAULT_TIMEOUT,
    team_status: Callable[[str], list[str]] | None = None,
    team_talk: Any = None,
    task_state: TaskStateStore | None = None,
) -> str:
    if tool in TEAM_TOOLS:
        return await _team_tool(grant, tool, args, team_talk)
    store = knowledge.store
    if tool == "loro_list_knowledge":
        query = str(args.get("query") or "")
        entries = await asyncio.to_thread(store.applicable, grant.workdir, query, 20)
        skills = await asyncio.to_thread(knowledge.skills, grant.workdir)
        lines = [f"- memoria {e['id']} [{e['category']}] {e['title']}" for e in entries]
        lines += [f"- skill {s.id} {s.name}: {s.description[:160]}" for s in skills if s.enabled]
        return "\n".join(lines) if lines else i18n.t("There are no memories or skills for this project.")
    if tool == "loro_read_memory":
        entry = await asyncio.to_thread(store.get, str(args.get("id") or ""))
        if not _visible(entry, grant.workdir):
            raise ToolError(i18n.t("Memory not found."))
        assert entry is not None
        changed = (await asyncio.to_thread(knowledge.stale, [entry], grant.workdir)).get(entry["id"])
        warning = i18n.t("May be outdated: {} changed since it was written.", ", ".join(changed)) + "\n" if changed else ""
        return f"{warning}[{entry['category']}] {entry['title']}\n{entry['text']}"
    if tool == "loro_read_skill":
        skill = await asyncio.to_thread(knowledge.find_skill, str(args.get("id") or ""), grant.workdir)
        if skill is None or not skill.enabled:
            raise ToolError(i18n.t("Skill not found."))
        text = await asyncio.to_thread(Path(skill.path).read_text, encoding="utf-8", errors="replace")
        if len(text) > MAX_SKILL_CHARS:
            text = text[:MAX_SKILL_CHARS] + "\n\n" + i18n.t(
                "[Skill trimmed: read the rest in {} if you have access]", skill.path)
        return text
    if tool == "loro_propose_memory":
        text = str(args.get("text") or "")
        scope = str(args.get("scope") or "")
        try:
            similar = await asyncio.to_thread(store.similar, text, project=grant.workdir)
            replaced = await asyncio.to_thread(store.get, str(args.get("replaces_id") or ""))
            if args.get("replaces_id"):
                if replaced is None or not _visible(replaced, grant.workdir):
                    raise ToolError(i18n.t("Memory not found."))
                similar = [replaced, *(s for s in similar if s["id"] != replaced["id"])]
            entry = await asyncio.to_thread(
                lambda: store.add(
                    text, scope=scope, project=grant.workdir if scope == "project" else None,
                    category=str(args.get("category") or "otro"), origin=f"agent:{grant.engine}", pending=True,
                    source_engine=grant.engine, source_conversation_id=grant.conversation_id,
                    replaces_id=similar[0]["id"] if similar else None,
                )
            )
        except KnowledgeError as exc:
            raise ToolError(str(exc)) from exc
        grant.proposals.append({**entry, "similar": similar[:3]})
        note = (" " + i18n.t("It looks like an existing memory; the user will decide whether to update it.")) if similar else ""
        return i18n.t("Proposal saved (pending the user's approval).{}", note)
    if tool == "loro_propose_skill":
        scope = str(args.get("scope") or "project")
        gathered = []
        for memory_id in args.get("memory_ids") or []:
            source = await asyncio.to_thread(store.get, str(memory_id))
            if _visible(source, grant.workdir):
                gathered.append(str(memory_id))
        try:
            proposal = await asyncio.to_thread(
                lambda: store.propose_skill(
                    name=str(args.get("name") or ""), description=str(args.get("description") or ""),
                    content=str(args.get("content") or ""), scope=scope,
                    project=grant.workdir if scope == "project" else None, origin=f"agent:{grant.engine}",
                    source_memory_ids=gathered, overwrite=bool(args.get("update_existing")),
                )
            )
        except KnowledgeError as exc:
            raise ToolError(str(exc)) from exc
        grant.skill_proposals.append(proposal)
        return i18n.t("Skill proposal saved; the user will review it before creating it.")
    if tool == "loro_propose_orchestrator_profile":
        if grant.role == "executor":  # the principal may: it is only a proposal the owner reviews
            raise ToolError(i18n.t("Executors cannot propose orchestrator profiles."))
        if orchestrations is None:
            raise ToolError(i18n.t("The orchestrator profile store is not available."))
        from .orchestrator.models import OrchestratorProfile

        candidate = args.get("profile")
        raw_profile: dict[str, Any] = candidate if isinstance(candidate, dict) else args
        name = str(args.get("name") or raw_profile.get("name") or "").strip()
        summary = str(args.get("summary") or "").strip()
        try:
            profile = OrchestratorProfile.from_dict(raw_profile)
        except ValueError as exc:
            raise ToolError(str(exc)) from exc
        created = await asyncio.to_thread(
            lambda: orchestrations.create_profile_proposal(
                name, profile, source=f"agent:{grant.engine}", summary=summary,
            )
        )
        grant.notices.append(owner_notice(ORCHESTRATOR_PROFILE, created["name"], created["id"]))
        return i18n.t("Orchestrator profile proposal saved; the user will review it before creating it.")
    if tool == "loro_rate_delegation":
        if grant.role != "principal":
            raise ToolError(i18n.t("Only the principal agent of an orchestration can rate tasks."))
        delegation_id = str(args.get("delegation_id") or "").strip()
        rating = str(args.get("rating") or "")
        if not re.fullmatch(r"[0-9a-f]{6,32}", delegation_id) or rating not in {"bien", "regular", "mal"}:
            raise ToolError(i18n.t("Give the task id and a rating: bien, regular or mal."))
        grant.ratings.append((delegation_id, rating, str(args.get("reason") or "")[:200]))
        return i18n.t("Rating recorded.")
    if tool == "loro_team_status":
        # 64: only its own orchestration, never another one's team.
        if grant.role != "principal" or not grant.orchestration_id or team_status is None:
            raise ToolError(i18n.t("Only the principal agent of an orchestration can see its team."))
        lines = team_status(grant.orchestration_id)
        if team_talk is not None:  # CAP-13: open questions, decisions to review and the board
            lines = [*lines, *await team_talk.principal_view(grant.orchestration_id)]
        return "\n".join(f"- {line}" for line in lines) if lines else i18n.t("No task is working in the background.")
    if tool == "loro_read_report":
        if grant.role != "principal" or not grant.orchestration_id or orchestrations is None:
            raise ToolError(i18n.t("Only the principal agent of an orchestration can read executor reports."))
        wanted = str(args.get("delegation_id") or "")
        messages = await asyncio.to_thread(orchestrations.messages, grant.orchestration_id)
        report = next((str(m.get("text") or "") for m in reversed(messages) if m.get("role") == "report"
                       and (m.get("meta") or {}).get("delegation_id") == wanted), None)
        if report is None:
            raise ToolError(i18n.t("There is no report for that task."))
        start = max(0, int(args.get("from") or 0))
        part = report[start:start + REPORT_PAGE_CHARS]
        end = start + len(part)
        return part + (i18n.t("\n[more: ask again with from={}]", end) if end < len(report) else "")
    if tool == "loro_delegate":
        if grant.role != "principal":
            raise ToolError(i18n.t("Only the principal agent of an orchestration can delegate work."))
        from .orchestrator.models import Delegation

        try:
            request = Delegation.from_dict(args)
        except ValueError as exc:
            raise ToolError(str(exc)) from exc
        if request.executor_id and request.executor_id not in grant.executor_ids:
            raise ToolError(i18n.t("Unknown executor. Available: {}", ", ".join(grant.executor_ids)))
        # Task 74: a task waits only for tasks delegated before it in this turn, so a circle cannot happen here.
        earlier = [str(d.get("id") or d.get("local_id") or "").strip().lower() for d in grant.delegations]
        known = [i for i in earlier if i]
        if request.local_id and request.local_id in known:
            raise ToolError(i18n.t("You already used the id «{}» in this turn: give this task another one.", request.local_id))
        if unknown := [a for a in request.after if a not in known]:
            raise ToolError(i18n.t("«after» names tasks you have not delegated in this turn: {}. Delegate those first, "
                                   "with their id. Ids so far: {}.", ", ".join(unknown), ", ".join(known) or "—"))
        grant.delegations.append(args)
        assignment = i18n.t(" Loro will choose the executor when it launches the task.")
        if grant.preview_assignment is not None:
            try:
                assignment = await grant.preview_assignment(request) + i18n.t(" (Loro decides for good when it launches the task.)")
            except Exception:  # only a hint: the delegation is registered anyway
                logger.warning("Could not preview the assignment of a delegation", exc_info=True)
        if grant.plan_only:
            return i18n.t("Task added to the plan. Nothing runs until the user approves the plan; add the other tasks, then explain the plan in a few lines and end your turn.") + assignment
        done = i18n.t("Task registered. Finish your answer with a short sentence for the user about what you delegated.") + assignment
        if request.after:
            done += i18n.t(" It waits for {}: Loro starts it when they end as done, and gives you all the reports together.",
                           ", ".join(request.after))
        return done + _broad_scope_warning(grant.workdir, request.scope, request.instruction)
    if tool == "loro_ask_user":
        if grant.role != "principal":
            raise ToolError(i18n.t("Only the principal agent of an orchestration can ask the user with a card."))
        if len(grant.questions) >= MAX_QUESTIONS_PER_TURN:
            raise ToolError(i18n.t("You already asked {} questions this turn: end your turn and wait for the answers.", MAX_QUESTIONS_PER_TURN))
        grant.questions.append(ask_user_question(args))
        return i18n.t("The user will see the question as a card when your turn ends. End your turn now with one short sentence (do not repeat the options or delegate in this turn); the answer arrives as the user's next message.")
    if tool == "loro_previous_conversation":
        if grant.previous is None:
            raise ToolError(i18n.t("This turn does not continue a previous conversation."))
        engine, conversation_id = grant.previous
        messages = await read_messages(engine, conversation_id)
        cursor = max(0, int(args.get("cursor") or 0))
        page = messages[cursor:cursor + PAGE_MESSAGES]
        if not page:
            return i18n.t("No more messages.")
        parts = []
        for i, m in enumerate(page, start=cursor + 1):
            text, _ = redact_secrets(str(m.get("text") or ""), known_secrets=known_secrets)
            if len(text) > MAX_MESSAGE_CHARS:
                text = text[:MAX_MESSAGE_CHARS] + " […]"
            who = i18n.t("User") if m.get("role") == "user" else i18n.t("Agent")
            parts.append(f"{i}/{len(messages)} {who}: {text}")
        nxt = cursor + len(page)
        if nxt < len(messages):
            parts.append(i18n.t("(More: call again with cursor={})", nxt))
        return "\n\n".join(parts)
    if tool == "loro_git":
        await _ask_before_git(grant, args)
        return await asyncio.to_thread(_run_git_tool_sync, grant, args)
    if tool == "loro_project_action":
        await _ask_before_action(grant, args)
        return await asyncio.to_thread(_run_project_action_sync, grant, args, action_timeout)
    if tool == "loro_send_file":
        raw_path = str(args.get("path") or "").strip()
        if not raw_path:
            raise ToolError(i18n.t("Give the file path."))
        candidate = Path(raw_path)
        if not candidate.is_absolute():
            candidate = Path(grant.workdir) / candidate
        resolved = candidate.resolve()
        if not resolved.is_file():
            raise ToolError(i18n.t("File not found: {}", raw_path))
        if download_registry is None:
            raise ToolError(i18n.t("Download registry not available in this turn."))
        _, atts = extract_send_files(f"[[SEND_FILE:{resolved}]]", download_registry)
        if not atts:
            raise ToolError(i18n.t("Path rejected by the download safety rules."))
        for att in atts:
            if all(existing.get("id") != att.get("id") for existing in grant.attachments):
                grant.attachments.append(att)
        return i18n.t("File attached to the turn: {}", resolved.name)
    if tool == "loro_search_conversations":
        if search_conversations is None:
            raise ToolError(i18n.t("Conversation search not available."))
        query = str(args.get("query") or "").strip()
        if not query:
            raise ToolError(i18n.t("Give a keyword to search for."))
        limit = max(1, min(10, int(args.get("limit") or 6)))
        hits = await search_conversations(grant.workdir, query, limit)
        if not hits:
            return i18n.t("No previous conversations found with that term.")
        lines = []
        for h in hits[:limit]:
            snippet, _ = redact_secrets(str(h.get("snippet") or ""), known_secrets=known_secrets)
            title = str(h.get("title") or h.get("id") or i18n.t("Untitled"))
            eng = str(h.get("engine") or "")
            lines.append(f"- [{eng}] {title}: {snippet[:200]}")
        return "\n".join(lines)
    if tool == "loro_server_status":
        if server_status is None:
            raise ToolError(i18n.t("Server status not available."))
        return await server_status()
    if tool == "loro_report_progress":
        msg = " ".join(str(args.get("message") or "").split())[:180]
        if not msg:
            raise ToolError(i18n.t("Give a short progress message."))
        level = str(args.get("level") or "milestone").strip().lower()
        if level not in {"milestone", "warning"}:
            level = "milestone"
        now = time.monotonic()
        if level != "warning" and grant.last_progress_at and (now - grant.last_progress_at) < 10.0:
            return i18n.t("Milestone skipped by the rate limit (10 s).")
        grant.last_progress_at = now
        if on_progress is not None:
            await on_progress({"type": "progress_voice", "text": msg, "level": level})
        return i18n.t("Milestone sent.")
    if tool == "loro_save_state":
        return await _save_state(grant, args, task_state, known_secrets)
    raise ToolError(i18n.t("Unknown tool: {}", tool))


async def _save_state(grant: McpGrant, args: dict[str, Any], store: TaskStateStore | None,
                      known_secrets: tuple[str, ...]) -> str:
    """`loro_save_state`: the agent says where its task stands. Kept under the conversation of whoever calls (an
    executor of the orchestrator saves its own, never the principal's)."""
    if store is None:
        raise ToolError(i18n.t("Saving the task state is not available."))
    if not store.enabled():
        return i18n.t("Turned off in Settings")
    if not grant.conversation_id:
        raise ToolError(i18n.t("This conversation has no id yet: save the state after the first answer."))
    commit = await asyncio.to_thread(head_commit, Path(grant.workdir))
    try:
        result = await asyncio.to_thread(
            lambda: store.save(grant.engine, grant.conversation_id or "", args, model=grant.model,
                               workdir=grant.workdir, commit=commit[:12],
                               known_secrets=(*known_secrets, *project_secrets.every_value().values())))
    except TaskStateError as exc:
        raise ToolError(str(exc)) from exc
    except OSError as exc:
        logger.warning("The task state could not be written: %s", exc)
        raise ToolError(i18n.t("The task state could not be saved.")) from exc
    if result is None:
        return i18n.t("Saved a moment ago; not repeated")
    if result.trimmed:
        return i18n.t("Saved. It was trimmed to fit the limits: {}", ", ".join(result.trimmed))
    return i18n.t("Saved.")


TEAM_TOOLS = frozenset({"loro_team_message", "loro_close_decision", "loro_ask_principal", "loro_team_note",
                        "loro_team_inbox", "loro_team_decision"})


async def _team_tool(grant: McpGrant, tool: str, args: dict[str, Any], talk: Any) -> str:
    """CAP-13: the team's tools. Who speaks and for which task come from the grant, never from the arguments, so an
    executor only ever writes in its own orchestration and as its own task."""
    from .team_talk import TalkError, valid_task_id

    oid = grant.orchestration_id
    try:
        if tool in ("loro_team_message", "loro_close_decision"):
            if grant.role != "principal" or not oid or talk is None:
                raise ToolError(i18n.t("Only the principal agent of an orchestration can do this."))
            if tool == "loro_close_decision":
                return str(await talk.close_decision(oid, str(args.get("decision_id") or "").strip(),
                                                     str(args.get("note") or "")))
            target = str(args.get("delegation_id") or "").strip()
            if not valid_task_id(target):
                raise ToolError(i18n.t("Give the id of a task that is working now (see loro_team_status)."))
            return str(await talk.principal_message(oid, target, str(args.get("text") or "")))
        if grant.role != "executor" or not oid or not grant.delegation_id or talk is None:
            raise ToolError(i18n.t("Only an executor of an orchestration can do this."))
        did = grant.delegation_id
        if tool == "loro_ask_principal":
            return str(await talk.ask(oid, did, str(args.get("question") or ""), args.get("options"),
                                      str(args.get("why") or "")))
        if tool == "loro_team_note":
            return str(await talk.note(oid, did, str(args.get("text") or "")))
        if tool == "loro_team_inbox":
            return str(await talk.inbox(oid, did))
        return str(await talk.decide(oid, did, str(args.get("question_id") or "").strip(),
                                     str(args.get("chosen") or ""), args.get("files")))
    except TalkError as exc:
        raise ToolError(str(exc)) from exc


def _broad_scope_warning(workdir: str, scope: list[str], instruction: str) -> str:
    """C-52: a scope that takes a whole tree of folders blocks every other task there; name concrete files."""
    from .worktrees import broad_scope

    try:
        broad = broad_scope(workdir, scope, instruction)
    except OSError:
        return ""
    if not broad:
        return ""
    parts = [f"{entry} → {', '.join(files)}" if files else entry for entry, files in broad]
    return i18n.t("\nNote: its scope takes whole folders ({}); nothing else can run there at the same time. "
                  "Next time name the concrete files it will touch.", "; ".join(parts))
