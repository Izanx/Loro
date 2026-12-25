package dev.sergiomoral.loro.ui.components

import dev.sergiomoral.loro.util.ModelNames
import androidx.compose.foundation.BorderStroke
import androidx.compose.foundation.clickable
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.ExperimentalLayoutApi
import androidx.compose.foundation.layout.FlowRow
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.foundation.verticalScroll
import androidx.compose.material.icons.rounded.CompareArrows
import androidx.compose.material.icons.rounded.Add
import androidx.compose.material.icons.rounded.Stop
import androidx.compose.material.icons.rounded.Close
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.rounded.Check
import androidx.compose.material3.CircularProgressIndicator
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.Surface
import androidx.compose.runtime.Composable
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.rememberCoroutineScope
import androidx.compose.runtime.saveable.rememberSaveable
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.semantics.Role
import androidx.compose.ui.semantics.heading
import androidx.compose.ui.semantics.semantics
import androidx.compose.ui.unit.dp
import dev.sergiomoral.loro.data.ComparisonReport
import dev.sergiomoral.loro.data.Comparisons
import dev.sergiomoral.loro.data.ModelItem
import dev.sergiomoral.loro.data.conclusionText
import dev.sergiomoral.loro.network.LoroApiClient
import dev.sergiomoral.loro.ui.i18n.Text
import dev.sergiomoral.loro.ui.i18n.tr
import dev.sergiomoral.loro.ui.theme.GeminiError
import dev.sergiomoral.loro.ui.theme.GeminiOutlineVariant
import dev.sergiomoral.loro.ui.theme.GeminiSurfaceContainer
import dev.sergiomoral.loro.ui.theme.GeminiSurfaceLow
import dev.sergiomoral.loro.ui.theme.GeminiText
import dev.sergiomoral.loro.ui.theme.GeminiTextMuted
import kotlinx.coroutines.CancellationException
import kotlinx.coroutines.delay
import kotlinx.coroutines.launch

/** `{}` filled in order (the dictionary keeps the placeholders). */
internal fun fillIn(key: String, vararg values: Any): String =
    values.fold(tr(key)) { text, value -> text.replaceFirst("{}", value.toString()) }

/** One line per model of a report: passed, minutes and tokens; the winner marked. */
internal fun figureLines(report: ComparisonReport): List<Pair<String, Boolean>> = report.sides.map { side ->
    val f = report.verdict.figures[side.key]
    val text = if (f == null) tr("not measured") else
        fillIn("{} of {} passed · {} min each · {} tokens each", f.passed, f.runs, f.minutesEach, f.tokensEach)
    val won = report.verdict.winner == side.key
    "${if (won) "★ " else ""}${side.label}: $text" to won
}

/** «Compare models» in Bots (block 11): Loro replays some of your tasks with two models and runs their checks. */
@Composable
internal fun ModelComparisonSection(
    api: LoroApiClient.Maintenance,
    project: String,
    engines: List<Pair<String, String>>,
    activeEngine: String,
) {
    var data by remember { mutableStateOf<Comparisons?>(null) }
    var error by remember { mutableStateOf("") }
    var asking by remember { mutableStateOf(false) }
    val scope = rememberCoroutineScope()

    fun act(block: suspend () -> Unit) {
        scope.launch {
            try {
                error = ""
                block()
                data = api.comparisons()
            } catch (e: CancellationException) {
                throw e
            } catch (e: Exception) {
                error = e.message.orEmpty()
            }
        }
    }

    LaunchedEffect(Unit) { data = api.comparisons() }
    // While one runs, its progress is read again every few seconds.
    // A loop and not one read per change: a read whose progress had not moved never started the next one (REV10-B9).
    LaunchedEffect(data?.running != null) {
        while (data?.running != null) {
            delay(4000)
            data = api.comparisons() ?: data
        }
    }
    val shown = data ?: return
    Column(verticalArrangement = Arrangement.spacedBy(10.dp)) {
        val running = shown.running
        PanelSectionHead(Icons.Rounded.CompareArrows, "Compare models") {
            if (running == null) LoroActionButton(Icons.Rounded.Add, "Compare two models", { asking = true })
        }
        PanelExplanation("Loro repeats some of your recent tasks with two models, in copies of the project, and runs the checks those tasks passed. The first time it only calibrates what it costs. It spends quota of both.")
        SwitchRow(
            "Try new models at night",
            "When an engine brings a model Loro did not know, it compares it that night with the one you use, and the morning report says how it went. It changes nothing without you.",
            shown.enabled,
        ) { on -> act { api.setCompareNewModels(on) } }
        if (error.isNotEmpty()) androidx.compose.material3.Text(error, color = GeminiError)
        if (running != null) {
            Row(verticalAlignment = Alignment.CenterVertically, horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                CircularProgressIndicator(Modifier.size(16.dp), strokeWidth = 2.dp)
                androidx.compose.material3.Text(
                    fillIn("Comparing: {} of {} runs", running.done, if (running.total > 0) running.total else "…"),
                    Modifier.weight(1f), color = GeminiText,
                )
                LoroActionButton(Icons.Rounded.Stop, "Stop", { act { api.stopComparison() } })
            }
        }
        if (shown.reports.isEmpty()) Text("No comparisons yet.", style = MaterialTheme.typography.bodyMedium, color = GeminiTextMuted)
        shown.reports.forEach { report -> ComparisonCard(report) { accept -> act { api.answerComparison(report.id, accept) } } }
    }
    if (asking) {
        CompareDialog(api, project, engines, activeEngine, onDismiss = { asking = false }) { a, b, cases ->
            asking = false
            act { api.startComparison(project, a, b, cases) }
        }
    }
}

