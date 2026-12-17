package dev.sergiomoral.loro.ui.components

import androidx.compose.foundation.BorderStroke
import androidx.compose.foundation.background
import androidx.compose.foundation.clickable
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.ExperimentalLayoutApi
import androidx.compose.foundation.layout.FlowRow
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.fillMaxHeight
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.heightIn
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.layout.width
import androidx.compose.foundation.shape.CircleShape
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.Surface
import androidx.compose.runtime.Composable
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.clip
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.semantics.Role
import androidx.compose.ui.text.style.TextOverflow
import androidx.compose.ui.unit.dp
import dev.sergiomoral.loro.data.ActivityEntry
import dev.sergiomoral.loro.data.InboxItem
import dev.sergiomoral.loro.ui.TokenRow
import dev.sergiomoral.loro.ui.activityBreakdown
import dev.sergiomoral.loro.ui.activityColorIndex
import dev.sergiomoral.loro.ui.activityDuration
import dev.sergiomoral.loro.ui.activityQuota
import dev.sergiomoral.loro.ui.activityShortTitle
import dev.sergiomoral.loro.ui.activityTokens
import dev.sergiomoral.loro.ui.i18n.Text
import dev.sergiomoral.loro.ui.i18n.tr
import dev.sergiomoral.loro.ui.splitTasks
import dev.sergiomoral.loro.ui.theme.GeminiBlue
import dev.sergiomoral.loro.ui.theme.GeminiError
import dev.sergiomoral.loro.ui.theme.GeminiOutlineVariant
import dev.sergiomoral.loro.ui.theme.GeminiSuccess
import dev.sergiomoral.loro.ui.theme.GeminiSurfaceContainer
import dev.sergiomoral.loro.ui.theme.GeminiSurfaceHigh
import dev.sergiomoral.loro.ui.theme.GeminiText
import dev.sergiomoral.loro.ui.theme.GeminiTextMuted
import dev.sergiomoral.loro.ui.theme.GeminiWarning
import androidx.compose.material3.Text as RawText

/** «Activity» cards: short title, state pill and compact pills; the rest folded under «Details» (it remembers). */

/** A fold that remembers what the owner left, in the client's preferences (the same as the lists' folds). */
@Composable
private fun rememberedFold(key: String): Pair<Boolean, () -> Unit> {
    val context = LocalContext.current
    var open by remember(key) { mutableStateOf(SortPrefs.loadFlag(context, key, false)) }
    return open to { open = !open; SortPrefs.saveFlag(context, key, open) }
}

@Composable
private fun Pill(content: @Composable () -> Unit) {
    Surface(shape = CircleShape, color = GeminiSurfaceContainer, border = BorderStroke(1.dp, GeminiOutlineVariant)) {
        Row(Modifier.padding(horizontal = 9.dp, vertical = 3.dp), verticalAlignment = Alignment.CenterVertically,
            horizontalArrangement = Arrangement.spacedBy(5.dp)) { content() }
    }
}

@Composable
private fun PillText(text: String) = RawText(text, style = MaterialTheme.typography.labelSmall, color = GeminiText, maxLines = 1)

@Composable
private fun StatePill(state: String, label: String) {
    val color = when (state) {
        "failed", "interrupted", "alert" -> GeminiError
        "running" -> GeminiBlue
        "finished" -> GeminiSuccess
        else -> GeminiTextMuted
    }
    Surface(shape = CircleShape, color = color.copy(alpha = 0.14f)) {
        RawText(label, Modifier.padding(horizontal = 9.dp, vertical = 3.dp), style = MaterialTheme.typography.labelMedium, color = color, maxLines = 1)
    }
}

@Composable
private fun executorColor(name: String): Color = turnColor(activityColorIndex(name, 5))

