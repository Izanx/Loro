package dev.sergiomoral.loro.ui

import androidx.compose.animation.core.LinearEasing
import androidx.compose.animation.core.RepeatMode
import androidx.compose.animation.core.animateFloat
import androidx.compose.animation.core.infiniteRepeatable
import androidx.compose.animation.core.rememberInfiniteTransition
import androidx.compose.animation.core.tween
import androidx.compose.foundation.BorderStroke
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.rounded.Groups
import androidx.compose.material3.Icon
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.Surface
import androidx.compose.runtime.Composable
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.text.style.TextOverflow
import androidx.compose.ui.unit.dp
import dev.sergiomoral.loro.data.SubagentBadge
import dev.sergiomoral.loro.ui.components.LoroBottomSheet
import dev.sergiomoral.loro.ui.components.LoroTextButton
import dev.sergiomoral.loro.ui.i18n.Text
import dev.sergiomoral.loro.ui.i18n.tr
import dev.sergiomoral.loro.ui.theme.GeminiBlue
import dev.sergiomoral.loro.ui.theme.GeminiOutlineVariant
import dev.sergiomoral.loro.ui.theme.GeminiSurfaceLow
import dev.sergiomoral.loro.ui.theme.GeminiText
import dev.sergiomoral.loro.ui.theme.GeminiTextMuted
import dev.sergiomoral.loro.ui.theme.LoroMono
import androidx.compose.material3.Text as RawText

/*
 * SUB-1, layer 1: the «Subagents · N» chip next to the changes chip over the composer, and the short sheet it opens
 * with one line per subagent (how long it has run and what it did last), with «See detail» to the full «Team» view.
 */

/** «Subagents · 3», with a dot that pulses while one still works. */
@Composable
internal fun SubagentsChip(subagents: List<SubagentBadge>, onClick: () -> Unit) {
    val working = subagents.any { it.running }
    val pulse = if (working) {
        rememberInfiniteTransition(label = "subagents-chip").animateFloat(
            0.35f, 1f, infiniteRepeatable(tween(900, easing = LinearEasing), RepeatMode.Reverse), label = "subagents-chip-dot",
        ).value
    } else 1f
    Surface(onClick = onClick, shape = RoundedCornerShape(50), color = GeminiSurfaceLow,
        border = BorderStroke(1.dp, if (working) GeminiBlue.copy(alpha = 0.45f) else GeminiOutlineVariant)) {
        Row(Modifier.padding(horizontal = 12.dp, vertical = 5.dp), verticalAlignment = Alignment.CenterVertically,
            horizontalArrangement = Arrangement.spacedBy(6.dp)) {
            if (working) SubagentDot(GeminiBlue, pulse)
            else Icon(Icons.Rounded.Groups, contentDescription = null, tint = GeminiTextMuted, modifier = Modifier.size(14.dp))
            RawText("${tr("Subagents")} · ${subagents.size}", style = MaterialTheme.typography.labelMedium,
                color = if (working) GeminiBlue else GeminiTextMuted, maxLines = 1)
        }
    }
}

/** The short list: name, state, time (it runs by itself) and last action of each subagent. */
@Composable
internal fun SubagentsSheet(subagents: List<SubagentBadge>, onDetail: () -> Unit, onDismiss: () -> Unit) {
    val working = subagents.count { it.running }
    val now = rememberSubagentClock(working > 0)
    LoroBottomSheet(
        title = tr("Subagents"), icon = Icons.Rounded.Groups, onDismiss = onDismiss,
        subtitle = if (working > 0) tr("{} working now").replace("{}", working.toString()) else subagentsTitle(subagents.size),
    ) {
        subagents.forEach { sa ->
            val seconds = subagentSeconds(sa, now)
            val doing = subagentDoing(sa)
            Row(Modifier.fillMaxWidth(), verticalAlignment = Alignment.Top, horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                SubagentStateMark(sa, Modifier.padding(top = 2.dp))
                Column(Modifier.weight(1f), verticalArrangement = Arrangement.spacedBy(2.dp)) {
                    RawText(sa.role.ifBlank { tr("Subagent") }, style = MaterialTheme.typography.labelLarge, color = GeminiText,
                        maxLines = 2, overflow = TextOverflow.Ellipsis)
                    if (doing.isNotBlank()) RawText(doing, style = MaterialTheme.typography.labelSmall, fontFamily = LoroMono,
                        color = GeminiTextMuted, maxLines = 2, overflow = TextOverflow.Ellipsis)
                }
                if (seconds > 0) RawText(formatElapsed(seconds), style = MaterialTheme.typography.labelSmall, color = GeminiTextMuted, maxLines = 1)
            }
        }
        LoroTextButton(onClick = onDetail) { Text("See detail") }
    }
}
