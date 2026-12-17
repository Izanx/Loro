package dev.sergiomoral.loro.ui.components

import dev.sergiomoral.loro.ui.foldIcon
import androidx.compose.foundation.BorderStroke
import androidx.compose.foundation.background
import androidx.compose.foundation.border
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.shape.CircleShape
import androidx.compose.material.icons.rounded.Groups
import androidx.compose.material.icons.rounded.Insights
import androidx.compose.material.icons.rounded.Memory
import androidx.compose.material.icons.rounded.PersonSearch
import androidx.compose.material3.ExperimentalMaterial3Api
import androidx.compose.material3.PlainTooltip
import androidx.compose.material3.TooltipBox
import androidx.compose.material3.TooltipDefaults
import androidx.compose.material3.rememberTooltipState
import androidx.compose.ui.draw.clip
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.graphics.vector.ImageVector
import androidx.compose.ui.semantics.Role
import androidx.compose.ui.semantics.clearAndSetSemantics
import androidx.compose.ui.semantics.contentDescription
import androidx.compose.ui.semantics.semantics
import androidx.compose.ui.semantics.stateDescription
import androidx.compose.ui.platform.LocalConfiguration
import androidx.compose.foundation.clickable
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.ExperimentalLayoutApi
import androidx.compose.foundation.layout.FlowRow
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.heightIn
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.layout.width
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.verticalScroll
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.rounded.Close
import androidx.compose.material.icons.rounded.Shield
import androidx.compose.material3.Icon
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.Surface
import androidx.compose.runtime.Composable
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.SideEffect
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableLongStateOf
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.text.style.TextOverflow
import androidx.compose.ui.unit.dp
import dev.sergiomoral.loro.data.BatchSummary
import dev.sergiomoral.loro.data.ContextGauge
import dev.sergiomoral.loro.data.CompactHint
import dev.sergiomoral.loro.data.EngineItem
import dev.sergiomoral.loro.data.TeamPermission
import dev.sergiomoral.loro.data.TeamRow
import dev.sergiomoral.loro.ui.OrchestratorStatus
import dev.sergiomoral.loro.ui.hasUnhiddenTeamPermission
import dev.sergiomoral.loro.ui.PermissionButtons
import dev.sergiomoral.loro.ui.PrincipalContext
import dev.sergiomoral.loro.ui.batchLine
import dev.sergiomoral.loro.ui.teamQuietMinutes
import dev.sergiomoral.loro.ui.teamRowParts
import dev.sergiomoral.loro.ui.i18n.Text
import dev.sergiomoral.loro.ui.i18n.tr
import dev.sergiomoral.loro.ui.theme.GeminiBlue
import dev.sergiomoral.loro.ui.theme.GeminiError
import dev.sergiomoral.loro.ui.theme.GeminiOutlineVariant
import dev.sergiomoral.loro.ui.theme.GeminiSurfaceContainer
import dev.sergiomoral.loro.ui.theme.GeminiSurfaceLow
import dev.sergiomoral.loro.ui.theme.GeminiText
import dev.sergiomoral.loro.ui.theme.GeminiTextMuted
import dev.sergiomoral.loro.ui.theme.GeminiWarning
import dev.sergiomoral.loro.ui.theme.LoroMono
import kotlinx.coroutines.delay

/** Over the composer in the orchestrator: who is working, how full the principal's conversation is (C-48),
 * and the quick actions. «Compact» and «Continue in a new conversation» ask first with tasks in the background. */