@Composable
private fun BarRow(name: String, share: Int, color: Color, value: String) {
    Row(Modifier.fillMaxWidth(), verticalAlignment = Alignment.CenterVertically, horizontalArrangement = Arrangement.spacedBy(8.dp)) {
        RawText(name, Modifier.width(88.dp), style = MaterialTheme.typography.bodySmall, color = GeminiText, maxLines = 1, overflow = TextOverflow.Ellipsis)
        Box(Modifier.weight(1f).height(6.dp).clip(CircleShape).background(GeminiSurfaceHigh)) {
            Box(Modifier.fillMaxHeight().fillMaxWidth(share.coerceIn(2, 100) / 100f).clip(CircleShape).background(color))
        }
        RawText(value, Modifier.width(52.dp), style = MaterialTheme.typography.labelSmall, color = GeminiTextMuted, maxLines = 1,
            textAlign = androidx.compose.ui.text.style.TextAlign.End)
    }
}

@Composable
private fun TokenBars(rows: List<TokenRow>) {
    rows.forEach { row ->
        BarRow(row.name, row.share, if (row.principal) GeminiBlue else executorColor(row.name), activityTokens(row.tokens))
    }
}

@OptIn(ExperimentalLayoutApi::class)
@Composable
internal fun ActivityHistoryCard(entry: ActivityEntry, engineName: (String) -> String, onClick: () -> Unit) {
    val cost = entry.cost
    val engines = cost?.engines?.takeIf { it.isNotEmpty() } ?: listOfNotNull(entry.engine.takeIf { it.isNotBlank() })
    // Without an end it only counts while it runs: a stale entry must not grow a made-up duration.
    val taken = if (entry.endedAt.isNullOrBlank() && entry.state != "running") "" else activityDuration(entry.at, entry.endedAt, System.currentTimeMillis())
    val (open, toggle) = rememberedFold("activity_card_${entry.id}")
    val openable = entry.openConversation != null
    val meta = listOf(entry.label, entry.project, entry.engine.takeIf { it.isNotBlank() }?.let(engineName).orEmpty(),
        if (entry.hadEffects) tr("Changed files") else "").filter { it.isNotBlank() }.joinToString(" · ")
    Surface(
        shape = RoundedCornerShape(16.dp), color = GeminiSurfaceContainer, border = BorderStroke(1.dp, GeminiOutlineVariant),
        modifier = Modifier.fillMaxWidth().clip(RoundedCornerShape(16.dp))
            .then(if (openable) Modifier.clickable(role = Role.Button, onClick = onClick) else Modifier),
    ) {
        Column(Modifier.padding(horizontal = 14.dp, vertical = 10.dp), verticalArrangement = Arrangement.spacedBy(6.dp)) {
            Row(Modifier.fillMaxWidth(), horizontalArrangement = Arrangement.spacedBy(10.dp), verticalAlignment = Alignment.Top) {
                RawText(activityShortTitle(entry.title, entry.label), Modifier.weight(1f), style = MaterialTheme.typography.titleSmall,
                    color = GeminiText, maxLines = 2, overflow = TextOverflow.Ellipsis)
                RawText(relative(entry.at), style = MaterialTheme.typography.labelSmall, color = GeminiTextMuted)
            }
            FlowRow(horizontalArrangement = Arrangement.spacedBy(6.dp), verticalArrangement = Arrangement.spacedBy(6.dp)) {
                if (entry.stateLabel.isNotBlank()) StatePill(entry.state, entry.stateLabel)
                engines.forEach { id ->
                    Pill {
                        Box(Modifier.size(8.dp).clip(CircleShape).background(engineColor(id)))
                        PillText(engineName(id))
                    }
                }
                if (cost != null && cost.taskCount > 0) Pill { PillText(tr("${cost.taskCount} task(s)")) }
                if (taken.isNotBlank()) Pill { PillText(taken) }
                if (cost != null && cost.tokens > 0) Pill { PillText(activityTokens(cost.tokens) + " " + tr("tokens")) }
            }
            HistoryTeamRows(entry.team, engineName)
            LiveFoldHeader(tr("Details"), null, open, toggle, small = true)
            if (open) Column(Modifier.padding(start = 24.dp), verticalArrangement = Arrangement.spacedBy(6.dp)) {
                if (meta.isNotBlank()) RawText(meta, style = MaterialTheme.typography.bodySmall, color = GeminiTextMuted)
                if (cost != null) {
                    val rows = activityBreakdown(cost, tr("Principal"))
                    if (rows.isNotEmpty()) {
                        RawText(tr("Tokens"), style = MaterialTheme.typography.labelMedium, color = GeminiTextMuted)
                        TokenBars(rows)
                    }
                    if (cost.quota.isNotEmpty()) {
                        RawText(tr("Quota"), style = MaterialTheme.typography.labelMedium, color = GeminiTextMuted)
                        cost.quota.forEach { q ->
                            val name = engineName(q.engine) + (q.window?.takeIf { it.isNotBlank() }?.let { " · $it" } ?: "")
                            BarRow(name, q.percent, if (q.percent > 100) GeminiError else GeminiBlue, activityQuota(q.percent))
                        }
                        Text("Approximate: sum of several readings.", style = MaterialTheme.typography.bodySmall, color = GeminiTextMuted)
                    }
                }
            }
        }
    }
}

