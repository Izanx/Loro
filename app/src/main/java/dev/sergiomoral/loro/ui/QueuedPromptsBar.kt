package dev.sergiomoral.loro.ui

import androidx.compose.animation.AnimatedVisibility
import androidx.compose.foundation.verticalScroll
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.layout.heightIn
import androidx.compose.ui.semantics.Role
import androidx.compose.foundation.BorderStroke
import androidx.compose.foundation.clickable
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.automirrored.rounded.ArrowForward
import androidx.compose.material.icons.automirrored.rounded.Send
import androidx.compose.material.icons.rounded.Close
import androidx.compose.material.icons.rounded.Description
import androidx.compose.material.icons.rounded.Edit
import androidx.compose.material.icons.rounded.Pause
import androidx.compose.material.icons.rounded.PlayArrow
import androidx.compose.material3.Icon
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.Surface
import androidx.compose.runtime.Composable
import androidx.compose.runtime.getValue
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.semantics.contentDescription
import androidx.compose.ui.text.style.TextOverflow
import androidx.compose.ui.unit.dp
import dev.sergiomoral.loro.ui.components.LoroButtonStyle
import dev.sergiomoral.loro.ui.components.LoroTextButton
import dev.sergiomoral.loro.ui.i18n.Text
import dev.sergiomoral.loro.ui.i18n.tr
import dev.sergiomoral.loro.ui.theme.GeminiBlue
import dev.sergiomoral.loro.ui.theme.GeminiOutlineVariant
import dev.sergiomoral.loro.ui.theme.GeminiSurfaceLow
import dev.sergiomoral.loro.ui.theme.GeminiText
import dev.sergiomoral.loro.ui.theme.GeminiTextMuted

/** The messages waiting to go out, with their pause, edit, send-now and remove buttons. */
@Composable
internal fun QueuedPromptsBar(
    waiting: List<WaitingMessage>,
    queueHeld: Boolean,
    quotaPaused: Boolean,
    isConnected: Boolean,
    viewModel: MainViewModel,
    ui: MainScreenUi,
) {
    var queueFolded by rememberPersistentBoolean("queue_folded", LocalStartFolded.current.queue)
    AnimatedVisibility(visible = waiting.isNotEmpty()) {
        Surface(
            shape = RoundedCornerShape(18.dp),
            color = GeminiSurfaceLow,
            border = BorderStroke(1.dp, GeminiOutlineVariant),
            modifier = Modifier.fillMaxWidth()
        ) {
            Column(
                modifier = Modifier.padding(horizontal = 12.dp, vertical = 8.dp),
                verticalArrangement = Arrangement.spacedBy(6.dp)
            ) {
                if (queueHeld) {
                    Text(
                        text = if (quotaPaused) {
                            "Out of quota: it resumes by itself when the engine has some again."
                        } else {
                            "Paused. Nothing is sent until you resume it."
                        },
                        style = MaterialTheme.typography.bodySmall,
                        color = GeminiTextMuted
                    )
                    Row(horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                        LoroTextButton(onClick = { viewModel.resumeQueuedPrompts() }) { Text("Follow") }
                        LoroTextButton(
                            onClick = { viewModel.clearQueuedPrompts() },
                            style = LoroButtonStyle.Danger
                        ) { Text("Clear") }
                    }
                }
                Row(
                    modifier = Modifier.fillMaxWidth().heightIn(min = 32.dp).clickable(role = Role.Button) { queueFolded = !queueFolded },
                    verticalAlignment = Alignment.CenterVertically
                ) {
                    Text(
                        text = "${tr("Queued")} (${waiting.size})",
                        style = MaterialTheme.typography.labelSmall,
                        color = GeminiBlue
                    )
                    Icon(
                        foldIcon(!queueFolded),
                        contentDescription = tr(if (queueFolded) "Show the queue" else "Fold the queue"),
                        tint = GeminiBlue, modifier = Modifier.size(18.dp)
                    )
                }
                // ADF-01: a long queue scrolls inside its own box instead of pushing the chat and the composer off the screen.
                // Folded, there is no list at all: an empty one would still add its spacing under the title.
                if (!queueFolded) Column(Modifier.heightIn(max = 220.dp).verticalScroll(rememberScrollState())) {
                waiting.forEach { item ->
                    Row(
                        modifier = Modifier.fillMaxWidth(),
                        verticalAlignment = Alignment.CenterVertically,
                        horizontalArrangement = Arrangement.spacedBy(2.dp)
                    ) {
                        Column(modifier = Modifier.weight(1f)) {
                            androidx.compose.material3.Text(
                                text = item.prompt,
                                style = MaterialTheme.typography.bodySmall,
                                color = if (item.paused) GeminiTextMuted else GeminiText,
                                maxLines = 1,
                                overflow = TextOverflow.Ellipsis,
                            )
                            // N-9: the queue is shared by every conversation; say when a message is another one's.
                            if (!item.inThisChat) {
                                androidx.compose.material3.Text(
                                    text = tr("From another conversation"),
                                    style = MaterialTheme.typography.labelSmall,
                                    color = GeminiBlue,
                                    maxLines = 1,
                                )
                            }
                            if (item.why.isNotEmpty()) {
                                androidx.compose.material3.Text(
                                    text = item.why,
                                    style = MaterialTheme.typography.labelSmall,
                                    color = GeminiTextMuted,
                                    maxLines = 1,
                                    overflow = TextOverflow.Ellipsis,
                                )
                            }
                        }
                        // Four small buttons, the same bare style as the remove one.
                        if (isConnected && item.inThisChat) {
                            QueueButton(Icons.AutoMirrored.Rounded.ArrowForward, "Send now", GeminiBlue) {
                                viewModel.interruptAndSendQueued(item.id)
                            }
                        }
                        QueueButton(Icons.Rounded.Edit, "Edit") { ui.editingQueuedState.value = item }
                        QueueButton(
                            if (item.paused) Icons.Rounded.PlayArrow else Icons.Rounded.Pause,
                            if (item.paused) "Resume" else "Pause",
                        ) { viewModel.toggleQueuedPause(item.id) }
                        QueueButton(Icons.Rounded.Close, "Remove") { viewModel.removeQueuedPrompt(item.id) }
                    }
                }
                }
            }
        }
    }
}
