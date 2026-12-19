package dev.sergiomoral.loro.ui.components

import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.heightIn
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.verticalScroll
import androidx.compose.material3.MaterialTheme
import androidx.compose.runtime.Composable
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.saveable.rememberSaveable
import androidx.compose.runtime.remember
import androidx.compose.runtime.rememberCoroutineScope
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.unit.dp
import dev.sergiomoral.loro.data.ConversationNotes
import dev.sergiomoral.loro.ui.i18n.Text
import dev.sergiomoral.loro.ui.i18n.tr
import dev.sergiomoral.loro.ui.theme.GeminiError
import dev.sergiomoral.loro.ui.theme.GeminiText
import dev.sergiomoral.loro.ui.theme.GeminiTextMuted
import kotlinx.coroutines.launch

/** What the dialog asks of the server (one function per action, so the dialog knows nothing of the network). */
internal class NotesActions(
    val load: suspend () -> Result<ConversationNotes>,
    val save: suspend (notes: String, include: Boolean) -> Result<ConversationNotes>,
    val summarize: suspend (useModel: Boolean) -> Result<ConversationNotes>,
    val regenerateTitle: suspend (useModel: Boolean) -> Result<String>,
)

private const val MAX_NOTES_CHARS = 4000

/** 54: the notes of a conversation (and whether they go with every turn), its summary, and a new title. */
@Composable
internal fun ConversationNotesDialog(actions: NotesActions, onDismiss: () -> Unit) {
    var found by remember { mutableStateOf<ConversationNotes?>(null) }
    var notes by rememberSaveable { mutableStateOf("") }
    var include by rememberSaveable { mutableStateOf(false) }
    var message by remember { mutableStateOf("") }
    var error by remember { mutableStateOf(false) }
    var busy by remember { mutableStateOf(false) }
    val scope = rememberCoroutineScope()
    LaunchedEffect(Unit) {
        actions.load().onSuccess { found = it; notes = it.notes; include = it.includeNotes }
            .onFailure { message = it.message.orEmpty(); error = true }
    }
    fun run(done: String, block: suspend () -> Result<*>) {
        scope.launch {
            busy = true
            block().onSuccess { message = done; error = false }.onFailure { message = it.message.orEmpty(); error = true }
            busy = false
        }
    }
    LoroAlertDialog(
        onDismissRequest = onDismiss,
        title = { Text("Notes and summary") },
        text = {
            Column(Modifier.heightIn(max = cappedHeight(460)).verticalScroll(rememberScrollState()), verticalArrangement = Arrangement.spacedBy(8.dp)) {
                LoroTextField(
                    notes, { notes = it.take(MAX_NOTES_CHARS) }, Modifier.fillMaxWidth(), minLines = 4,
                    label = { Text("Notes of this conversation") },
                    supportingText = { Text("${notes.length}/$MAX_NOTES_CHARS", color = GeminiTextMuted) },
                )
                Row(verticalAlignment = Alignment.CenterVertically, horizontalArrangement = Arrangement.spacedBy(10.dp)) {
                    LoroSwitch(include, { include = it }, label = "Include the notes at the start of every turn")
                    Text("Include the notes at the start of every turn", Modifier.weight(1f), style = MaterialTheme.typography.bodySmall)
                }
                LoroTextButton(enabled = !busy, onClick = {
                    run(tr("Saved")) { actions.save(notes, include).onSuccess { found = it } }
                }) { Text("Save notes") }
                Text("Summary", style = MaterialTheme.typography.labelLarge, color = GeminiText)
                val summary = found?.summary.orEmpty()
                if (summary.isNotBlank()) {
                    Text(summary, style = MaterialTheme.typography.bodySmall, color = GeminiText)
                    if (found?.summarySource == "model") Text("Written by the agent", style = MaterialTheme.typography.labelSmall, color = GeminiTextMuted)
                }
                Row(horizontalArrangement = Arrangement.spacedBy(4.dp)) {
                    LoroTextButton(enabled = !busy, onClick = { run(tr("Saved")) { actions.summarize(false).onSuccess { found = it } } }) { Text("Summarize here (free)") }
                    LoroTextButton(enabled = !busy, onClick = { run(tr("Saved")) { actions.summarize(true).onSuccess { found = it } } }) { Text("Summarize with the agent") }
                }
                Text("Summarizing with the agent uses a small turn.", style = MaterialTheme.typography.labelSmall, color = GeminiTextMuted)
                LoroTextButton(enabled = !busy, onClick = { run(tr("Title updated")) { actions.regenerateTitle(false) } }) { Text("Regenerate title") }
                if (message.isNotBlank()) Text(message, color = if (error) GeminiError else GeminiTextMuted, style = MaterialTheme.typography.labelSmall)
            }
        },
        confirmButton = { LoroTextButton(onClick = onDismiss) { Text("Close") } },
    )
}