/** The rows of a «Working in the background» card: a dot in the executor's colour, who, the task and its time. */
@Composable
internal fun BackgroundTaskRows(item: InboxItem, engineName: (String) -> String) {
    val rows = item.team.filter { !it.finished }
    if (rows.isEmpty()) return
    val (open, toggle) = rememberedFold("activity_team_${item.conversationId}")
    val (shown, hidden) = splitTasks(rows, open)
    val now = System.currentTimeMillis()
    Column(verticalArrangement = Arrangement.spacedBy(4.dp)) {
        shown.forEach { row ->
            val who = row.executorId.ifBlank { engineName(row.engine) }
            Row(verticalAlignment = Alignment.CenterVertically, horizontalArrangement = Arrangement.spacedBy(6.dp)) {
                Box(Modifier.size(9.dp).clip(CircleShape).background(executorColor(who)))
                RawText(who, style = MaterialTheme.typography.labelLarge, color = GeminiText, maxLines = 1)
                RawText(row.title, Modifier.weight(1f), style = MaterialTheme.typography.bodySmall, color = GeminiTextMuted, maxLines = 1,
                    overflow = TextOverflow.Ellipsis)
                if (!row.pending) {
                    RawText(activityDuration(row.startedAt, null, now), style = MaterialTheme.typography.labelSmall, color = GeminiTextMuted)
                }
            }
        }
        if (hidden > 0 || (open && rows.size > 3)) {
            RawText(if (hidden > 0) tr("+$hidden more") else tr("Show fewer"), Modifier.clip(CircleShape).clickable(role = Role.Button, onClick = toggle)
                .heightIn(min = 32.dp).padding(horizontal = 4.dp), style = MaterialTheme.typography.labelLarge, color = GeminiBlue)
        }
    }
}

/** 64: a background orchestration still working lists its executors under its card. */
@Composable
private fun HistoryTeamRows(team: List<dev.sergiomoral.loro.data.TeamRow>, engineName: (String) -> String) {
    if (team.isEmpty()) return
    val waiting = tr("Waiting for your permission")
    val now = System.currentTimeMillis()
    Column(verticalArrangement = Arrangement.spacedBy(2.dp)) {
        team.forEach { row ->
            RawText("↳ " + dev.sergiomoral.loro.ui.teamRowText(row, now, waiting, engineName,
                waitsForText = { tr("Waits for: $it") }, quietText = { tr("No sign for $it min") }),
                style = MaterialTheme.typography.bodySmall, color = if (row.waiting) GeminiWarning else GeminiTextMuted,
                maxLines = 2, overflow = TextOverflow.Ellipsis)
        }
    }
}
