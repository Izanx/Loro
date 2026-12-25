package dev.sergiomoral.loro.ui

import dev.sergiomoral.loro.data.LoopNotice

/** null: no card (it goes with the turn, or when answered). The words are English keys, shown through the translating `Text`. */
internal fun loopCardMode(notice: LoopNotice?, sent: String?, editing: Boolean, streaming: Boolean): LoopCardMode? = when {
    !streaming || notice == null -> null
    sent != null -> LoopCardMode.Sent
    editing -> LoopCardMode.Editing
    else -> LoopCardMode.Asking
}

internal const val LOOP_TITLE = "Looks like it is repeating itself"

/** «The command `make test` has failed 3 times the same way.»: the translation is a pattern, `{}` are the two values. */
internal fun loopSentence(notice: LoopNotice): String = "The command `${notice.command}` has failed ${notice.count} times the same way."

/** A sentence cut at its backticks: (text, isCode). The marks themselves are dropped; an unclosed one stays as text. */
internal fun splitCode(text: String): List<Pair<String, Boolean>> {
    val parts = text.split('`')
    if (parts.size % 2 == 0) return listOf(text to false)  // an odd number of marks: it is not code, leave it as it came
    return parts.mapIndexedNotNull { index, part -> if (part.isEmpty()) null else part to (index % 2 == 1) }
}

/** What the server's `delivered` means for the owner. */
internal fun loopSentText(delivered: String): String =
    if (delivered == "live") "Sent to the agent" else "The turn was restarted with your note"

/** The notice of an event, or null when it carries no command. */
internal fun loopNoticeOf(command: String?, count: Int?): LoopNotice? =
    command?.takeIf { it.isNotBlank() }?.let { LoopNotice(it, count ?: 0) }

/** What the snapshot of the turn says about the card, given what the message already has: an answered card stays until the turn ends. */
internal fun loopNoticeFromSnapshot(snapshot: LoopNotice?, current: LoopNotice?, sent: String?): LoopNotice? =
    if (snapshot != null) current ?: snapshot else if (sent != null) current else null

internal const val LOOP_MIN_ATTEMPTS = 2
internal const val LOOP_MAX_ATTEMPTS = 10

/** The control of steps of «Failures before telling you»: one more or one less, never outside 2 to 10. */
internal fun loopAttemptsStep(current: Int, delta: Int): Int = (current + delta).coerceIn(LOOP_MIN_ATTEMPTS, LOOP_MAX_ATTEMPTS)

/**
 * One step of a number control: [current] plus [delta] steps of [step], kept in [range]. With [wrap] (the hours of the
 * day) it goes round: one more after 23 is 0.
 */
internal fun automationStep(current: Int, delta: Int, step: Int, range: IntRange, wrap: Boolean = false): Int {
    val next = current + delta * step
    if (!wrap) return next.coerceIn(range.first, range.last)
    val size = range.last - range.first + 1
    return range.first + Math.floorMod(next - range.first, size)
}
