package dev.sergiomoral.loro.ui

import dev.sergiomoral.loro.ui.i18n.tr
import dev.sergiomoral.loro.ui.components.LoroButtonStyle
import androidx.compose.material3.CircularProgressIndicator
import dev.sergiomoral.loro.ui.components.LoroAlertDialog
import dev.sergiomoral.loro.ui.components.LoroTextButton
import androidx.compose.foundation.BorderStroke
import androidx.compose.foundation.clickable
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.shape.CircleShape
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.rounded.Edit
import androidx.compose.material.icons.rounded.Memory
import androidx.compose.material.icons.rounded.Schedule
import androidx.compose.material.icons.rounded.Warning
import androidx.compose.material3.Icon
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.Surface
import dev.sergiomoral.loro.ui.i18n.Text
import androidx.compose.runtime.Composable
import androidx.compose.runtime.getValue
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.clip
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.graphics.vector.ImageVector
import androidx.compose.ui.semantics.Role
import androidx.compose.ui.semantics.contentDescription
import androidx.compose.ui.semantics.semantics
import androidx.compose.ui.semantics.stateDescription
import androidx.compose.ui.unit.dp
import dev.sergiomoral.loro.ui.theme.GeminiBlue
import dev.sergiomoral.loro.ui.theme.GeminiWarning
import dev.sergiomoral.loro.ui.theme.GeminiOutlineVariant
import dev.sergiomoral.loro.ui.theme.GeminiSurfaceHigh
import dev.sergiomoral.loro.ui.theme.GeminiText
import dev.sergiomoral.loro.ui.theme.GeminiTextMuted

// Token counts, the context meter and its dialogs, and the links between relayed conversations.
// Moved out of MainScreen.kt (tarea 19).

internal fun compactTokensShort(tokens: Long): String = when {
    tokens >= 1_000_000 -> "%.1f M".format(dev.sergiomoral.loro.ui.i18n.AppLanguage.locale, tokens / 1_000_000.0)
    tokens >= 1_000 -> "%.1f k".format(dev.sergiomoral.loro.ui.i18n.AppLanguage.locale, tokens / 1_000.0)
    else -> "$tokens"
}

/** What the two token figures under an answer mean, with bars and a way to compact when the conversation is full. */
@Composable
internal fun TokenDetailDialog(
    newTokens: Long,
    processed: Long?,
    gauge: dev.sergiomoral.loro.data.ContextGauge?,
    canCompact: Boolean,
    onCompact: () -> Unit,
    onRelay: () -> Unit,
    onDismiss: () -> Unit,
) {
    val format = java.text.NumberFormat.getIntegerInstance(dev.sergiomoral.loro.ui.i18n.AppLanguage.locale)
    val total = maxOf(processed ?: newTokens, newTokens)
    val reread = (total - newTokens).coerceAtLeast(0)
    val needs = gauge?.needsCompaction == true
    LoroAlertDialog(
        onDismissRequest = onDismiss,
        title = { Text("Tokens in this answer") },
        text = {
            Column(verticalArrangement = Arrangement.spacedBy(14.dp)) {
                Text("A token is a piece of text, about three quarters of a word.", style = MaterialTheme.typography.bodySmall, color = GeminiTextMuted)
                TokenBar(Icons.Rounded.Edit, "New", format.format(newTokens), newTokens, total, GeminiBlue,
                    "What the agent read for the first time (your message, files, results) and what it wrote.")
                if (reread > 0) {
                    TokenBar(Icons.Rounded.Schedule, "Reread from cache", format.format(reread), reread, total, MaterialTheme.colorScheme.secondary,
                        "The conversation it already knew and rereads at each step. Each costs far less than a new one, but long conversations add up and use quota too.")
                }
                if (gauge != null) {
                    TokenBar(Icons.Rounded.Memory, "Conversation memory", "${gauge.percent}%", gauge.tokens, gauge.window,
                        if (needs) GeminiWarning else GeminiBlue,
                        "${format.format(gauge.tokens)} / ${format.format(gauge.window)} tokens")
                }
                Row(Modifier.fillMaxWidth(), horizontalArrangement = Arrangement.SpaceBetween) {
                    Text("Processed in total", style = MaterialTheme.typography.labelLarge, color = GeminiTextMuted)
                    Text(format.format(total), style = MaterialTheme.typography.titleSmall, color = GeminiText)
                }
                // The memory bar above already says how full it is: only what to do, no second box with the same bar.
                if (needs) Text(
                    if (canCompact) "Compacting it makes each turn cheaper." else "A new conversation makes each turn cheaper.",
                    style = MaterialTheme.typography.bodySmall, color = GeminiTextMuted,
                )
                else if (reread > 0) Text("To use fewer, start a new conversation when you change topic, or compact this one.", style = MaterialTheme.typography.bodySmall, color = GeminiTextMuted)
            }
        },
        confirmButton = {
            Row(horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                if (needs && !canCompact) LoroTextButton(onClick = onRelay) { Text("Another agent") }
                if (needs) LoroTextButton(onClick = onCompact) { Text(if (canCompact) "Compact now" else "New conversation") }
                LoroTextButton(style = LoroButtonStyle.Primary, onClick = onDismiss) { Text("Got it") }
            }
        },
    )
}

