package dev.sergiomoral.loro.ui.components

import androidx.compose.foundation.BorderStroke
import androidx.compose.ui.semantics.Role
import androidx.compose.foundation.clickable
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.ExperimentalLayoutApi
import androidx.compose.foundation.layout.FlowRow
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.shape.CircleShape
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.automirrored.rounded.Reply
import androidx.compose.material3.Icon
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.Surface
import androidx.compose.runtime.Composable
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.saveable.rememberSaveable
import androidx.compose.runtime.setValue
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.clip
import androidx.compose.ui.unit.dp
import dev.sergiomoral.loro.data.LiveDecision
import dev.sergiomoral.loro.data.LiveOwnerQuestion
import dev.sergiomoral.loro.data.OrchestrationLiveView
import dev.sergiomoral.loro.ui.i18n.Text
import dev.sergiomoral.loro.ui.i18n.tr
import dev.sergiomoral.loro.ui.liveStamp
import dev.sergiomoral.loro.ui.liveDecisionState
import dev.sergiomoral.loro.ui.theme.GeminiBlue
import dev.sergiomoral.loro.ui.theme.GeminiOutlineVariant
import dev.sergiomoral.loro.ui.theme.GeminiSurfaceLow
import dev.sergiomoral.loro.ui.theme.GeminiText
import dev.sergiomoral.loro.ui.theme.GeminiTextMuted
import androidx.compose.material3.Text as RawText

/*
 * CAP-13: what the team asks the owner and the decisions it took without an answer, in the «Live view» and in
 * «Waiting for you». Texts the agents wrote are shown with the raw Text, so they are never translated.
 */

/**
 * The owner answers a question of the team: one of its options at once, or their own words. [onSend] gets the
 * answer; the dialog closes either way.
 */
@OptIn(ExperimentalLayoutApi::class)
@Composable
internal fun TeamAnswerDialog(question: String, options: List<String>, onSend: (String) -> Unit, onDismiss: () -> Unit) {
    var own by rememberSaveable(question) { mutableStateOf("") }
    LoroAlertDialog(
        onDismissRequest = onDismiss,
        title = { Text("The team asks you") },
        text = {
            Column(verticalArrangement = Arrangement.spacedBy(10.dp)) {
                RawText(question, style = MaterialTheme.typography.bodyMedium, color = GeminiText)
                if (options.isNotEmpty()) {
                    FlowRow(horizontalArrangement = Arrangement.spacedBy(8.dp), verticalArrangement = Arrangement.spacedBy(8.dp)) {
                        options.forEach { option ->
                            LoroTextButton(onClick = { onSend(option); onDismiss() }, style = LoroButtonStyle.Tonal) { RawText(option) }
                        }
                    }
                }
                LoroTextField(value = own, onValueChange = { own = it }, modifier = Modifier.fillMaxWidth(),
                    placeholder = { Text("Your answer") }, maxLines = 4)
            }
        },
        confirmButton = {
            LoroTextButton(onClick = { onSend(own.trim()); onDismiss() }, style = LoroButtonStyle.Primary, enabled = own.isNotBlank()) {
                Text("Send")
            }
        },
        dismissButton = { LoroTextButton(onClick = onDismiss) { Text("Cancel") } },
    )
}

/** A card waiting for the owner, with «Reply». */
@Composable
internal fun LiveOwnerQuestionItem(q: LiveOwnerQuestion, onAnswer: (LiveOwnerQuestion) -> Unit) {
    TeamBox {
        MarkdownText(q.question, compact = true)  // C-67
        if (q.options.isNotEmpty()) RawText(q.options.joinToString(" / "), style = MaterialTheme.typography.bodySmall, color = GeminiTextMuted)
        val meta = listOfNotNull(q.executorId.ifBlank { null }, liveStamp(q.at).ifBlank { null },
            if (q.stopped) tr("That part stopped until you answer") else null).joinToString(" · ")
        if (meta.isNotBlank()) RawText(meta, style = MaterialTheme.typography.labelSmall, color = GeminiTextMuted)
        LoroTextButton(onClick = { onAnswer(q) }, style = LoroButtonStyle.Primary, autoIcon = false) {
            Icon(Icons.AutoMirrored.Rounded.Reply, contentDescription = null, modifier = Modifier.size(16.dp))
            Text("Reply", Modifier.padding(start = 6.dp))
        }
    }
}

/** A decision taken without an answer: the question, what was chosen, the files, and whether it was reviewed. */
@OptIn(ExperimentalLayoutApi::class)
@Composable
internal fun LiveDecisionItem(d: LiveDecision, data: OrchestrationLiveView, onTask: (String) -> Unit) {
    val taskId = d.taskId?.takeIf { id -> data.tasks.any { it.id == id } }
    TeamBox {
        if (d.question.isNotBlank()) MarkdownText(d.question, compact = true)  // C-67
        RawText(tr("Chosen:") + " " + d.chosen.ifBlank { tr("(not stated)") }, style = MaterialTheme.typography.bodySmall, color = GeminiText)
        if (d.files.isNotEmpty()) RawText(d.files.joinToString(", "), style = MaterialTheme.typography.labelSmall, color = GeminiTextMuted)
        d.note?.takeIf { it.isNotBlank() }?.let {
            RawText(tr("Review:") + " " + it, style = MaterialTheme.typography.labelSmall, color = GeminiTextMuted)
        }
        FlowRow(horizontalArrangement = Arrangement.spacedBy(8.dp), verticalArrangement = Arrangement.spacedBy(4.dp)) {
            val state = liveDecisionState(d.status)
            Text(state.words, style = MaterialTheme.typography.labelMedium, color = liveToneColor(state.tone))
            RawText(listOf(d.executorId, liveStamp(d.at)).filter { it.isNotBlank() }.joinToString(" · "),
                style = MaterialTheme.typography.labelSmall, color = GeminiTextMuted)
            if (taskId != null) {
                Text("View task", Modifier.clip(CircleShape).clickable(role = Role.Button) { onTask(taskId) }.padding(horizontal = 6.dp, vertical = 2.dp),
                    style = MaterialTheme.typography.labelMedium, color = GeminiBlue)
            }
        }
    }
}

@Composable
private fun TeamBox(content: @Composable () -> Unit) {
    Surface(shape = RoundedCornerShape(12.dp), color = GeminiSurfaceLow, border = BorderStroke(1.dp, GeminiOutlineVariant)) {
        Column(Modifier.fillMaxWidth().padding(horizontal = 10.dp, vertical = 8.dp), verticalArrangement = Arrangement.spacedBy(4.dp)) {
            content()
        }
    }
}
