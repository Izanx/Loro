package dev.sergiomoral.loro.voice

/** Time allowed to start talking before giving up, even with a short silence setting. */
internal const val START_GRACE_MS = 8_000L

/** C-84: a sentence that stops on a connector or a filler is not finished: wait this much longer. */
private const val UNFINISHED_EXTRA_MS = 1_500L

private val unfinishedEndings = setOf(
    "y", "e", "o", "u", "pero", "que", "porque", "pues", "como", "si", "de", "del", "en", "con", "para", "por",
    "a", "la", "el", "un", "una", "los", "las", "eh", "em", "mm", "este", "entonces", "and", "or", "but", "so",
    "the", "to", "of", "uh", "um",
)

internal fun unfinishedExtraMs(text: String): Long {
    val last = text.trim().trimEnd('…', '.', ',').substringAfterLast(' ').lowercase()
    val open = !text.trim().endsWith(".") && !text.trim().endsWith("?") && !text.trim().endsWith("!")
    return if (open && last in unfinishedEndings) UNFINISHED_EXTRA_MS else 0L
}

/** How long loud sound alone can keep a dictation open after the last recognized text. */
private const val NOISE_GRACE_MS = 6_000L

/**
 * Text and silence bookkeeping of one dictation, which spans several recognizer passes.
 * Pure (the clock is passed in) so it can be tested without a microphone.
 */
class DictationSession(private val silenceLimitMs: Long, startedAtMs: Long) {
    private val segments = mutableListOf<String>()
    private var partial = ""
    private var lastTextMs = startedAtMs
    private var lastActivityMs = startedAtMs
    private var heardSpeech = false

    val text: String get() = (segments + partial).filter { it.isNotBlank() }.joinToString(" ").trim()

    fun onSpeechStart(nowMs: Long) {
        heardSpeech = true
        lastTextMs = nowMs
        lastActivityMs = nowMs
    }

    /** Loudness only extends a dictation for a while: constant noise (a car) must not hold it open. */
    fun onLoudSound(nowMs: Long) {
        if (heardSpeech && nowMs - lastTextMs < NOISE_GRACE_MS) lastActivityMs = nowMs
    }

    /** Returns true when the visible text changed. */
    fun onPartial(value: String, nowMs: Long): Boolean {
        if (value.isBlank() || value == partial) return false
        partial = value
        markText(nowMs)
        return true
    }

    fun onResult(value: String, nowMs: Long) {
        if (value.isBlank()) {
            commitPartial()
            return
        }
        segments.add(value)
        partial = ""
        markText(nowMs)
    }

    /** Keep what was heard before restarting the recognizer, so the next pass cannot overwrite it. */
    fun commitPartial() {
        if (partial.isNotBlank()) segments.add(partial)
        partial = ""
    }

    fun isSilent(nowMs: Long): Boolean {
        val limit = if (heardSpeech) silenceLimitMs + unfinishedExtraMs(text) else maxOf(silenceLimitMs, START_GRACE_MS)
        return nowMs - lastActivityMs >= limit
    }

    private fun markText(nowMs: Long) {
        heardSpeech = true
        lastTextMs = nowMs
        lastActivityMs = nowMs
    }
}