@OptIn(ExperimentalLayoutApi::class)
@Composable
internal fun OrchestratorBar(
    status: OrchestratorStatus, engines: List<EngineItem>, busy: Boolean, onReview: (String) -> Unit,
    principal: PrincipalContext = PrincipalContext(),
    onShorten: (kind: String, confirm: Boolean) -> Unit = { _, _ -> },
    onDismissHint: () -> Unit = {},
    onCancelConfirm: () -> Unit = {},
    batches: List<BatchSummary> = emptyList(),
    team: List<TeamRow> = emptyList(),
    /** C-92: the rows of the executors, unfolded under «Working in the background». */
    onStopTask: (id: String, reason: String) -> Unit = { _, _ -> },
    onOpenTask: (String) -> Unit = {},
    onAnswerPermission: (requestId: String, approved: Boolean, sending: () -> Unit, done: () -> Unit) -> Unit = { _, _, _, _ -> },
    /** 67: «Several versions»: first the confirmation with [versionsPreview], then the run. */
    onVersions: () -> Unit = {},
    versionsPreview: dev.sergiomoral.loro.data.VersionsPreview? = null,
    onVersionsConfirm: (Int, String) -> Unit = { _, _ -> },
    onVersionsDismiss: () -> Unit = {},
) {
    var now by remember { mutableLongStateOf(System.currentTimeMillis()) }
    var asking by remember { mutableStateOf<String?>(null) }
    var showMeter by remember { mutableStateOf(false) }
    var confirming by remember { mutableStateOf<String?>(null) }
    val canCompact = principal.hint?.canCompact ?: principal.canCompact
    fun shorten(kind: String) {
        showMeter = false
        if (busy) return
        if (status.background > 0) confirming = kind else onShorten(kind, false)
    }
    LaunchedEffect(status.phase) {
        while (status.phase != OrchestratorStatus.Phase.IDLE) {
            now = System.currentTimeMillis()
            delay(1_000)
        }
    }
    val line = statusLine(status, engines, team.size)
    Column(Modifier.fillMaxWidth().padding(bottom = 6.dp)) {
        // C-92: one piece. With executors in the background the line folds their rows (remembered; folded by default).
        BackgroundTasks(
            line = line,
            elapsedMs = if (status.sinceMs > 0) now - status.sinceMs else null, team = team, engines = engines,
            onStopTask = onStopTask, onOpenTask = onOpenTask, onAnswerPermission = onAnswerPermission,
        )
        principal.hint?.let { PrincipalHint(it, onDismissHint, ::shorten) }
        // C-68: the quota of each participant and the actions as icon buttons share one line when they fit
        // (two at most on a phone); each group stays whole and the actions go to the right.
        FlowRow(
            modifier = Modifier.fillMaxWidth(),
            horizontalArrangement = Arrangement.SpaceBetween,
            verticalArrangement = Arrangement.spacedBy(4.dp),
        ) {
            FlowRow(
                modifier = Modifier.align(Alignment.CenterVertically),
                horizontalArrangement = Arrangement.spacedBy(4.dp),
                verticalArrangement = Arrangement.spacedBy(4.dp),
            ) {
                principal.gauge?.let { gauge -> PrincipalGaugeButton(gauge) { showMeter = true } }
                BatchesButton(batches)
                OrchestratorIconButton(tr("Second opinion"), Icons.Rounded.PersonSearch, onClick = { if (!busy) asking = "second_opinion" })
                OrchestratorIconButton(tr("Committee"), Icons.Rounded.Groups, onClick = { if (!busy) asking = "committee" })
                VersionsButton(busy, versionsPreview, engines, onVersions, onVersionsConfirm, onVersionsDismiss)
            }
        }
    }
    if (showMeter) {
        val gauge = principal.gauge
        LoroAlertDialog(
            onDismissRequest = { showMeter = false },
            title = { Text("Principal's conversation") },
            text = {
                Column(verticalArrangement = Arrangement.spacedBy(8.dp)) {
                    if (gauge != null) Text("${gauge.tokens / 1000}k / ${gauge.window / 1000}k tokens (${gauge.percent} %)")
                    Text("Each turn the principal rereads its whole conversation. Compacting it, or continuing in a new conversation that starts with a summary, makes each turn cheaper.",
                        style = MaterialTheme.typography.bodySmall, color = GeminiTextMuted)
                    if (canCompact) LoroTextButton(style = LoroButtonStyle.Primary, onClick = { shorten("compact") }) { Text("Compact") }
                }
            },
            confirmButton = { LoroTextButton(onClick = { shorten("new_conversation") }) { Text("Continue in a new conversation") } },
            dismissButton = { LoroTextButton(onClick = { showMeter = false }) { Text("Close") } },
        )
    }
    (confirming ?: principal.confirm)?.let { kind ->
        ShortenConfirmation(
            kind = kind,
            onClose = { confirming = null; onCancelConfirm() },
            onConfirm = { confirming = null; onShorten(kind, true) },
        )
    }
    asking?.let { kind ->
        LoroAlertDialog(
            onDismissRequest = { asking = null },
            title = { Text(if (kind == "second_opinion") "Second opinion" else "Committee") },
            text = {
                Text(
                    if (kind == "second_opinion") "Another engine reviews it without changing anything. It uses an extra turn of that engine."
                    else "Two different engines review it without changing anything. It uses extra turns of both."
                )
            },
            confirmButton = { LoroTextButton(style = LoroButtonStyle.Primary, onClick = { asking = null; onReview(kind) }) { Text("Ask") } },
            dismissButton = { LoroTextButton(onClick = { asking = null }) { Text("Cancel") } },
        )
    }
}

