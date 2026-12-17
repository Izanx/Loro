package dev.sergiomoral.loro.ui.components

import androidx.compose.foundation.BorderStroke
import androidx.compose.foundation.background
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.ExperimentalLayoutApi
import androidx.compose.foundation.layout.FlowRow
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.RowScope
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.Surface
import dev.sergiomoral.loro.ui.i18n.Text
import androidx.compose.runtime.Composable
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.clip
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.unit.dp
import dev.sergiomoral.loro.data.BatchSummary
import dev.sergiomoral.loro.ui.batchDuration
import dev.sergiomoral.loro.ui.batchOutcomesText
import dev.sergiomoral.loro.ui.batchParallelText
import dev.sergiomoral.loro.ui.batchRetriesText
import dev.sergiomoral.loro.ui.batchTokens
import dev.sergiomoral.loro.ui.i18n.tr
import dev.sergiomoral.loro.ui.theme.GeminiBlue
import dev.sergiomoral.loro.ui.theme.GeminiError
import dev.sergiomoral.loro.ui.theme.GeminiOutline
import dev.sergiomoral.loro.ui.theme.GeminiOutlineVariant
import dev.sergiomoral.loro.ui.theme.GeminiSuccess
import dev.sergiomoral.loro.ui.theme.GeminiSurfaceHigh
import dev.sergiomoral.loro.ui.theme.GeminiSurfaceHighest
import dev.sergiomoral.loro.ui.theme.GeminiText
import dev.sergiomoral.loro.ui.theme.GeminiTextMuted
import dev.sergiomoral.loro.ui.theme.GeminiWarning

/** The «Batches» sheet: one card per batch, with its numbers as chips and a bar of what became of its tasks. */
@Composable
internal fun BatchCards(batches: List<BatchSummary>) {
    Column(verticalArrangement = Arrangement.spacedBy(10.dp)) {
        batches.sortedByDescending { it.index }.forEach { BatchCard(it) }
    }
}

@OptIn(ExperimentalLayoutApi::class)
@Composable
private fun BatchCard(batch: BatchSummary) {
    Surface(
        shape = RoundedCornerShape(14.dp), color = GeminiSurfaceHigh,
        border = BorderStroke(1.dp, GeminiOutlineVariant), modifier = Modifier.fillMaxWidth(),
    ) {
        Column(Modifier.padding(12.dp), verticalArrangement = Arrangement.spacedBy(8.dp)) {
            Row(Modifier.fillMaxWidth(), verticalAlignment = Alignment.CenterVertically) {
                Text(tr("Batch ${batch.index}"), style = MaterialTheme.typography.titleSmall, fontWeight = FontWeight.SemiBold,
                    color = GeminiText, modifier = Modifier.weight(1f))
                BatchChip(batchDuration(batch.seconds), GeminiBlue)
            }
            FlowRow(horizontalArrangement = Arrangement.spacedBy(6.dp), verticalArrangement = Arrangement.spacedBy(6.dp)) {
                BatchChip("${batchTokens(batch.tokens)} tokens")
                BatchChip(tr(if (batch.delegations == 1) "1 task" else "${batch.delegations} tasks"))
                BatchChip(batchParallelText(batch))
                batchRetriesText(batch)?.let { BatchChip(it, GeminiWarning) }
            }
            OutcomeBar(batch)
            batchOutcomesText(batch).takeIf { it.isNotEmpty() }?.let {
                Text(it, style = MaterialTheme.typography.labelSmall, color = GeminiTextMuted)
            }
        }
    }
}

@Composable
private fun BatchChip(text: String, tint: Color = GeminiTextMuted) {
    Surface(shape = RoundedCornerShape(50), color = GeminiSurfaceHighest) {
        Text(text, style = MaterialTheme.typography.labelMedium, color = tint, modifier = Modifier.padding(horizontal = 10.dp, vertical = 4.dp))
    }
}

/** Alone (green), by hand (amber), with errors (red), not launched (grey) and still working (blue), in proportion. */
@Composable
private fun OutcomeBar(batch: BatchSummary) {
    val parts = listOf(
        batch.appliedAuto to GeminiSuccess, batch.appliedByHand to GeminiWarning, batch.failed to GeminiError,
        batch.notLaunched to GeminiOutline, batch.running to GeminiBlue,
    ).filter { it.first > 0 }
    if (parts.isEmpty()) return
    Row(Modifier.fillMaxWidth().height(8.dp).clip(RoundedCornerShape(4.dp)), horizontalArrangement = Arrangement.spacedBy(2.dp)) {
        parts.forEach { (count, color) -> Segment(count, color) }
    }
}

@Composable
private fun RowScope.Segment(count: Int, color: Color) {
    Box(Modifier.weight(count.toFloat()).height(8.dp).background(color))
}
