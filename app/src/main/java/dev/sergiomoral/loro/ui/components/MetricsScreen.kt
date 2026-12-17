package dev.sergiomoral.loro.ui.components

import dev.sergiomoral.loro.ui.i18n.tr
import androidx.compose.ui.semantics.heading
import androidx.compose.ui.semantics.semantics
import androidx.activity.compose.BackHandler
import androidx.compose.foundation.background
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.fillMaxHeight
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.shape.CircleShape
import androidx.compose.ui.draw.clip
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.text.style.TextOverflow
import dev.sergiomoral.loro.ui.theme.GeminiSurfaceHigh
import dev.sergiomoral.loro.ui.theme.GeminiSuccess
import dev.sergiomoral.loro.ui.theme.GeminiTeal
import dev.sergiomoral.loro.ui.theme.GeminiViolet
import dev.sergiomoral.loro.ui.theme.GeminiWarning
import androidx.compose.foundation.BorderStroke
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.safeDrawingPadding
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.layout.width
import androidx.compose.foundation.lazy.LazyColumn
import androidx.compose.foundation.lazy.items
import dev.sergiomoral.loro.data.EngineNames
import dev.sergiomoral.loro.data.TokenRow
import dev.sergiomoral.loro.data.TokenUsage
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.rounded.Close
import androidx.compose.material.icons.rounded.Insights
import androidx.compose.material3.Icon
import androidx.compose.material3.IconButton
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.Surface
import dev.sergiomoral.loro.ui.i18n.Text
import androidx.compose.runtime.Composable
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.unit.dp
import dev.sergiomoral.loro.data.MetricItem
import dev.sergiomoral.loro.data.MetricsResponse
import dev.sergiomoral.loro.ui.theme.GeminiBlue
import dev.sergiomoral.loro.ui.theme.GeminiError
import dev.sergiomoral.loro.ui.theme.GeminiOutlineVariant
import dev.sergiomoral.loro.ui.theme.GeminiSurfaceContainer
import dev.sergiomoral.loro.ui.theme.GeminiSurfaceLow
import dev.sergiomoral.loro.ui.theme.GeminiText
import dev.sergiomoral.loro.ui.theme.GeminiTextMuted


/** "Statistics": relays, quota rejections, delegations and proposals. Counts only. */
@Composable
fun MetricsScreen(
    days: Int,
    data: MetricsResponse?,
    error: String?,
    showDayChart: Boolean = true,
    showByModel: Boolean = true,
    onDays: (Int) -> Unit,
    onClose: () -> Unit,
) {
    BackHandler(onBack = onClose)
    Surface(modifier = Modifier.fillMaxSize(), color = GeminiSurfaceLow) {
        Column(Modifier.fillMaxSize().safeDrawingPadding().padding(horizontal = 16.dp, vertical = 10.dp)) {
            Row(verticalAlignment = Alignment.CenterVertically) {
                Icon(Icons.Rounded.Insights, null, Modifier.size(24.dp), tint = GeminiBlue)
                Spacer(Modifier.width(10.dp))
                Column(Modifier.weight(1f)) {
                    Text("Statistics", Modifier.semantics { heading() }, style = MaterialTheme.typography.titleMedium, color = GeminiText)
                    Text("Only counts are kept, never content", style = MaterialTheme.typography.bodySmall, color = GeminiTextMuted)
                }
                NamedIconButton(name = tr("Close"), onClick = onClose) { Icon(Icons.Rounded.Close, contentDescription = tr("Close"), tint = GeminiTextMuted) }
            }
            Spacer(Modifier.size(12.dp))
            LoroSegmented(listOf(7 to "7 days", 30 to "30 days", 90 to "90 days"), days, onDays)
            Spacer(Modifier.size(12.dp))
            when {
                error != null -> Text(error, style = MaterialTheme.typography.bodySmall, color = GeminiError)
                data == null -> Text("Loading…", style = MaterialTheme.typography.bodyMedium, color = GeminiTextMuted)
                data.metrics.isEmpty() && data.tokens.turns == 0 -> Text("No data in this period yet. It fills up as you use handovers, memory and the orchestrator.",
                    style = MaterialTheme.typography.bodyMedium, color = GeminiTextMuted)
                else -> LazyColumn(Modifier.weight(1f), verticalArrangement = Arrangement.spacedBy(10.dp)) {
                    if (data.tokens.turns > 0) item(key = "tokens") { TokensCard(data.tokens, showDayChart, showByModel) }
                    items(data.metrics, key = { it.kind }) { MetricCard(it) }
                }
            }
        }
    }
}

