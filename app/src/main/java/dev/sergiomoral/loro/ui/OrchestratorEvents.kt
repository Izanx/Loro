package dev.sergiomoral.loro.ui

import dev.sergiomoral.loro.data.AgentStep
import dev.sergiomoral.loro.ui.i18n.tr

/** CAP-11: what the orchestrator does is a short line in the bubble ([AgentStep.kind] = this), not a step of the work. */
internal const val EVENT_KIND = "event"

private const val SHORT_TASK = 80

/** One report, from the live event or the saved row: the facts its lines need. */
internal data class ReportFacts(
    val name: String,
    val text: String,
    val delegationId: String = "",
    val note: String = "",
    val files: List<String> = emptyList(),
    val status: String? = null,
    val failed: Boolean = false,
    val skipped: Boolean = false,
    val review: Boolean = false,
    val applied: Boolean = false,
    val commits: Int = 0,
    /** C-64: the owner stopped it with «Stop»: «Stopped by you», not «… failed». */
    val stoppedByOwner: Boolean = false,
)

/** Builds the event lines; [nextIndex] gives each one the bubble's next step index. */
internal class OrchestratorEventLines(private val nextIndex: () -> Int) {

    fun line(icon: String, title: String, full: String, tone: String = "", delegationId: String = "",
        note: String = "", paths: List<String> = emptyList()): AgentStep =
        AgentStep(index = nextIndex(), title = title, kind = EVENT_KIND, toolName = icon, rawDetail = full.trim(),
            isDone = true, delegationId = delegationId, tone = tone, note = note, paths = paths)

    /** «Delegated to Codex · <task>»; the full instruction (and why it went there) opens on tap. */
    fun delegation(name: String, instruction: String, why: String, delegationId: String,
        afterTitles: List<String> = emptyList(), title: String = ""): AgentStep {
        val task = shortTask(title.ifBlank { instruction })  // ORQ-VISTA-2: the title the principal gave the task
        val waits = waitsFor(afterTitles)
        val title = tr("Delegated to $name") + (if (task.isBlank()) "" else " · $task") + (if (waits.isBlank()) "" else " · $waits")
        return line("orch_delegation", title, if (why.isBlank()) instruction else "$why\n\n$instruction", delegationId = delegationId)
    }

    /** 74: a task that waits for others of its turn; Loro starts it on its own when they end as done. */
    fun waiting(instruction: String, afterTitles: List<String>): AgentStep {
        val task = shortTask(instruction)
        return line("orch_waiting", waitsFor(afterTitles) + if (task.isBlank()) "" else " · $task", instruction)
    }

    /** How the executor finished, then the changes applied and the commits linked, when there were any. */
    fun report(r: ReportFacts): List<AgentStep> {
        if (r.skipped) return listOf(line("orch_blocked", tr("Task not started"), r.text, tone = "warning"))
        // The files go with «Applied…» when the changes were applied; otherwise with the report itself.
        val applied = r.applied && r.files.isNotEmpty()
        val paths = if (applied) emptyList() else r.files
        val (icon, tone, title) = when {
            r.stoppedByOwner -> Triple("orch_stopped", "", tr("Stopped by you"))
            r.failed -> Triple("orch_error", "error", tr("${r.name} failed"))
            r.review -> Triple("orch_report", "", tr("Final review by ${r.name}"))
            r.status == "done" -> Triple("orch_done", "success", tr("${r.name} finished · done"))
            r.status == "done_with_problems" -> Triple("orch_warning", "warning", tr("${r.name} finished · done with problems"))
            r.status == "not_done" -> Triple("orch_error", "error", tr("${r.name} finished · not done"))
            else -> Triple("orch_report", "", tr("${r.name} finished"))
        }
        // The final review is not a task: its card has no «View task» (it would open another executor's task).
        val taskId = if (r.review) "" else r.delegationId
        val lines = mutableListOf(line(icon, title, r.text, tone, taskId, r.note, paths))
        if (applied) {
            lines += line("orch_merge", tr("Applied the changes of ${r.name} · ${r.files.size} file(s)"), "", "success",
                r.delegationId, paths = r.files)
        }
        if (r.commits > 0) lines += line("orch_commit", tr("Linked ${r.commits} commit(s) of ${r.name}"), "", delegationId = r.delegationId)
        return lines
    }