@OptIn(ExperimentalLayoutApi::class)
@Composable
private fun ComparisonCard(report: ComparisonReport, onAnswer: (Boolean) -> Unit) {
    var open by rememberSaveable(report.id) { mutableStateOf(false) }
    Surface(shape = RoundedCornerShape(16.dp), color = GeminiSurfaceContainer, border = BorderStroke(1.dp, GeminiOutlineVariant)) {
        Column(Modifier.fillMaxWidth().padding(14.dp), verticalArrangement = Arrangement.spacedBy(4.dp)) {
            // Engine and model names: never translated.
            androidx.compose.material3.Text(report.sides.joinToString(" · vs · ") { it.label },
                style = MaterialTheme.typography.titleSmall, color = GeminiText)
            androidx.compose.material3.Text(
                listOf(report.started.replace('T', ' '), report.project.substringAfterLast('/'),
                    tr(if (report.origin == "new_model") "New model" else "You asked for it"),
                    tr(conclusionText(report.verdict.conclusion))).joinToString(" · "),
                style = MaterialTheme.typography.labelSmall, color = GeminiTextMuted,
            )
            if (report.headline.isNotBlank()) androidx.compose.material3.Text(report.headline, color = GeminiText)
            figureLines(report).forEach { (line, won) ->
                androidx.compose.material3.Text(line, style = MaterialTheme.typography.bodySmall, color = if (won) GeminiText else GeminiTextMuted)
            }
            androidx.compose.material3.Text(
                (if (open) "▾ " else "▸ ") + tr("Method and cases"),
                Modifier.clickable(role = Role.Button) { open = !open }.padding(vertical = 6.dp),
                style = MaterialTheme.typography.labelMedium, color = GeminiTextMuted,
            )
            if (open) MethodLines(report)
            val proposal = report.proposal
            if (proposal?.state == "open") {
                Surface(shape = RoundedCornerShape(12.dp), color = GeminiSurfaceLow) {
                    Column(Modifier.fillMaxWidth().padding(10.dp), verticalArrangement = Arrangement.spacedBy(4.dp)) {
                        androidx.compose.material3.Text(
                            fillIn("Loro proposes using {} in: {}.", ModelNames.of(proposal.model).ifBlank { tr("Default") }, proposal.posts.joinToString(", ") { it.name }),
                            color = GeminiText,
                        )
                        FlowRow(horizontalArrangement = Arrangement.spacedBy(6.dp)) {
                            LoroActionButton(Icons.Rounded.Check, "Use it in those posts", { onAnswer(true) }, LoroButtonStyle.Primary)
                            LoroActionButton(Icons.Rounded.Close, "Not now", { onAnswer(false) })
                        }
                    }
                }
            } else if (proposal?.state == "adopted") {
                Text("You accepted it.", style = MaterialTheme.typography.labelSmall, color = GeminiTextMuted)
            }
        }
    }
}

