package dev.sergiomoral.loro.ui

import androidx.compose.foundation.BorderStroke
import androidx.compose.foundation.background
import androidx.compose.foundation.border
import androidx.compose.foundation.gestures.awaitEachGesture
import androidx.compose.foundation.gestures.awaitFirstDown
import kotlinx.coroutines.withTimeoutOrNull
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.IntrinsicSize
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.fillMaxHeight
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.layout.width
import androidx.compose.foundation.shape.CircleShape
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.rounded.Warning
import androidx.compose.material3.Icon
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.Surface
import androidx.compose.runtime.Composable
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.saveable.rememberSaveable
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.input.pointer.pointerInput
import androidx.compose.ui.semantics.contentDescription
import androidx.compose.ui.text.style.TextOverflow
import androidx.compose.ui.unit.dp
import dev.sergiomoral.loro.data.AgentStep
import dev.sergiomoral.loro.data.ChatMessage
import dev.sergiomoral.loro.data.DownloadableFile
import dev.sergiomoral.loro.data.MessageRole
import dev.sergiomoral.loro.ui.components.LoroButtonStyle
import dev.sergiomoral.loro.ui.components.LoroTextButton
import dev.sergiomoral.loro.ui.i18n.Text
import dev.sergiomoral.loro.ui.i18n.tr
import dev.sergiomoral.loro.ui.theme.GeminiBlue
import dev.sergiomoral.loro.ui.theme.GeminiError
import dev.sergiomoral.loro.ui.theme.GeminiSuccess
import dev.sergiomoral.loro.ui.theme.GeminiText
import dev.sergiomoral.loro.ui.theme.GeminiTextMuted
import dev.sergiomoral.loro.ui.theme.GeminiWarning

// One message of the conversation, with its steps, attachments, permission card and actions.
// Moved out of MainScreen.kt (tarea 19).

/**
 * A long hold opens the message's actions. It waits twice the system's long press (and at least 900 ms): the system's
 * own long press starts selecting text, and a menu that opened at the same moment made selecting impossible. A move
 * of the finger, or a gesture that something else already took (dragging a selection handle, scrolling), cancels it.
 */
private fun Modifier.holdForActions(key: Any, onHold: () -> Unit): Modifier = pointerInput(key) {
    awaitEachGesture {
        val down = awaitFirstDown(requireUnconsumed = false)
        val wait = maxOf(viewConfiguration.longPressTimeoutMillis * 2, 900L)
        val held = withTimeoutOrNull(wait) {
            var cancelled = false
            while (!cancelled) {
                val event = awaitPointerEvent()
                val change = event.changes.firstOrNull { it.id == down.id }
                cancelled = change == null || !change.pressed || change.isConsumed ||
                    (change.position - down.position).getDistance() > viewConfiguration.touchSlop
            }
        }
        if (held == null) onHold()
    }
}