@Composable
internal fun TokenBar(icon: ImageVector, label: String, value: String, part: Long, total: Long, tint: androidx.compose.ui.graphics.Color, help: String) {
    Column(verticalArrangement = Arrangement.spacedBy(5.dp)) {
        Row(Modifier.fillMaxWidth(), verticalAlignment = Alignment.CenterVertically, horizontalArrangement = Arrangement.spacedBy(8.dp)) {
            Icon(icon, contentDescription = null, tint = tint, modifier = Modifier.size(18.dp))
            Text(label, Modifier.weight(1f), style = MaterialTheme.typography.labelLarge, color = GeminiText)
            Text(value, style = MaterialTheme.typography.titleSmall, color = GeminiText)
        }
        androidx.compose.material3.LinearProgressIndicator(
            progress = { if (total > 0) (part.toFloat() / total).coerceIn(0.02f, 1f) else 0f },
            modifier = Modifier.fillMaxWidth().height(8.dp).clip(CircleShape),
            color = tint,
            trackColor = GeminiSurfaceHigh,
            gapSize = 0.dp,
            drawStopIndicator = {},
        )
        Text(help, style = MaterialTheme.typography.bodySmall, color = GeminiTextMuted)
    }
}

/** "580 tokens", "12,4 k tokens", "1,2 M tokens". */
internal fun compactTokens(tokens: Long): String = "${compactTokensShort(tokens)} tokens"

/** "Continúa de … / Continuó en …" links between the conversations of one relayed task. */
@OptIn(androidx.compose.foundation.layout.ExperimentalLayoutApi::class)
@Composable
internal fun TaskLinksBar(
    title: String,
    previous: dev.sergiomoral.loro.data.TaskConversation?,
    next: dev.sergiomoral.loro.data.TaskConversation?,
    engineName: (String) -> String,
    onOpen: (dev.sergiomoral.loro.data.TaskConversation) -> Unit,
    onExport: () -> Unit = {},
) {
    androidx.compose.foundation.layout.FlowRow(
        horizontalArrangement = Arrangement.spacedBy(8.dp),
        verticalArrangement = Arrangement.spacedBy(6.dp),
    ) {
        Text(title.ifBlank { "Task" }, style = MaterialTheme.typography.labelMedium, color = GeminiTextMuted,
            modifier = Modifier.align(Alignment.CenterVertically))
        previous?.let { c ->
            LoroTextButton(onClick = { onOpen(c) }) { Text("← Continues from ${engineName(c.engine)}", style = MaterialTheme.typography.labelMedium) }
        }
        next?.let { c ->
            LoroTextButton(onClick = { onOpen(c) }) { Text("Continued in ${engineName(c.engine)} →", style = MaterialTheme.typography.labelMedium) }
        }
        LoroTextButton(onClick = onExport) { Text("Export task", style = MaterialTheme.typography.labelMedium) }
    }
}