@Composable
private fun MethodLines(report: ComparisonReport) {
    val muted = MaterialTheme.typography.bodySmall
    androidx.compose.material3.Text(
        fillIn("{} cases, {} repetitions each, in copies of the project. A run passes when it changed files and the checks the original task passed still pass.",
            report.cases.size, report.repetitions), style = muted, color = GeminiTextMuted,
    )
    androidx.compose.material3.Text(
        fillIn("Left out: {} without a check Loro can repeat, {} whose check fails even on the original.", report.leftOut, report.notReproducible),
        style = muted, color = GeminiTextMuted,
    )
    report.cases.forEach { case ->
        androidx.compose.material3.Text("• «${case.request}» · ${case.checks.joinToString(", ")}", style = muted, color = GeminiTextMuted)
    }
    Text("Not measured: how good the code is beyond the checks, and tasks without a check.", style = muted, color = GeminiTextMuted)
}

@Composable
private fun CompareDialog(
    api: LoroApiClient.Maintenance,
    project: String,
    engines: List<Pair<String, String>>,
    activeEngine: String,
    onDismiss: () -> Unit,
    onStart: (Pair<String, String>, Pair<String, String>, Int) -> Unit,
) {
    var engineA by rememberSaveable { mutableStateOf(activeEngine) }
    var modelA by rememberSaveable { mutableStateOf("") }
    var engineB by rememberSaveable { mutableStateOf(activeEngine) }
    var modelB by rememberSaveable { mutableStateOf("") }
    var cases by rememberSaveable { mutableStateOf(4) }
    LoroAlertDialog(
        onDismissRequest = onDismiss,
        title = { Text("Compare two models") },
        text = {
            Column(Modifier.verticalScroll(rememberScrollState()), verticalArrangement = Arrangement.spacedBy(8.dp)) {
                androidx.compose.material3.Text(
                    fillIn("With the tasks of {} that passed a check. Each one runs twice per model.", project.substringAfterLast('/')),
                    style = MaterialTheme.typography.bodySmall, color = GeminiTextMuted,
                )
                SidePicker("A", api, engines, engineA, { engineA = it; modelA = "" }, modelA) { modelA = it }
                SidePicker("B", api, engines, engineB, { engineB = it; modelB = "" }, modelB) { modelB = it }
                Text("How many tasks (1 to 6)", style = MaterialTheme.typography.labelMedium, color = GeminiText)
                LoroSegmented((1..6).map { it.toString() to it.toString() }, cases.toString(), { cases = it.toInt() })
            }
        },
        dismissButton = { LoroTextButton(onClick = onDismiss) { Text("Cancel") } },
        confirmButton = {
            LoroTextButton(style = LoroButtonStyle.Primary, enabled = engineA != engineB || modelA != modelB,
                onClick = { onStart(engineA to modelA, engineB to modelB, cases) }) { Text("Compare") }
        },
    )
}

@Composable
private fun SidePicker(
    side: String,
    api: LoroApiClient.Maintenance,
    engines: List<Pair<String, String>>,
    engine: String,
    onEngine: (String) -> Unit,
    model: String,
    onModel: (String) -> Unit,
) {
    var models by remember { mutableStateOf(emptyList<ModelItem>()) }
    var menu by remember { mutableStateOf(false) }
    LaunchedEffect(engine) { models = api.modelsOf(engine).orEmpty() }
    androidx.compose.material3.Text("${tr("Engine")} $side", style = MaterialTheme.typography.labelMedium, color = GeminiText)
    LoroSegmented(engines, engine, onEngine)
    Box {
        LoroTextButton(onClick = { menu = true }) {
            androidx.compose.material3.Text(
                "${tr("Model")} $side: " + (models.firstOrNull { it.id == model }?.name ?: model.ifBlank { tr("Default") }), maxLines = 1,
            )
        }
        LoroDropdownMenu(menu, { menu = false }) {
            LoroMenuItem(tr("Default"), Icons.Rounded.Check, { onModel(""); menu = false })
            models.forEach { item -> LoroMenuItem(item.name, Icons.Rounded.Check, { onModel(item.id); menu = false }) }
        }
    }
}
