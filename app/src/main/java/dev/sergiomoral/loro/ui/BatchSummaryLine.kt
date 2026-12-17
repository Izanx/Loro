package dev.sergiomoral.loro.ui

import dev.sergiomoral.loro.data.BatchSummary
import dev.sergiomoral.loro.ui.i18n.AppLanguage
import dev.sergiomoral.loro.ui.i18n.tr
import kotlin.math.roundToLong

private const val THOUSAND = 1_000L
private const val MILLION = 1_000_000L
private const val MINUTE = 60L

/** C-51: «Batch 3 · 12 min · 84k tokens · 5 tasks (4 alone, 1 by hand) · 1 retry · parallel ×1.8», the same as the web. */
fun batchLine(batch: BatchSummary): String = listOfNotNull(
    tr("Batch ${batch.index}"),
    batchDuration(batch.seconds),
    "${batchTokens(batch.tokens)} tokens",
    batchTasksText(batch),
    batchRetriesText(batch),
    batchParallelText(batch),
).joinToString(" · ")

private fun plural(count: Int, one: String, many: String) = tr(if (count == 1) one else many.replace("{}", count.toString()))

/** «5 tasks (4 alone, 1 by hand)». */
internal fun batchTasksText(batch: BatchSummary): String {
    val outcomes = batchOutcomesText(batch)
    return plural(batch.delegations, "1 task", "{} tasks") + if (outcomes.isNotEmpty()) " ($outcomes)" else ""
}

/** «4 alone, 1 by hand»: what became of the tasks, empty when there is none. */
internal fun batchOutcomesText(batch: BatchSummary): String = listOfNotNull(
    batch.appliedAuto.takeIf { it > 0 }?.let { plural(it, "1 alone", "{} alone") },
    batch.appliedByHand.takeIf { it > 0 }?.let { tr("$it by hand") },
    batch.failed.takeIf { it > 0 }?.let { plural(it, "1 with errors", "{} with errors") },
    batch.notLaunched.takeIf { it > 0 }?.let { tr("$it not launched") },
    batch.running.takeIf { it > 0 }?.let { tr("$it still working") },
).joinToString(", ")

internal fun batchRetriesText(batch: BatchSummary): String? =
    batch.retries.takeIf { it > 0 }?.let { plural(it, "1 retry", "{} retries") }

internal fun batchParallelText(batch: BatchSummary): String =
    tr("parallel ×" + String.format(AppLanguage.locale, "%.1f", batch.parallelism))

internal fun batchDuration(seconds: Long): String {
    val s = seconds.coerceAtLeast(0)
    if (s < MINUTE) return "$s s"
    val minutes = (s.toDouble() / MINUTE).roundToLong()
    return if (minutes < MINUTE) "$minutes min" else "${minutes / MINUTE} h ${minutes % MINUTE} min"
}

internal fun batchTokens(tokens: Long): String = when {
    tokens < THOUSAND -> tokens.toString()
    tokens < MILLION -> "${(tokens.toDouble() / THOUSAND).roundToLong()}k"
    else -> String.format(AppLanguage.locale, "%.1fM", tokens.toDouble() / MILLION)
}