@OptIn(ExperimentalLayoutApi::class)
@Composable
private fun PrincipalHint(hint: CompactHint, onDismiss: () -> Unit, onShorten: (String) -> Unit) {
    // Folded: one line with what it is and the close button, always on screen. Unfolded: why, and the two actions.
    // It can also be dragged sideways to send it away.
    var open by remember { mutableStateOf(false) }
    Surface(
        shape = RoundedCornerShape(14.dp), color = GeminiSurfaceContainer, border = BorderStroke(1.dp, GeminiOutlineVariant),
        modifier = Modifier.fillMaxWidth().padding(bottom = 6.dp).swipeAway(onDismiss),
    ) {
        Column(Modifier.padding(start = 12.dp, end = 2.dp, bottom = if (open) 8.dp else 0.dp)) {
            Row(verticalAlignment = Alignment.CenterVertically) {
                Row(
                    Modifier.weight(1f).clip(RoundedCornerShape(10.dp)).clickable(role = Role.Button) { open = !open }.padding(vertical = 10.dp),
                    verticalAlignment = Alignment.CenterVertically, horizontalArrangement = Arrangement.spacedBy(6.dp),
                ) {
                    Text(tr("Long conversation") + " · ${hint.percent} %", style = MaterialTheme.typography.labelLarge, color = GeminiText,
                        maxLines = 1, overflow = TextOverflow.Ellipsis, modifier = Modifier.weight(1f, fill = false))
                    Icon(foldIcon(open), null, Modifier.size(18.dp), tint = GeminiTextMuted)
                }
                NamedIconButton(name = tr("Close notice"), onClick = onDismiss) {
                    Icon(Icons.Rounded.Close, contentDescription = tr("Close notice"), tint = GeminiTextMuted, modifier = Modifier.size(18.dp))
                }
            }
            if (open) {
                Text("The principal already carries ${hint.tokens / 1000}k tokens (${hint.percent} %) and rereads them every turn.",
                    Modifier.padding(end = 10.dp, bottom = 6.dp), style = MaterialTheme.typography.bodySmall, color = GeminiTextMuted)
                FlowRow(horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                    if (hint.canCompact) LoroTextButton(style = LoroButtonStyle.Primary, onClick = { onShorten("compact") }) { Text("Compact") }
                    LoroTextButton(onClick = { onShorten("new_conversation") }) { Text("Continue in a new conversation") }
                }
            }
        }
    }
}

@Composable
private fun ShortenConfirmation(kind: String, onClose: () -> Unit, onConfirm: () -> Unit) {
    val compacting = kind == "compact"
    LoroAlertDialog(
        onDismissRequest = onClose,
        title = { Text(if (compacting) "Compact with tasks working?" else "New conversation with tasks working?") },
        text = {
            Text(
                if (compacting) "There are tasks working in the background. Their report will reach the principal in the compacted conversation, which keeps only a summary of what came before."
                else "There are tasks working in the background. Their report will reach the principal in the new conversation, which starts with a summary of this one and the list of tasks."
            )
        },
        confirmButton = {
            LoroTextButton(style = LoroButtonStyle.Primary, onClick = onConfirm) {
                Text(if (compacting) "Compact" else "Continue in a new conversation")
            }
        },
        dismissButton = { LoroTextButton(onClick = onClose) { Text("Cancel") } },
    )
}

