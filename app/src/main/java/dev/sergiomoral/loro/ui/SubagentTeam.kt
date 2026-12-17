package dev.sergiomoral.loro.ui

import dev.sergiomoral.loro.data.SubagentBadge
import dev.sergiomoral.loro.data.WsEvent

/*
 * SUB-1: the pure part of the subagents of a conversation: building one from the `subagent` event, merging by id (the
 * event is the whole state, not a delta), and the words about their time. No Compose, so tests can check it alone.
 */

/** The state a `subagent` event carries as a [SubagentBadge]; [fallbackRole] names one the server sent without a description. */
internal fun subagentFromEvent(ev: WsEvent, fallbackRole: String): SubagentBadge {
    val state = ev.state.orEmpty().takeIf { it == "running" || it == "done" || it == "failed" }.orEmpty()
    val done = ev.done == true || state == "done" || state == "failed"
    return SubagentBadge(
        id = ev.id.orEmpty(),
        role = ev.role.orEmpty().ifBlank { fallbackRole },
        typeName = ev.typeName.orEmpty(),
        done = done,
        detail = ev.detail.orEmpty(),
        stepCount = ev.stepCount ?: 0,
        state = state.ifBlank { if (done) "done" else "running" },
        startedAt = ev.startedAt,
        endedAt = ev.endedAt,
        lastAction = ev.lastAction,
        toolCount = ev.toolCount ?: 0,
        tokens = ev.tokens ?: 0,
        report = ev.report?.takeIf { it.isNotBlank() },
        reportTruncated = ev.reportTruncated == true,
    )
}

/** What an older copy knew that [incoming] lacks (an old server, or a rebuilt state without activity) is kept. */
private fun SubagentBadge.keepingFrom(old: SubagentBadge): SubagentBadge = copy(
    startedAt = startedAt ?: old.startedAt,
    lastAction = lastAction ?: old.lastAction,
    report = report ?: old.report,
    reportTruncated = reportTruncated || (report == null && old.reportTruncated),
    toolCount = maxOf(toolCount, old.toolCount),
    tokens = maxOf(tokens, old.tokens),
    stepCount = maxOf(stepCount, old.stepCount),
    detail = detail.ifBlank { old.detail },
    typeName = typeName.ifBlank { old.typeName },
)

/**
 * Puts [incoming] in [list]: the one with the same id is replaced (a blank id matches by description), a new one is
 * added at the end. A subagent that already ended does not come back to work because of a late event.
 */
internal fun mergeSubagent(list: List<SubagentBadge>, incoming: SubagentBadge): List<SubagentBadge> {
    val index = if (incoming.id.isNotBlank()) list.indexOfFirst { it.id == incoming.id }
    else list.indexOfFirst { it.id.isBlank() && it.role == incoming.role }
    if (index < 0) return list + incoming
    val old = list[index]
    val merged = if (old.done && !incoming.done) old else incoming.keepingFrom(old)
    return list.toMutableList().also { it[index] = merged }
}

/** The subagents the server sent for a turn (on reconnecting or reopening) over those the phone already holds. */
internal fun mergeSubagents(existing: List<SubagentBadge>, fromServer: List<SubagentBadge>): List<SubagentBadge> =
    fromServer.fold(existing) { acc, item -> mergeSubagent(acc, item) }

/** The subagents of the turn on screen or of the latest one: those of the last assistant message (the chip over the composer). */
internal fun lastSubagents(messages: List<dev.sergiomoral.loro.data.ChatMessage>): List<SubagentBadge> =
    messages.lastOrNull { it.role == dev.sergiomoral.loro.data.MessageRole.ASSISTANT }?.subagents.orEmpty()

/** Seconds a subagent worked: until it ended, or until [nowMs] while it runs; 0 when it has no start time. */
internal fun subagentSeconds(sa: SubagentBadge, nowMs: Long): Long {
    val start = isoMillis(sa.startedAt)
    if (start <= 0) return 0
    val end = if (sa.running) nowMs else isoMillis(sa.endedAt).takeIf { it > 0 } ?: nowMs
    return ((end - start) / 1000).coerceAtLeast(0)
}

/** The span of a whole team: from the first start to the last end (or [nowMs] while one runs), in seconds. */
internal fun subagentsSpanSeconds(list: List<SubagentBadge>, nowMs: Long): Long {
    val starts = list.map { isoMillis(it.startedAt) }.filter { it > 0 }
    if (starts.isEmpty()) return 0
    val end = if (list.any { it.running }) nowMs else list.maxOf { isoMillis(it.endedAt) }.takeIf { it > 0 } ?: nowMs
    return ((end - starts.min()) / 1000).coerceAtLeast(0)
}