/** One colour per engine, so the same engine looks the same in every chart. */
@Composable
internal fun engineColor(key: String): Color = when (key) {
    "claude" -> GeminiWarning
    "agy" -> GeminiBlue
    "codex" -> GeminiTeal
    "opencode" -> GeminiViolet
    "orchestrator" -> GeminiSuccess
    else -> GeminiTextMuted
}

/** Names that are not engines (models, executors) take their colours in turn. */
@Composable
internal fun turnColor(index: Int): Color = listOf(GeminiBlue, GeminiViolet, GeminiTeal, GeminiWarning, GeminiSuccess)[index % 5]

/** One bar split in parts: what share each one has, at a glance. */
@Composable
private fun ShareBar(parts: List<Pair<Color, Long>>) {
    Row(Modifier.fillMaxWidth().height(12.dp).clip(RoundedCornerShape(6.dp)).background(GeminiSurfaceHigh)) {
        parts.filter { it.second > 0 }.forEach { (color, value) ->
            Box(Modifier.weight(value.toFloat()).fillMaxHeight().background(color))
        }
    }
}

@OptIn(androidx.compose.foundation.layout.ExperimentalLayoutApi::class)
@Composable
private fun Legend(entries: List<Triple<Color, String, Long>>, value: (Long) -> String = { it.toString() }) {
    val total = entries.sumOf { it.third }.coerceAtLeast(1)
    androidx.compose.foundation.layout.FlowRow(horizontalArrangement = Arrangement.spacedBy(14.dp), verticalArrangement = Arrangement.spacedBy(4.dp)) {
        entries.forEach { (color, name, amount) ->
            Row(verticalAlignment = Alignment.CenterVertically) {
                Box(Modifier.size(8.dp).clip(CircleShape).background(color))
                Spacer(Modifier.width(6.dp))
                androidx.compose.material3.Text(
                    "$name ${value(amount)} · ${amount * 100 / total} %",
                    style = MaterialTheme.typography.labelMedium, color = GeminiTextMuted,
                )
            }
        }
    }
}

/** Names with a bar each, the longest for the biggest: the ranking is read without reading numbers. */
@Composable
private fun RankBars(rows: List<Triple<Color, String, Long>>, value: (Long) -> String = { it.toString() }) {
    val biggest = rows.maxOfOrNull { it.third }?.coerceAtLeast(1) ?: 1
    Column(verticalArrangement = Arrangement.spacedBy(7.dp)) {
        rows.forEach { (color, name, amount) ->
            Column {
                Row(verticalAlignment = Alignment.CenterVertically) {
                    androidx.compose.material3.Text(name, Modifier.weight(1f), style = MaterialTheme.typography.labelMedium, color = GeminiText,
                        maxLines = 1, overflow = TextOverflow.Ellipsis)
                    androidx.compose.material3.Text(value(amount), style = MaterialTheme.typography.labelMedium, color = GeminiTextMuted)
                }
                Spacer(Modifier.height(3.dp))
                Box(Modifier.fillMaxWidth().height(6.dp).clip(RoundedCornerShape(3.dp)).background(GeminiSurfaceHigh)) {
                    Box(Modifier.fillMaxWidth(amount.toFloat() / biggest).fillMaxHeight().background(color, RoundedCornerShape(3.dp)))
                }
            }
        }
    }
}

@Composable
private fun SectionLabel(text: String) {
    Text(text, style = MaterialTheme.typography.labelMedium, color = GeminiTextMuted, modifier = Modifier.padding(top = 6.dp))
}

@Composable
private fun MetricCard(item: MetricItem) {
    Surface(shape = RoundedCornerShape(16.dp), color = GeminiSurfaceContainer, border = BorderStroke(1.dp, GeminiOutlineVariant)) {
        Column(Modifier.fillMaxWidth().padding(14.dp), verticalArrangement = Arrangement.spacedBy(8.dp)) {
            Row(verticalAlignment = Alignment.CenterVertically) {
                androidx.compose.material3.Text(item.title, Modifier.weight(1f), style = MaterialTheme.typography.titleSmall, color = GeminiText)
                Text(item.total.toString(), style = MaterialTheme.typography.headlineSmall, color = GeminiBlue)
            }
            val engines = item.byEngine.entries.sortedByDescending { it.value }.take(5)
                .map { Triple(engineColor(it.key), EngineNames.of(it.key), it.value.toLong()) }
            if (engines.isNotEmpty()) {
                ShareBar(engines.map { it.first to it.third })
                Legend(engines)
            }
            val labels = item.byLabel.entries.sortedByDescending { it.value }.take(4)
                .mapIndexed { i, e -> Triple(turnColor(i), e.key, e.value.toLong()) }
            if (labels.isNotEmpty()) {
                SectionLabel(tr(if (item.kind.startsWith("encargo")) "By executor" else "Detail"))
                RankBars(labels)
            }
        }
    }
}

