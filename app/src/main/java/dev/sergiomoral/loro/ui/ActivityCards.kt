package dev.sergiomoral.loro.ui

import dev.sergiomoral.loro.data.ActivityCost

/**
 * «Activity» cards, the pure part (no Compose), the same rules as the web (`activity-cards.js`): token and quota
 * wording, durations, a short clean title and the grouping of rows, so unit tests can check them on their own.
 */

private const val TITLE_LIMIT = 60
private const val SHOWN_TASKS = 3
private val MARKER = Regex("""^\s*\[[^\]\n]*]\s*""")

/** 15_200_000 → «15.2M», 1_300 → «1.3K»: at most one decimal and never a trailing «.0». */
internal fun activityTokens(n: Long): String {
    val units = listOf(1_000_000_000L to "B", 1_000_000L to "M", 1_000L to "K")
    for ((size, mark) in units) {
        if (n >= size) {
            val tenths = Math.round(n.toDouble() / size * 10).toInt()
            return (if (tenths % 10 == 0) (tenths / 10).toString() else "${tenths / 10}.${tenths % 10}") + mark
        }
    }
    return n.toString()
}

/** «≈42 %»; past 100 it says «>100 %»: a figure above the whole quota means nothing to the owner. */
internal fun activityQuota(percent: Int): String = if (percent > 100) ">100 %" else "≈$percent %"

/** «45 s», «12 min», «2 h 05 min» between two ISO times (`endIso` empty: until `nowMs`); "" when it cannot be known. */
internal fun activityDuration(startIso: String?, endIso: String?, nowMs: Long): String {
    val from = isoMillis(startIso)
    val to = if (endIso.isNullOrBlank()) nowMs else isoMillis(endIso)
    if (from <= 0 || to < from) return ""
    val seconds = Math.round((to - from) / 1000.0)
    val minutes = seconds / 60
    return when {
        seconds < 60 -> "$seconds s"
        minutes < 60 -> "$minutes min"
        else -> "${minutes / 60} h ${(minutes % 60).toString().padStart(2, '0')} min"
    }
}

/** The first clean line of a title: no Loro marks, no «[internal prompt]» brackets, at most 60 characters with «…». */
internal fun activityShortTitle(text: String, fallback: String = ""): String {
    val line = text.lineSequence().map { it.trim().replace(Regex("[*_`#>]+"), "") }.map { line ->
        var rest = line
        while (MARKER.containsMatchIn(rest)) rest = rest.replace(MARKER, "").trim()
        rest
    }.firstOrNull { it.isNotBlank() } ?: fallback
    val clean = line.trim().replace(Regex("\\s+"), " ")
    return if (clean.length <= TITLE_LIMIT) clean else clean.take(TITLE_LIMIT - 1).trimEnd() + "…"
}

/** The first rows of a list and how many stay folded (all of them when [open] or when there are few). */
internal fun <T> splitTasks(rows: List<T>, open: Boolean, limit: Int = SHOWN_TASKS): Pair<List<T>, Int> =
    if (open || rows.size <= limit) rows to 0 else rows.take(limit) to rows.size - limit

/** One row of the token breakdown: who, how many and its bar as a share (4–100) of the biggest. */
internal data class TokenRow(val id: String, val name: String, val tokens: Long, val share: Int, val principal: Boolean)

/** The breakdown of an orchestration's cost as rows: the principal and each executor, the biggest first. */
internal fun activityBreakdown(cost: ActivityCost, principalName: String): List<TokenRow> {
    val rows = buildList {
        if (cost.principalTokens > 0) add(Triple("principal", principalName, cost.principalTokens))
        cost.executors.forEach { add(Triple(it.id.orEmpty(), it.id.orEmpty(), it.tokens)) }
    }.filter { it.third > 0 }
    val top = rows.maxOfOrNull { it.third } ?: return emptyList()
    return rows.sortedByDescending { it.third }.map { (id, name, tokens) ->
        TokenRow(id, name, tokens, maxOf(4, Math.round(tokens * 100.0 / top).toInt()), id == "principal")
    }
}

/** A stable position in a palette for the same name, so an executor keeps its colour everywhere. */
internal fun activityColorIndex(name: String, size: Int): Int = Math.floorMod(name.fold(0) { hash, ch -> hash * 31 + ch.code }, size)
