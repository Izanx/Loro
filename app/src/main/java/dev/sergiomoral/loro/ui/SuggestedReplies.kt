package dev.sergiomoral.loro.ui

import androidx.compose.foundation.horizontalScroll
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.BorderStroke
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.shape.CircleShape
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.Surface
import androidx.compose.runtime.Composable
import androidx.compose.ui.Modifier
import androidx.compose.ui.text.style.TextOverflow
import androidx.compose.ui.unit.dp
import dev.sergiomoral.loro.data.ChatTurnOutcome
import dev.sergiomoral.loro.ui.i18n.Text
import dev.sergiomoral.loro.ui.i18n.tr
import dev.sergiomoral.loro.ui.theme.GeminiOutlineVariant
import dev.sergiomoral.loro.ui.theme.GeminiSurfaceLow
import dev.sergiomoral.loro.ui.theme.GeminiTextMuted

private const val LONG_ANSWER_CHARS = 1500

/** Whether the owner wants the suggested next steps (a setting); the chat list provides it. */
internal val LocalShowSuggestedReplies = androidx.compose.runtime.staticCompositionLocalOf { true }

/** UX-19: what could be asked next after a finished answer (English keys, translated when shown). */
internal fun suggestedReplies(text: String, editedFiles: Int, outcome: ChatTurnOutcome?): List<String> = when {
    text.isBlank() || (outcome != null && outcome != ChatTurnOutcome.DONE) -> emptyList()
    editedFiles > 0 -> listOf("Run the tests", "Review these changes for bugs")
    text.length > LONG_ANSWER_CHARS -> listOf("Summarize it in three lines")
    else -> emptyList()
}

/** The suggestions as chips; a tap puts the words in the box, it does not send them. */
@Composable
internal fun SuggestedReplyChips(replies: List<String>, onPick: (String) -> Unit) {
    Row(Modifier.fillMaxWidth().horizontalScroll(rememberScrollState()), horizontalArrangement = Arrangement.spacedBy(8.dp)) {
        replies.forEach { reply ->
            Surface(
                onClick = { onPick(tr(reply)) },
                shape = CircleShape,
                color = GeminiSurfaceLow,
                border = BorderStroke(1.dp, GeminiOutlineVariant),
            ) {
                Text(
                    reply, Modifier.padding(horizontal = 12.dp, vertical = 6.dp),
                    style = MaterialTheme.typography.labelMedium, color = GeminiTextMuted, maxLines = 1, overflow = TextOverflow.Ellipsis,
                )
            }
        }
    }
}
