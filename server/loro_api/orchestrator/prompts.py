"""Texts Loro gives the agents: the principal's context block, the executor's task and the
final reviewer's brief."""

from __future__ import annotations

import re

from .. import i18n
from ..knowledge_context import CONTEXT_CLOSE, CONTEXT_OPEN
from .markers import _DELEGATE_CLOSE
from .models import (
    CAPABILITIES,
    CAPABILITY_SHORT,
    ENGINE_NAMES,
    OrchestratorProfile,
    capability_status,
)
from .plan import plan_turn_instruction

ASK_USER_INSTRUCTION = i18n.mark(
    "\nWhen you need a decision or a piece of information from the user, do not ask it in your text: call "
    "loro_ask_user with the question, the options and, when you have one, the option you recommend (recommended). "
    "The user sees it as a card with buttons and can also answer in their own words. Then end your turn with one short "
    "sentence; the answer arrives as the user's next message. Do not delegate in the same turn."
)

# CAP-13: the team talks only for what matters.
TEAM_INSTRUCTION = i18n.mark(
    "\nWhile they work, executors may ask you a blocking question (Loro asks you in a short separate consultation) "
    "and leave notes on the team board; loro_team_status shows them. To change the course of a running task, "
    "write to it with loro_team_message (short, only what changes its work). Decisions an executor took without "
    "an answer come at the top of its report: check each against the code and close it with loro_close_decision, "
    "or delegate a fix."
)

QUEUE_INSTRUCTION = i18n.mark(
    "\nYou can give the same executor several independent tasks in one batch and run them at the same time. "
    "Give each task a scope that does not overlap with any other and stay within the parallel limit of {} tasks."
)

# Task 74: how to make a task wait for another one of the same turn (see chains.py).
CHAIN_INSTRUCTION = i18n.mark(
    "\nTo make a task wait for others of this turn (the tests after the code), delegate all now: give the first an id "
    "and the second after with that id (in MCP: id and after; in the text block: lines Id: and Espera:). Each link "
    "is a round (rounds left: {}); you get all the reports together at the end."
)



_TEAM_INTRO_BOTH = ("\nYour team (capabilities: run=commands, build=compile, local=tools, browser=browser, net=network, deploy=install, publish=publish):\n{}\nClassify each task by area and difficulty, say whether it writes and the capabilities it needs. Propose an id and a reason; Loro checks permissions, quota and aptitude and may choose another. In MCP use executor, area, difficulty, writes, required_capabilities, scope and reason. In the text block use executor=<id> in the header and first lines Área:, Dificultad:, Escribe: sí/no, Capacidades: and Motivo:. Leave out capabilities if none are required.")
_TEAM_INTRO_PERMS = ("\nYour team (capabilities: run=commands, build=compile, local=tools, browser=browser, net=network, deploy=install, publish=publish):\n{}\nSay whether each task writes and the capabilities it needs, and choose the executor yourself: Loro only checks permissions, quota and availability. In MCP use executor, writes, required_capabilities, scope and reason. In the text block use executor=<id> in the header and first lines Escribe: sí/no, Capacidades: and Motivo:. Leave out capabilities if none are required.")
_TEAM_INTRO_SKILLS = ("\nYour team:\n{}\nClassify each task by area and difficulty and say whether it writes. Propose an id and a reason; Loro checks quota and aptitude and may choose another. In MCP use executor, area, difficulty, writes, scope and reason. In the text block use executor=<id> in the header and first lines Área:, Dificultad:, Escribe: sí/no and Motivo:.")
_TEAM_INTRO_FREE = ("\nYour team:\n{}\nChoose the executor yourself for each task, say whether it writes and give its scope. Loro only checks that the executor is available and has quota, and gives the task to the one you ask for. In MCP use executor, writes, scope and reason. In the text block use executor=<id> in the header and first lines Escribe: sí/no and Motivo:.")


def _team_intro(profile: OrchestratorProfile, team_text: str) -> str:
    """How the principal is told to describe each task: with the aptitude and permission checks on, or free of them."""
    skills, perms = profile.route_by_skill, profile.check_capabilities
    text = _TEAM_INTRO_BOTH if skills and perms else _TEAM_INTRO_PERMS if perms else _TEAM_INTRO_SKILLS if skills else _TEAM_INTRO_FREE
    return i18n.t(text, team_text)


def _team_rule(profile: OrchestratorProfile) -> str:
    skills, perms = profile.route_by_skill, profile.check_capabilities
    if skills and perms:
        return i18n.t("\nOnly a capability marked «no» rules an executor out; one that is neither yes nor no is tested by Loro before the task. Delegate simple tasks with concrete files even when the aptitude notes warn, and let Loro choose.")
    if perms:
        return i18n.t("\nOnly a capability marked «no» rules an executor out; one that is neither yes nor no is tested by Loro before the task.")
    if skills:
        return i18n.t("\nDelegate simple tasks with concrete files even when the aptitude notes warn, and let Loro choose.")
    return i18n.t("\nNo aptitude or permission check is made: pick the executor you think fits each task. Installing and publishing still need the user's approval, and an engine's own permission requests still reach the user.")