/** C-51: «Batches (N)» and the list of their summaries, one line each. Nothing while there is none. */
@Composable
private fun BatchesButton(batches: List<BatchSummary>) {
    if (batches.isEmpty()) return
    var showBatches by remember { mutableStateOf(false) }
    OrchestratorIconButton(tr("Batches"), Icons.Rounded.Insights, onClick = { showBatches = true }, count = "${batches.size}")
    if (showBatches) {
        LoroAlertDialog(
            onDismissRequest = { showBatches = false },
            title = { Text("Batches") },
            text = {
                Column(Modifier.verticalScroll(rememberScrollState()), verticalArrangement = Arrangement.spacedBy(8.dp)) {
                    Text("Each message and all the work it started. «Alone»: Loro applied the changes; «by hand»: they were left in a patch. Parallel: executor time divided by the batch time.",
                        style = MaterialTheme.typography.bodySmall, color = GeminiTextMuted)
                    BatchCards(batches)
                }
            },
            confirmButton = { LoroTextButton(onClick = { showBatches = false }) { Text("Close") } },
        )
    }
}

/** The principal's meter (C-48): blue, then amber from half the window, red from 70 %. */
@Composable
private fun PrincipalGaugeButton(gauge: ContextGauge, onClick: () -> Unit) {
    val tone = when {
        gauge.percent >= 70 -> GeminiError
        gauge.percent >= 50 -> GeminiWarning
        else -> GeminiBlue
    }
    OrchestratorIconButton(tr("Principal's conversation"), Icons.Rounded.Memory, onClick = onClick, count = "${gauge.percent} %", tint = tone)
}

/**
 * C-68: a compact round button of the orchestrator bar: an icon and, when it has one, its number. Its name is
 * what a screen reader says and what a long press shows.
 */
@OptIn(ExperimentalMaterial3Api::class)
@Composable
internal fun OrchestratorIconButton(
    name: String, icon: ImageVector, onClick: () -> Unit, count: String? = null, tint: Color = GeminiBlue,
) {
    TooltipBox(
        positionProvider = TooltipDefaults.rememberPlainTooltipPositionProvider(),
        tooltip = { PlainTooltip { androidx.compose.material3.Text(name) } },
        state = rememberTooltipState(),
    ) {
        Row(
            verticalAlignment = Alignment.CenterVertically,
            horizontalArrangement = if (count == null) Arrangement.Center else Arrangement.spacedBy(4.dp),
            modifier = Modifier
                .height(36.dp)
                .then(if (count == null) Modifier.width(36.dp) else Modifier)
                .clip(CircleShape)
                .background(GeminiSurfaceContainer)
                .border(1.dp, GeminiOutlineVariant, CircleShape)
                .semantics { contentDescription = if (count == null) name else "$name: $count" }
                .clickable(role = Role.Button, onClick = onClick)
                .padding(start = if (count == null) 0.dp else 9.dp, end = if (count == null) 0.dp else 11.dp),
        ) {
            Icon(icon, contentDescription = null, tint = tint, modifier = Modifier.size(18.dp))
            if (count != null) {
                androidx.compose.material3.Text(count, style = MaterialTheme.typography.labelMedium, color = tint,
                    maxLines = 1, modifier = Modifier.clearAndSetSemantics {})
            }
        }
    }
}

/** Who is working, in one line; empty when nobody is. */
private fun statusLine(status: OrchestratorStatus, engines: List<EngineItem>, teamSize: Int): String {
    val names = status.executors.values.joinToString(", ") { id -> engines.firstOrNull { it.id == id }?.name ?: id }
    return when (status.phase) {
        OrchestratorStatus.Phase.IDLE, OrchestratorStatus.Phase.BACKGROUND ->
            if (teamSize > 0) "Working in the background ($teamSize)" else ""
        OrchestratorStatus.Phase.PRINCIPAL -> "The principal is working"
        OrchestratorStatus.Phase.EXECUTORS -> "Executors working (${status.executors.size}): $names"
        OrchestratorStatus.Phase.REVIEWING -> "The principal is reviewing the result…"
    }
}