@Composable
internal fun ChatMessageRow(
    msg: ChatMessage,
    showTokens: Boolean,
    expandActivity: Boolean,
    compactSteps: Boolean = false,
    isLastMessage: Boolean = false,
    models: List<dev.sergiomoral.loro.data.ModelItem> = emptyList(),
    contextGauge: dev.sergiomoral.loro.data.ContextGauge? = null,
    canCompact: Boolean = false,
    onCompact: () -> Unit = {},
    onRelay: () -> Unit = {},
    onListen: () -> Unit,
    onRegenerate: () -> Unit,
    onRetryPrompt: (String) -> Unit = {},
    onRetryWithModel: (String) -> Unit = {},
    onQuickReply: (String) -> Unit = {},
    onOpenArtifact: (String) -> Unit = {},
    onWorkspaceFile: (String) -> Unit = {},
    onUseOutput: (String) -> Unit = {},
    onQuote: (String) -> Unit = {},
    onDownloadFile: (DownloadableFile) -> Unit,
    onOpenFile: (DownloadableFile) -> Unit = {},
    onOpenFileExternal: (DownloadableFile) -> Unit = {},
    onEditPrompt: (String, String) -> Unit = { _, _ -> },
    onSaveMemory: (String) -> Unit = {},
    onSavePrompt: (String) -> Unit = {},
    onBranch: () -> Unit = {},
    onRate: ((Boolean) -> Unit)? = null,
    onCrossReview: (() -> Unit)? = null,
    onRespondPermission: (String, String, Boolean, String) -> Unit = { _, _, _, _ -> },
    onResolveSandbox: (String, String, Boolean, String) -> Unit = { _, _, _, _ -> },
    onOpenDiff: (String?) -> Unit,
    onPreviewImage: (Any, String) -> Unit,
    /** SUB-1: «See activity» of a subagent: the «Team» view on its card (its id; blank for the whole team). */
    onOpenTeam: (String) -> Unit = {},
) {
    // MOV-03: a long press on a message opens the same actions as its icons and its three dots, as a sheet.
    val actionSheet = remember { mutableStateOf(false) }
    val haptic = androidx.compose.ui.platform.LocalHapticFeedback.current
    val openActions = {
        haptic.performHapticFeedback(androidx.compose.ui.hapticfeedback.HapticFeedbackType.LongPress)
        actionSheet.value = true
    }
    val longPress = Modifier.holdForActions(msg.id, openActions)
    ChatMessageActions(
        expanded = actionSheet,
        msg = msg,
        hasModels = models.isNotEmpty(),
        onRetryPrompt = onRetryPrompt,
        onEditPrompt = onEditPrompt,
        onSaveMemory = onSaveMemory,
        onSavePrompt = onSavePrompt,
        onBranch = onBranch,
        onListen = onListen,
        onRegenerate = onRegenerate,
        onQuote = onQuote,
        onRate = onRate,
        onRetryWithModel = onRetryWithModel,
    )

    when (msg.role) {
        MessageRole.USER -> Column(verticalArrangement = Arrangement.spacedBy(6.dp)) {
            UserMessageBubble(msg, longPress, onPreviewImage, onRetryPrompt, onEditPrompt, onSaveMemory, onSavePrompt, onBranch)
            TaskStateChip(msg)  // «Resumed from the saved state», only when the turn began with it
        }
        MessageRole.ASSISTANT -> {
            Row(
                modifier = Modifier.fillMaxWidth(),
                horizontalArrangement = Arrangement.Start,
                verticalAlignment = Alignment.Top
            ) {
                AssistantAvatar(msg, isLastMessage)
                Spacer(modifier = Modifier.width(10.dp))
                Column(
                    modifier = Modifier.weight(1f).then(longPress),
                    verticalArrangement = Arrangement.spacedBy(8.dp)
                ) {
                    // While it works the plan is shown above the composer instead.
                    if (msg.checklist.isNotEmpty() && !msg.isStreaming) ChecklistCard(msg.checklist)
                    if (msg.subagents.isNotEmpty()) SubagentsCard(msg.subagents, onOpenTeam)

                    // CAP-11: the orchestrator's events go as lines of their own; the pill counts and lists the work steps.
                    val workSteps = remember(msg.steps) { msg.steps.filter { it.kind != EVENT_KIND } }
                    val eventSteps = remember(msg.steps) { msg.steps.filter { it.kind == EVENT_KIND } }
                    if (workSteps.isNotEmpty() || !msg.statusHint.isNullOrBlank()) {
                        AgentStepsBlock(msg, workSteps, expandActivity, compactSteps, onOpenDiff, onWorkspaceFile, onUseOutput)
                    }

                    LoopNoticeCard(msg)  // «looks like it is repeating itself», under the steps; nothing when there is no notice
                    if (!msg.isStreaming) CrossReviewBadge(msg.reviewState)  // nothing for an answer without adversarial review

                    if (eventSteps.isNotEmpty()) {
                        OrchestratorEventRows(
                            events = eventSteps,
                            onOpenTask = { onWorkspaceFile(DELEGATION_LINK + it) },
                            onOpenFile = onWorkspaceFile,
                            onOpenDiff = { onOpenDiff(it) },
                        )
                    }

                    if (msg.text.isNotBlank()) AssistantTextBody(msg, isLastMessage, onRegenerate, onWorkspaceFile)

                    if (!msg.isStreaming) ProofBookCard(msg.proof)  // nothing when the answer claimed no check
                    if (!msg.isStreaming) ContractCard(msg.contract)  // nothing without a task contract

                    AssistantFollowUps(msg, isLastMessage, onWorkspaceFile, onOpenDiff)

                    msg.sandbox?.let { SandboxDraftCard(msg.id, it, onResolveSandbox) }

                    msg.permissionRequest?.takeIf { !isLastMessage || it.resolved != null }?.let { pr ->
                        PermissionCard(msg.id, pr, msg.permissionQueue.size, onRespondPermission)
                    }

                    if (msg.downloadableFiles.isNotEmpty()) {
                        DownloadableFilesList(msg.downloadableFiles, onOpenFile, onOpenFileExternal, onDownloadFile)
                    }

                    if (msg.artifacts.isNotEmpty()) ArtifactChips(msg.artifacts, onOpenArtifact)

                    if (false && !msg.isStreaming && msg.questions.isNotEmpty() && isLastMessage) {
                        QuestionChips(msg.questions, onQuickReply)
                    }

                    if (!msg.isStreaming && msg.text.isNotBlank()) {
                        AssistantActionsRow(
                            msg = msg,
                            showTokens = showTokens,
                            hasModels = models.isNotEmpty(),
                            contextGauge = contextGauge,
                            canCompact = canCompact,
                            onCompact = onCompact,
                            onRelay = onRelay,
                            onListen = onListen,
                            onRegenerate = onRegenerate,
                            onQuote = onQuote,
                            onSaveMemory = onSaveMemory,
                            onBranch = onBranch,
                            onRate = onRate,
                            onRetryWithModel = onRetryWithModel,
                            onCrossReview = onCrossReview,
                        )
                    }
                }
            }
        }
        MessageRole.SYSTEM -> SystemMessageNotice(msg.text)
    }
}

