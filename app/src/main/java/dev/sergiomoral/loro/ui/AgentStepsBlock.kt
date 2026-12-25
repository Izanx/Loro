package dev.sergiomoral.loro.ui

import androidx.compose.animation.AnimatedVisibility
import androidx.compose.ui.semantics.Role
import androidx.compose.foundation.BorderStroke
import androidx.compose.foundation.border
import androidx.compose.foundation.clickable
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.RowScope
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.shape.CircleShape
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.rounded.Add
import androidx.compose.material.icons.rounded.Bolt
import androidx.compose.material.icons.rounded.CheckCircle
import androidx.compose.material.icons.rounded.Code
import androidx.compose.material.icons.rounded.Description
import androidx.compose.material.icons.rounded.Error
import androidx.compose.material.icons.rounded.HourglassTop
import androidx.compose.material.icons.rounded.Search
import androidx.compose.material.icons.rounded.Terminal
import androidx.compose.material3.CircularProgressIndicator
import androidx.compose.material3.Icon
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.Surface
import androidx.compose.runtime.Composable
import androidx.compose.runtime.getValue
import androidx.compose.runtime.produceState
import androidx.compose.runtime.remember
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.clip
import androidx.compose.ui.semantics.contentDescription
import androidx.compose.ui.text.AnnotatedString
import androidx.compose.ui.text.style.TextOverflow
import androidx.compose.ui.unit.dp
import dev.sergiomoral.loro.data.AgentStep
import dev.sergiomoral.loro.data.ChatMessage
import dev.sergiomoral.loro.ui.components.LoroTextButton
import dev.sergiomoral.loro.ui.components.isDone
import dev.sergiomoral.loro.ui.i18n.Text
import dev.sergiomoral.loro.ui.i18n.tr
import dev.sergiomoral.loro.ui.theme.GeminiBg
import dev.sergiomoral.loro.ui.theme.GeminiBlue
import dev.sergiomoral.loro.ui.theme.GeminiError
import dev.sergiomoral.loro.ui.theme.GeminiOutlineVariant
import dev.sergiomoral.loro.ui.theme.GeminiPrimaryContainer
import dev.sergiomoral.loro.ui.theme.GeminiSuccess
import dev.sergiomoral.loro.ui.theme.GeminiSurfaceContainer
import dev.sergiomoral.loro.ui.theme.GeminiSurfaceLow
import dev.sergiomoral.loro.ui.theme.GeminiText
import dev.sergiomoral.loro.ui.theme.GeminiTextMuted
import dev.sergiomoral.loro.ui.theme.GeminiViolet
import dev.sergiomoral.loro.ui.theme.LoroMono