/** The «Working in the background» line: who is working and for how long, with their rows folded under it. */
@Composable
private fun BackgroundTasks(
    line: String, elapsedMs: Long?, team: List<TeamRow>, engines: List<EngineItem>,
    onStopTask: (id: String, reason: String) -> Unit, onOpenTask: (String) -> Unit,
    onAnswerPermission: (requestId: String, approved: Boolean, sending: () -> Unit, done: () -> Unit) -> Unit,
) {
    if (line.isEmpty()) return
    val context = LocalContext.current.applicationContext
    // The owner's choice is remembered like the other folds (SortPrefs); folded until the owner opens it.
    var chosen by remember { mutableStateOf(SortPrefs.loadFlag(context, "orch_team_fold", false)) }
    // A temporary fold hides the permissions currently outstanding. New requests still open the panel.
    val permissionIds = team.mapNotNull { it.permission?.requestId?.takeIf(String::isNotBlank) }.toSet()
    var hiddenPermissionIds by remember { mutableStateOf(emptySet<String>()) }
    SideEffect { hiddenPermissionIds = hiddenPermissionIds intersect permissionIds }
    val asking = hasUnhiddenTeamPermission(permissionIds, hiddenPermissionIds)
    val open = team.isNotEmpty() && (chosen || asking)
    val toggle = {
        if (open) {
            if (chosen) { chosen = false; SortPrefs.saveFlag(context, "orch_team_fold", false) }
            hiddenPermissionIds = permissionIds
        } else {
            chosen = true; SortPrefs.saveFlag(context, "orch_team_fold", true)
        }
    }
    StatusLine(line, elapsedMs, foldable = team.isNotEmpty(), open = open, onToggle = toggle)
    if (open) RunningTasksList(team, engines, onStopTask, onOpenTask, onAnswerPermission)
}

/** Who is working and for how long; with executors in the background it folds their list (64, C-92). */
@Composable
private fun StatusLine(line: String, elapsedMs: Long?, foldable: Boolean, open: Boolean, onToggle: () -> Unit) {
    val state = tr(if (open) "Unfolded" else "Folded")
    Row(verticalAlignment = Alignment.CenterVertically,
        modifier = Modifier.fillMaxWidth().heightIn(min = 36.dp).clip(RoundedCornerShape(10.dp))
            .then(if (foldable) Modifier.clickable(role = Role.Button, onClickLabel = tr(if (open) "Fold" else "Unfold"), onClick = onToggle)
                .semantics { stateDescription = state } else Modifier)
            .padding(horizontal = 6.dp, vertical = 2.dp)) {
        SquaresLoader(Modifier.size(12.dp))
        Spacer(Modifier.width(8.dp))
        Text(line, Modifier.weight(1f), style = MaterialTheme.typography.labelMedium, color = GeminiTextMuted)
        if (elapsedMs != null) {
            val seconds = (elapsedMs / 1_000).coerceAtLeast(0)
            Text("${seconds / 60}:${(seconds % 60).toString().padStart(2, '0')}",
                style = MaterialTheme.typography.labelSmall, color = GeminiTextMuted)
        }
        if (foldable) {
            Icon(foldIcon(open), contentDescription = tr("Executors in the background"),
                tint = GeminiTextMuted, modifier = Modifier.size(18.dp))
        }
    }
}

/** CAP-27 / C-92: one row per executor: who and the short title, how long it has been working (C-61) or what it waits
 * for, «View task» (C-62; the long current command is there) and «Stop» with a reason (C-64). A task quiet for longer
 * than the server's threshold says so. */
