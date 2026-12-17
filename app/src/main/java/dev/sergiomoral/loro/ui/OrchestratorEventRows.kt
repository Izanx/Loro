package dev.sergiomoral.loro.ui

import androidx.compose.foundation.BorderStroke
import androidx.compose.ui.semantics.Role
import androidx.compose.foundation.clickable
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.heightIn
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.shape.CircleShape
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.automirrored.rounded.Assignment
import androidx.compose.material.icons.automirrored.rounded.CallMerge
import androidx.compose.material.icons.automirrored.rounded.Chat
import androidx.compose.material.icons.automirrored.rounded.FactCheck
import androidx.compose.material.icons.automirrored.rounded.HelpOutline
import androidx.compose.material.icons.automirrored.rounded.Reply
import androidx.compose.material.icons.automirrored.rounded.StickyNote2
import androidx.compose.material.icons.rounded.Gavel
import androidx.compose.material.icons.rounded.PanTool
import androidx.compose.material.icons.rounded.Person
import androidx.compose.material.icons.rounded.TaskAlt
import androidx.compose.material.icons.rounded.TimerOff
import androidx.compose.material.icons.rounded.Block
import androidx.compose.material.icons.rounded.CheckCircle
import androidx.compose.material.icons.rounded.Commit
import androidx.compose.material.icons.rounded.Error
import androidx.compose.material.icons.rounded.HourglassTop
import androidx.compose.material.icons.rounded.RestartAlt
import androidx.compose.material.icons.rounded.StopCircle
import androidx.compose.material.icons.rounded.SwapHoriz
import androidx.compose.material.icons.rounded.Warning
import androidx.compose.material3.Icon
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.Surface
import dev.sergiomoral.loro.ui.i18n.Text
import androidx.compose.runtime.Composable
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.clip
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.graphics.vector.ImageVector
import androidx.compose.ui.text.AnnotatedString
import androidx.compose.ui.text.style.TextOverflow
import androidx.compose.ui.unit.dp
import dev.sergiomoral.loro.data.AgentStep
import dev.sergiomoral.loro.ui.i18n.tr
import dev.sergiomoral.loro.ui.theme.GeminiBg
import dev.sergiomoral.loro.ui.theme.GeminiBlue
import dev.sergiomoral.loro.ui.theme.GeminiError
import dev.sergiomoral.loro.ui.theme.GeminiOutlineVariant
import dev.sergiomoral.loro.ui.theme.GeminiSuccess
import dev.sergiomoral.loro.ui.theme.GeminiSurfaceLow
import dev.sergiomoral.loro.ui.theme.GeminiText
import dev.sergiomoral.loro.ui.theme.GeminiTextMuted
import dev.sergiomoral.loro.ui.theme.GeminiWarning
import dev.sergiomoral.loro.ui.theme.LoroMono

/**
 * CAP-11: the orchestrator's events of one answer, one short line each. A tap opens the full text and its
 * files; the chip opens the task (instruction, full report and the executor's conversation).
 */
@Composable
internal fun OrchestratorEventRows(
    events: List<AgentStep>,
    onOpenTask: (String) -> Unit,
    onOpenFile: (String) -> Unit,
    onOpenDiff: (String) -> Unit,
) {
    Column(verticalArrangement = Arrangement.spacedBy(2.dp), modifier = Modifier.fillMaxWidth()) {
        events.forEach { event -> EventRow(event, onOpenTask, onOpenFile, onOpenDiff) }
    }
}

@Composable
private fun EventRow(
    event: AgentStep,
    onOpenTask: (String) -> Unit,
    onOpenFile: (String) -> Unit,
    onOpenDiff: (String) -> Unit,
) {
    val expandable = event.rawDetail.isNotBlank() || event.paths.isNotEmpty()
    var open by rememberMessageBoolean("event:${event.index}")
    Column(Modifier.fillMaxWidth()) {
        Row(
            verticalAlignment = Alignment.CenterVertically,
            horizontalArrangement = Arrangement.spacedBy(6.dp),
            modifier = Modifier.fillMaxWidth().heightIn(min = 32.dp),
        ) {
            Row(
                verticalAlignment = Alignment.CenterVertically,
                horizontalArrangement = Arrangement.spacedBy(8.dp),
                modifier = Modifier
                    .weight(1f)
                    .clip(RoundedCornerShape(8.dp))
                    .then(if (expandable) Modifier.clickable(role = Role.Button) { open = !open } else Modifier)
                    .padding(horizontal = 4.dp, vertical = 4.dp),
            ) {
                Icon(eventIcon(event.toolName), contentDescription = null, tint = toneColor(event.tone), modifier = Modifier.size(15.dp))
                // Material Text: the line holds the task the principal wrote, which is never translated.
                androidx.compose.material3.Text(
                    text = if (event.note.isBlank()) event.title else "${event.title} · ${event.note}",
                    style = MaterialTheme.typography.labelMedium,
                    color = GeminiTextMuted,
                    maxLines = 2,
                    overflow = TextOverflow.Ellipsis,
                    modifier = Modifier.weight(1f),
                )
                if (expandable) {
                    Icon(
                        imageVector = foldIcon(open),
                        contentDescription = tr("Expand"),
                        tint = GeminiTextMuted,
                        modifier = Modifier.size(15.dp),
                    )
                }
            }
            if (event.delegationId.isNotBlank()) TaskChip { onOpenTask(event.delegationId) }
        }
        if (open) EventDetail(event, onOpenFile, onOpenDiff)
    }
}

