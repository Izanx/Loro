package dev.sergiomoral.loro.ui.components

import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.padding
import androidx.compose.material3.MaterialTheme
import androidx.compose.runtime.Composable
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.rememberCoroutineScope
import androidx.compose.runtime.setValue
import androidx.compose.ui.Modifier
import androidx.compose.ui.unit.dp
import dev.sergiomoral.loro.network.LoroApiClient
import dev.sergiomoral.loro.ui.i18n.Text
import kotlinx.coroutines.CancellationException
import kotlinx.coroutines.launch

/** The diff with «stage», «unstage» or «discard» on each block when `workspace` is given. */
@Composable
internal fun GitHunkDiff(
    diff: String,
    workspace: LoroApiClient.Workspace?,
    path: String,
    scope: String,
    onChanged: () -> Unit,
    onSendReview: ((String) -> Unit)?,
    wrap: Boolean = false,
) {
    val coroutines = rememberCoroutineScope()
    var error by remember(path, scope) { mutableStateOf("") }
    var discarding by remember(diff) { mutableStateOf<String?>(null) }
    var busy by remember(diff) { mutableStateOf(false) }

    fun act(action: String, hunk: String) {
        val target = workspace ?: return
        if (busy) return
        busy = true
        coroutines.launch {
            try {
                error = ""
                target.hunk(path, hunk, action)
                onChanged()
            } catch (e: CancellationException) {
                throw e
            } catch (e: Exception) {
                error = e.message.orEmpty()
            } finally {
                busy = false
            }
        }
    }

    Column {
        if (error.isNotBlank()) Text(error, color = MaterialTheme.colorScheme.error)
        UnifiedDiffView(
            diff, Modifier.padding(bottom = 8.dp), onSendReview = onSendReview, wrap = wrap,
            hunkActions = when {
                workspace == null -> emptyList()
                scope == "index" -> listOf("unstage" to "Unstage")
                else -> listOf("stage" to "Stage", "discard" to "Discard")
            },
            onHunk = { action, hunk -> if (action == "discard") discarding = hunk else act(action, hunk) },
        )
    }
    discarding?.let { hunk ->
        ConfirmGitDialog(
            "Discard this block?", "These lines go back to how they were. It cannot be undone.", "Discard",
            onDismiss = { discarding = null },
        ) { discarding = null; act("discard", hunk) }
    }
}

/** A question before a Git action that loses something. */
@Composable
internal fun ConfirmGitDialog(title: String, text: String, confirm: String, onDismiss: () -> Unit, onConfirm: () -> Unit) {
    LoroAlertDialog(
        onDismissRequest = onDismiss,
        title = { Text(title) },
        text = { Text(text) },
        confirmButton = { LoroTextButton(style = LoroButtonStyle.Danger, onClick = onConfirm) { Text(confirm) } },
        dismissButton = { LoroTextButton(onClick = onDismiss) { Text("Cancel") } },
    )
}
