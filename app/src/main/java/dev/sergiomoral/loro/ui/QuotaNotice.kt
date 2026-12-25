package dev.sergiomoral.loro.ui

import dev.sergiomoral.loro.data.EndedRun
import dev.sergiomoral.loro.ui.i18n.AppLanguage
import dev.sergiomoral.loro.ui.i18n.tr
import java.time.OffsetDateTime
import java.time.ZonedDateTime
import java.time.format.DateTimeFormatter

/** The kind of owner notice an engine out of quota sends (C-59, `quota_notices.py`). */
internal const val QUOTA_NOTICE = "quota"

/**
 * «Claude Code has run out of quota · resets at 19:00» in the app's language (C-59). The reset is said only when the
 * server knew it and it is still ahead; a reset on another day says the day.
 */
internal fun quotaNoticeText(engineName: String, resetAt: String, now: ZonedDateTime = ZonedDateTime.now()): String {
    val reset = runCatching { OffsetDateTime.parse(resetAt).atZoneSameInstant(now.zone) }.getOrNull()
    if (reset == null || !reset.isAfter(now)) return tr("$engineName has run out of quota")
    val time = reset.format(DateTimeFormatter.ofPattern("HH:mm"))
    return when (reset.toLocalDate()) {
        now.toLocalDate() -> tr("$engineName has run out of quota · resets at $time")
        now.toLocalDate().plusDays(1) -> tr("$engineName has run out of quota · resets tomorrow at $time")
        else -> {
            val day = reset.format(DateTimeFormatter.ofPattern("d MMM", AppLanguage.locale))
            tr("$engineName has run out of quota · resets on $day at $time")
        }
    }
}

/**
 * The turn the background monitor watched, if it ended out of quota: the newest ended run of [conversationId] (any,
 * when blank) that ended after [sinceMs]. Null when it finished some other way.
 */
internal fun endedOutOfQuota(runs: List<EndedRun>, conversationId: String, sinceMs: Long): EndedRun? =
    lastEnded(runs, conversationId, sinceMs)?.takeIf { it.errorKind == QUOTA_NOTICE }

/** How the last turn of a conversation ended: «done», «error», «cancelled»… or "" when the server does not say. */
internal fun lastOutcome(runs: List<EndedRun>, conversationId: String, sinceMs: Long): String =
    lastEnded(runs, conversationId, sinceMs)?.outcome.orEmpty()

private fun lastEnded(runs: List<EndedRun>, conversationId: String, sinceMs: Long): EndedRun? = runs.firstOrNull { run ->
    (conversationId.isBlank() || run.conversationId == conversationId) &&
        (runCatching { OffsetDateTime.parse(run.endedAt).toInstant().toEpochMilli() }.getOrDefault(0L) >= sinceMs)
}
