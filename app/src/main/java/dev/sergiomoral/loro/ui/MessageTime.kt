package dev.sergiomoral.loro.ui

import androidx.compose.foundation.background
import androidx.compose.ui.semantics.Role
import androidx.compose.foundation.clickable
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.shape.CircleShape
import androidx.compose.material3.MaterialTheme
import dev.sergiomoral.loro.ui.i18n.Text
import dev.sergiomoral.loro.ui.i18n.tr
import androidx.compose.runtime.Composable
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.setValue
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.clip
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.unit.dp
import dev.sergiomoral.loro.ui.components.GeminiAuroraBackground
import dev.sergiomoral.loro.ui.theme.GeminiTextMuted

// The voice aurora and the times shown on messages and steps.
// Moved out of MainScreen.kt (tarea 19).

/** The background glow, which is the only part of the screen that follows the microphone level. */
@Composable
internal fun AuroraFollowingVoice(intensity: Float, isListening: Boolean, isStreaming: Boolean, level: () -> Float) {
    GeminiAuroraBackground(
        intensity = intensity,
        audioEnergy = if (isListening) level() / 10f else if (isStreaming) 0.35f else 0f,
    )
}

/** The colour a step darker (0 = unchanged, 1 = black). */
internal fun darker(color: Color, amount: Float): Color = androidx.compose.ui.graphics.lerp(color, Color.Black, amount)

/** "45s", "3m 12s" or "1h 5m". */
internal fun formatElapsed(seconds: Long): String {
    val total = seconds.coerceAtLeast(0)
    return when {
        total < 60 -> "${total}s"
        total < 3600 -> "${total / 60}m ${total % 60}s"
        else -> "${total / 3600}h ${total % 3600 / 60}m"
    }
}

/** Clock time a step began, plus how long it took when that is a second or more; null when unknown. */
internal fun stepClock(startedMs: Long, endedMs: Long): String? {
    if (startedMs <= 0) return null
    val clock = java.text.DateFormat.getTimeInstance(java.text.DateFormat.MEDIUM).format(java.util.Date(startedMs))
    val seconds = if (endedMs > startedMs) (endedMs - startedMs) / 1000 else 0
    return if (seconds >= 1) "$clock · ${formatElapsed(seconds)}" else clock
}

/** Whether messages show their time (a setting; the chat list provides it). */
internal val LocalShowMessageTimes = androidx.compose.runtime.staticCompositionLocalOf { true }

/** Short time of a message; a tap shows the full date and time. Nothing when the time is unknown. */
@Composable
internal fun MessageTimeLabel(createdMs: Long, workedSeconds: Int? = null) {
    if (createdMs <= 0) return
    var full by rememberMessageBoolean("time:$createdMs")
    val date = java.util.Date(createdMs)
    val text = if (full) {
        java.text.DateFormat.getDateTimeInstance(java.text.DateFormat.MEDIUM, java.text.DateFormat.MEDIUM).format(date)
    } else {
        java.text.DateFormat.getTimeInstance(java.text.DateFormat.SHORT).format(date) +
            // CAP-17: how long the turn worked, at the foot of its answer.
            (workedSeconds?.takeIf { it >= 5 }?.let { " · ${tr("Worked")} ${formatElapsed(it.toLong())}" } ?: "")
    }
    Text(
        text = text,
        style = MaterialTheme.typography.labelSmall,
        color = GeminiTextMuted,
        maxLines = 1,
        modifier = Modifier
            .clip(CircleShape)
            .clickable(role = Role.Button) { full = !full }
            .padding(horizontal = 6.dp, vertical = 4.dp)
    )
}

/** "The task has finished." plus how long it took ("It took 2m 5s."), when that is known. */
internal fun finishedMessage(base: String, tookLabel: String, seconds: Long?): String =
    if (seconds != null && seconds >= 1) "$base $tookLabel ${formatElapsed(seconds)}." else base
