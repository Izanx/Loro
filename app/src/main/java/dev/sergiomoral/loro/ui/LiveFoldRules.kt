package dev.sergiomoral.loro.ui

import dev.sergiomoral.loro.data.LiveMessage
import dev.sergiomoral.loro.data.LiveParticipant

/* The «Worktree» view's folding and ordering rules (no Compose), the same as the web's foldDefault, recent and newestFirst. */

/** How many items a long list shows before «Show all (N)», and past how many «Closed» starts folded. */
internal const val LIVE_RECENT = 5

/** How a section starts before the owner chooses: open, but «Closed» past 5, the full instruction and «Show all» folded. */
internal fun liveFoldDefault(key: String, count: Int): Boolean = when {
    key.endsWith(":all") -> false
    key == "card-instruction" -> false
    key == "free" -> false  // the free participants start folded
    key == "closed" -> count <= LIVE_RECENT
    else -> true
}

/** The newest [limit] of a long list (its tail, or its head when it goes newest first), or all of it. */
internal fun <T> liveRecent(items: List<T>, all: Boolean, newestFirst: Boolean = false, limit: Int = LIVE_RECENT): List<T> = when {
    all || items.size <= limit -> items
    newestFirst -> items.take(limit)
    else -> items.takeLast(limit)
}

/**
 * C-67: [items] newest first by the time [at] gives, as every list of the «Worktree» view goes (like the graph).
 * The server sends its lists oldest first and its times to the second, so the list is turned round before the
 * (stable) sort: equal times stay newest first.
 */
internal fun <T> liveNewestFirst(items: List<T>, at: (T) -> String?): List<T> =
    items.asReversed().sortedByDescending { isoMillis(at(it)) }

/** C-67: the key of a team line for «Show more»; one with a `seq` can be read whole (`msg:` + seq). */
internal fun liveMessageKey(m: LiveMessage): String = m.seq?.let { "msg:$it" } ?: "note:${m.taskId.orEmpty()}:${m.at.orEmpty()}"

/** Those «Team» lists: the current profile's and retired executors still on a task. The diagram keeps every lane. */
internal fun liveTeamPeople(people: List<LiveParticipant>): List<LiveParticipant> = people.filter { it.listed }
