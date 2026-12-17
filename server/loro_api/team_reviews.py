"""«Second opinion» and «Committee»: one orchestrator turn that only reads, with other engines (ORQ-13).

«Several versions» (task 67, ORCA-ORQ-05) is the third kind: the same task to 2 or 3 executors of different
engines, each in its own copy and never merged; a read-only reviewer compares them and recommends one, and the
owner picks which one to apply (`team_versions`).
"""

from __future__ import annotations

from . import i18n
from .orchestrator.models import OrchestratorProfile

KINDS = ("second_opinion", "committee", "versions")
VERSIONS = "versions"
# How many versions may be asked for (from the design: 2 or 3) and the one offered first (decided on 2026-12-11).
VERSION_COUNTS = (2, 3)
DEFAULT_VERSION_COUNT = 2


def prepare(kind: str, prompt: str, profile: OrchestratorProfile) -> tuple[str, str, OrchestratorProfile]:
    """(what the user is shown as having asked, instructions for the principal, the profile for this turn).

    Raises ValueError when the team cannot give it.
    """
    others = [w for w in profile.executors if w.engine != profile.principal.engine]
    if kind == "second_opinion":
        if not others:
            raise ValueError(i18n.t("A second opinion needs an executor of a different engine than the principal"))
    elif len({w.engine for w in profile.executors}) < 2:
        raise ValueError(i18n.t("A committee needs executors of at least two different engines"))
    turn = profile.copy()
    turn.max_executor_mode = "plan"  # nobody edits anything
    turn.principal.mode = "plan"  # not even the principal, whatever mode its profile has (SGF-03)
    turn.background = False
    subject = prompt.strip() or i18n.t("what we have just discussed")
    if kind == "second_opinion":
        turn.max_rounds = max(turn.max_rounds, 2)
        asked = i18n.t("Second opinion: {}", subject)
        note = i18n.t(
            "[Loro: the user wants a second opinion. Delegate once, with writes=false, to one of these executors: {}. "
            "Give it the question and the facts, not your conclusion. Then compare both views: where you agree, "
            "where you do not and what you recommend.]\n\n", ", ".join(w.id for w in others))
    else:
        turn.max_rounds = max(turn.max_rounds, 3)
        asked = i18n.t("Committee: {}", subject)
        note = i18n.t(
            "[Loro: the user wants a committee. Delegate with writes=false to two executors of different engines, "
            "among: {}. Each gets the same question and facts, without your view or the other's answer. Then sum up "
            "what they agree on, what they do not and what you recommend.]\n\n",
            ", ".join(f"{w.id} ({w.engine})" for w in profile.executors))
    return asked, note, turn


def version_engines(profile: OrchestratorProfile) -> list[str]:
    """The engines that can make a version: executors that may write, in the profile's order, once each."""
    if profile.read_only_team():
        return []
    return list(dict.fromkeys(w.engine for w in profile.executors if w.mode != "plan"))


def prepare_versions(prompt: str, profile: OrchestratorProfile, count: int) -> tuple[str, int]:
    """(what the user is shown as having asked, how many versions run). Raises ValueError when the team or the
    request cannot give it. With fewer engines than versions asked, there are as many versions as engines."""
    if count not in VERSION_COUNTS:
        raise ValueError(i18n.t("Ask for 2 or 3 versions"))
    if not prompt.strip():
        raise ValueError(i18n.t("Write the task each version has to do"))
    engines = version_engines(profile)
    if len(engines) < 2:
        raise ValueError(i18n.t("Several versions need executors of at least two different engines that may edit files"))
    return i18n.t("Several versions: {}", prompt.strip()), min(count, len(engines))
