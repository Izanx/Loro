package dev.sergiomoral.loro.ui.components

import dev.sergiomoral.loro.util.ModelNames
import androidx.compose.foundation.BorderStroke
import androidx.compose.foundation.layout.Arrangement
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
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.automirrored.rounded.TrendingUp
import androidx.compose.material.icons.rounded.Check
import androidx.compose.material.icons.rounded.Close
import androidx.compose.material.icons.rounded.VerifiedUser
import androidx.compose.material3.Icon
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.Surface
import androidx.compose.runtime.Composable
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.semantics.heading
import androidx.compose.ui.semantics.semantics
import androidx.compose.ui.unit.dp
import dev.sergiomoral.loro.data.PostHistory
import dev.sergiomoral.loro.data.PostProposal
import dev.sergiomoral.loro.data.PostRun
import dev.sergiomoral.loro.data.ScheduledTask
import dev.sergiomoral.loro.ui.i18n.Text
import dev.sergiomoral.loro.ui.i18n.tr
import dev.sergiomoral.loro.ui.theme.GeminiBlue
import dev.sergiomoral.loro.ui.theme.GeminiSurfaceLow
import dev.sergiomoral.loro.ui.theme.GeminiText
import dev.sergiomoral.loro.ui.theme.GeminiTextMuted

/** Where a post applies by itself (given by hand); on hold when it was granted to another model. "" for none. */
internal fun autonomyText(task: ScheduledTask): String {
    val m = task.mandate ?: return ""
    if (m.applyZones.isEmpty()) return ""
    val zones = m.applyZones.joinToString(", ")
    return if (m.applyModel == task.model.orEmpty()) tr("Applies its changes by itself in {}").replace("{}", zones)
    else tr("On hold: it applied by itself in {} with another model; save the post again to grant it to this one").replace("{}", zones)
}

/** The folders the owner typed, as the server keeps them (it checks them again). */
internal fun zonesOf(text: String): List<String> =
    text.split(',').map { it.trim().trim('/') }.filter { it.isNotEmpty() }.distinct()

/** Under the mandate line: the autonomy line and «More room?» with the owner's two answers. */
@OptIn(ExperimentalLayoutApi::class)
@Composable
internal fun PostAutonomy(task: ScheduledTask, onAnswer: (Boolean) -> Unit) {
    autonomyText(task).takeIf { it.isNotEmpty() }?.let {
        Row(horizontalArrangement = Arrangement.spacedBy(4.dp)) {
            Icon(Icons.Rounded.VerifiedUser, null, Modifier.size(14.dp), tint = GeminiTextMuted)
            androidx.compose.material3.Text(it, style = MaterialTheme.typography.labelSmall, color = GeminiTextMuted)
        }
    }
    val proposal: PostProposal = task.proposal ?: return
    Surface(shape = RoundedCornerShape(10.dp), color = GeminiSurfaceLow, border = BorderStroke(1.dp, GeminiBlue)) {
        Column(Modifier.fillMaxWidth().padding(8.dp), verticalArrangement = Arrangement.spacedBy(6.dp)) {
            Row(horizontalArrangement = Arrangement.spacedBy(6.dp), verticalAlignment = Alignment.Top) {
                Icon(Icons.AutoMirrored.Rounded.TrendingUp, null, Modifier.size(18.dp), tint = GeminiBlue)
                androidx.compose.material3.Text(
                    tr("You applied its last {} changes in {} without discarding any. Let it apply there by itself?")
                        .replaceFirst("{}", proposal.runs.toString()).replaceFirst("{}", proposal.zone),
                    style = MaterialTheme.typography.bodySmall, color = GeminiText,
                )
            }
            FlowRow(horizontalArrangement = Arrangement.spacedBy(6.dp)) {
                LoroActionButton(Icons.Rounded.Check, tr("Let it apply in {}").replace("{}", proposal.zone), { onAnswer(true) }, LoroButtonStyle.Primary)
                LoroActionButton(Icons.Rounded.Close, "Not now", { onAnswer(false) })
            }
        }
    }
}

private val OUTCOMES = mapOf(
    "waiting" to "Waiting for your decision", "applied" to "You applied it", "applied_alone" to "Applied by itself",
    "discarded" to "You discarded it", "reported" to "Reported", "failed" to "Failed",
    "stopped" to "Stopped at its time limit", "beyond" to "Went beyond its mandate",
)
private val AUTONOMY_BY = mapOf(
    "owner" to "You changed it", "proposal" to "You accepted a proposal",
    "model_gone" to "Its model is gone: on hold until you grant it again",
)