/** The pill of the steps of a turn, and the list that opens under it. */
@android.annotation.SuppressLint("ProduceStateDoesNotAssignValue")  // it does, inside the loop
@Composable
internal fun AgentStepsBlock(
    msg: ChatMessage,
    workSteps: List<AgentStep>,
    expandActivity: Boolean,
    compactSteps: Boolean,
    onOpenDiff: (String?) -> Unit,
    onWorkspaceFile: (String) -> Unit,
    onUseOutput: (String) -> Unit,
) {
    var stepsExpanded by rememberMessageBoolean("steps", expandActivity)
    val isActive = msg.isStreaming && !msg.statusHint.isNullOrBlank()
    val dur = msg.durationSeconds
    val elapsedSeconds by produceState(0L, msg.turnStartedMs, isActive) {
        while (isActive && msg.turnStartedMs > 0) {
            value = (System.currentTimeMillis() - msg.turnStartedMs) / 1000L
            kotlinx.coroutines.delay(1000)
        }
    }
    val pillLabel = when {
        isActive -> msg.statusHint!!
        // «Worked …» only for a finished turn: a running one with no status yet still says how many steps it has.
        msg.isStreaming -> "${workSteps.size} ${if (workSteps.size == 1) tr("step") else tr("steps")}"
        dur != null && dur > 0 -> {
            val durStr = formatElapsed(dur.toLong())
            val summary = stepsSummaryText(workSteps)
                .ifEmpty { "${workSteps.size} ${if (workSteps.size == 1) tr("step") else tr("steps")}" }
            "Worked $durStr • $summary"
        }
        workSteps.size == 1 -> "1 step completed"
        else -> "${workSteps.size} steps completed"
    }

    Column(verticalArrangement = Arrangement.spacedBy(6.dp)) {
        Surface(
            shape = CircleShape,
            color = if (isActive) GeminiPrimaryContainer.copy(alpha = 0.30f) else GeminiSurfaceLow,
            border = BorderStroke(
                1.dp,
                if (isActive) GeminiBlue.copy(alpha = 0.45f) else GeminiOutlineVariant
            ),
            modifier = Modifier.clip(CircleShape).clickable(role = Role.Button, enabled = workSteps.isNotEmpty()) {
                stepsExpanded = !stepsExpanded
            }
        ) {
            Row(
                modifier = Modifier.padding(horizontal = 12.dp, vertical = 6.dp),
                verticalAlignment = Alignment.CenterVertically,
                horizontalArrangement = Arrangement.spacedBy(6.dp)
            ) {
                // While it works the clock takes the place of the bolt: it is always seen, however long the text is.
                if (isActive && msg.turnStartedMs > 0) {
                    Text(
                        text = formatElapsed(elapsedSeconds),
                        style = MaterialTheme.typography.labelMedium,
                        color = GeminiBlue,
                        maxLines = 1,
                        softWrap = false,
                    )
                } else {
                    Icon(
                        Icons.Rounded.Bolt,
                        contentDescription = null,
                        tint = if (isActive) GeminiBlue else GeminiViolet,
                        modifier = Modifier.size(15.dp)
                    )
                }
                dev.sergiomoral.loro.ui.components.StatusText(
                    text = pillLabel,
                    style = MaterialTheme.typography.labelMedium,
                    color = if (isActive) GeminiBlue else GeminiTextMuted,
                    modifier = Modifier.weight(1f, fill = false),
                )
                if (workSteps.isNotEmpty()) {
                    Icon(
                        imageVector = foldIcon(stepsExpanded),
                        contentDescription = tr("See steps"),
                        tint = GeminiTextMuted,
                        modifier = Modifier.size(16.dp)
                    )
                }
            }
        }

        AnimatedVisibility(visible = stepsExpanded && workSteps.isNotEmpty()) {
            Surface(
                shape = RoundedCornerShape(16.dp),
                color = GeminiSurfaceLow,
                border = BorderStroke(1.dp, GeminiOutlineVariant),
                modifier = Modifier.fillMaxWidth()
            ) {
                Column(
                    modifier = Modifier.padding(12.dp),
                    verticalArrangement = Arrangement.spacedBy(8.dp)
                ) {
                    val renderStep: @Composable (AgentStep) -> Unit = { step ->
                        if (step.kind == REVIEW_KIND) {
                            ReviewStepRow(step, msg.isStreaming)
                        } else if (compactSteps) {
                            if (step.kind != "thought") dev.sergiomoral.loro.ui.components.StatusText(
                                listOf(step.title, step.detail.lineSequence().firstOrNull().orEmpty())
                                    .filter { it.isNotBlank() }.joinToString(" "),
                                style = MaterialTheme.typography.labelSmall, color = GeminiTextMuted,
                                modifier = Modifier.fillMaxWidth(),
                            )
                        } else if (step.kind == "thought") {
                            ReasoningStep(step)
                        } else {
                            AgentStepRow(step, msg.isStreaming, step === workSteps.lastOrNull(), expandActivity, onOpenDiff, onWorkspaceFile, onUseOutput)
                        }
                    }
                    // SUB-1: tools that ran at the same time go together under «N in parallel».
                    val entries = remember(workSteps, compactSteps) {
                        if (compactSteps) workSteps.map { StepEntry.Single(it) } else groupParallelSteps(workSteps)
                    }
                    entries.forEach { entry ->
                        when (entry) {
                            is StepEntry.Single -> renderStep(entry.step)
                            is StepEntry.Parallel -> ParallelStepsGroup(entry, msg.isStreaming) {
                                entry.steps.forEach { renderStep(it) }
                            }
                        }
                    }
                }
            }
        }
    }
}