    /** A notice (agent change, task not started, executor failed): its kind, then its first line. */
    fun notice(icon: String, label: String, text: String, tone: String = ""): AgentStep {
        val first = shortTask(text)
        return line(icon, if (first.isBlank()) label else "$label · $first", text, tone)
    }
}

/** CAP-13: one message of the team, from the live event or the saved row (same fields). */
internal data class TeamLineFacts(
    val kind: String,
    val executorId: String,
    val text: String,
    val by: String = "",
    val options: List<String> = emptyList(),
    val question: String = "",
    val files: List<String> = emptyList(),
    val delegationId: String = "",
)

/** CAP-13: what the team says to each other, one short line each; the tap shows the whole text as written. */
internal fun OrchestratorEventLines.team(f: TeamLineFacts): AgentStep {
    val who = f.executorId.ifBlank { tr("Executor") }
    val withOptions = if (f.options.isEmpty()) f.text else f.text + "\n\n" + f.options.joinToString(" / ")
    fun said(icon: String, label: String, full: String = f.text, tone: String = ""): AgentStep {
        val first = shortTask(f.text)
        return line(icon, if (first.isBlank()) label else "$label · $first", full, tone, f.delegationId)
    }
    return when (f.kind) {
        "note" -> said("orch_team_note", tr("Board note from $who"))
        "question" -> said("orch_team_question", tr("$who asks the principal"), withOptions)
        "answer" -> if (f.by == "owner") said("orch_team_owner_answer", tr("You answered $who"))
            else said("orch_team_answer", tr("The principal answers $who"))
        "message" -> said("orch_team_message", tr("The principal writes to $who"))
        "owner_question" -> said("orch_team_owner", tr("Question for you"), withOptions, "warning")
        "timeout" -> said("orch_team_timeout", tr("No answer for $who: it chooses the most prudent option"), "")
        "owner_timeout" -> said("orch_team_timeout", tr("No answer from you: that part of $who stopped"), "", "warning")
        "owner_dismissed" -> said("orch_waiting", tr("You left the question of $who for later"), "")
        "decision" -> {
            val chosen = f.text.ifBlank { tr("(not stated)") }
            val full = listOf(if (f.question.isBlank()) chosen else "${f.question} → $chosen", f.files.joinToString(", "))
                .filter { it.isNotBlank() }.joinToString("\n")
            line("orch_team_decision", tr("$who decided without an answer") + if (f.text.isBlank()) "" else " · " + shortTask(f.text),
                full, "warning", f.delegationId)
        }
        "decision_closed" -> said("orch_team_closed", tr("Decision reviewed"), f.text, "success")
        "board_closed" -> said("orch_blocked", tr("The team board closed for this round"), "")
        else -> said("orch_team_note", tr("Team notice"))
    }
}

/** 74: «Waits for: …» with the short titles of the tasks a task waits (or waited) for; "" when none. */
internal fun waitsFor(afterTitles: List<String>): String {
    val titles = afterTitles.map(::shortTask).filter { it.isNotBlank() }
    return if (titles.isEmpty()) "" else tr("Waits for: ${titles.joinToString(", ")}")
}

/** The first line of a task, short: the line says what was delegated; the tap and the chip show all of it. */
internal fun shortTask(text: String): String {
    val first = text.lineSequence().map { it.trimStart('#', '>', '*', '-', ' ', '\t').trim() }.firstOrNull { it.isNotBlank() }.orEmpty()
    return if (first.length > SHORT_TASK) first.take(SHORT_TASK - 1) + "…" else first
}