private fun modelName(id: String) = ModelNames.of(id).ifBlank { tr("Default") }

/** One line of experience: what happened, when, with which model and on what. */
internal fun runLine(run: PostRun): String = buildList {
    add(tr(OUTCOMES[run.outcome] ?: "Failed"))
    add(run.at.replace('T', ' '))
    add(modelName(run.model))
    if (run.files == 1) add(tr("1 file")) else if (run.files > 1) add(tr("{} files").replace("{}", run.files.toString()))
    if (run.zones.isNotEmpty()) add(run.zones.joinToString(", "))
    if (run.verified) add(tr("proven"))
}.joinToString(" · ")

private val AUDITS = mapOf(
    "passed" to "Audit: no problems", "notes" to "Audit: notes", "unresolved" to "Audit: problems found",
    "not_reviewed" to "Audit: could not review",
)

/** What the auditor of another maker said about a run (block 14), or "" when it was not audited. */
internal fun auditLine(run: PostRun): String {
    val audit = run.audit ?: return ""
    val said = AUDITS[audit.state] ?: return ""
    val who = when {
        audit.maker.isBlank() -> ""
        audit.sameMaker -> " (${audit.maker}, ${tr("same maker")})"
        else -> " (${audit.maker})"
    }
    return tr(said) + who
}

/** The three histories of a post: experience, how each model did, and its autonomy. */
@Composable
internal fun PostHistoryDialog(name: String, history: PostHistory, onDismiss: () -> Unit) {
    LoroAlertDialog(
        onDismissRequest = onDismiss,
        title = { androidx.compose.material3.Text("${tr("History")} · $name") },
        text = {
            Column(Modifier.verticalScroll(rememberScrollState()), verticalArrangement = Arrangement.spacedBy(6.dp)) {
                HistorySection("Experience", "What it did and what you did with it. A new model inherits it, and the post is reminded of it.")
                if (history.experience.isEmpty()) Muted(tr("Nothing yet."))
                history.experience.forEach { run ->
                    androidx.compose.material3.Text(runLine(run), style = MaterialTheme.typography.bodySmall, color = GeminiText)
                    if (run.summary.isNotBlank()) Muted("«${run.summary}»")
                    if (run.reason.isNotBlank()) Muted("${tr("Why")}: ${run.reason}")
                    auditLine(run).takeIf { it.isNotEmpty() }?.let {
                        androidx.compose.material3.Text(it, style = MaterialTheme.typography.bodySmall, color = GeminiText)
                    }
                }
                HistorySection("By model", "How each model did in this post.")
                if (history.models.isEmpty()) Muted(tr("Nothing yet."))
                history.models.forEach { (id, m) ->
                    androidx.compose.material3.Text(
                        listOf(modelName(id), tr("{} runs").replace("{}", m.runs.toString()),
                            tr("{} applied").replace("{}", m.applied.toString()),
                            tr("{} discarded").replace("{}", m.discarded.toString()),
                            tr("{} failures").replace("{}", m.failed.toString()),
                            tr("{} proven").replace("{}", m.verified.toString())).plus(
                            if (m.compared > 0) listOf(tr("compared: {} of {} passed").replaceFirst("{}", m.comparedPassed.toString())
                                .replaceFirst("{}", m.compared.toString())) else emptyList()).joinToString(" · "),
                        style = MaterialTheme.typography.bodySmall, color = GeminiText,
                    )
                }
                HistorySection("Autonomy", "Where it may apply by itself, who decided it and for which model. Loro only proposes it.")
                if (history.autonomy.isEmpty()) Muted(tr("It always asks: you have not let it apply anything by itself."))
                history.autonomy.forEach { change ->
                    androidx.compose.material3.Text(
                        listOf(tr(AUTONOMY_BY[change.by] ?: "You changed it"), change.at.replace('T', ' '), modelName(change.model),
                            change.zones.joinToString(", ").ifEmpty { tr("it always asks") }).joinToString(" · "),
                        style = MaterialTheme.typography.bodySmall, color = GeminiText,
                    )
                }
            }
        },
        confirmButton = { LoroTextButton(onClick = onDismiss) { Text("Close") } },
    )
}

@Composable
private fun HistorySection(title: String, note: String) {
    Text(title, Modifier.padding(top = 6.dp).semantics { heading() }, style = MaterialTheme.typography.titleSmall, color = GeminiText)
    Text(note, style = MaterialTheme.typography.labelSmall, color = GeminiTextMuted)
}

@Composable
private fun Muted(text: String) {
    androidx.compose.material3.Text(text, style = MaterialTheme.typography.labelSmall, color = GeminiTextMuted)
}