@Composable
internal fun ReasoningStep(step: AgentStep) {
    Surface(
        shape = RoundedCornerShape(12.dp),
        color = GeminiSurfaceContainer.copy(alpha = 0.6f),
        border = BorderStroke(1.dp, GeminiOutlineVariant),
        modifier = Modifier.fillMaxWidth()
    ) {
        Column(
            modifier = Modifier.padding(10.dp),
            verticalArrangement = Arrangement.spacedBy(4.dp)
        ) {
            Text(
                text = "Reasoning",
                style = MaterialTheme.typography.labelMedium,
                color = GeminiViolet
            )
            Text(
                text = step.detail,
                style = MaterialTheme.typography.bodySmall,
                color = GeminiTextMuted
            )
        }
    }
}

@Composable
internal fun AgentStepRow(
    step: AgentStep,
    streaming: Boolean,
    isLastWorkStep: Boolean,
    expandActivity: Boolean,
    onOpenDiff: (String?) -> Unit,
    onWorkspaceFile: (String) -> Unit,
    onUseOutput: (String) -> Unit,
) {
val nonZeroExitCode = step.exitCode?.takeIf { it != 0 }
    val isEditable = (step.toolName == "edit_file" || step.toolName == "write_file") &&
        step.rawDetail.isNotBlank() && nonZeroExitCode == null
    val canExpand = !isEditable && (
        step.rawDetail.length > 40 || step.output.isNotBlank() || nonZeroExitCode != null
    )
    var stepDetailExpanded by rememberMessageBoolean("step:${step.key.ifBlank { step.index.toString() }}", expandActivity && canExpand)
    val stepImage = step.paths.firstOrNull(::isImagePath) ?: step.rawDetail.takeIf(::isImagePath)
    val stepIcon = stepIconOf(step)
    // MOV-04: the row says only what is unusual: still running, or failed.
    val stepFailed = nonZeroExitCode != null || step.phase.equals("FAILED", ignoreCase = true)
    val stepRunning = !stepFailed && streaming && !step.isDone &&
        !step.phase.equals("COMPLETED", ignoreCase = true) && isLastWorkStep
    Column(modifier = Modifier.fillMaxWidth()) {
        Row(
            verticalAlignment = Alignment.Top,
            horizontalArrangement = Arrangement.spacedBy(8.dp),
            modifier = Modifier
                .fillMaxWidth()
                .then(
                    when {
                        isEditable -> Modifier.clickable(role = Role.Button) { onOpenDiff(step.rawDetail) }
                        canExpand -> Modifier.clickable(role = Role.Button) { stepDetailExpanded = !stepDetailExpanded }
                        else -> Modifier
                    }
                )
                .padding(vertical = 2.dp)
        ) {
            if (stepRunning) {
                CircularProgressIndicator(
                    color = GeminiBlue, strokeWidth = 2.dp,
                    modifier = Modifier.padding(top = 2.dp).size(14.dp)
                )
            } else {
                Icon(
                    imageVector = if (stepFailed) Icons.Rounded.Error else stepIcon,
                    contentDescription = if (stepFailed) tr("Failed") else null,
                    tint = if (stepFailed) GeminiError else if (step.isDone) GeminiSuccess else GeminiBlue,
                    modifier = Modifier
                        .padding(top = 2.dp)
                        .size(14.dp)
                )
            }
            StepSummary(step, stepImage, isEditable, canExpand, stepDetailExpanded, onWorkspaceFile)
        }
        if (canExpand && stepDetailExpanded) StepDetailPanel(step, nonZeroExitCode, onUseOutput)
    }
}

