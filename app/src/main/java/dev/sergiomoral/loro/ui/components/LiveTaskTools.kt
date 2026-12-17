package dev.sergiomoral.loro.ui.components

import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.size
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.automirrored.rounded.Chat
import androidx.compose.material.icons.rounded.Bolt
import androidx.compose.material.icons.rounded.Cancel
import androidx.compose.material.icons.rounded.CheckCircle
import androidx.compose.material.icons.rounded.Autorenew
import androidx.compose.material.icons.rounded.StopCircle
import androidx.compose.material3.Icon
import androidx.compose.material3.MaterialTheme
import androidx.compose.runtime.Composable
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.compositionLocalOf
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableLongStateOf
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.saveable.rememberSaveable
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.unit.dp
import dev.sergiomoral.loro.data.DelegationDetail
import dev.sergiomoral.loro.data.LiveAction
import dev.sergiomoral.loro.data.LiveTask
import dev.sergiomoral.loro.ui.i18n.Text
import dev.sergiomoral.loro.ui.i18n.tr
import dev.sergiomoral.loro.ui.liveRunningFor
import dev.sergiomoral.loro.ui.liveShortDetail
import dev.sergiomoral.loro.ui.theme.GeminiBlue
import dev.sergiomoral.loro.ui.theme.GeminiError
import dev.sergiomoral.loro.ui.theme.GeminiSuccess
import dev.sergiomoral.loro.ui.theme.GeminiText
import dev.sergiomoral.loro.ui.theme.GeminiTextMuted
import dev.sergiomoral.loro.ui.theme.LoroMono
import kotlinx.coroutines.delay
import androidx.compose.material3.Text as RawText

/*
 * C-61 to C-65: what the «Worktree» view does with one task: how long it has been working (counted on the phone),
 * its real step and last actions, its «Activity» (live, or its conversation once it ended), «View full screen» and
 * «Stop» with an optional reason.
 */

/** What the rows and the card of a task can do; given by the screen. */
internal class LiveTaskTools(
    /** Asks for the reason and stops that task (C-64). */
    val stop: (LiveTask) -> Unit = {},
    /** Opens its activity or conversation full screen (C-65). */
    val fullScreen: (String) -> Unit = {},
    /** The conversation of a finished task, null until it is loaded. */
    val detail: (String) -> DelegationDetail? = { null },
    val loadDetail: (String) -> Unit = {},
    /** C-67: the whole text behind a «Show more» key (`msg:<seq>`, `report:<task>`), null until it is read. */
    val fullText: (String) -> String? = { null },
    val loadFullText: (String) -> Unit = {},
    /** Now, in ms: the clock of «In progress · N min». */
    val nowMs: Long = System.currentTimeMillis(),
    /** SUB-1: the view is the team of subagents of a conversation: no stop, no conversation of the task, its own activity. */
    val conversation: Boolean = false,
    /** SUB-1: the actions of a finished subagent, null until they are read. */
    val activity: (String) -> List<LiveAction>? = { null },
    val loadActivity: (String) -> Unit = {},
)

internal val LocalLiveTaskTools = compositionLocalOf { LiveTaskTools() }

/** The clock of the running tasks: it moves every 20 s; nothing is asked of the server. */
@Composable
internal fun rememberLiveClock(): Long {
    var now by remember { mutableLongStateOf(System.currentTimeMillis()) }
    LaunchedEffect(Unit) {
        while (true) {
            delay(20_000)
            now = System.currentTimeMillis()
        }
    }
    return now
}

/** «In progress · 22 min» of a task still working. */
@Composable
internal fun liveRunningText(task: LiveTask): String =
    tr(liveRunningFor(task.startedAt ?: task.createdAt, LocalLiveTaskTools.current.nowMs))

/** C-64: the small «Stop» of a row of a task still working. */
@Composable
internal fun LiveStopIcon(task: LiveTask) {
    val tools = LocalLiveTaskTools.current
    if (!task.open || task.executorId.isBlank() || tools.conversation) return
    NamedIconButton(name = tr("Stop this task"), onClick = { tools.stop(task) }) {
        Icon(Icons.Rounded.StopCircle, contentDescription = tr("Stop this task"), tint = GeminiError, modifier = Modifier.size(20.dp))
    }
}

/**
 * C-64: asks why before stopping ONE task (the reason is optional; the principal gets it and decides what to do
 * instead). What it did so far is kept as a patch, not applied.
 */
@Composable
internal fun StopTaskDialog(who: String, title: String, onStop: (reason: String) -> Unit, onDismiss: () -> Unit) {
    var reason by rememberSaveable { mutableStateOf("") }
    LoroAlertDialog(
        onDismissRequest = onDismiss,
        title = { Text("Stop this task?") },
        text = {
            Column(verticalArrangement = Arrangement.spacedBy(10.dp)) {
                Text(tr("$who stops «$title». What it did so far is kept as a patch, not applied. Why? The principal gets it and decides what to do instead (optional)."),
                    style = MaterialTheme.typography.bodyMedium, color = GeminiText)
                LoroTextField(value = reason, onValueChange = { reason = it }, modifier = Modifier.fillMaxWidth(),
                    placeholder = { Text("Reason (optional)") }, maxLines = 4)
            }
        },
        confirmButton = {
            LoroTextButton(style = LoroButtonStyle.Danger, onClick = { onStop(reason.trim()); onDismiss() }) { Text("Stop") }
        },
        dismissButton = { LoroTextButton(onClick = onDismiss) { Text("Cancel") } },
    )
}

