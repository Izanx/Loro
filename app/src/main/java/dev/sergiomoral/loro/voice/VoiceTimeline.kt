package dev.sergiomoral.loro.voice

import android.os.SystemClock
import android.util.Log

/**
 * C-83: where the time goes between the end of what you say and the first word you hear. Marks are taken once per
 * turn and the line is written to logcat (tag `LoroTiming`) when the audio starts. Costs nothing noticeable.
 */
internal object VoiceTimeline {
    private val marks = LinkedHashMap<String, Long>()

    /** The end of the owner's speech: starts a new measure. */
    @Synchronized
    fun begin(name: String) {
        marks.clear()
        marks[name] = SystemClock.elapsedRealtime()
    }

    /** Only the first time in the turn, and only if a measure is running. */
    @Synchronized
    fun mark(name: String) {
        if (marks.isEmpty() || name in marks) return
        marks[name] = SystemClock.elapsedRealtime()
        if (name == AUDIO_START) {
            val start = marks.values.first()
            Log.i(TAG, marks.entries.joinToString(" ") { "${it.key}=+${it.value - start}ms" })
            marks.clear()
        }
    }

    const val AUDIO_START = "audio_start"
    private const val TAG = "LoroTiming"
}