@Composable
internal fun StepDetailPanel(step: AgentStep, nonZeroExitCode: Int?, onUseOutput: (String) -> Unit) {
    val clipboard = loroClipboard()
    Surface(
        shape = RoundedCornerShape(10.dp),
        color = GeminiBg,
        border = BorderStroke(1.dp, GeminiOutlineVariant),
        modifier = Modifier
            .fillMaxWidth()
            .padding(start = 22.dp, top = 4.dp, bottom = 4.dp)
    ) {
        Column(
            modifier = Modifier.padding(8.dp),
            verticalArrangement = Arrangement.spacedBy(6.dp)
        ) {
            if (step.rawDetail.isNotBlank()) {
                StepBlock("Input", step.rawDetail, GeminiText) { clipboard.setText(AnnotatedString(step.rawDetail)) }
            }
            if (step.output.isNotBlank()) {
                if (step.rawDetail.isNotBlank()) {
                    androidx.compose.material3.HorizontalDivider(color = GeminiOutlineVariant)
                }
                StepBlock("Output", step.output, GeminiTextMuted) { clipboard.setText(AnnotatedString(step.output)) }
            }
            if (nonZeroExitCode != null) {
                Text(
                    "Exit code: $nonZeroExitCode",
                    style = MaterialTheme.typography.labelSmall,
                    color = GeminiTextMuted,
                )
                if (step.output.isNotBlank()) {
                    LoroTextButton(onClick = { onUseOutput(step.output) }) {
                        Text("Add output to draft")
                    }
                }
            }
        }
    }
}

@Composable
internal fun RowScope.StepSummary(
    step: AgentStep,
    stepImage: String?,
    isEditable: Boolean,
    canExpand: Boolean,
    stepDetailExpanded: Boolean,
    onWorkspaceFile: (String) -> Unit,
) {
    Column(
        modifier = Modifier.weight(1f),
        verticalArrangement = Arrangement.spacedBy(2.dp)
    ) {
        Row(
            modifier = Modifier.fillMaxWidth(),
            horizontalArrangement = Arrangement.SpaceBetween,
            verticalAlignment = Alignment.CenterVertically
        ) {
            Row(
                modifier = Modifier.weight(1f, fill = false),
                horizontalArrangement = Arrangement.spacedBy(8.dp),
                verticalAlignment = Alignment.CenterVertically
            ) {
                Text(
                    text = step.title,
                    style = MaterialTheme.typography.labelMedium,
                    color = GeminiText,
                    modifier = Modifier.weight(1f, fill = false)
                )
                stepClock(step.startedMs, step.endedMs)?.let { clock ->
                    Text(
                        text = clock,
                        style = MaterialTheme.typography.labelSmall,
                        color = GeminiTextMuted,
                        maxLines = 1
                    )
                }
            }
            if (stepImage != null) {
                Text(
                    text = "View image",
                    style = MaterialTheme.typography.labelSmall,
                    color = GeminiBlue,
                    modifier = Modifier
                        .clip(CircleShape)
                        .clickable(role = Role.Button) { onWorkspaceFile(stepImage) }
                        .padding(horizontal = 8.dp, vertical = 4.dp)
                )
            }
            if (step.delegationId.isNotBlank()) {
                Text(
                    text = "View task",
                    style = MaterialTheme.typography.labelSmall,
                    color = GeminiBlue,
                    modifier = Modifier
                        .clip(CircleShape)
                        .clickable(role = Role.Button) { onWorkspaceFile(DELEGATION_LINK + step.delegationId) }
                        .padding(horizontal = 8.dp, vertical = 4.dp)
                )
            }
            if (isEditable) {
                Text(
                    text = "View diff →",
                    style = MaterialTheme.typography.labelSmall,
                    color = GeminiBlue
                )
            } else if (canExpand) {
                Icon(
                    imageVector = foldIcon(stepDetailExpanded),
                    contentDescription = tr("Expand"),
                    tint = GeminiTextMuted,
                    modifier = Modifier.size(15.dp)
                )
            }
        }
        // 68: on its own line, so the title never has to squeeze next to it on a phone.
        taskStatusLook(step.taskStatus)?.let { (label, tone) -> TaskStatusChip(label, tone) }
        if (step.detail.isNotBlank() && !stepDetailExpanded &&
            dev.sergiomoral.loro.ui.components.looksLikePath(step.detail)) {
            dev.sergiomoral.loro.ui.components.StartEllipsisText(
                text = step.detail.trim(),
                style = MaterialTheme.typography.labelSmall.copy(fontFamily = LoroMono),
                color = GeminiBlue,
                modifier = Modifier.fillMaxWidth(),
            )
        } else if (step.detail.isNotBlank() && !stepDetailExpanded) {
            Text(
                text = step.detail,
                style = MaterialTheme.typography.labelSmall,
                fontFamily = LoroMono,
                color = GeminiBlue,
                maxLines = 2,
                overflow = TextOverflow.Ellipsis
            )
        }
        if (step.output.isNotBlank() && !stepDetailExpanded) {
            Text(
                text = step.output,
                style = MaterialTheme.typography.bodySmall,
                fontFamily = LoroMono,
                color = GeminiTextMuted,
                maxLines = 2,
                overflow = TextOverflow.Ellipsis
            )
        }
    }
}

