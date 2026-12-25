package dev.sergiomoral.loro.ui.components

import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.heightIn
import androidx.compose.foundation.layout.padding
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
import androidx.compose.ui.text.style.TextOverflow
import androidx.compose.ui.unit.dp
import dev.sergiomoral.loro.data.CheckpointList
import dev.sergiomoral.loro.network.LoroApiClient
import dev.sergiomoral.loro.ui.i18n.Text
import dev.sergiomoral.loro.ui.i18n.tr
import dev.sergiomoral.loro.ui.theme.GeminiError
import dev.sergiomoral.loro.ui.theme.GeminiText
import dev.sergiomoral.loro.ui.theme.GeminiTextMuted
import dev.sergiomoral.loro.util.catchingNonCancellation
import kotlinx.coroutines.launch

/** 52: the turns that changed the project, each with «Back to before this turn» (what is there now stays as one more turn). */
@Composable
internal fun CheckpointsDialog(workspace: LoroApiClient.Workspace, conversationId: String, onDismiss: () -> Unit) {
    var found by remember { mutableStateOf<CheckpointList?>(null) }
    var message by rememberSaveable { mutableStateOf("") }
    var pending by remember { mutableStateOf<Int?>(null) }
    val scope = rememberCoroutineScope()
    suspend fun load() {
        catchingNonCancellation { workspace.checkpoints(conversationId) }
            .onSuccess { found = it }.onFailure { message = it.message.orEmpty() }
    }
    LaunchedEffect(conversationId) { load() }
    val askWhy = dev.sergiomoral.loro.ui.LocalAskWhy.current
    var whyFor by remember { mutableStateOf<Int?>(null) }
    fun restore(index: Int, reason: String) {
        scope.launch {
            catchingNonCancellation { workspace.restoreCheckpoint(conversationId, index, reason) }
                .onSuccess { message = "" }.onFailure { message = it.message.orEmpty() }
            load()
        }
    }
    whyFor?.let { index ->
        // Closing «Why?» goes back anyway, without a reason: the owner already confirmed it.
        dev.sergiomoral.loro.ui.WhyDialog("Why go back?", "Go back", onDismiss = { whyFor = null; restore(index, "") }) { reason ->
            whyFor = null
            restore(index, reason)
        }
    }
    LoroAlertDialog(
        onDismissRequest = onDismiss,
        title = { Text("Checkpoints") },
        text = {
            Column(Modifier.heightIn(max = cappedHeight(420)).verticalScroll(rememberScrollState()), verticalArrangement = Arrangement.spacedBy(8.dp)) {
                Text(
                    "Going back changes the files of the project to how they were before that turn, and also undoes the turns after it. What is there now is kept as one more turn, so you can undo this too.",
                    style = MaterialTheme.typography.bodySmall, color = GeminiTextMuted,
                )
                val list = found?.checkpoints
                if (list != null && list.isEmpty()) Text("No turn of this conversation has changed the project yet.", color = GeminiTextMuted)
                list?.forEachIndexed { position, item ->
                    Row(Modifier.fillMaxWidth(), verticalAlignment = Alignment.CenterVertically) {
                        Column(Modifier.weight(1f)) {
                            val time = if (item.at > 0) java.text.DateFormat.getDateTimeInstance(java.text.DateFormat.SHORT, java.text.DateFormat.SHORT)
                                .format(java.util.Date(item.at * 1000)) else tr("Earlier")
                            Text(time + if (position == 0) " · ${tr("last")}" else "", color = GeminiText, style = MaterialTheme.typography.labelLarge)
                            Text(
                                item.files.joinToString(", ") { it.path.substringAfterLast('/') } +
                                    if (item.count > item.files.size) " +${item.count - item.files.size}" else "",
                                color = GeminiTextMuted, style = MaterialTheme.typography.labelSmall, maxLines = 1, overflow = TextOverflow.Ellipsis,
                            )
                        }
                        LoroTextButton(enabled = found?.turnRunning != true, onClick = { pending = item.index }) { Text("Go back") }
                    }
                }
                if (found?.turnRunning == true) Text("A turn is working now: going back waits for it.", color = GeminiTextMuted, style = MaterialTheme.typography.labelSmall)
                if (message.isNotBlank()) Text(message, color = GeminiError, style = MaterialTheme.typography.labelSmall, modifier = Modifier.padding(top = 4.dp))
            }
        },
        confirmButton = { LoroTextButton(onClick = onDismiss) { Text("Close") } },
    )
    pending?.let { index ->
        LoroAlertDialog(
            onDismissRequest = { pending = null },
            title = { Text("Go back to before this turn?") },
            text = { Text("The files of the project change on disk. Later turns are undone too, and the current state stays in the list.") },
            confirmButton = {
                LoroTextButton(style = LoroButtonStyle.Danger, onClick = {
                    pending = null
                    if (askWhy()) whyFor = index else restore(index, "")  // «Why?» first when learning from corrections is on
                }) { Text("Go back") }
            },
            dismissButton = { LoroTextButton(onClick = { pending = null }) { Text("Cancel") } },
        )
    }
}