/** 68: how an executor's task ended, as a small coloured pill next to its report. */
@Composable
internal fun TaskStatusChip(label: String, tone: TaskTone) {
    val color = when (tone) {
        TaskTone.DONE -> GeminiSuccess
        TaskTone.PROBLEMS -> GeminiWarning
        TaskTone.NOT_DONE -> GeminiError
        TaskTone.UNKNOWN -> GeminiTextMuted
    }
    Text(
        text = label,
        style = MaterialTheme.typography.labelSmall,
        color = color,
        maxLines = 1,
        modifier = Modifier
            .border(1.dp, color.copy(alpha = 0.4f), CircleShape)
            .padding(horizontal = 8.dp, vertical = 2.dp)
    )
}

/**
 * C-73: the colour parrot (26 dp) is centred on the first line of its message, whatever comes first: the text (24 sp lines),
 * the subagent chips (24 dp), the activity pill (30 dp), the orchestrator's event lines (32 dp), the progress card
 * or a warning notice (their first line 16–17 dp down).
 */
internal fun parrotTopInset(message: ChatMessage) = when {
    message.checklist.isNotEmpty() && !message.isStreaming -> 4.dp
    message.subagents.isNotEmpty() -> 0.dp
    !message.statusHint.isNullOrBlank() || message.steps.any { it.kind != EVENT_KIND } -> 3.dp
    message.steps.isNotEmpty() -> 4.dp
    message.text.trim().let { !it.contains('\n') && (it.startsWith("⚠️") || isStoppedMessage(it)) } -> 5.dp
    else -> 0.dp
}