/** One action: a tool with its file or command (and whether it ended), or what it said. */
@Composable
private fun LiveActionRow(action: LiveAction, short: Boolean) {
    Row(verticalAlignment = Alignment.Top, horizontalArrangement = Arrangement.spacedBy(8.dp)) {
        val text = action.kind == "text"
        Icon(if (text) Icons.AutoMirrored.Rounded.Chat else Icons.Rounded.Bolt, contentDescription = null,
            tint = GeminiTextMuted, modifier = Modifier.size(16.dp).padding(top = 2.dp))
        Column(Modifier.weight(1f)) {
            if (text) {
                LiveLongText(action.key.ifBlank { action.text.orEmpty().take(40) }, action.text.orEmpty())  // C-67
            } else {
                RawText(action.label.orEmpty(), style = MaterialTheme.typography.bodySmall, color = GeminiText)
                val detail = if (short) liveShortDetail(action.detail) else action.detail.orEmpty()
                if (detail.isNotBlank()) {
                    RawText(detail, style = MaterialTheme.typography.labelSmall, fontFamily = LoroMono, color = GeminiTextMuted, maxLines = 3)
                }
            }
        }
        if (!text) {
            val (icon, tint) = when (action.state) {
                "running" -> Icons.Rounded.Autorenew to GeminiBlue
                "failed" -> Icons.Rounded.Cancel to GeminiError
                else -> Icons.Rounded.CheckCircle to GeminiSuccess
            }
            Icon(icon, contentDescription = null, tint = tint, modifier = Modifier.size(16.dp))
        }
    }
}

@Composable
internal fun LiveActionList(actions: List<LiveAction>, short: Boolean = false) {
    Column(verticalArrangement = Arrangement.spacedBy(6.dp)) { actions.forEach { LiveActionRow(it, short) } }
}

/** C-65: a finished conversation as actions and texts (Loro's task to it is already in «Full instruction»). */
internal fun transcriptActions(detail: DelegationDetail): List<LiveAction> = detail.messages.filter { it.role != "user" }.flatMap { m ->
    m.steps.filter { it.toolName.isNotBlank() }.map { step ->
        LiveAction(kind = "tool", label = step.label.ifBlank { step.toolName }, detail = step.detail,
            state = if (step.stepState.equals("FAILED", ignoreCase = true)) "failed" else "done")
    } + listOfNotNull(m.text.takeIf { it.isNotBlank() }?.let { LiveAction(kind = "text", text = it) })
}

/** C-65: «Activity» of a task's card: live while it works (also in the background), its conversation once it ended. */
@Composable
internal fun LiveTaskActivity(task: LiveTask) {
    val tools = LocalLiveTaskTools.current
    if (task.executorId.isBlank() || task.state == "queued") return
    Column(verticalArrangement = Arrangement.spacedBy(6.dp)) {
        if (task.open) {
            val actions = task.now?.activity.orEmpty()
            if (actions.isEmpty()) RawText(tr("Nothing yet: it has just started."), style = MaterialTheme.typography.bodySmall, color = GeminiTextMuted)
            else LiveActionList(actions.mapIndexed { index, action -> action.copy(key = "act:${task.id}:$index") }.asReversed())
        } else if (tools.conversation) {
            LaunchedEffect(task.id) { tools.loadActivity(task.id) }
            val actions = tools.activity(task.id)
            when {
                actions == null -> RawText(tr("Loading…"), style = MaterialTheme.typography.bodySmall, color = GeminiTextMuted)
                actions.isEmpty() -> RawText(tr("This engine does not record what its subagents do."),
                    style = MaterialTheme.typography.bodySmall, color = GeminiTextMuted)
                else -> LiveActionList(actions.mapIndexed { index, action -> action.copy(key = "sub:${task.id}:$index") }.asReversed())
            }
        } else {
            LaunchedEffect(task.id) { tools.loadDetail(task.id) }
            val detail = tools.detail(task.id)
            when {
                detail == null -> RawText(tr("Loading…"), style = MaterialTheme.typography.bodySmall, color = GeminiTextMuted)
                transcriptActions(detail).isEmpty() ->
                    RawText(tr("Its conversation is not available."), style = MaterialTheme.typography.bodySmall, color = GeminiTextMuted)
                else -> LiveActionList(transcriptActions(detail).mapIndexed { index, action -> action.copy(key = "said:${task.id}:$index") }
                    .asReversed())  // C-67: newest first
            }
        }
        if (!tools.conversation) LoroTextButton(onClick = { tools.fullScreen(task.id) }) { Text("View full screen") }
    }
}