@Composable
private fun RunningTasksList(
    team: List<TeamRow>, engines: List<EngineItem>, onStopTask: (id: String, reason: String) -> Unit, onOpenTask: (String) -> Unit,
    onAnswerPermission: (requestId: String, approved: Boolean, sending: () -> Unit, done: () -> Unit) -> Unit,
) {
    var now by remember { mutableLongStateOf(System.currentTimeMillis()) }
    var stopping by remember { mutableStateOf<TeamRow?>(null) }
    var answering by remember { mutableStateOf(setOf<String>()) }  // 72: answers on their way
    LaunchedEffect(Unit) {
        while (true) {
            now = System.currentTimeMillis()
            delay(1_000)
        }
    }
    val waiting = tr("Waiting for your permission")
    val engineName = { id: String -> engines.firstOrNull { it.id == id }?.name ?: id }
    Surface(
        shape = RoundedCornerShape(20.dp), color = GeminiSurfaceLow, border = BorderStroke(1.dp, GeminiOutlineVariant),
        modifier = Modifier.fillMaxWidth().padding(bottom = 6.dp),
    ) {
        Column(Modifier.heightIn(max = (LocalConfiguration.current.screenHeightDp * 0.4f).dp).verticalScroll(rememberScrollState())
            .padding(horizontal = 14.dp, vertical = 8.dp), verticalArrangement = Arrangement.spacedBy(4.dp)) {
            team.forEach { row ->
                val quiet = teamQuietMinutes(row, now) >= 0
                val (who, state) = teamRowParts(row, now, waiting, engineName, waitsForText = { tr("Waits for: $it") },
                    quietText = { tr("No sign for $it min") }, runningText = { tr(it) }, withProgress = false,
                    finishedText = tr("Done, waiting for the rest"))
                val tone = if (quiet || row.waiting) GeminiWarning else if (row.pending) GeminiTextMuted else GeminiText
                Column {
                    // What the server and the agent wrote is shown as it is (Material Text, never translated).
                    androidx.compose.material3.Text(who, style = MaterialTheme.typography.bodyMedium, color = tone,
                        maxLines = 1, overflow = TextOverflow.Ellipsis)
                    Row(verticalAlignment = Alignment.CenterVertically) {
                        androidx.compose.material3.Text(state, Modifier.weight(1f), style = MaterialTheme.typography.bodySmall,
                            color = if (quiet || row.waiting) GeminiWarning else GeminiTextMuted, maxLines = 1, overflow = TextOverflow.Ellipsis)
                        if (!row.pending) {
                            LoroTextButton(onClick = { onOpenTask(row.delegationId) }) { Text("View task") }
                            if (!row.finished) LoroTextButton(style = LoroButtonStyle.Danger, onClick = { stopping = row }) { Text("Stop") }
                        }
                    }
                    row.permission?.takeIf { it.requestId.isNotBlank() }?.let { asked ->
                        ExecutorPermissionCard(asked, engineName(asked.executorEngine.ifBlank { row.engine }),
                            sending = asked.requestId in answering) { approved ->
                            onAnswerPermission(asked.requestId, approved, { answering = answering + asked.requestId },
                                { answering = answering - asked.requestId })
                        }
                    }
                }
            }
        }
    }
    stopping?.let { row ->
        StopTaskDialog(row.executorId.ifBlank { engineName(row.engine) }, row.title,
            onStop = { reason -> onStopTask(row.delegationId, reason) }, onDismiss = { stopping = null })
    }
}

/** 72: what an executor working in the background asks the owner, with Approve and Reject (only the owner answers). */
@Composable
private fun ExecutorPermissionCard(asked: TeamPermission, engine: String, sending: Boolean, onAnswer: (Boolean) -> Unit) {
    Surface(
        shape = RoundedCornerShape(16.dp), color = GeminiSurfaceLow, border = BorderStroke(1.dp, GeminiWarning.copy(alpha = 0.6f)),
        modifier = Modifier.fillMaxWidth().padding(top = 4.dp),
    ) {
        Column(Modifier.padding(12.dp), verticalArrangement = Arrangement.spacedBy(6.dp)) {
            Row(verticalAlignment = Alignment.CenterVertically, horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                Icon(Icons.Rounded.Shield, contentDescription = null, tint = GeminiWarning, modifier = Modifier.size(18.dp))
                Text("The $engine executor asks for permission", style = MaterialTheme.typography.labelMedium, color = GeminiTextMuted)
            }
            // What the agent asks is shown as it is (Material Text, never translated).
            androidx.compose.material3.Text(
                asked.title.ifBlank { tr("Confirm action") }, style = MaterialTheme.typography.titleSmall, color = GeminiText,
            )
            if (asked.detail.isNotBlank()) {
                androidx.compose.material3.Text(
                    asked.detail, style = MaterialTheme.typography.bodySmall, fontFamily = LoroMono, color = GeminiTextMuted,
                )
            }
            PermissionButtons(sending = sending, onApprove = { onAnswer(true) }, onReject = { onAnswer(false) })
        }
    }
}
