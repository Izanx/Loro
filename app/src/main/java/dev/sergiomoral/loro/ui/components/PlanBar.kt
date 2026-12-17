package dev.sergiomoral.loro.ui.components

import dev.sergiomoral.loro.ui.foldIcon
import dev.sergiomoral.loro.ui.rememberPersistentBoolean
import androidx.compose.ui.semantics.Role

import androidx.compose.foundation.BorderStroke
import androidx.compose.foundation.clickable
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.heightIn
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.width
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.foundation.verticalScroll
import androidx.compose.material.icons.Icons
import androidx.compose.material3.Icon
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.Surface
import androidx.compose.runtime.Composable
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.saveable.rememberSaveable
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.text.style.TextOverflow
import androidx.compose.ui.unit.dp
import dev.sergiomoral.loro.data.ChecklistStep
import dev.sergiomoral.loro.ui.i18n.tr
import dev.sergiomoral.loro.ui.theme.GeminiBlue
import dev.sergiomoral.loro.ui.theme.GeminiError
import dev.sergiomoral.loro.ui.theme.GeminiOutlineVariant
import dev.sergiomoral.loro.ui.theme.GeminiSurfaceLow
import dev.sergiomoral.loro.ui.theme.GeminiText
import dev.sergiomoral.loro.ui.theme.GeminiTextMuted

/** Engines say «completed» or «done» for a finished step. */
internal fun ChecklistStep.isDone(): Boolean = status.equals("done", true) || status.equals("completed", true)

/** Whether the plan still deserves a place above the composer. */
internal fun planPending(steps: List<ChecklistStep>, working: Boolean): Boolean =
    steps.isNotEmpty() && (working || steps.any { !it.isDone() })

private fun ChecklistStep.mark(): String = when {
    isDone() -> "✓"
    status.equals("in_progress", true) -> "▶"
    status.equals("failed", true) -> "✕"
    else -> "○"
}

/** The plan of the work in hand, collapsed to the current step; tap to see all of it. */
@Composable
fun PlanBar(steps: List<ChecklistStep>, working: Boolean) {
    var open by rememberPersistentBoolean("plan_bar_open", false)
    if (!planPending(steps, working)) return
    val current = steps.firstOrNull { it.status.equals("in_progress", true) } ?: steps.firstOrNull { !it.isDone() }
    Surface(
        shape = RoundedCornerShape(18.dp),
        color = GeminiSurfaceLow,
        border = BorderStroke(1.dp, GeminiOutlineVariant),
        modifier = Modifier.fillMaxWidth(),
    ) {
        Column(Modifier.padding(horizontal = 12.dp, vertical = 8.dp), verticalArrangement = Arrangement.spacedBy(4.dp)) {
            Row(Modifier.fillMaxWidth().clickable(role = Role.Button) { open = !open }, verticalAlignment = Alignment.CenterVertically) {
                androidx.compose.material3.Text(
                    "${tr("Steps")} ${steps.count { it.isDone() }}/${steps.size}",
                    style = MaterialTheme.typography.labelMedium, color = GeminiBlue,
                )
                Spacer(Modifier.width(8.dp))
                androidx.compose.material3.Text(
                    if (open) "" else current?.title.orEmpty(), Modifier.weight(1f), maxLines = 1,
                    overflow = TextOverflow.Ellipsis, style = MaterialTheme.typography.bodySmall, color = GeminiTextMuted,
                )
                Icon(foldIcon(!open), tr("Expand"), tint = GeminiTextMuted)
            }
            if (open) Column(Modifier.heightIn(max = 160.dp).verticalScroll(rememberScrollState())) {
                steps.forEach { step ->
                    androidx.compose.material3.Text(
                        "${step.mark()} ${step.title}", style = MaterialTheme.typography.bodySmall,
                        color = when {
                            step.isDone() -> GeminiTextMuted
                            step.status.equals("failed", true) -> GeminiError
                            step.status.equals("in_progress", true) -> GeminiBlue
                            else -> GeminiText
                        },
                    )
                }
            }
        }
    }
}
