package dev.sergiomoral.loro.ui

import androidx.compose.foundation.clickable
import androidx.compose.ui.semantics.Role
import androidx.compose.foundation.horizontalScroll
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.shape.CircleShape
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.automirrored.rounded.CallSplit
import androidx.compose.material.icons.automirrored.rounded.VolumeUp
import androidx.compose.material.icons.rounded.Add
import androidx.compose.material.icons.rounded.BookmarkAdd
import androidx.compose.material.icons.rounded.BugReport
import androidx.compose.material.icons.rounded.ContentCopy
import androidx.compose.material.icons.rounded.DataUsage
import androidx.compose.material.icons.rounded.Description
import androidx.compose.material.icons.rounded.FormatQuote
import androidx.compose.material.icons.rounded.Refresh
import androidx.compose.material.icons.rounded.ThumbDown
import androidx.compose.material.icons.rounded.ThumbUp
import androidx.compose.material.icons.rounded.Tune
import androidx.compose.material.icons.rounded.Warning
import androidx.compose.material3.Icon
import androidx.compose.material3.MaterialTheme
import androidx.compose.runtime.Composable
import androidx.compose.runtime.getValue
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.clip
import androidx.compose.ui.semantics.contentDescription
import androidx.compose.ui.semantics.semantics
import androidx.compose.ui.semantics.stateDescription
import androidx.compose.ui.text.AnnotatedString
import androidx.compose.ui.unit.dp
import dev.sergiomoral.loro.data.ChatMessage
import dev.sergiomoral.loro.data.ContextGauge
import dev.sergiomoral.loro.ui.i18n.Text
import dev.sergiomoral.loro.ui.i18n.tr
import dev.sergiomoral.loro.ui.theme.GeminiBlue
import dev.sergiomoral.loro.ui.theme.GeminiTextMuted
import dev.sergiomoral.loro.ui.theme.GeminiWarning
import dev.sergiomoral.loro.voice.withoutInternalBlocks

/** The row under a finished assistant message: time, listen, copy, regenerate, more and the tokens used. */
@Composable
internal fun AssistantActionsRow(
    msg: ChatMessage,
    showTokens: Boolean,
    hasModels: Boolean,
    contextGauge: ContextGauge?,
    canCompact: Boolean,
    onCompact: () -> Unit,
    onRelay: () -> Unit,
    onListen: () -> Unit,
    onRegenerate: () -> Unit,
    onQuote: (String) -> Unit,
    onSaveMemory: (String) -> Unit,
    onBranch: () -> Unit,
    onRate: ((Boolean) -> Unit)?,
    onRetryWithModel: (String) -> Unit,
    onCrossReview: (() -> Unit)? = null,
) {
val clipboard = loroClipboard()
    val tokensShown = showTokens && msg.tokensUsed != null && msg.tokensUsed > 0
    // Two lines: the buttons and the tokens, and under them the time and how long it worked, so no button is pushed out of view.
    Column(Modifier.fillMaxWidth()) {
    Row(
        modifier = Modifier.fillMaxWidth(),
        verticalAlignment = Alignment.CenterVertically,
        horizontalArrangement = Arrangement.spacedBy(6.dp)
    ) {
        Row(
            modifier = Modifier
                .weight(1f)
                .horizontalScroll(rememberScrollState()),
            verticalAlignment = Alignment.CenterVertically,
            horizontalArrangement = Arrangement.spacedBy(2.dp)
        ) {
            // Every message action is a round icon bubble, like the rest of the app.
            // Three actions in view; the rest are in the menu so the row always fits.
            MessageActionBubble(Icons.AutoMirrored.Rounded.VolumeUp, "Listen") { onListen() }
            MessageActionBubble(Icons.Rounded.ContentCopy, "Copy") { clipboard.setText(AnnotatedString(withoutInternalBlocks(msg.text))) }
            MessageActionBubble(Icons.Rounded.Refresh, "Regenerate", onClick = onRegenerate)
            MessageMoreMenu(
                listOf(
                    MessageMenuEntry("Quote", Icons.Rounded.FormatQuote) { onQuote(msg.text) },
                    MessageMenuEntry("Save as memory", Icons.Rounded.BookmarkAdd) { onSaveMemory(msg.text) },
                    MessageMenuEntry("Branch from here", Icons.AutoMirrored.Rounded.CallSplit, onClick = onBranch),
                ) + listOfNotNull(
                    // Orchestrator only: the user's verdict on the final answer (§16).
                    onRate?.let { rate -> MessageMenuEntry("Good result", Icons.Rounded.ThumbUp) { rate(true) } },
                    onRate?.let { rate -> MessageMenuEntry("Bad result", Icons.Rounded.ThumbDown) { rate(false) } },
                    if (hasModels) MessageMenuEntry("Retry with another model", Icons.Rounded.Tune) { onRetryWithModel("") } else null,
                    // A plain chat's last answer: another engine tries to break its change (read only, in a copy).
                    onCrossReview?.let { ask -> MessageMenuEntry("Ask another engine to try to break it", Icons.Rounded.BugReport, onClick = ask) },
                )
            )
        }
        if (showTokens && msg.tokensUsed != null && msg.tokensUsed > 0) {
            var explainTokens by rememberMessageBoolean("tokens")
            if (explainTokens) {
                TokenDetailDialog(
                    msg.tokensUsed, msg.processedTokensUsed,
                    gauge = contextGauge,
                    canCompact = canCompact,
                    onCompact = { explainTokens = false; onCompact() },
                    onRelay = { explainTokens = false; onRelay() },
                ) { explainTokens = false }
            }
            Row(
                modifier = Modifier
                    .clip(CircleShape)
                    .clickable(role = Role.Button, onClickLabel = tr("What these tokens mean")) { explainTokens = true }
                    .padding(horizontal = 8.dp, vertical = 6.dp),
                verticalAlignment = Alignment.CenterVertically,
                horizontalArrangement = Arrangement.spacedBy(4.dp)
            ) {
                val memory = contextGauge
                if (memory != null) {
                    // How full the conversation's window is, next to the tokens (amber when it needs compacting).
                    Text(
                        text = "${memory.percent}%",
                        style = MaterialTheme.typography.labelSmall,
                        color = if (memory.needsCompaction) GeminiWarning else GeminiBlue,
                        maxLines = 1,
                        softWrap = false,
                        modifier = Modifier.semantics { stateDescription = tr("Conversation memory ${memory.percent}% full") },
                    )
                    Text("·", style = MaterialTheme.typography.labelSmall, color = GeminiTextMuted)
                }
                Icon(Icons.Rounded.DataUsage, contentDescription = null, tint = GeminiTextMuted, modifier = Modifier.size(13.dp))
                Text(
                    text = if (msg.processedTokensUsed != null && msg.processedTokensUsed > msg.tokensUsed) {
                        "${compactTokensShort(msg.tokensUsed)} · ${compactTokensShort(msg.processedTokensUsed)}"
                    } else {
                        compactTokens(msg.tokensUsed)
                    },
                    style = MaterialTheme.typography.labelSmall,
                    color = GeminiTextMuted,
                    maxLines = 1,
                    softWrap = false,
                )
            }
        }
    }
    Row(Modifier.fillMaxWidth(), horizontalArrangement = if (tokensShown) Arrangement.End else Arrangement.Start) {
        if (LocalShowMessageTimes.current) MessageTimeLabel(msg.createdMs, msg.durationSeconds)
    }
    }
}
