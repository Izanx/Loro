package dev.sergiomoral.loro.ui

import androidx.compose.animation.AnimatedVisibility
import androidx.compose.ui.semantics.Role
import androidx.compose.foundation.BorderStroke
import androidx.compose.foundation.Canvas
import androidx.compose.foundation.clickable
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.rounded.CallSplit
import androidx.compose.material3.Icon
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.Surface
import androidx.compose.runtime.Composable
import androidx.compose.runtime.getValue
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.clip
import androidx.compose.ui.geometry.CornerRadius
import androidx.compose.ui.geometry.Offset
import androidx.compose.ui.geometry.Size
import androidx.compose.ui.unit.dp
import dev.sergiomoral.loro.ui.i18n.tr
import dev.sergiomoral.loro.ui.theme.GeminiBlue
import dev.sergiomoral.loro.ui.theme.GeminiError
import dev.sergiomoral.loro.ui.theme.GeminiOutlineVariant
import dev.sergiomoral.loro.ui.theme.GeminiSuccess
import dev.sergiomoral.loro.ui.theme.GeminiSurfaceContainer
import dev.sergiomoral.loro.ui.theme.GeminiTextMuted
import androidx.compose.material3.Text as RawText

/** How many tools ran at the same time, in the words of the group's header. */
internal fun parallelTitle(count: Int): String = tr("{} in parallel").replace("{}", count.toString())

/**
 * SUB-1: tools that ran at the same time: «3 in parallel · 4s» with a mini time bar (one thin line per tool, placed
 * where it ran), and the steps themselves when it is open. It stays open while one still works; the owner's choice
 * is remembered under its own key (the keys of the steps are untouched).
 */
@Composable
internal fun ParallelStepsGroup(group: StepEntry.Parallel, streaming: Boolean, steps: @Composable () -> Unit) {
    val first = group.steps.first()
    val working = streaming && group.steps.any { !it.isDone && !it.phase.equals("COMPLETED", true) && !it.phase.equals("FAILED", true) }
    var open by rememberMessageBoolean("parallel:${first.key.ifBlank { first.index.toString() }}", working)
    val seconds = ((group.endMs - group.startMs) / 1000).coerceAtLeast(0)
    Surface(
        shape = RoundedCornerShape(12.dp),
        color = GeminiSurfaceContainer.copy(alpha = 0.6f),
        border = BorderStroke(1.dp, GeminiOutlineVariant),
        modifier = Modifier.fillMaxWidth(),
    ) {
        Column(Modifier.padding(horizontal = 10.dp, vertical = 8.dp), verticalArrangement = Arrangement.spacedBy(6.dp)) {
            Row(
                Modifier.fillMaxWidth().clip(RoundedCornerShape(8.dp)).clickable(role = Role.Button) { open = !open },
                verticalAlignment = Alignment.CenterVertically,
                horizontalArrangement = Arrangement.spacedBy(6.dp),
            ) {
                Icon(Icons.Rounded.CallSplit, contentDescription = null, tint = GeminiBlue, modifier = Modifier.size(15.dp))
                RawText(
                    parallelTitle(group.steps.size) + if (seconds > 0) " · ${formatElapsed(seconds)}" else "",
                    Modifier.weight(1f), style = MaterialTheme.typography.labelMedium, color = GeminiTextMuted, maxLines = 1,
                )
                Icon(foldIcon(open), contentDescription = tr("Expand"),
                    tint = GeminiTextMuted, modifier = Modifier.size(15.dp))
            }
            ParallelTimeBar(group)
            AnimatedVisibility(visible = open) {
                Column(verticalArrangement = Arrangement.spacedBy(8.dp)) { steps() }
            }
        }
    }
}

/** One thin line per tool, from when it began to when it ended within the span of the group. */
@Composable
private fun ParallelTimeBar(group: StepEntry.Parallel) {
    val track = GeminiOutlineVariant
    val colors = group.steps.map { step ->
        when {
            step.exitCode?.let { it != 0 } == true || step.phase.equals("FAILED", true) -> GeminiError
            step.isDone -> GeminiSuccess
            else -> GeminiBlue
        }
    }
    val rows = group.steps.size
    Canvas(Modifier.fillMaxWidth().height((rows * (BAR_HEIGHT_DP + BAR_GAP_DP) - BAR_GAP_DP).dp)) {
        val span = (group.endMs - group.startMs).coerceAtLeast(1).toFloat()
        val h = BAR_HEIGHT_DP.dp.toPx()
        val gap = BAR_GAP_DP.dp.toPx()
        val radius = CornerRadius(h / 2, h / 2)
        group.steps.forEachIndexed { index, step ->
            val y = index * (h + gap)
            drawRoundRect(track.copy(alpha = 0.35f), Offset(0f, y), Size(size.width, h), radius)
            val from = ((step.startedMs - group.startMs) / span).coerceIn(0f, 1f)
            val to = ((step.endedMs - group.startMs) / span).coerceIn(from, 1f)
            drawRoundRect(colors[index], Offset(from * size.width, y), Size(((to - from) * size.width).coerceAtLeast(h), h), radius)
        }
    }
}

private const val BAR_HEIGHT_DP = 4
private const val BAR_GAP_DP = 3
