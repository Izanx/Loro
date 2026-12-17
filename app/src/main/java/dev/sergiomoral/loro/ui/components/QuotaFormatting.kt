package dev.sergiomoral.loro.ui.components

import dev.sergiomoral.loro.ui.i18n.tr
import androidx.compose.runtime.Composable
import androidx.compose.ui.graphics.Color
import dev.sergiomoral.loro.data.QuotaItem
import dev.sergiomoral.loro.data.UsageResponse
import dev.sergiomoral.loro.ui.theme.GeminiError
import dev.sergiomoral.loro.ui.theme.GeminiSuccess
import dev.sergiomoral.loro.ui.theme.GeminiWarning
import java.time.Duration
import java.time.Instant
import java.time.OffsetDateTime
import java.time.ZoneId
import java.time.format.DateTimeFormatter
import java.time.format.DateTimeParseException
import java.util.Locale

private val clockFormat = DateTimeFormatter.ofPattern("HH:mm", Locale.forLanguageTag("es-ES"))
private val dayClockFormat = DateTimeFormatter.ofPattern("EEE d, HH:mm", Locale.forLanguageTag("es-ES"))
/** The number that counts for the active model, and the window it comes from (null when no window counts). */
data class CountedQuota(val percent: Int, val window: QuotaItem?)

/**
 * What the server decided counts for the model (`available_percent` and `limiting`): the client only paints it.
 * A server older than those fields gets the lowest window, with no floor, so nothing is invented.
 */
fun countedQuotaOf(usage: UsageResponse): CountedQuota? =
    if (usage.countsOnServer) {
        usage.availablePercent?.let { CountedQuota(it.coerceIn(0, 100), usage.limiting) }
    } else {
        usage.quotas.minByOrNull { it.remainingPercent }
            ?.let { CountedQuota(it.remainingPercent.coerceIn(0, 100), it) }
    }

@Composable
internal fun quotaColor(remainingPercent: Int): Color = when {
    remainingPercent >= 50 -> GeminiSuccess
    remainingPercent >= 20 -> GeminiWarning
    else -> GeminiError
}

/** Short label shared by every engine (agy, Codex, Claude Code), e.g. "Gemini • 5h". */
fun QuotaItem.displayLabel(): String {
    val groupLabel = group.replace(Regex("\\s+models?$", RegexOption.IGNORE_CASE), "")
    val windowLabel = window
        .replace(" Limit Remaining", "")
        .replace("Five Hour", "5h")
        .replace("Weekly", tr("Weekly"))
    return listOf(groupLabel, windowLabel).filter { it.isNotBlank() }.joinToString(" • ")
}

/**
 * When the quota window resets, e.g. "Reinicia en 2h 15m (17:30)".
 * Returns null when the server sent no reset time.
 */
fun QuotaItem.resetLabel(now: Instant = Instant.now()): String? {
    val resetAt = parseInstant(resetAt) ?: return null
    if (resetAt.epochSecond <= 0) return null
    val remaining = Duration.between(now, resetAt)
    if (remaining.isNegative || remaining.isZero) return tr("Already reset")
    val local = resetAt.atZone(ZoneId.systemDefault())
    val minutes = remaining.toMinutes().coerceAtLeast(1)
    val hours = minutes / 60
    return when {
        minutes < 60 -> "Resets in ${minutes}m (${clockFormat.format(local)})"
        hours < 24 -> "Resets in ${hours}h ${minutes % 60}m (${clockFormat.format(local)})"
        else -> "Resets in ${hours / 24}d ${hours % 24}h (${dayClockFormat.format(local)})"
    }
}

private fun parseInstant(value: String): Instant? {
    if (value.isBlank()) return null
    return try {
        OffsetDateTime.parse(value).toInstant()
    } catch (_: DateTimeParseException) {
        try {
            Instant.parse(value)
        } catch (_: DateTimeParseException) {
            null
        }
    }
}
