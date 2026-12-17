package dev.sergiomoral.loro.ui

/** Older orchestration journals recorded a stop in an error entry with one of these exact messages. */
internal fun orchestrationStopMark(message: String): Boolean =
    isStoppedMessage(message) || message.trim().lowercase() in setOf("run cancelled", "ejecuci\u00f3n cancelada", "turno cancelado")

internal fun orchestrationTurnEventType(type: String, role: String, errorKind: String?, message: String): String {
    val unclassifiedTurnError = type == "error" && role != "executor" && errorKind.isNullOrBlank()
    return if (unclassifiedTurnError && orchestrationStopMark(message)) "cancelled" else type
}

/** Who is working in the orchestration on screen (A1). */
data class OrchestratorStatus(
    val phase: Phase = Phase.IDLE,
    /** Task -> engine of the executors working now. */
    val executors: Map<String, String> = emptyMap(),
    val background: Int = 0,
    val sinceMs: Long = 0,
) {
    enum class Phase { IDLE, PRINCIPAL, EXECUTORS, REVIEWING, BACKGROUND }

    /** Where an event of the orchestration leaves it. */
    fun after(type: String, task: String, engine: String, backgroundTasks: Int, agentRole: String, nowMs: Long): OrchestratorStatus =
        when {
            type == "orchestration" -> OrchestratorStatus(Phase.PRINCIPAL, sinceMs = nowMs)
            // The principal's own failure or stop ends the orchestration's turn: no «done» follows it.
            agentRole == "principal" && (type == "error" || type == "cancelled") -> OrchestratorStatus()
            type == "delegation" -> copy(phase = Phase.EXECUTORS, executors = executors + (task to engine))
            type == "report" -> (executors - task).let { left ->
                copy(phase = if (left.isEmpty()) Phase.REVIEWING else Phase.EXECUTORS, executors = left)
            }
            agentRole.isNotBlank() -> this
            type == "done" && backgroundTasks > 0 -> OrchestratorStatus(Phase.BACKGROUND, background = backgroundTasks, sinceMs = nowMs)
            type == "done" || type == "error" || type == "cancelled" -> OrchestratorStatus()
            else -> this
        }
}

/** What the bar knows of the principal's conversation (C-48) and what it can do with it. */
data class PrincipalContext(
    val gauge: dev.sergiomoral.loro.data.ContextGauge? = null,
    val hint: dev.sergiomoral.loro.data.CompactHint? = null,
    /** The principal's engine can shorten its own conversation (Claude, Antigravity). */
    val canCompact: Boolean = false,
    /** An action the server asked to confirm because tasks work in the background. */
    val confirm: String? = null,
)

/** 68: the tone of how an executor's task ended. */
enum class TaskTone { DONE, PROBLEMS, NOT_DONE, UNKNOWN }

/** The English text and tone of a task status code; null for a report from before 68, which gets no mark. */
fun taskStatusLook(code: String?): Pair<String, TaskTone>? = when (code) {
    null -> null
    "done" -> "Task done" to TaskTone.DONE
    "done_with_problems" -> "Task done with problems" to TaskTone.PROBLEMS
    "not_done" -> "Task not done" to TaskTone.NOT_DONE
    else -> "Status not reported" to TaskTone.UNKNOWN
}

/** A folded permission list only opens for an outstanding request the owner has not hidden. */
internal fun hasUnhiddenTeamPermission(permissionIds: Set<String>, hiddenIds: Set<String>): Boolean =
    permissionIds.any { it !in hiddenIds }

/** CAP-27: minutes the task has gone without a sign once past the server's threshold; -1 when it is not quiet. */
fun teamQuietMinutes(row: dev.sergiomoral.loro.data.TeamRow, nowMs: Long): Long {
    if (row.waiting || row.pending || row.finished) return -1
    if (row.stallSeconds <= 0) return -1
    val since = parseIsoMs(row.lastSignalAt.ifBlank { row.startedAt }).takeIf { it > 0 } ?: nowMs
    val quiet = nowMs - since
    return if (quiet >= row.stallSeconds * 1_000) quiet / 60_000 else -1
}

/** 64: «codex-1 · Fix login · 4:05 · Running», with the last progress note, `waitingText` when it waits, or
 * `quietText` (CAP-27) when it has given no sign for too long. */
fun teamRowText(
    row: dev.sergiomoral.loro.data.TeamRow, nowMs: Long, waitingText: String, engineName: (String) -> String,
    waitsForText: (String) -> String = { "Waits for: $it" },
    /** C-61: «In progress · 22 min» in the screen's language (English by default). */
    runningText: (String) -> String = { it },
    quietText: (Long) -> String = { "No sign for $it min" },
): String {
    val (who, state) = teamRowParts(row, nowMs, waitingText, engineName, waitsForText, runningText, quietText)
    return listOf(who, state).filter { it.isNotBlank() }.joinToString(" · ")
}

/** C-92: a row of the folded list in two parts: «codex-1 · Fix login» and «In progress · 4 min» (or the quiet, waiting
 * or «Waits for …» state). The agent's current command is not here: it is in «View task». */
fun teamRowParts(
    row: dev.sergiomoral.loro.data.TeamRow, nowMs: Long, waitingText: String, engineName: (String) -> String,
    waitsForText: (String) -> String = { "Waits for: $it" },
    runningText: (String) -> String = { it },
    quietText: (Long) -> String = { "No sign for $it min" },
    withProgress: Boolean = true,
    finishedText: String = "Done, waiting for the rest",
): Pair<String, String> {
    // 74: a task that waits for others of its turn has no executor nor clock yet.
    if (row.pending) return row.title to waitsForText(row.after.joinToString(", "))
    val quiet = teamQuietMinutes(row, nowMs)
    val doing = when {
        row.finished -> finishedText
        quiet >= 0 -> quietText(quiet)
        row.waiting -> waitingText
        withProgress -> row.progress.ifBlank { row.step }
        else -> ""
    }
    return listOf(row.executorId.ifBlank { engineName(row.engine) }, row.title)
        .filter { it.isNotBlank() }.joinToString(" · ") to
        listOf(runningText(liveRunningFor(row.startedAt, nowMs)).takeIf { parseIsoMs(row.startedAt) > 0 }.orEmpty(), doing)
            .filter { it.isNotBlank() }.joinToString(" · ")
}

/**
 * Key of an executor's step in the bubble. Parallel tasks (even two of the same executor in the same round) and the
 * attempts of one task (each executor replacement) must not overwrite each other, so it comes from the task
 * (`delegation_id`), the attempt and the step, untruncated; an old event without `delegation_id` falls back to
 * executor + round.
 */
fun executorStepKey(delegationId: String, executorId: String, round: Int, attempt: Int, step: Int): String =
    if (delegationId.isNotBlank()) "exec-$delegationId-$attempt-$step"
    else "exec-$executorId-$round-$step"