private fun stepIconOf(step: AgentStep): androidx.compose.ui.graphics.vector.ImageVector = when {
    step.isDone -> Icons.Rounded.CheckCircle
    step.toolName == BACKGROUND_WAIT_TOOL -> Icons.Rounded.HourglassTop
    step.toolName == "run_command" -> Icons.Rounded.Terminal
    step.toolName == "read_file" || step.toolName == "view_file" -> Icons.Rounded.Description
    step.toolName == "edit_file" || step.toolName == "write_file" -> Icons.Rounded.Code
    step.toolName == "grep_search" || step.toolName == "search_web" -> Icons.Rounded.Search
    else -> Icons.Rounded.Bolt
}

/** The final review in one line: «Final review · <engine>», a spinner while it works, its real steps inside (closed, remembered). */
@Composable
internal fun ReviewStepRow(step: AgentStep, streaming: Boolean) {
    var open by rememberMessageBoolean("review:${step.key}", false)
    Column(modifier = Modifier.fillMaxWidth()) {
        Row(
            verticalAlignment = Alignment.CenterVertically,
            horizontalArrangement = Arrangement.spacedBy(8.dp),
            modifier = Modifier.fillMaxWidth().clickable(role = Role.Button) { open = !open }.padding(vertical = 2.dp)
        ) {
            Icon(Icons.Rounded.Bolt, contentDescription = null, tint = GeminiViolet, modifier = Modifier.size(15.dp))
            Text(step.title, style = MaterialTheme.typography.labelMedium, color = GeminiTextMuted,
                maxLines = 1, overflow = TextOverflow.Ellipsis, modifier = Modifier.weight(1f))
            if (streaming && !step.isDone) {
                CircularProgressIndicator(color = GeminiBlue, strokeWidth = 2.dp, modifier = Modifier.size(14.dp))
            }
            Icon(foldIcon(open), contentDescription = tr("See steps"), tint = GeminiTextMuted, modifier = Modifier.size(16.dp))
        }
        if (open) {
            Column(modifier = Modifier.padding(start = 23.dp), verticalArrangement = Arrangement.spacedBy(2.dp)) {
                step.children.forEach { child ->
                    Text(listOf(child.title, child.detail.lineSequence().firstOrNull().orEmpty()).filter { it.isNotBlank() }.joinToString(" · "),
                        style = MaterialTheme.typography.labelSmall, color = GeminiTextMuted, maxLines = 2, overflow = TextOverflow.Ellipsis)
                }
            }
        }
    }
}
