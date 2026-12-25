package dev.sergiomoral.loro.ui

import androidx.compose.animation.AnimatedVisibility
import androidx.compose.ui.semantics.Role
import androidx.compose.foundation.BorderStroke
import androidx.compose.foundation.background
import androidx.compose.foundation.clickable
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.shape.CircleShape
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.rounded.CheckCircle
import androidx.compose.material.icons.rounded.Error
import androidx.compose.material.icons.rounded.Groups
import androidx.compose.material3.CircularProgressIndicator
import androidx.compose.material3.Icon
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.Surface
import androidx.compose.runtime.Composable
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.produceState
import androidx.compose.runtime.saveable.rememberSaveable
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.clip
import androidx.compose.ui.text.style.TextOverflow
import androidx.compose.ui.unit.dp
import dev.sergiomoral.loro.data.SubagentBadge
import dev.sergiomoral.loro.ui.components.LoroTextButton
import dev.sergiomoral.loro.ui.i18n.Text
import dev.sergiomoral.loro.ui.i18n.tr
import dev.sergiomoral.loro.ui.theme.GeminiBlue
import dev.sergiomoral.loro.ui.theme.GeminiError
import dev.sergiomoral.loro.ui.theme.GeminiOutlineVariant
import dev.sergiomoral.loro.ui.theme.GeminiPrimaryContainer
import dev.sergiomoral.loro.ui.theme.GeminiSuccess
import dev.sergiomoral.loro.ui.theme.GeminiSurfaceContainer
import dev.sergiomoral.loro.ui.theme.GeminiSurfaceLow
import dev.sergiomoral.loro.ui.theme.GeminiText
import dev.sergiomoral.loro.ui.theme.GeminiTextMuted
import dev.sergiomoral.loro.ui.theme.LoroMono
import androidx.compose.material3.Text as RawText

/*
 * SUB-1, layer 3: the card of the subagents a turn launched, in the assistant's message (also when the conversation is
 * reopened). Folded when they all ended, open while one works; each row opens its final report.
 */

/** The clock of a card with subagents at work: one tick a second while any runs, none otherwise. */
@android.annotation.SuppressLint("ProduceStateDoesNotAssignValue")  // it does, inside the loop
@Composable
internal fun rememberSubagentClock(running: Boolean): Long {
    val now by produceState(System.currentTimeMillis(), running) {
        while (running) {
            value = System.currentTimeMillis()
            kotlinx.coroutines.delay(1000)
        }
        value = System.currentTimeMillis()
    }
    return now
}

/** «a few words about what it did last»: the label of its last action and its short detail. */
internal fun subagentDoing(sa: SubagentBadge): String {
    val last = sa.lastAction
    val action = if (last != null) listOf(last.label, liveShortDetail(last.detail)).filter { it.isNotBlank() }.joinToString(" · ") else ""
    return action.ifBlank { sa.detail }
}

/** The state mark of a subagent: a spinner while it works, a check when it ended well, a red mark when it failed. */
@Composable
internal fun SubagentStateMark(sa: SubagentBadge, modifier: Modifier = Modifier) {
    when {
        sa.running -> CircularProgressIndicator(color = GeminiBlue, strokeWidth = 2.dp, modifier = modifier.size(14.dp))
        sa.failed -> Icon(Icons.Rounded.Error, contentDescription = tr("Failed"), tint = GeminiError, modifier = modifier.size(14.dp))
        else -> Icon(Icons.Rounded.CheckCircle, contentDescription = tr("Done"), tint = GeminiSuccess, modifier = modifier.size(14.dp))
    }
}

/** «2 subagents» / «1 subagent» with how many still work. */
internal fun subagentsTitle(count: Int): String =
    if (count == 1) tr("1 subagent") else tr("{} subagents").replace("{}", count.toString())

/** The card: «3 subagents · 2m 10s», folding; its rows say state, name, type, time, tokens and last action. */
@Composable
internal fun SubagentsCard(subagents: List<SubagentBadge>, onOpenTeam: (taskId: String) -> Unit) {
    val working = subagents.any { it.running }
    var open by rememberMessageBoolean("subagents", working)
    val now = rememberSubagentClock(working)
    val span = subagentsSpanSeconds(subagents, now)
    val title = subagentsTitle(subagents.size) + if (span > 0) " · ${formatElapsed(span)}" else ""
    Column(verticalArrangement = Arrangement.spacedBy(6.dp)) {
        Surface(
            shape = CircleShape,
            color = if (working) GeminiPrimaryContainer.copy(alpha = 0.30f) else GeminiSurfaceLow,
            border = BorderStroke(1.dp, if (working) GeminiBlue.copy(alpha = 0.45f) else GeminiOutlineVariant),
            modifier = Modifier.clip(CircleShape).clickable(role = Role.Button) { open = !open },
        ) {
            Row(
                Modifier.padding(horizontal = 12.dp, vertical = 6.dp),
                verticalAlignment = Alignment.CenterVertically,
                horizontalArrangement = Arrangement.spacedBy(6.dp),
            ) {
                Icon(Icons.Rounded.Groups, contentDescription = null, tint = if (working) GeminiBlue else GeminiTextMuted, modifier = Modifier.size(16.dp))
                RawText(title, style = MaterialTheme.typography.labelMedium, color = if (working) GeminiBlue else GeminiTextMuted,
                    maxLines = 1, overflow = TextOverflow.Ellipsis, modifier = Modifier.weight(1f, fill = false))
                Icon(foldIcon(open), contentDescription = tr("See subagents"),
                    tint = GeminiTextMuted, modifier = Modifier.size(16.dp))
            }
        }
        AnimatedVisibility(visible = open) {
            Surface(shape = RoundedCornerShape(16.dp), color = GeminiSurfaceLow, border = BorderStroke(1.dp, GeminiOutlineVariant),
                modifier = Modifier.fillMaxWidth()) {
                Column(Modifier.padding(12.dp), verticalArrangement = Arrangement.spacedBy(10.dp)) {
                    subagents.forEachIndexed { index, sa -> SubagentCardRow(sa, index, now, onOpenTeam) }
                }
            }
        }
    }
}