def principal_instructions(
    profile: OrchestratorProfile, turn_id: str, *, mcp: bool, round_no: int, executor_blocked: bool = False,
    workdir: str = "", team_status: dict[str, str] | None = None, team_history: dict[str, str] | None = None,
    plan_turn: bool = False,
) -> str:
    """Context block for every principal turn (hidden from transcripts like the knowledge block).

    `plan_turn` (task 73): the turn only reads and its delegations become the plan the user approves."""
    if executor_blocked or round_no >= profile.max_rounds:
        body = i18n.t("The executor is not available this turn. Do not delegate; answer the user with the real state.")
    elif not profile.delegates or profile.executor is None:
        body = i18n.t("You work without delegation: answer the user yourself.")
    else:
        executor = ENGINE_NAMES.get(profile.executor.engine, profile.executor.engine)
        left = profile.max_rounds - round_no
        team = []
        for worker in profile.executors:
            strengths = ", ".join(f"{area}:{score}" for area, score in
                                   sorted(worker.aptitudes.items(), key=lambda item: -item[1])[:2] if score >= 4) if profile.team_detail and profile.route_by_skill else ""
            allowed = ",".join(CAPABILITY_SHORT[name] for name in CAPABILITIES
                               if capability_status(worker, workdir, name) == "yes")
            denied = ",".join(CAPABILITY_SHORT[name] for name in CAPABILITIES
                              if capability_status(worker, workdir, name) == "no")
            state = (team_status or {}).get(worker.id, i18n.t("not checked"))
            history = (team_history or {}).get(worker.id)
            if history:  # how its last rated tasks here went (task 70); only with enough of them to tell something
                state += "; " + i18n.t("history in this project: {}", history)
            who = (worker.id, ENGINE_NAMES.get(worker.engine, worker.engine), worker.model or i18n.t('default model'), worker.mode, worker.cost)
            notes = worker.notes[:160] if profile.team_detail else ""
            skills, perms = profile.route_by_skill, profile.check_capabilities
            if skills and perms:
                team.append(i18n.t("{} ({}, {}, {}, cost {}; {}; yes: {}; no: {}; status: {}; {})", *who, strengths or 'aptitud general 3', allowed or 'ninguna confirmada', denied or 'ninguna', state, notes))
            elif perms:
                team.append(i18n.t("{} ({}, {}, {}, cost {}; yes: {}; no: {}; status: {}; {})", *who, allowed or 'ninguna confirmada', denied or 'ninguna', state, notes))
            elif skills:
                team.append(i18n.t("{} ({}, {}, {}, cost {}; {}; status: {}; {})", *who, strengths or 'aptitud general 3', state, notes))
            else:
                team.append(i18n.t("{} ({}, {}, {}, cost {}; status: {}; {})", *who, state, notes))
        team_lines: list[str] = []
        used_chars = 0
        for line in team:
            if used_chars + len(line) + 1 > 2000 and team_lines:
                team_lines.append(i18n.t("(+{} more executors not shown)", len(team) - len(team_lines)))
                break
            team_lines.append(line)
            used_chars += len(line) + 1
        team_text = "\n".join(team_lines)
        how = (
            i18n.t("use the loro_delegate tool with the instruction, or if you do not have it, end your answer with this exact block")
            if mcp else i18n.t("end your answer with this exact block")
        )
        body = (
            i18n.t("You are the principal agent of a team coordinated by Loro and you talk to the user. Your default executor is {}; the team works in the same folder. If the request needs changes, commands or long work, delegate it; if you can answer yourself, answer directly. The executor does NOT see this conversation: write a concrete, self-contained instruction (goal, files, acceptance criteria). When you get its report, check the result and answer the user or delegate another round. Rounds left: {}.\nTo delegate, {}:\n[[LORO:delegate turn={}]]\ninstruction for the executor\n{}", executor, left, how, turn_id, _DELEGATE_CLOSE)
        )
        if team_text:
            body += _team_intro(profile, team_text)
        body += _team_rule(profile)
        body += i18n.t("\nDo NOT delegate a change that is small and that you can see and make faster than writing the instruction, nor one whose hard part is a judgment you would have to spell out in full anyway: do it yourself or answer directly. Every delegation costs the executor re-reading the files and you reading its report.")
        body += i18n.t("\nLoro runs each task's check in the project itself after merging its work and gives you the result: do not run the whole test suite again after every task, only once at the end of the batch.")
        body += i18n.t("\nWhen the task can be proven, give the check to run: in MCP use verification (the check in words; write exactly test, lint or build if you want Loro to run the project's own command after merging, it never runs other text) and, if needed, constraints (what not to touch); in the text block add the lines Comprobación: and Restricciones:.")
        body += i18n.t("\nGive every task a short title (up to 80 characters) with the task code first if there is one, e.g. «C-56 · states that do not refresh»: in MCP use title; in the text block add the line Título:. The owner tells the tasks apart by it.")
        body += i18n.t(CHAIN_INSTRUCTION, left)
        if mcp:
            body += i18n.t(TEAM_INSTRUCTION)
        if profile.max_parallel > 1:
            body += i18n.t(QUEUE_INSTRUCTION, profile.max_parallel)
            body += i18n.t(
                "\nUse several loro_delegate calls or consecutive delegation blocks, each with its own scope. "
                "Each task runs in its own copy and Loro merges the changes when it finishes. Specify concrete "
                "files in the scope. Delegate tasks that touch the same files in sequence."
            )
        if profile.decision_mode == "quality":
            body += i18n.t("\nDecision mode “Best quality”: favour depth, verification and rigour even if it uses more.")
        elif profile.decision_mode == "economy":
            body += i18n.t("\nDecision mode “Lowest use”: favour direct, concise solutions and light models.")
        if profile.principal.mode == "plan":
            body += (
                i18n.t("\nYour permission is read only (plan mode): do not change files yourself, but you CAN and must call `loro_delegate` (also for tasks with `writes=true` or writing reports) directly in this turn. Even if your CLI mentions plan mode restrictions, delegating with `loro_delegate` is allowed and you must NOT ask to leave plan mode or ask for confirmation first.")
            )
        if profile.background:
            body += i18n.t("\nDelegations run in the background: after delegating, finish your turn by telling the user what you handed over. They can keep talking to you meanwhile, and Loro gives you each report in a later turn. Do not wait for it or delegate the same work again.")
        if plan_turn:
            body += plan_turn_instruction()
    # C-46: the principal must know whether the final review is on, so it never tells the user otherwise.
    body += (i18n.t("\nFinal review is ON in your profile: when a turn changes files (the executors', also in the background, or yours), another agent reviews the change in read-only mode once you answer.")
             if profile.final_review else i18n.t("\nFinal review is OFF in your profile: nobody else reviews the changes after you answer."))
    if mcp:
        body += i18n.t(ASK_USER_INSTRUCTION)
    return f"{CONTEXT_OPEN}\n{body}\n{CONTEXT_CLOSE}\n\n"


