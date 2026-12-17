package dev.sergiomoral.loro.ui

import dev.sergiomoral.loro.data.LiveTask
import dev.sergiomoral.loro.data.OrchestrationLiveView

/** Task states that no longer move: their line goes back to the principal. */
internal val LIVE_CLOSED_STATES = setOf("done", "done_with_problems", "failed", "stopped")

/**
 * One lane line that passes through a row of the graph, and whether its task still waits in the queue (dashed).
 * [lane] is its executor's lane (the colour); [col] the column it is drawn in (C-95: tasks of one executor open at
 * the same time each have their own column).
 */
internal data class LiveLaneLine(val taskId: String, val lane: Int, val queued: Boolean, val col: Int = lane)

/** One row of the graph (CAP-26), newest first (C-63). */
internal data class LiveGraphRow(
    val kind: Kind,
    /** The task that leaves (FORK), comes back (MERGE) or still works (NOW). */
    val task: LiveTask?,
    /** Its executor's lane: the colour. */
    val lane: Int,
    /** The lines of other tasks still open that cross this row. */
    val through: List<LiveLaneLine>,
    /** NOW: its task on its column (C-63: one NOW row per task still open). */
    val open: List<Pair<LiveTask, Int>> = emptyList(),
    /** C-95: the column its task is drawn in (its executor's lane, or an extra column when it overlaps a sibling). */
    val col: Int = lane,
) {
    enum class Kind { FORK, MERGE, NOW }
}

/** C-95: how many extra columns, beyond the participants', the graph may add for tasks of one executor open together. */
internal const val LIVE_MAX_EXTRA_COLS = 6

private fun LiveTask.closedAt(): String? = endedAt?.takeIf { it.isNotBlank() } ?: startedAt?.takeIf { it.isNotBlank() } ?: createdAt

/**
 * The rows of the map, newest first like `git log` (C-63): a FORK when a task leaves the principal, a MERGE when its
 * report comes back, and one NOW row per task still open (each opens its card). Each row says which other lines
 * cross it. Events at the same time keep forks first.
 *
 * C-95: a task is drawn in its executor's own column when no open task uses it; otherwise in the first free extra
 * column from [base] on. Extra columns are shared by ALL executors (interval assignment): one frees when the task
 * using it closes, and the next task that needs one reuses the first free (the colour stays its own executor's).
 * At most [LIVE_MAX_EXTRA_COLS] extra columns; the last is shared only when more tasks are open at once.
 */
internal fun liveGraphRows(tasks: List<LiveTask>, base: Int? = null, laneOf: (String) -> Int): List<LiveGraphRow> {
    data class Event(val merge: Boolean, val task: LiveTask, val lane: Int, val at: Long)
    val events = tasks.flatMap { task ->
        val lane = laneOf(task.executorId)
        listOfNotNull(
            Event(false, task, lane, isoMillis(task.createdAt)),
            // A task closed without an end time (stopped, or never launched) closes at its last known time.
            if (task.state in LIVE_CLOSED_STATES) Event(true, task, lane, isoMillis(task.closedAt())) else null,
        )
    }.sortedWith(compareBy<Event> { it.at }.thenBy { if (it.merge) 1 else 0 })
    val firstExtra = base ?: ((tasks.maxOfOrNull { laneOf(it.executorId) } ?: 0) + 1)
    val colOf = HashMap<String, Int>()                // task id -> its column
    val open = LinkedHashMap<String, Triple<Int, Int, Boolean>>()  // task id -> lane, column and queued, while its line runs
    val rows = events.map { ev ->
        if (ev.merge) open.remove(ev.task.id)
        val through = open.map { (id, v) -> LiveLaneLine(id, v.first, v.third, v.second) }
        if (!ev.merge) {
            val used = open.values.map { it.second }.toSet()
            val col = if (ev.lane !in used) ev.lane else {
                (firstExtra until firstExtra + LIVE_MAX_EXTRA_COLS).firstOrNull { it !in used } ?: (firstExtra + LIVE_MAX_EXTRA_COLS - 1)
            }
            colOf[ev.task.id] = col
            open[ev.task.id] = Triple(ev.lane, col, ev.task.state == "queued")
        }
        LiveGraphRow(if (ev.merge) LiveGraphRow.Kind.MERGE else LiveGraphRow.Kind.FORK, ev.task, ev.lane, through, col = colOf[ev.task.id] ?: ev.lane)
    }
    // The rows are flipped below, so a later NOW row sits higher: only the lines of the tasks above cross this one.
    val still = tasks.filter { it.id in open && it.state !in LIVE_CLOSED_STATES }
    val now = still.mapIndexed { index, task ->
        val lane = laneOf(task.executorId)
        val col = colOf[task.id] ?: lane
        LiveGraphRow(LiveGraphRow.Kind.NOW, task, lane,
            still.drop(index + 1).map { other -> LiveLaneLine(other.id, laneOf(other.executorId), other.state == "queued", colOf[other.id] ?: laneOf(other.executorId)) },
            listOf(task to col), col)
    }
    return (rows + now).asReversed()
}

/** The first column after the participants' lanes (where the extra columns of C-95 start). */
private fun liveBaseColumns(view: OrchestrationLiveView): Int =
    maxOf(1, view.participants.size, (view.participants.maxOfOrNull { it.lane } ?: 0) + 1)

/** The graph of a whole view, with the lanes of its participants (an unknown executor goes on the principal's). */
internal fun liveGraphRows(view: OrchestrationLiveView): List<LiveGraphRow> {
    val lanes = view.participants.associate { it.id to it.lane }
    return liveGraphRows(view.tasks, liveBaseColumns(view)) { lanes[it] ?: 0 }
}

/** How many columns the graph needs: the participants' lanes plus the extra ones of tasks open together (C-95). */
internal fun liveLaneCount(view: OrchestrationLiveView): Int =
    maxOf(liveBaseColumns(view), (liveGraphRows(view).maxOfOrNull { row -> maxOf(row.col, row.through.maxOfOrNull { it.col } ?: 0) } ?: 0) + 1)
