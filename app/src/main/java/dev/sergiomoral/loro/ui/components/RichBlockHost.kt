package dev.sergiomoral.loro.ui.components

import androidx.compose.foundation.BorderStroke
import androidx.compose.ui.semantics.Role
import androidx.compose.foundation.Canvas
import androidx.compose.foundation.background
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.FlowRow
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.rounded.Description
import androidx.compose.material.icons.rounded.EditNote
import androidx.compose.material.icons.rounded.PlayArrow
import androidx.compose.material3.Icon
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.Surface
import androidx.compose.material3.Text as PlainText
import dev.sergiomoral.loro.ui.i18n.Text
import androidx.compose.runtime.Composable
import androidx.compose.runtime.remember
import androidx.compose.runtime.staticCompositionLocalOf
import androidx.compose.foundation.layout.ExperimentalLayoutApi
import androidx.compose.foundation.clickable
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.geometry.Offset
import androidx.compose.ui.geometry.Size
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.graphics.Path
import androidx.compose.ui.graphics.StrokeCap
import androidx.compose.ui.graphics.StrokeJoin
import androidx.compose.ui.graphics.drawscope.DrawScope
import androidx.compose.ui.graphics.drawscope.Stroke
import androidx.compose.ui.semantics.contentDescription
import androidx.compose.ui.semantics.semantics
import androidx.compose.ui.text.TextMeasurer
import androidx.compose.ui.text.TextStyle
import androidx.compose.ui.text.drawText
import androidx.compose.ui.text.rememberTextMeasurer
import androidx.compose.ui.text.style.TextAlign
import androidx.compose.ui.unit.IntSize
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import dev.sergiomoral.loro.ui.i18n.tr
import dev.sergiomoral.loro.ui.theme.GeminiBlue
import dev.sergiomoral.loro.ui.theme.GeminiOutlineVariant
import dev.sergiomoral.loro.ui.theme.GeminiSurfaceContainer
import dev.sergiomoral.loro.ui.theme.GeminiSurfaceLow
import dev.sergiomoral.loro.ui.theme.GeminiTeal
import dev.sergiomoral.loro.ui.theme.GeminiText
import dev.sergiomoral.loro.ui.theme.GeminiTextMuted
import dev.sergiomoral.loro.ui.theme.GeminiViolet
import dev.sergiomoral.loro.ui.theme.GeminiWarning
import kotlin.math.abs
import kotlin.math.max
import kotlin.math.min

/** What the buttons of a `loro-actions` block do; the chat provides it. Nothing runs until a tap. */
class RichBlockHost(
    val onCommand: (String) -> Unit = {},
    val onOpenFile: (String) -> Unit = {},
    val onPrompt: (String) -> Unit = {},
)

val LocalRichBlockHost = staticCompositionLocalOf { RichBlockHost() }

/** A `loro-chart` or `loro-actions` block, or its code with a discreet note when it is not valid. */
@Composable
internal fun RichBlockView(language: String, code: String, fallback: @Composable () -> Unit) {
    when (val block = remember(language, code) { parseRichBlock(language, code) }) {
        is RichBlock.Chart -> ChartCard(block.spec)
        is RichBlock.Actions -> ActionsRow(block.actions)
        else -> {
            fallback()
            Text(
                "Loro could not draw this block, so it is shown as code.",
                style = MaterialTheme.typography.labelSmall,
                color = GeminiTextMuted,
            )
        }
    }
}

@Composable
private fun seriesColors(): List<Color> = listOf(GeminiBlue, GeminiViolet, GeminiTeal, GeminiWarning)

@OptIn(ExperimentalLayoutApi::class)
@Composable
private fun ChartCard(spec: ChartSpec) {
    val colors = seriesColors()
    val kindName = tr(
        when (spec.kind) {
            ChartKind.Bar -> "Bar chart"
            ChartKind.Line -> "Line chart"
            ChartKind.Pie -> "Pie chart"
        }
    )
    val seriesWord = tr("Series")
    val summary = remember(spec, kindName, seriesWord) { chartSummary(spec, kindName) { "$seriesWord $it" } }
    Surface(
        shape = RoundedCornerShape(14.dp),
        color = GeminiSurfaceLow,
        border = BorderStroke(1.dp, GeminiOutlineVariant),
        modifier = Modifier.fillMaxWidth(),
    ) {
        Column(Modifier.padding(12.dp), verticalArrangement = Arrangement.spacedBy(6.dp)) {
            if (spec.title.isNotEmpty()) {
                PlainText(spec.title, style = MaterialTheme.typography.labelLarge, color = GeminiText)
            }
            val measurer = rememberTextMeasurer()
            val axisStyle = TextStyle(fontSize = 10.sp, color = GeminiTextMuted)
            val grid = GeminiOutlineVariant
            Canvas(
                Modifier
                    .fillMaxWidth()
                    .height(if (spec.kind == ChartKind.Pie) 170.dp else 180.dp)
                    .semantics { contentDescription = summary }
            ) {
                when (spec.kind) {
                    ChartKind.Pie -> drawPie(spec, colors)
                    else -> drawCartesian(spec, colors, measurer, axisStyle, grid)
                }
            }
            val legend = if (spec.kind == ChartKind.Pie) {
                spec.labels.mapIndexed { i, l -> colors[i % colors.size] to l }
            } else if (spec.series.size > 1) {
                spec.series.mapIndexed { i, s -> colors[i % colors.size] to s.name.ifEmpty { "$seriesWord ${i + 1}" } }
            } else emptyList()
            if (legend.isNotEmpty()) {
                FlowRow(horizontalArrangement = Arrangement.spacedBy(12.dp), verticalArrangement = Arrangement.spacedBy(4.dp)) {
                    legend.forEach { (color, name) ->
                        Row(verticalAlignment = Alignment.CenterVertically, horizontalArrangement = Arrangement.spacedBy(4.dp)) {
                            Box(Modifier.size(8.dp).background(color, RoundedCornerShape(2.dp)))
                            PlainText(name, style = MaterialTheme.typography.labelSmall, color = GeminiTextMuted)
                        }
                    }
                }
            }
        }
    }
}