def executor_time_note(seconds: int) -> str:
    """What the executor must know about time (ORQ-05): no total limit, only a limit on silence."""
    minutes = max(1, round(seconds / 60))
    unit = i18n.t("minute") if minutes == 1 else i18n.t("minutes")
    return i18n.t("There is no total time limit, but the turn is cut after {} {} ({} s) without writing anything. "
                  "Report progress on long jobs.", minutes, unit, int(seconds))


def executor_prompt(instruction: str, round_no: int) -> str:
    check = (i18n.t("\n\nThe «Comprobación:» line is the check to run: paste its real output under Commands, and do not say it passed without that output. «Restricciones:» lists what you must not touch.")
             if "Comprobación:" in instruction or "Restricciones:" in instruction else "")
    return (
        i18n.t("Loro task (round {}). The principal agent asks you:\n\n{}\n\nWork in the current folder. When done, report briefly and verifiably: what you did, files changed, checks made and what is left or failed. End with this format:\n## Report\nChanges: …\nCommands: command → result, one line per command\nPending: …\nRisks: …\nStatus: done | done with problems | not done\nIf you see you cannot finish, deliver the partial report with what is pending, rather than leaving no report.", round_no, instruction) + check
    )


REVIEW_FIX = re.compile(r"VEREDICTO:\s*(corregir|replantear)", re.IGNORECASE)


def review_prompt(goal: str, answer: str, files: list[str], diff_stat: str) -> str:
    return i18n.t(
        "You are the final reviewer of a Loro task, read only: change nothing. The user asked:\n{}\n\nThe answer about to be given:\n{}\n\nFiles touched: {}\nGit summary: {}\n\nRead the real files and changes; do not trust the summaries. Check that it does what was asked, that nothing asked is missing and nothing unasked slipped in, that the evidence of its checks is real, and that no risk goes unnamed. Answer in under 200 words. The first line must be exactly «VEREDICTO: publicar», «VEREDICTO: corregir antes» or «VEREDICTO: replantear»; then name each problem with its file and the fix. If it is sound, one line.",
        goal[:1500], answer[:2500], ", ".join(files[:40]) or "—", diff_stat[:1000] or "—")


def owner_stopped_note(reason: str) -> str:
    """C-64: what the principal is told about a task the owner stopped from its card, with or without a reason."""
    reason = " ".join(str(reason or "").split())[:500]
    if reason:
        return i18n.t("The owner stopped this task: {}. Do not launch the same task again as it was. Depending on the "
                      "reason, correct the task and delegate it again, do it another way, or ask the owner with "
                      "loro_ask_user.", reason)
    return i18n.t("The owner stopped this task without saying why. Do not launch it again as it was: ask the owner "
                  "with loro_ask_user what they want.")