/** What the user wrote, with a quoted reply (lines that start with ">") shown as a quote and not as raw signs. */
@Composable
internal fun UserMessageText(text: String, modifier: Modifier = Modifier) {
    val (quote, own) = splitQuote(text)
    Column(modifier = modifier, verticalArrangement = Arrangement.spacedBy(8.dp)) {
        if (quote.isNotBlank()) {
            Row(modifier = Modifier.height(IntrinsicSize.Min), horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                Box(Modifier.width(3.dp).fillMaxHeight().background(GeminiBlue.copy(alpha = 0.6f), RoundedCornerShape(2.dp)))
                androidx.compose.material3.Text(
                    text = quote,
                    style = MaterialTheme.typography.bodySmall,
                    color = GeminiTextMuted,
                    maxLines = QUOTE_MAX_LINES,
                    overflow = androidx.compose.ui.text.style.TextOverflow.Ellipsis
                )
            }
        }
        if (own.isNotBlank()) {
            // UX-10: a long message is folded to a few lines, with «Show more».
            val long = own.length > LONG_MESSAGE_CHARS || own.count { it == '\n' } >= LONG_MESSAGE_LINES
            var folded by rememberSaveable(own) { mutableStateOf(true) }
            androidx.compose.material3.Text(
                text = own, style = MaterialTheme.typography.bodyMedium, color = GeminiText,
                maxLines = if (long && folded) FOLDED_MESSAGE_LINES else Int.MAX_VALUE,
                overflow = androidx.compose.ui.text.style.TextOverflow.Ellipsis,
            )
            if (long) {
                LoroTextButton(onClick = { folded = !folded }) { Text(tr(if (folded) "Show more" else "Show less")) }
            }
        }
    }
}

private const val QUOTE_MAX_LINES = 8
private const val LONG_MESSAGE_CHARS = 1200
private const val LONG_MESSAGE_LINES = 14
private const val FOLDED_MESSAGE_LINES = 10

/** The leading ">" lines without their signs (and without empty quote lines), and the rest of the message. */
internal fun splitQuote(text: String): Pair<String, String> {
    val lines = text.lines()
    val count = lines.takeWhile { it.trimStart().startsWith(">") || it.isBlank() }.count()
    val quoted = lines.take(count).filter { it.trimStart().startsWith(">") }
    if (quoted.isEmpty()) return "" to text
    val quote = quoted.map { it.trimStart().removePrefix(">").trim() }.filter { it.isNotEmpty() }.joinToString("\n")
    return quote to lines.drop(count).joinToString("\n").trim()
}

/** UX-2: «read 3 · edited 2 · ran 1 · failed 1», in the user's language; empty when no step has a known kind. */
internal fun stepsSummaryText(steps: List<AgentStep>): String = stepBreakdown(steps).joinToString(" · ") { (group, count) ->
    val word = when (group) {
        StepsSummary.READ -> tr("read")
        StepsSummary.EDIT -> tr("edited")
        StepsSummary.RUN -> tr("ran")
        StepsSummary.SEARCH -> tr("searched")
        StepsSummary.FAILED -> tr("failed")
    }
    "$word $count"
}

/** UX-3: an error as a card: what happened, how to fix it when the kind is known, and what can be done. */
@Composable
internal fun ErrorCard(detail: String, kind: String, onRetry: (() -> Unit)?, onCopy: () -> Unit) {
    val hint = when (kind) {
        "auth" -> tr("The engine needs you to log in again: open Settings → Engines and sign in.")
        "quota" -> tr("The engine is out of quota: pick another engine, or wait until it renews.")
        else -> ""
    }
    Surface(
        shape = RoundedCornerShape(14.dp),
        color = MaterialTheme.colorScheme.errorContainer.copy(alpha = 0.55f),
        border = BorderStroke(1.dp, GeminiError.copy(alpha = 0.45f))
    ) {
        Column(Modifier.padding(horizontal = 12.dp, vertical = 8.dp), verticalArrangement = Arrangement.spacedBy(6.dp)) {
            Row(verticalAlignment = Alignment.Top, horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                Icon(Icons.Rounded.Warning, contentDescription = null, tint = GeminiError, modifier = Modifier.size(16.dp))
                Text(detail, style = MaterialTheme.typography.labelMedium, color = MaterialTheme.colorScheme.onErrorContainer)
            }
            if (hint.isNotEmpty()) {
                Text(hint, style = MaterialTheme.typography.bodySmall, color = GeminiTextMuted)
            }
            @OptIn(androidx.compose.foundation.layout.ExperimentalLayoutApi::class)
            androidx.compose.foundation.layout.FlowRow(
                horizontalArrangement = Arrangement.spacedBy(8.dp),
                verticalArrangement = Arrangement.spacedBy(8.dp),
            ) {
                if (onRetry != null) LoroTextButton(style = LoroButtonStyle.Tonal, onClick = onRetry) { Text("Try again") }
                LoroTextButton(onClick = onCopy) { Text("Copy the detail") }
            }
        }
    }
}