@Composable
private fun SubagentCardRow(sa: SubagentBadge, index: Int, nowMs: Long, onOpenTeam: (String) -> Unit) {
    val hasReport = !sa.report.isNullOrBlank()
    var reportOpen by rememberMessageBoolean("subagent:${sa.id.ifBlank { index.toString() }}", false)
    val seconds = subagentSeconds(sa, nowMs)
    val facts = listOfNotNull(
        sa.typeName.takeIf { it.isNotBlank() },
        if (seconds > 0) formatElapsed(seconds) else null,
        if (sa.tokens > 0) "${liveTokens(sa.tokens)} tokens" else null,
        if (sa.toolCount > 0) tr("{} tools").replace("{}", sa.toolCount.toString()) else null,
    ).joinToString(" · ")
    val doing = subagentDoing(sa)
    Column(verticalArrangement = Arrangement.spacedBy(4.dp)) {
        Row(
            Modifier.fillMaxWidth().then(if (hasReport) Modifier.clickable(role = Role.Button) { reportOpen = !reportOpen } else Modifier),
            verticalAlignment = Alignment.Top, horizontalArrangement = Arrangement.spacedBy(8.dp),
        ) {
            SubagentStateMark(sa, Modifier.padding(top = 2.dp))
            Column(Modifier.weight(1f), verticalArrangement = Arrangement.spacedBy(2.dp)) {
                RawText(sa.role.ifBlank { tr("Subagent") }, style = MaterialTheme.typography.labelMedium, color = GeminiText,
                    maxLines = 2, overflow = TextOverflow.Ellipsis)
                if (facts.isNotBlank()) RawText(facts, style = MaterialTheme.typography.labelSmall, color = GeminiTextMuted, maxLines = 1,
                    overflow = TextOverflow.Ellipsis)
                if (doing.isNotBlank()) RawText(doing, style = MaterialTheme.typography.labelSmall, fontFamily = LoroMono,
                    color = if (sa.running) GeminiBlue else GeminiTextMuted, maxLines = 2, overflow = TextOverflow.Ellipsis)
            }
            if (hasReport) Icon(foldIcon(reportOpen), contentDescription = tr("Expand"),
                tint = GeminiTextMuted, modifier = Modifier.padding(top = 2.dp).size(15.dp))
        }
        if (hasReport && reportOpen) SubagentReport(sa)
        Row(Modifier.padding(start = 22.dp)) {
            LoroTextButton(onClick = { onOpenTeam(sa.id) }) { Text("See activity") }
        }
    }
}

/** Its final report, clipped with «Show all» (the same way the long output of a step is). */
@Composable
private fun SubagentReport(sa: SubagentBadge) {
    val text = sa.report.orEmpty()
    var all by rememberSaveable(sa.id, text.length) { mutableStateOf(false) }
    val cut = text.length > REPORT_SHOWN && !all
    Surface(shape = RoundedCornerShape(10.dp), color = GeminiSurfaceContainer.copy(alpha = 0.6f), border = BorderStroke(1.dp, GeminiOutlineVariant),
        modifier = Modifier.fillMaxWidth().padding(start = 22.dp)) {
        Column(Modifier.padding(8.dp), verticalArrangement = Arrangement.spacedBy(4.dp)) {
            Text("Report", style = MaterialTheme.typography.labelSmall, color = GeminiTextMuted)
            RawText(if (cut) text.take(REPORT_SHOWN) + "…" else text, style = MaterialTheme.typography.bodySmall, color = GeminiText)
            if (cut) LoroTextButton(onClick = { all = true }) { Text("Show all") }
            else if (sa.reportTruncated) Text("The report was cut by the server.", style = MaterialTheme.typography.labelSmall, color = GeminiTextMuted)
        }
    }
}

private const val REPORT_SHOWN = 500

/** The small dot of the chip over the composer: it pulses while a subagent works. */
@Composable
internal fun SubagentDot(color: androidx.compose.ui.graphics.Color, alpha: Float, modifier: Modifier = Modifier) {
    Box(modifier.size(8.dp).clip(CircleShape).background(color.copy(alpha = alpha)))
}
