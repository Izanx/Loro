package dev.sergiomoral.loro.ui

import dev.sergiomoral.loro.data.AgentStep

/** SUB-1: one entry of the list of steps of a turn: a step on its own, or tools that ran at the same time. */
internal sealed interface StepEntry {
    data class Single(val step: AgentStep) : StepEntry

    /** Two or more tool steps whose running times overlap; [startMs] to [endMs] is the span of them all. */
    data class Parallel(val steps: List<AgentStep>, val startMs: Long, val endMs: Long) : StepEntry
}

/** A step can be placed in time only if it has a start and an end that is not before it. */
private fun AgentStep.timed(): Boolean = kind == "tool" && startedMs > 0 && endedMs >= startedMs

/**
 * Groups the tool steps that really ran at the same time as [StepEntry.Parallel]: a step joins the group only if it
 * started before every step already in it had ended, so all of them overlap each other. A single long step (a
 * background command, a subagent) therefore cannot chain dozens of sequential tools into «70 in parallel».
 * A step without an end time, a thought or an event is never grouped and breaks the group, so what comes back
 * keeps the order of [steps] and nothing is lost or moved.
 */
internal fun groupParallelSteps(steps: List<AgentStep>): List<StepEntry> {
    val entries = mutableListOf<StepEntry>()
    var run = mutableListOf<AgentStep>()
    var firstEnd = 0L  // the earliest end in the group: a new step must start before it to overlap them all
    var lastEnd = 0L
    fun flush() {
        when {
            run.size > 1 -> entries += StepEntry.Parallel(run.toList(), run.minOf { it.startedMs }, lastEnd)
            run.size == 1 -> entries += StepEntry.Single(run[0])
        }
        run = mutableListOf()
    }
    for (step in steps) {
        if (!step.timed()) {
            flush()
            entries += StepEntry.Single(step)
        } else {
            if (run.isNotEmpty() && step.startedMs >= firstEnd) flush()
            firstEnd = if (run.isEmpty()) step.endedMs else minOf(firstEnd, step.endedMs)
            lastEnd = if (run.isEmpty()) step.endedMs else maxOf(lastEnd, step.endedMs)
            run += step
        }
    }
    flush()
    return entries
}