private fun formatTokens(n: Long): String = when {
    n >= 1_000_000_000 -> String.format(java.util.Locale.US, "%.1f G", n / 1e9)
    n >= 1_000_000 -> String.format(java.util.Locale.US, "%.1f M", n / 1e6)
    n >= 1_000 -> String.format(java.util.Locale.US, "%.1f k", n / 1e3)
    else -> n.toString()
}

@Composable
private fun StatTile(value: String, label: String, modifier: Modifier = Modifier, accent: Boolean = false) {
    Surface(modifier, shape = RoundedCornerShape(14.dp), color = GeminiSurfaceHigh) {
        Column(Modifier.padding(horizontal = 12.dp, vertical = 10.dp)) {
            androidx.compose.material3.Text(value, style = MaterialTheme.typography.titleLarge, color = if (accent) GeminiBlue else GeminiText, maxLines = 1)
            Text(label, style = MaterialTheme.typography.labelSmall, color = GeminiTextMuted)
        }
    }
}

/** Tokens per day as bars, oldest on the left; today's is the brightest. */
@Composable
private fun DayBars(days: List<TokenRow>) {
    val ordered = days.reversed()
    val biggest = ordered.maxOfOrNull { it.newTokens }?.coerceAtLeast(1) ?: 1
    val gap = if (ordered.size > 40) 1.dp else 3.dp
    Row(Modifier.fillMaxWidth().height(92.dp), horizontalArrangement = Arrangement.spacedBy(gap), verticalAlignment = Alignment.Bottom) {
        ordered.forEachIndexed { index, day ->
            val last = index == ordered.lastIndex
            Box(
                Modifier.weight(1f).fillMaxHeight((day.newTokens.toFloat() / biggest).coerceAtLeast(0.03f))
                    .background(GeminiBlue.copy(alpha = if (last) 1f else 0.55f), RoundedCornerShape(topStart = 3.dp, topEnd = 3.dp)),
            )
        }
    }
    Row(Modifier.fillMaxWidth().padding(top = 4.dp), horizontalArrangement = Arrangement.SpaceBetween) {
        val short = { key: String -> key.takeLast(5) }
        Text(ordered.firstOrNull()?.key?.let(short).orEmpty(), style = MaterialTheme.typography.labelSmall, color = GeminiTextMuted)
        Text("max ${formatTokens(biggest)}", style = MaterialTheme.typography.labelSmall, color = GeminiTextMuted)
        Text(ordered.lastOrNull()?.key?.let(short).orEmpty(), style = MaterialTheme.typography.labelSmall, color = GeminiTextMuted)
    }
}

@Composable
private fun TokensCard(t: TokenUsage, showDayChart: Boolean, showByModel: Boolean) {
    Surface(shape = RoundedCornerShape(16.dp), color = GeminiSurfaceContainer, border = BorderStroke(1.dp, GeminiOutlineVariant)) {
        Column(Modifier.fillMaxWidth().padding(14.dp), verticalArrangement = Arrangement.spacedBy(10.dp)) {
            Text("Tokens used", style = MaterialTheme.typography.titleSmall, color = GeminiText)
            Row(Modifier.fillMaxWidth(), horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                StatTile(formatTokens(t.newTokens), tr("New tokens"), Modifier.weight(1f), accent = true)
                StatTile(t.turns.toString(), tr("Turns"), Modifier.weight(1f))
                StatTile(formatTokens(t.processedTokens), tr("With cache"), Modifier.weight(1f))
            }
            if (showDayChart && t.byDay.isNotEmpty()) {
                SectionLabel(tr("Tokens per day"))
                DayBars(t.byDay)
            }
            val engines = t.byEngine.map { Triple(engineColor(it.key), EngineNames.of(it.key), it.newTokens) }
            if (engines.isNotEmpty()) {
                SectionLabel(tr("By engine"))
                ShareBar(engines.map { it.first to it.third })
                Legend(engines, ::formatTokens)
            }
            val models = t.byModel.take(6).mapIndexed { i, row -> Triple(turnColor(i), EngineNames.of(row.key), row.newTokens) }
            if (showByModel && models.isNotEmpty()) {
                SectionLabel(tr("By model"))
                RankBars(models, ::formatTokens)
            }
        }
    }
}