private fun DrawScope.drawPie(spec: ChartSpec, colors: List<Color>) {
    val values = spec.series.first().values
    val total = values.sum()
    val diameter = min(size.width, size.height) * 0.9f
    val topLeft = Offset((size.width - diameter) / 2f, (size.height - diameter) / 2f)
    var start = -90f
    values.forEachIndexed { i, v ->
        if (v <= 0.0) return@forEachIndexed
        val sweep = (v / total * 360.0).toFloat()
        drawArc(colors[i % colors.size], start, sweep, true, topLeft, Size(diameter, diameter))
        start += sweep
    }
}

private fun DrawScope.drawCartesian(spec: ChartSpec, colors: List<Color>, measurer: TextMeasurer, axisStyle: TextStyle, grid: Color) {
    val all = spec.series.flatMap { it.values }
    val low = min(0.0, all.min())
    var high = max(0.0, all.max())
    if (low == high) high = low + 1.0
    val left = 36.dp.toPx()
    val right = 8.dp.toPx()
    val top = 10.dp.toPx()
    val bottom = 22.dp.toPx()
    val plotW = size.width - left - right
    val plotH = size.height - top - bottom
    fun y(v: Double) = (top + plotH - ((v - low) / (high - low) * plotH)).toFloat()
    for (i in 0..4) {
        val v = low + (high - low) * i / 4
        drawLine(grid, Offset(left, y(v)), Offset(size.width - right, y(v)), 1.dp.toPx())
        val label = measurer.measure(formatChartNumber(v), axisStyle.copy(textAlign = TextAlign.End))
        drawText(label, topLeft = Offset(left - 4.dp.toPx() - label.size.width, y(v) - label.size.height / 2f))
    }
    val n = spec.labels.size
    val step = plotW / n
    spec.labels.forEachIndexed { i, text ->
        val shown = if (text.length > 8) text.take(7) + "…" else text
        val label = measurer.measure(shown, axisStyle, maxLines = 1)
        val cx = left + step * (i + 0.5f)
        drawText(label, topLeft = Offset(cx - label.size.width / 2f, size.height - bottom + 4.dp.toPx()))
    }
    if (spec.kind == ChartKind.Bar) drawBars(spec, colors, left, step, ::y) else drawLines(spec, colors, left, step, ::y)
}

private fun DrawScope.drawBars(spec: ChartSpec, colors: List<Color>, left: Float, step: Float, y: (Double) -> Float) {
    val group = step * 0.7f
    val bar = group / spec.series.size
    spec.series.forEachIndexed { si, s ->
        s.values.forEachIndexed { i, v ->
            val x = left + step * i + (step - group) / 2f + bar * si
            val topY = min(y(v), y(0.0))
            val h = max(abs(y(v) - y(0.0)), 1f)
            drawRoundRect(
                colors[si % colors.size], Offset(x, topY), Size(max(bar - 1f, 1f), h),
                cornerRadius = androidx.compose.ui.geometry.CornerRadius(2.dp.toPx()),
            )
        }
    }
}

private fun DrawScope.drawLines(spec: ChartSpec, colors: List<Color>, left: Float, step: Float, y: (Double) -> Float) {
    spec.series.forEachIndexed { si, s ->
        val color = colors[si % colors.size]
        val path = Path()
        s.values.forEachIndexed { i, v ->
            val p = Offset(left + step * (i + 0.5f), y(v))
            if (i == 0) path.moveTo(p.x, p.y) else path.lineTo(p.x, p.y)
        }
        drawPath(path, color, style = Stroke(2.dp.toPx(), cap = StrokeCap.Round, join = StrokeJoin.Round))
        s.values.forEachIndexed { i, v -> drawCircle(color, 3.dp.toPx(), Offset(left + step * (i + 0.5f), y(v))) }
    }
}

@OptIn(ExperimentalLayoutApi::class)
@Composable
private fun ActionsRow(actions: List<RichAction>) {
    val host = LocalRichBlockHost.current
    FlowRow(horizontalArrangement = Arrangement.spacedBy(8.dp), verticalArrangement = Arrangement.spacedBy(8.dp)) {
        actions.forEach { action ->
            val (icon, run) = when (action.kind) {
                RichActionKind.Command -> Icons.Rounded.PlayArrow to { host.onCommand(action.value) }
                RichActionKind.OpenFile -> Icons.Rounded.Description to { host.onOpenFile(action.value) }
                RichActionKind.Prompt -> Icons.Rounded.EditNote to { host.onPrompt(action.value) }
            }
            Surface(
                shape = androidx.compose.foundation.shape.CircleShape,
                color = GeminiSurfaceContainer,
                border = BorderStroke(1.dp, GeminiOutlineVariant),
                modifier = Modifier.clickable(role = Role.Button, onClick = run),
            ) {
                Row(
                    Modifier.height(40.dp).padding(horizontal = 14.dp),
                    verticalAlignment = Alignment.CenterVertically,
                    horizontalArrangement = Arrangement.spacedBy(6.dp),
                ) {
                    Icon(icon, contentDescription = null, tint = GeminiBlue, modifier = Modifier.size(16.dp))
                    PlainText(action.label, style = MaterialTheme.typography.labelLarge, color = GeminiText, maxLines = 1)
                }
            }
        }
    }
}