@Composable
private fun TaskChip(onClick: () -> Unit) {
    Surface(
        shape = CircleShape,
        color = GeminiSurfaceLow,
        border = BorderStroke(1.dp, GeminiOutlineVariant),
        modifier = Modifier.clip(CircleShape).clickable(role = Role.Button, onClick = onClick),
    ) {
        Row(
            verticalAlignment = Alignment.CenterVertically,
            horizontalArrangement = Arrangement.spacedBy(4.dp),
            modifier = Modifier.padding(horizontal = 10.dp, vertical = 5.dp),
        ) {
            Icon(Icons.AutoMirrored.Rounded.Assignment, contentDescription = null, tint = GeminiBlue, modifier = Modifier.size(13.dp))
            Text("View task", style = MaterialTheme.typography.labelSmall, color = GeminiBlue, maxLines = 1, softWrap = false)
        }
    }
}

@Composable
private fun EventDetail(event: AgentStep, onOpenFile: (String) -> Unit, onOpenDiff: (String) -> Unit) {
    val clipboard = loroClipboard()
    Surface(
        shape = RoundedCornerShape(10.dp),
        color = GeminiBg,
        border = BorderStroke(1.dp, GeminiOutlineVariant),
        modifier = Modifier.fillMaxWidth().padding(start = 23.dp, top = 2.dp, bottom = 4.dp),
    ) {
        Column(Modifier.padding(8.dp), verticalArrangement = Arrangement.spacedBy(6.dp)) {
            if (event.rawDetail.isNotBlank()) {
                StepBlock("Full text", event.rawDetail, GeminiText, prose = true) { clipboard.setText(AnnotatedString(event.rawDetail)) }
            }
            event.paths.forEach { path ->
                Row(verticalAlignment = Alignment.CenterVertically, horizontalArrangement = Arrangement.spacedBy(4.dp)) {
                    androidx.compose.material3.Text(
                        path, style = MaterialTheme.typography.labelSmall, fontFamily = LoroMono, color = GeminiBlue,
                        maxLines = 1, overflow = TextOverflow.Ellipsis,
                        modifier = Modifier.weight(1f).clip(RoundedCornerShape(6.dp)).clickable(role = Role.Button) { onOpenFile(path) }.padding(vertical = 6.dp),
                    )
                    androidx.compose.material3.Text(
                        DIFF_LABEL, style = MaterialTheme.typography.labelSmall, color = GeminiBlue,
                        modifier = Modifier.clip(CircleShape).clickable(role = Role.Button) { onOpenDiff(path) }.padding(horizontal = 8.dp, vertical = 6.dp),
                    )
                }
            }
        }
    }
}

private fun eventIcon(name: String): ImageVector = when (name) {
    "orch_delegation" -> Icons.AutoMirrored.Rounded.Assignment
    "orch_done" -> Icons.Rounded.CheckCircle
    "orch_warning" -> Icons.Rounded.Warning
    "orch_error" -> Icons.Rounded.Error
    "orch_blocked" -> Icons.Rounded.Block
    "orch_stopped" -> Icons.Rounded.StopCircle
    "orch_waiting" -> Icons.Rounded.HourglassTop
    "orch_merge" -> Icons.AutoMirrored.Rounded.CallMerge
    "orch_commit" -> Icons.Rounded.Commit
    "orch_switch" -> Icons.Rounded.SwapHoriz
    "orch_context" -> Icons.Rounded.RestartAlt
    // CAP-13: the team's own lines
    "orch_team_note" -> Icons.AutoMirrored.Rounded.StickyNote2
    "orch_team_question" -> Icons.AutoMirrored.Rounded.HelpOutline
    "orch_team_answer" -> Icons.AutoMirrored.Rounded.Reply
    "orch_team_message" -> Icons.AutoMirrored.Rounded.Chat
    "orch_team_owner" -> Icons.Rounded.PanTool
    "orch_team_owner_answer" -> Icons.Rounded.Person
    "orch_team_timeout" -> Icons.Rounded.TimerOff
    "orch_team_decision" -> Icons.Rounded.Gavel
    "orch_team_closed" -> Icons.Rounded.TaskAlt
    else -> Icons.AutoMirrored.Rounded.FactCheck
}

@Composable
private fun toneColor(tone: String): Color = when (tone) {
    "success" -> GeminiSuccess
    "warning" -> GeminiWarning
    "error" -> GeminiError
    else -> GeminiBlue
}

/** The same word in both languages. */
private const val DIFF_LABEL = "Diff"
