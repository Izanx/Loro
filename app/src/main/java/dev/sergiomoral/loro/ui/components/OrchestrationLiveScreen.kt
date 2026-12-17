package dev.sergiomoral.loro.ui.components

import android.provider.Settings
import androidx.compose.ui.semantics.heading
import androidx.compose.ui.semantics.Role
import androidx.compose.animation.core.LinearEasing
import androidx.compose.animation.core.RepeatMode
import androidx.compose.animation.core.animateFloat
import androidx.compose.animation.core.infiniteRepeatable
import androidx.compose.animation.core.rememberInfiniteTransition
import androidx.compose.animation.core.tween
import androidx.compose.foundation.BorderStroke
import androidx.compose.foundation.Canvas
import androidx.compose.foundation.background
import androidx.compose.foundation.clickable
import androidx.compose.foundation.gestures.detectHorizontalDragGestures
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.BoxWithConstraints
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.ExperimentalLayoutApi
import androidx.compose.foundation.layout.FlowRow
import androidx.compose.foundation.layout.IntrinsicSize
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.fillMaxHeight
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.heightIn
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.layout.width
import androidx.compose.foundation.layout.widthIn
import androidx.compose.foundation.lazy.LazyColumn
import androidx.compose.foundation.lazy.LazyListScope
import androidx.compose.foundation.lazy.items
import androidx.compose.foundation.shape.CircleShape
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.automirrored.rounded.PlaylistAddCheck
import androidx.compose.material.icons.rounded.AccountTree
import androidx.compose.material.icons.rounded.Autorenew
import androidx.compose.material.icons.rounded.BatteryAlert
import androidx.compose.material.icons.rounded.Cancel
import androidx.compose.material.icons.rounded.CheckCircle
import androidx.compose.material.icons.rounded.Close
import androidx.compose.material.icons.rounded.Description
import androidx.compose.material.icons.rounded.Download
import androidx.compose.material.icons.rounded.Error
import androidx.compose.material.icons.rounded.EventRepeat
import androidx.compose.material.icons.rounded.HourglassTop
import androidx.compose.material.icons.rounded.PanTool
import androidx.compose.material.icons.rounded.PauseCircle
import androidx.compose.material.icons.rounded.Refresh
import androidx.compose.material.icons.rounded.Replay
import androidx.compose.material.icons.rounded.Schedule
import androidx.compose.material.icons.rounded.StopCircle
import androidx.compose.material.icons.rounded.Timer
import androidx.compose.material.icons.rounded.Toll
import androidx.compose.material.icons.rounded.TipsAndUpdates
import androidx.compose.material.icons.rounded.Tune
import androidx.compose.material3.Icon
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.Surface
import androidx.compose.runtime.Composable
import androidx.compose.runtime.CompositionLocalProvider
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableFloatStateOf
import androidx.compose.runtime.mutableStateListOf
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.saveable.rememberSaveable
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.clip
import androidx.compose.ui.draw.clipToBounds
import androidx.compose.ui.draw.rotate
import androidx.compose.ui.geometry.Offset
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.graphics.Path
import androidx.compose.ui.graphics.PathEffect
import androidx.compose.ui.graphics.StrokeCap
import androidx.compose.ui.graphics.drawscope.DrawScope
import androidx.compose.ui.graphics.drawscope.Stroke
import androidx.compose.ui.graphics.vector.ImageVector
import androidx.compose.ui.input.pointer.pointerInput
import androidx.compose.ui.platform.LocalConfiguration
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.platform.LocalDensity
import androidx.compose.ui.semantics.contentDescription
import androidx.compose.ui.semantics.semantics
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.text.style.TextOverflow
import androidx.compose.ui.unit.dp
import dev.sergiomoral.loro.data.EngineItem
import dev.sergiomoral.loro.data.LiveOwnerQuestion
import dev.sergiomoral.loro.data.LiveParticipant
import dev.sergiomoral.loro.data.LiveRun
import dev.sergiomoral.loro.data.LiveTask
import dev.sergiomoral.loro.data.OrchestrationLiveView
import dev.sergiomoral.loro.data.ParticipantQuota
import dev.sergiomoral.loro.ui.LIVE_RECENT
import dev.sergiomoral.loro.ui.LiveGraphRow
import dev.sergiomoral.loro.ui.LiveTone
import dev.sergiomoral.loro.ui.OrchestrationLiveState
import dev.sergiomoral.loro.ui.i18n.AppLanguage
import dev.sergiomoral.loro.ui.i18n.Text
import dev.sergiomoral.loro.ui.i18n.tr
import dev.sergiomoral.loro.ui.liveCardCanGoBack
import dev.sergiomoral.loro.ui.liveClock
import dev.sergiomoral.loro.ui.liveStamp
import dev.sergiomoral.loro.ui.liveDayLabel
import dev.sergiomoral.loro.ui.liveDuration
import dev.sergiomoral.loro.ui.liveGraphRows
import dev.sergiomoral.loro.ui.liveHeadline
import dev.sergiomoral.loro.ui.liveHomeTasks
import dev.sergiomoral.loro.ui.liveLaneCount
import dev.sergiomoral.loro.ui.liveMessagesFor
import dev.sergiomoral.loro.ui.liveNewestFirst
import dev.sergiomoral.loro.ui.liveModelLine
import dev.sergiomoral.loro.ui.liveName
import dev.sergiomoral.loro.ui.livePickRun
import dev.sergiomoral.loro.ui.liveRecent
import dev.sergiomoral.loro.ui.liveRunView
import dev.sergiomoral.loro.ui.liveRunningRuns
import dev.sergiomoral.loro.ui.liveState
import dev.sergiomoral.loro.ui.liveTaskFacts
import dev.sergiomoral.loro.ui.liveTaskStateWords
import dev.sergiomoral.loro.ui.liveTaskWho
import dev.sergiomoral.loro.ui.liveParticipantStateWords
import dev.sergiomoral.loro.ui.liveSplitParticipants
import dev.sergiomoral.loro.ui.liveTasksByDay
import dev.sergiomoral.loro.ui.liveTokens
import dev.sergiomoral.loro.ui.theme.GeminiBg
import dev.sergiomoral.loro.ui.theme.GeminiBlue
import dev.sergiomoral.loro.ui.theme.GeminiError
import dev.sergiomoral.loro.ui.theme.GeminiOnPrimaryContainer
import dev.sergiomoral.loro.ui.theme.GeminiOutlineVariant
import dev.sergiomoral.loro.ui.theme.GeminiPrimaryContainer
import dev.sergiomoral.loro.ui.theme.GeminiSuccess
import dev.sergiomoral.loro.ui.theme.GeminiSurface
import dev.sergiomoral.loro.ui.theme.GeminiSurfaceContainer
import dev.sergiomoral.loro.ui.theme.GeminiSurfaceLow
import dev.sergiomoral.loro.ui.theme.GeminiText
import dev.sergiomoral.loro.ui.theme.GeminiTextMuted
import dev.sergiomoral.loro.ui.theme.GeminiViolet
import dev.sergiomoral.loro.ui.theme.GeminiWarning
import androidx.compose.material3.Text as RawText

/*
 * ORQ-VISTA: the orchestrator's «Worktree» view, reached from its settings and from the team pill over the chat (CAP-12).
 * ORQ-VISTA-2: two sub-tabs. «Current run» (always first) shows one run, a message of the owner with everything it
 * set off: its participants, graph, tasks, cost and team conversation. Several running: chips on top to switch (the
 * newest by default); none running: the last one, «Last run · finished at HH:MM». «History» is everything.
 * On top a Git-like graph (CAP-26): one lane per participant, one dot per task that leaves the principal and comes
 * back with the report, colour by state, and «Right now» with what is open. Below, the summary, the orchestrator's
 * home (CAP-8) and the team conversation. Tapping a participant or a task opens its card (CAP-9): narrow, it takes
 * the screen with «Back»; wide, it sits beside the map with a divider that can be dragged.
 */

private val GRAPH_ROW = 34.dp
private val GRAPH_LANE = 16.dp
private val GRAPH_START = 10.dp
private val WIDE_FROM = 720.dp

/** What is selected: a task or a participant, by id. */
internal data class LiveSelection(val task: Boolean, val id: String)

/** The screen's colour of a tone. */
@Composable
internal fun liveToneColor(tone: LiveTone): Color = when (tone) {
    LiveTone.PRIMARY -> GeminiBlue
    LiveTone.SUCCESS -> GeminiSuccess
    LiveTone.WARNING -> GeminiWarning
    LiveTone.ERROR -> GeminiError
    LiveTone.QUOTA -> GeminiViolet
    LiveTone.MUTED -> GeminiTextMuted
}

@Composable
internal fun liveStateColor(code: String): Color = liveToneColor(liveState(code).tone)

internal fun liveStateIcon(code: String): ImageVector = when (code) {
    "queued" -> Icons.Rounded.Schedule
    "running", "working" -> Icons.Rounded.Autorenew
    "waiting_tasks" -> Icons.Rounded.HourglassTop
    "waiting_answer" -> Icons.Rounded.PanTool
    "waiting_quota" -> Icons.Rounded.BatteryAlert
    "done_waiting" -> Icons.Rounded.CheckCircle
    "done" -> Icons.Rounded.CheckCircle
    "done_with_problems" -> Icons.Rounded.Error
    "failed", "not_done" -> Icons.Rounded.Cancel
    "stopped" -> Icons.Rounded.StopCircle
    else -> Icons.Rounded.PauseCircle
}

/** The system asks for less motion (animations off in the developer or accessibility settings). */
@Composable
internal fun reducedMotion(): Boolean {
    val resolver = LocalContext.current.contentResolver
    return remember(resolver) { Settings.Global.getFloat(resolver, Settings.Global.ANIMATOR_DURATION_SCALE, 1f) == 0f }
}

/** ORQ-VISTA-2: the icon of a state at work turns, like the web's; still when the system asks for less motion. */
@Composable
internal fun LiveStateIcon(code: String, color: Color, modifier: Modifier = Modifier) {
    val spins = code == "running" || code == "working"
    val angle = if (spins && !reducedMotion()) {
        rememberInfiniteTransition(label = "live-spin").animateFloat(
            0f, 360f, infiniteRepeatable(tween(1000, easing = LinearEasing), RepeatMode.Restart), label = "live-spin-angle",
        ).value
    } else 0f
    Icon(liveStateIcon(code), contentDescription = null, tint = color, modifier = modifier.rotate(angle))
}

/** A state as a small pill: icon and words, in its colour. */
@Composable
internal fun LiveStatePill(code: String, modifier: Modifier = Modifier, words: String = "") {
    val info = liveState(code)
    val color = liveToneColor(info.tone)
    Surface(shape = CircleShape, color = color.copy(alpha = 0.12f), modifier = modifier) {
        Row(Modifier.padding(horizontal = 8.dp, vertical = 3.dp), verticalAlignment = Alignment.CenterVertically,
            horizontalArrangement = Arrangement.spacedBy(4.dp)) {
            LiveStateIcon(code, color, Modifier.size(14.dp))
            // `words` (C-64 «Stopped by you») comes already translated.
            if (words.isNotBlank()) RawText(words, style = MaterialTheme.typography.labelSmall, color = color, maxLines = 1, overflow = TextOverflow.Ellipsis)
            else Text(info.words, style = MaterialTheme.typography.labelSmall, color = color, maxLines = 1, overflow = TextOverflow.Ellipsis)
        }
    }
}

/** ORQ-VISTA-2: the count of what waits for the owner, the same mark as the orchestrator's icon; 0 hides it. */
@Composable
internal fun LiveCountBadge(count: Int, modifier: Modifier = Modifier) {
    if (count <= 0) return
    Surface(shape = CircleShape, color = GeminiBlue, modifier = modifier.semantics { contentDescription = tr("$count waiting for you") }) {
        RawText(if (count > 99) "99+" else count.toString(), Modifier.padding(horizontal = 6.dp, vertical = 1.dp),
            style = MaterialTheme.typography.labelSmall, fontWeight = FontWeight.SemiBold, color = GeminiBg, maxLines = 1)
    }
}

/** An executor's id (or «Principal») in its lane's colour. */
@Composable
internal fun LiveWhoTag(name: String, lane: Int, modifier: Modifier = Modifier) {
    RawText(name, modifier, style = MaterialTheme.typography.labelMedium, fontWeight = FontWeight.SemiBold,
        color = laneColor(lane), maxLines = 1, overflow = TextOverflow.Ellipsis)
}

/** CAP-28 in small: the bar and the percent of a participant's quota. */
@Composable
internal fun LiveQuotaBar(quota: ParticipantQuota?, modifier: Modifier = Modifier) {
    quota ?: return
    val percent = quota.percent
    Row(verticalAlignment = Alignment.CenterVertically, horizontalArrangement = Arrangement.spacedBy(4.dp),
        modifier = modifier.semantics { contentDescription = quota.describe(tr("Quota")) }) {
        // In a row of its own (modifier fills the width) the bar takes what the percent leaves; alone it keeps 40 dp.
        Box((if (modifier == Modifier) Modifier.width(40.dp) else Modifier.weight(1f)).height(4.dp).clip(CircleShape).background(GeminiOutlineVariant)) {
            if (percent != null) Box(Modifier.fillMaxHeight().fillMaxWidth(percent.coerceIn(0, 100) / 100f).background(quotaColor(percent)))
        }
        RawText(if (percent == null) tr("No quota data") else "$percent%", style = MaterialTheme.typography.labelSmall, color = GeminiTextMuted)
    }
}

internal fun engineNameOf(engines: List<EngineItem>, id: String): String = engines.firstOrNull { it.id == id }?.name ?: id

@Composable
internal fun OrchestrationLiveScreen(
    live: OrchestrationLiveState,
    engines: List<EngineItem>,
    onClose: () -> Unit,
    onRefresh: () -> Unit,
    onSettings: () -> Unit,
    /** C-65: a task's activity or conversation, full screen. */
    onFullScreen: (taskId: String) -> Unit,
    onExport: (format: String) -> Unit = {},
    onAnswerTeam: (questionId: String, answer: String) -> Unit = { _, _ -> },
    /** The orchestrator's suggestions to review (the count on its icon), shown with a way to its settings. */
    suggestions: Int = 0,
    /** C-64: stop one task with the owner's reason. */
    onStopTask: (taskId: String, reason: String) -> Unit = { _, _ -> },
    /** C-65: read a finished task's conversation for its card. */
    onLoadDetail: (taskId: String) -> Unit = {},
    /** C-67: read the whole text behind a «Show more» (`msg:<seq>` or `report:<task>`). */
    onLoadFullText: (key: String) -> Unit = {},
    /** C-62: the task asked from the chat is on screen. */
    onTaskShown: () -> Unit = {},
    /** SUB-1: this is the «Team» of the subagents of a conversation (no stop, export or settings; its own activity). */
    conversation: Boolean = false,
    onLoadActivity: (taskId: String) -> Unit = {},
) {
    var selected by rememberSaveable(live.orchestrationId, stateSaver = LiveSelectionSaver) { mutableStateOf<LiveSelection?>(null) }
    // The cards opened from another card: «Back» returns to the one it came from.
    val history = remember(live.orchestrationId) { mutableStateListOf<LiveSelection>() }
    val back = { selected = history.removeLastOrNull() }
    var mode by rememberSaveable(live.orchestrationId) { mutableStateOf("run") }
    var chosenRun by rememberSaveable(live.orchestrationId) { mutableStateOf<Int?>(null) }
    // C-62: a task asked from the chat opens with its card, on the run it belongs to.
    LaunchedEffect(live.pendingTask, live.data) {
        val task = live.pendingTask.takeIf { it.isNotBlank() }?.let { id -> live.data?.tasks?.firstOrNull { it.id == id } }
        if (task != null) {
            history.clear()
            selected = LiveSelection(true, task.id)
            mode = "run"
            chosenRun = task.batch.takeIf { it > 0 }
            onTaskShown()
        }
    }
    var stopping by remember { mutableStateOf<LiveTask?>(null) }  // C-64: asking why
    stopping?.let { task ->
        StopTaskDialog(task.executorId, task.title, onStop = { reason -> onStopTask(task.id, reason) }, onDismiss = { stopping = null })
    }
    val tools = LiveTaskTools(stop = { stopping = it }, fullScreen = onFullScreen, detail = { live.taskDetails[it] },
        loadDetail = onLoadDetail, nowMs = rememberLiveClock(),
        fullText = { key -> live.fullTexts[key] ?: key.takeIf { it.startsWith("report:") }
            ?.let { live.taskDetails[it.removePrefix("report:")]?.report?.ifBlank { null } } },
        loadFullText = onLoadFullText, conversation = conversation,
        activity = { live.activities[it] }, loadActivity = onLoadActivity)
    // CAP-13: the question of the team the owner is answering.
    var answering by remember { mutableStateOf<LiveOwnerQuestion?>(null) }
    answering?.let { q ->
        TeamAnswerDialog(q.question, q.options, onSend = { answer -> if (answer.isNotBlank()) onAnswerTeam(q.id, answer) },
            onDismiss = { answering = null })
    }
    val folds = rememberLiveFolds()  // the owner's folds, remembered; a live refresh does not touch them
    val screenWidth = LocalConfiguration.current.screenWidthDp
    val wide = screenWidth.dp >= WIDE_FROM
    val canGoBack = liveCardCanGoBack(wide, selected != null, history.isNotEmpty())
    FullScreenLayer(GeminiBg, onDismiss = { if (canGoBack) back() else onClose() }) {
      CompositionLocalProvider(LocalLiveTaskTools provides tools, LocalLiveFolds provides folds) {
        BoxWithConstraints(Modifier.fillMaxSize()) {
            val data = live.data
            val pick: (LiveSelection) -> Unit = { history.clear(); selected = it }
            val pickFromCard: (LiveSelection) -> Unit = { next -> selected?.takeIf { it != next }?.let { history.add(it) }; selected = next }
            val card: @Composable (Modifier) -> Unit = { modifier ->
                LiveCardPane(data, selected, engines, modifier, onBack = back.takeIf { canGoBack }, onPick = pickFromCard)
            }
            if (!wide && selected != null && data != null) {
                card(Modifier.fillMaxSize())
            } else {
                val main: @Composable (Modifier) -> Unit = { modifier ->
                    LiveMain(live, engines, selected, modifier, LiveActions(onClose, onRefresh, onSettings, onExport, suggestions, conversation) { answering = it }, pick,
                        LiveRunChoice(mode, { mode = it }, chosenRun, { chosenRun = it }))
                }
                if (wide) LiveSplit(maxWidth.value, main, card) else main(Modifier.fillMaxSize())
            }
        }
      }
    }
}

/** ORQ-VISTA-2: the sub-tab and the run on screen (held by the screen so a task from the chat can choose them). */
private class LiveRunChoice(val mode: String, val setMode: (String) -> Unit, val run: Int?, val setRun: (Int) -> Unit)

/** What the header of the live view can do. */
private class LiveActions(
    val close: () -> Unit,
    val refresh: () -> Unit,
    val settings: () -> Unit,
    val export: (format: String) -> Unit,
    val suggestions: Int,
    /** SUB-1: the team of a conversation: no export and no orchestrator settings. */
    val conversation: Boolean,
    val answerTeam: (LiveOwnerQuestion) -> Unit,
)

/** 58: «Export report» (HTML, printable to PDF) and «Download diagram (SVG)», in one menu to keep the header short. */
@Composable
private fun LiveExportButton(enabled: Boolean, onExport: (String) -> Unit) {
    var open by remember { mutableStateOf(false) }
    Box {
        NamedIconButton(name = tr("Export report"), onClick = { open = true }, enabled = enabled) {
            Icon(Icons.Rounded.Download, contentDescription = tr("Export report"), tint = GeminiTextMuted)
        }
        LoroDropdownMenu(expanded = open, onDismissRequest = { open = false }) {
            LoroMenuItem(text = "Export report", icon = Icons.Rounded.Description, onClick = { open = false; onExport("html") })
            LoroMenuItem(text = "Download diagram (SVG)", icon = Icons.Rounded.AccountTree, onClick = { open = false; onExport("svg") })
        }
    }
}

private val LiveSelectionSaver = androidx.compose.runtime.saveable.Saver<LiveSelection?, String>(
    save = { it?.let { s -> (if (s.task) "t:" else "p:") + s.id } ?: "" },
    restore = { if (it.length < 2) null else LiveSelection(it.startsWith("t:"), it.substring(2)) },
)

/** Wide screens: the map and the card side by side, with a divider that can be dragged. */
@Composable
private fun LiveSplit(totalDp: Float, main: @Composable (Modifier) -> Unit, card: @Composable (Modifier) -> Unit) {
    // The width the owner left is kept after closing the app; while dragging it only lives here and is saved on release.
    var savedCardDp by dev.sergiomoral.loro.ui.rememberPersistentFloat("live_detail_width_dp", 380f)
    var cardDp by remember { mutableFloatStateOf(savedCardDp) }
    val density = LocalDensity.current.density
    val maxCard = (totalDp - 340f).coerceAtLeast(280f)
    val shown = cardDp.coerceIn(280f, maxCard)
    Row(Modifier.fillMaxSize()) {
        main(Modifier.weight(1f).fillMaxHeight())
        Box(
            Modifier.width(14.dp).fillMaxHeight()
                .semantics { contentDescription = tr("Width of the detail") }
                .pointerInput(maxCard) {
                    detectHorizontalDragGestures(onDragEnd = { savedCardDp = cardDp }, onDragCancel = { savedCardDp = cardDp }) { change, dx ->
                        change.consume()
                        cardDp = (cardDp.coerceIn(280f, maxCard) - dx / density).coerceIn(280f, maxCard)
                    }
                },
            contentAlignment = Alignment.Center,
        ) {
            Box(Modifier.width(4.dp).height(40.dp).clip(CircleShape).background(GeminiOutlineVariant))
        }
        card(Modifier.width(shown.dp).fillMaxHeight())
    }
}

@OptIn(ExperimentalLayoutApi::class)
@Composable
private fun LiveMain(
    live: OrchestrationLiveState,
    engines: List<EngineItem>,
    selected: LiveSelection?,
    modifier: Modifier,
    actions: LiveActions,
    onPick: (LiveSelection) -> Unit,
    choice: LiveRunChoice,
) {
    val data = live.data
    // ORQ-VISTA-2: the view always opens on «Current run» (this state goes with the screen when it closes).
    val mode = choice.mode
    val folds = LocalLiveFolds.current
    Column(modifier) {
        Row(Modifier.fillMaxWidth().padding(start = 16.dp, end = 4.dp, top = 8.dp), verticalAlignment = Alignment.CenterVertically) {
            Column(Modifier.weight(1f)) {
                Text(if (actions.conversation) "Team" else "Worktree", Modifier.semantics { heading() }, style = MaterialTheme.typography.titleMedium, color = GeminiText, maxLines = 1)
                data?.title?.takeIf { it.isNotBlank() }?.let {
                    RawText(it, style = MaterialTheme.typography.bodySmall, color = GeminiTextMuted, maxLines = 1, overflow = TextOverflow.Ellipsis)
                }
            }
            NamedIconButton(name = tr("Refresh"), onClick = actions.refresh, enabled = live.orchestrationId.isNotBlank()) {
                Icon(Icons.Rounded.Refresh, contentDescription = tr("Refresh"), tint = GeminiTextMuted)
            }
            if (!actions.conversation) {
                LiveExportButton(enabled = data != null && !live.exporting, onExport = actions.export)
                NamedIconButton(name = tr("Set up orchestrator"), onClick = actions.settings) {
                    Icon(Icons.Rounded.Tune, contentDescription = tr("Set up orchestrator"), tint = GeminiTextMuted)
                }
            }
            NamedIconButton(name = tr("Close"), onClick = actions.close) {
                Icon(Icons.Rounded.Close, contentDescription = tr("Close"), tint = GeminiTextMuted)
            }
        }
        LazyColumn(
            Modifier.fillMaxWidth().weight(1f),
            contentPadding = androidx.compose.foundation.layout.PaddingValues(start = 16.dp, end = 16.dp, top = 6.dp, bottom = 24.dp),
            verticalArrangement = Arrangement.spacedBy(8.dp),
        ) {
            item(key = "modes") {
                LoroSegmented(listOf("run" to "Current run", "history" to "History"), mode, choice.setMode, Modifier.fillMaxWidth())
            }
            if (actions.suggestions > 0) item(key = "suggestions") { LiveSuggestionsNote(actions.suggestions, actions.settings) }
            when {
                live.orchestrationId.isBlank() -> item { LiveEmpty(if (actions.conversation) "Open a conversation to see its team." else "Open or start an orchestration to see its team live.") }
                data == null && live.error != null -> item { LiveEmpty(tr("Could not load the live view.") + " " + live.error) }
                data == null -> item { LiveEmpty("Loading…") }
                mode == "history" -> liveMainItems(data, live.error, engines, selected, onPick, actions.answerTeam, folds)
                else -> liveRunItems(data, choice.run, live.error, engines, selected, onPick, actions.answerTeam, choice.setRun, folds)
            }
        }
    }
}

/** The orchestrator's suggestions to review (the count of its icon on top), with a way to its settings. */
@Composable
private fun LiveSuggestionsNote(count: Int, onReview: () -> Unit) {
    Surface(shape = RoundedCornerShape(16.dp), color = GeminiWarning.copy(alpha = 0.12f), border = BorderStroke(1.dp, GeminiWarning.copy(alpha = 0.4f))) {
        Row(Modifier.fillMaxWidth().padding(horizontal = 12.dp, vertical = 8.dp), verticalAlignment = Alignment.CenterVertically,
            horizontalArrangement = Arrangement.spacedBy(8.dp)) {
            Icon(Icons.Rounded.TipsAndUpdates, contentDescription = null, tint = GeminiWarning, modifier = Modifier.size(18.dp))
            Text(tr("The orchestrator has $count suggestion(s) to review"), Modifier.weight(1f), style = MaterialTheme.typography.bodySmall, color = GeminiText)
            LoroTextButton(onClick = onReview) { Text("Review") }
        }
    }
}

/**
 * ORQ-VISTA-2: «Current run»: the chips of the runs in progress (when more than one), the run's heading and the same
 * blocks as «History» cut to that run.
 */
@OptIn(ExperimentalLayoutApi::class)
private fun LazyListScope.liveRunItems(
    data: OrchestrationLiveView,
    chosen: Int?,
    error: String?,
    engines: List<EngineItem>,
    selected: LiveSelection?,
    onPick: (LiveSelection) -> Unit,
    onAnswerTeam: (LiveOwnerQuestion) -> Unit,
    onChoose: (Int) -> Unit,
    folds: LiveFolds,
) {
    val run = livePickRun(data.runs, data.currentRuns, chosen)
    if (run == null) {
        item(key = "no-runs") {
            LiveEmpty(if (data.isConversation) "No subagents yet. When the agent launches some, they show here." else "No runs yet. Each message you send and everything it sets off shows here.")
        }
        return
    }
    val running = liveRunningRuns(data)
    if (running.size > 1) item(key = "run-chips") {
        FlowRow(horizontalArrangement = Arrangement.spacedBy(6.dp), verticalArrangement = Arrangement.spacedBy(6.dp)) {
            running.forEach { r -> LiveRunChip(r, r.id == run.id) { onChoose(r.id) } }
        }
    }
    item(key = "run-head") { LiveRunHead(run) }
    liveMainItems(liveRunView(data, run), error, engines, selected, onPick, onAnswerTeam, folds, whole = false)
}

/** A run in progress as a chip (the app's pill: selected = primary container with a blue border). */
@Composable
private fun LiveRunChip(run: LiveRun, selected: Boolean, onClick: () -> Unit) {
    Surface(
        shape = CircleShape, color = if (selected) GeminiPrimaryContainer else GeminiSurfaceContainer,
        border = BorderStroke(1.dp, if (selected) GeminiBlue else GeminiOutlineVariant),
        modifier = Modifier.widthIn(max = 280.dp).clip(CircleShape).clickable(role = Role.Button, onClickLabel = run.title, onClick = onClick),
    ) {
        Row(Modifier.heightIn(min = 34.dp).padding(horizontal = 12.dp, vertical = 6.dp), verticalAlignment = Alignment.CenterVertically,
            horizontalArrangement = Arrangement.spacedBy(6.dp)) {
            LiveStateIcon("running", GeminiBlue, Modifier.size(14.dp))
            RawText(run.title.ifBlank { tr("Untitled run") }, style = MaterialTheme.typography.labelMedium, maxLines = 1,
                overflow = TextOverflow.Ellipsis, color = if (selected) GeminiOnPrimaryContainer else GeminiText)
        }
    }
}

/** The run's heading: the owner's message, its state, when it started or finished and how long it took. */
@OptIn(ExperimentalLayoutApi::class)
@Composable
private fun LiveRunHead(run: LiveRun) {
    val live = run.state == "running"
    Column(verticalArrangement = Arrangement.spacedBy(4.dp)) {
        if (!live) Text(tr("Last run · finished at ${liveClock(run.endedAt)}"), style = MaterialTheme.typography.labelLarge, color = GeminiTextMuted)
        RawText(run.title.ifBlank { tr("Untitled run") }, style = MaterialTheme.typography.titleSmall, color = GeminiText,
            maxLines = 3, overflow = TextOverflow.Ellipsis)
        FlowRow(horizontalArrangement = Arrangement.spacedBy(8.dp), verticalArrangement = Arrangement.spacedBy(4.dp)) {
            LiveStatePill(run.state)
            val started = if (live) tr("Started at ${liveClock(run.startedAt)}") + " · " else ""
            RawText(started + tr(liveDuration(run.seconds)), style = MaterialTheme.typography.labelSmall, color = GeminiTextMuted)
        }
    }
}

@OptIn(ExperimentalLayoutApi::class)
private fun LazyListScope.liveMainItems(
    data: OrchestrationLiveView,
    error: String?,
    engines: List<EngineItem>,
    selected: LiveSelection?,
    onPick: (LiveSelection) -> Unit,
    onAnswerTeam: (LiveOwnerQuestion) -> Unit,
    folds: LiveFolds,
    /** False for one run: its heading replaces the orchestration's. */
    whole: Boolean = true,
) {
    if (whole) item(key = "headline") { LiveHeadline(data.state, data.isConversation) }
    if (error != null) item(key = "error") { RawText(error, style = MaterialTheme.typography.bodySmall, color = GeminiError) }
    // Compact cards, two per row (also on a phone); the free ones go under a fold that remembers what the owner chose.
    val (busy, free) = liveSplitParticipants(data.participants)
    if (busy.isNotEmpty()) item(key = "people") { LivePeopleGrid(busy, data, engines, selected, onPick) }
    if (free.isNotEmpty()) {
        val freeOpen = folds.isOpen("free")
        item(key = "free-head") { LiveFoldHeader(tr("Free"), free.size, freeOpen, { folds.toggle("free") }, small = true) }
        if (freeOpen) item(key = "free") { LivePeopleGrid(free, data, engines, selected, onPick) }
    }
    val rows = liveGraphRows(data)
    val lanes = liveLaneCount(data)
    if (rows.isEmpty()) item(key = "graph-empty") {
        LiveEmpty(when {
            data.isConversation -> "No subagents in this turn."
            whole -> "No tasks yet. When the principal delegates, each task shows here."
            else -> "This run delegated nothing."
        })
    }
    // The diagram folds too (open by default): with many tasks it pushes everything else down.
    val graphOpen = folds.isOpen("graph")
    if (rows.isNotEmpty()) item(key = "graph-head") {
        LiveFoldHeader(tr("Diagram"), data.tasks.size, graphOpen, { folds.toggle("graph") })
    }
    if (rows.isNotEmpty() && graphOpen && data.tasksTotal > data.tasks.size) {
        item(key = "graph-more") { Text("Last ${data.tasks.size} of ${data.tasksTotal} tasks", style = MaterialTheme.typography.labelSmall, color = GeminiTextMuted) }
    }
    // One item for the whole graph: the list's spacing between items would cut the lanes.
    if (rows.isNotEmpty() && graphOpen) item(key = "graph") {
        Column {
            rows.forEach { row ->
                val target = row.task?.id
                LiveGraphRowItem(row, lanes, engines, selected?.let { it.task && it.id == target } == true,
                    onClick = target?.let { id -> { onPick(LiveSelection(true, id)) } })
            }
        }
    }
    item(key = "summary") { LiveSummaryChips(data) }
    data.cost?.takeIf { hasCost(it.tokens, it.quota) }?.let { cost ->
        val open = folds.isOpen("cost")
        item(key = "cost-head") { LiveFoldHeader(tr("Cost"), null, open, { folds.toggle("cost") }) }
        if (open) item(key = "cost") { LiveCostBlock(cost, data, engines) }
    }
    item(key = "home-title") { LiveHeading(if (data.isConversation) "Subagents" else "Delegated tasks") }
    item(key = "home") { LiveHome(data, selected, onPick) }
    if (!data.isConversation) liveTeamItems(data, onPick, onAnswerTeam, folds)
}

/**
 * CAP-13: the cards waiting for the owner, the decisions taken without an answer (newest first) and the team
 * conversation; each folds, and the long ones show their 5 newest with «Show all (N)».
 */
private fun LazyListScope.liveTeamItems(
    data: OrchestrationLiveView,
    onPick: (LiveSelection) -> Unit,
    onAnswerTeam: (LiveOwnerQuestion) -> Unit,
    folds: LiveFolds,
) {
    val team = data.team
    if (team.ownerQuestions.isNotEmpty()) {
        val open = folds.isOpen("owner")
        item(key = "owner-title") { LiveFoldHeader(tr("The team asks you"), team.ownerQuestions.size, open, { folds.toggle("owner") }) }
        val cards = liveNewestFirst(team.ownerQuestions) { it.at }  // C-67: newest first
        if (open) items(cards.size, key = { index -> "owner-${cards[index].id}" }) { index ->
            LiveOwnerQuestionItem(cards[index], onAnswerTeam)
        }
    }
    if (team.decisions.isNotEmpty()) {
        val decisions = liveNewestFirst(team.decisions) { it.at }
        liveFoldedList("decisions", tr("Decisions without an answer"), decisions, folds, newestFirst = true,
            note = if (team.pendingReview > 0) tr("${team.pendingReview} pending review") else "",
            key = { it.id }) { LiveDecisionItem(it, data, onTask = { id -> onPick(LiveSelection(true, id)) }) }
    }
    val said = liveMessagesFor(data)
    liveFoldedList("talk", tr("Team conversation"), said, folds, newestFirst = true, empty = "Nothing said yet.") {  // C-67
        LiveMessageItem(it, data, onTask = { id -> onPick(LiveSelection(true, id)) })
    }
}

/** A long list of the main view as a folding section: header, «Show all (N)» and its 5 newest (or all). */
private fun <T> LazyListScope.liveFoldedList(
    fold: String,
    title: String,
    list: List<T>,
    folds: LiveFolds,
    newestFirst: Boolean = false,
    note: String = "",
    empty: String = "",
    key: ((T) -> String)? = null,
    row: @Composable (T) -> Unit,
) {
    val open = folds.isOpen(fold, list.size)
    item(key = "$fold-head") { LiveFoldHeader(title, list.size, open, { folds.toggle(fold, list.size) }, note = note) }
    if (!open) return
    if (list.isEmpty() && empty.isNotBlank()) item(key = "$fold-empty") { LiveEmpty(empty) }
    val all = folds.showsAll(fold)
    if (list.size > LIVE_RECENT) item(key = "$fold-all") { LiveShowAll(list.size, all) { folds.toggleAll(fold) } }
    val shown = liveRecent(list, all, newestFirst)
    val first = if (newestFirst) 0 else list.size - shown.size  // the index in the whole list, for a stable key
    items(shown.size, key = { index -> key?.invoke(shown[index])?.let { "$fold-$it" } ?: "$fold-${first + index}" }) { index -> row(shown[index]) }
}

@Composable
internal fun LiveEmpty(text: String) {
    Text(text, Modifier.fillMaxWidth().padding(vertical = 12.dp), style = MaterialTheme.typography.bodyMedium, color = GeminiTextMuted)
}

@Composable
internal fun LiveHeading(text: String) {
    Text(text, Modifier.padding(top = 8.dp), style = MaterialTheme.typography.titleSmall, color = GeminiText)
}

@Composable
private fun LiveHeadline(state: String, conversation: Boolean = false) {
    val tone = when (state) {
        "running", "background" -> GeminiBlue
        "waiting_answer" -> GeminiWarning
        else -> GeminiOutlineVariant
    }
    val pulsing = state == "running" || state == "background"
    val alpha = if (pulsing) {
        rememberInfiniteTransition(label = "live-headline").animateFloat(
            0.35f, 1f, infiniteRepeatable(tween(900, easing = LinearEasing), RepeatMode.Reverse), label = "live-headline-dot",
        ).value
    } else 1f
    Row(verticalAlignment = Alignment.CenterVertically, horizontalArrangement = Arrangement.spacedBy(8.dp)) {
        Box(Modifier.size(10.dp).clip(CircleShape).background(tone.copy(alpha = alpha)))
        Text(liveHeadline(state, conversation), style = MaterialTheme.typography.bodyMedium, color = GeminiText)
    }
}

/** Participant cards two per row; an odd last card leaves its half empty. */
@Composable
private fun LivePeopleGrid(
    people: List<LiveParticipant>, data: OrchestrationLiveView, engines: List<EngineItem>, selected: LiveSelection?,
    onPick: (LiveSelection) -> Unit,
) {
    Column(verticalArrangement = Arrangement.spacedBy(8.dp)) {
        people.chunked(2).forEach { pair ->
            Row(Modifier.fillMaxWidth().height(IntrinsicSize.Min), horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                pair.forEach { p ->
                    LiveParticipantChip(p, engines, selected?.let { !it.task && it.id == p.id } == true,
                        tr(liveParticipantStateWords(p, data.tasks)), Modifier.weight(1f).fillMaxHeight()) { onPick(LiveSelection(false, p.id)) }
                }
                if (pair.size == 1) Spacer(Modifier.weight(1f))
            }
        }
    }
}

/** A compact participant: its colour and short name, its state and a thin quota bar. The engine and model are not shown. */
@Composable
private fun LiveParticipantChip(
    p: LiveParticipant, engines: List<EngineItem>, selected: Boolean, stateWords: String, modifier: Modifier, onClick: () -> Unit,
) {
    val description = listOf(liveName(p), liveModelLine(engineNameOf(engines, p.engine), p.model), stateWords).filter { it.isNotBlank() }.joinToString(", ")
    Surface(
        shape = RoundedCornerShape(14.dp),
        color = if (selected) GeminiPrimaryContainer else GeminiSurfaceContainer,
        border = BorderStroke(1.dp, if (selected) GeminiBlue else GeminiOutlineVariant),
        modifier = modifier.heightIn(min = 48.dp).clip(RoundedCornerShape(14.dp))
            .clickable(role = Role.Button, onClick = onClick).semantics { contentDescription = description },
    ) {
        Column(Modifier.padding(horizontal = 10.dp, vertical = 6.dp), verticalArrangement = Arrangement.spacedBy(3.dp)) {
            Row(verticalAlignment = Alignment.CenterVertically, horizontalArrangement = Arrangement.spacedBy(6.dp)) {
                Box(Modifier.size(8.dp).clip(CircleShape).background(laneColor(p.lane)))
                LiveWhoTag(liveName(p), p.lane, Modifier.weight(1f))
            }
            LiveStatePill(p.state, words = stateWords)
            LiveQuotaBar(p.quota, Modifier.fillMaxWidth())
        }
    }
}

/** One row of the graph: its piece of the lanes on the left and what happened on the right. */
@Composable
private fun LiveGraphRowItem(
    row: LiveGraphRow, lanes: Int, engines: List<EngineItem>, selected: Boolean, onClick: (() -> Unit)?,
) {
    // C-95: with many columns the graph tightens its lane spacing (never past 40% of THIS row, which in the split panel is
    // narrower than the screen) so the title keeps its width.
    BoxWithConstraints(Modifier.fillMaxWidth()) {
    val screenWidth = maxWidth
    val natural = GRAPH_START * 2 + GRAPH_LANE * (lanes - 1).coerceAtLeast(0)
    val width = natural.coerceAtMost(screenWidth * 0.4f).coerceAtLeast(GRAPH_START * 2)
    val scale = if (natural > GRAPH_START * 2) ((width - GRAPH_START * 2) / (natural - GRAPH_START * 2)).coerceIn(0.2f, 1f) else 1f
    val narrow = screenWidth < 400.dp
    Row(
        Modifier.fillMaxWidth().height(IntrinsicSize.Min).heightIn(min = GRAPH_ROW)
            .background(if (selected) GeminiPrimaryContainer.copy(alpha = 0.5f) else Color.Transparent)
            .then(if (onClick != null) Modifier.clickable(role = Role.Button, onClick = onClick) else Modifier),
        verticalAlignment = Alignment.CenterVertically,
    ) {
        LiveGraphCell(row, scale, Modifier.width(width).fillMaxHeight().clipToBounds())
        Column(Modifier.weight(1f).padding(start = 6.dp, top = 4.dp, bottom = 4.dp)) {
            LiveGraphLabel(row, engines, showWho = !narrow || lanes <= 3)
        }
        // C-64: a task still working can be stopped from its row.
        if (row.kind == LiveGraphRow.Kind.NOW) row.task?.let { LiveStopIcon(it) }
    }
    }
}

@Composable
private fun LiveGraphCell(row: LiveGraphRow, scale: Float, modifier: Modifier) {
    val surface = GeminiSurface
    val pulse = if (row.kind == LiveGraphRow.Kind.NOW) {
        rememberInfiniteTransition(label = "live-now").animateFloat(
            0.45f, 1f, infiniteRepeatable(tween(900, easing = LinearEasing), RepeatMode.Reverse), label = "live-now-dot",
        ).value
    } else 1f
    val dotColor = row.task?.let { liveStateColor(it.state) } ?: GeminiBlue
    val openColors = row.open.map { (task, _) -> liveStateColor(task.state) }
    Canvas(modifier) { drawLiveCell(row, scale, surface, dotColor, openColors, pulse) }
}

private fun DrawScope.drawLiveCell(row: LiveGraphRow, scale: Float, surface: Color, dotColor: Color, openColors: List<Color>, pulse: Float) {
    val x = { lane: Int -> GRAPH_START.toPx() + lane * GRAPH_LANE.toPx() * scale }
    val h = size.height
    val mid = h / 2
    val stroke = 2.dp.toPx()
    val dash = PathEffect.dashPathEffect(floatArrayOf(3.dp.toPx(), 3.dp.toPx()))
    // C-63: rows go newest first, so what is drawn oldest-to-newest downwards is flipped upside down.
    val flip = { y: Float -> h - y }
    // C-95: [col] is where it is drawn, [lane] (its executor's) the colour.
    fun line(col: Int, lane: Int, y0: Float, y1: Float, dashed: Boolean = false) =
        drawLine(laneColor(lane), Offset(x(col), flip(y0)), Offset(x(col), flip(y1)), stroke, StrokeCap.Round, if (dashed) dash else null)
    fun curve(fromLane: Int, y0: Float, toLane: Int, y1: Float, color: Color) {
        val path = Path().apply {
            moveTo(x(fromLane), flip(y0))
            cubicTo(x(fromLane), flip((y0 + y1) / 2), x(toLane), flip((y0 + y1) / 2), x(toLane), flip(y1))
        }
        drawPath(path, color, style = Stroke(stroke, cap = StrokeCap.Round))
    }
    line(0, 0, 0f, h)
    row.through.forEach { line(it.col, it.lane, 0f, h, it.queued) }
    when (row.kind) {
        LiveGraphRow.Kind.FORK -> {
            curve(0, mid, row.col, h, laneColor(row.lane))
            drawCircle(laneColor(0), 3.5.dp.toPx(), Offset(x(0), mid))
        }
        LiveGraphRow.Kind.MERGE -> {
            line(row.col, row.lane, 0f, mid)
            curve(row.col, mid, 0, h, laneColor(row.lane))
            drawCircle(dotColor, 5.dp.toPx(), Offset(x(row.col), mid))
        }
        LiveGraphRow.Kind.NOW -> row.open.forEachIndexed { index, (task, col) ->
            line(col, row.lane, 0f, mid, task.state == "queued")
            val center = Offset(x(col), mid)
            drawCircle(surface, 5.dp.toPx(), center)
            drawCircle(openColors[index].copy(alpha = pulse), 5.dp.toPx(), center, style = Stroke(2.5.dp.toPx()))
        }
    }
}

@Composable
private fun LiveGraphLabel(row: LiveGraphRow, engines: List<EngineItem>, showWho: Boolean = true) {
    val task = row.task ?: return
    val name = liveTaskWho(task).ifBlank { engineNameOf(engines, task.engine) }
    Row(verticalAlignment = Alignment.CenterVertically, horizontalArrangement = Arrangement.spacedBy(6.dp)) {
        // 74: a queued task may have no executor yet: no empty tag (and no double gap) before its title.
        if (name.isNotBlank() && showWho) LiveWhoTag(name, row.lane, Modifier.widthIn(max = 120.dp))
        val (text, meta) = when (row.kind) {
            // C-61/C-63: what it does now and how long it has been working; the row opens its card.
            LiveGraphRow.Kind.NOW -> {
                val doing = if (task.state == "running") task.now?.progress?.ifBlank { null } ?: task.now?.step.orEmpty()
                    else tr(liveTaskStateWords(task))
                (task.title to doing) to (if (task.open) liveRunningText(task) else "")
            }
            LiveGraphRow.Kind.FORK -> (task.title to "") to liveStamp(task.createdAt)
            LiveGraphRow.Kind.MERGE -> {
                val files = task.report?.files?.size ?: 0
                val words = if (task.stoppedByOwner) tr("Stopped by you") else tr(liveState(task.state).words)
                (words + if (files > 0) " · " + tr("$files file(s)") else "").let { it to "" } to
                    listOf(liveDuration(task.seconds), liveStamp(task.endedAt)).filter { it.isNotBlank() }.joinToString(" · ")
            }
        }
        // C-95: the title whole on one line (an ellipsis only if it does not fit); the detail on a smaller second line.
        Column(Modifier.weight(1f).widthIn(min = 72.dp)) {
            RawText(text.first, style = MaterialTheme.typography.bodySmall, color = GeminiText, maxLines = 1, overflow = TextOverflow.Ellipsis)
            if (text.second.isNotBlank()) RawText(text.second, style = MaterialTheme.typography.labelSmall, color = GeminiTextMuted,
                maxLines = 1, overflow = TextOverflow.Ellipsis)
        }
        if (meta.isNotBlank()) RawText(meta, style = MaterialTheme.typography.labelSmall, color = GeminiTextMuted, maxLines = 1)
    }
}

@OptIn(ExperimentalLayoutApi::class)
@Composable
private fun LiveSummaryChips(data: OrchestrationLiveView) {
    val s = data.summary
    val chips = listOfNotNull(
        Triple(Icons.Rounded.CheckCircle, LiveTone.SUCCESS, tr("Completed: ${s.done}")),
        if (s.doneWithProblems > 0) Triple(Icons.Rounded.Error, LiveTone.WARNING, tr("With problems: ${s.doneWithProblems}")) else null,
        if (s.failed > 0) Triple(Icons.Rounded.Cancel, LiveTone.ERROR, tr("Failed: ${s.failed}")) else null,
        Triple(Icons.Rounded.Autorenew, LiveTone.PRIMARY, tr("In progress: ${s.running}")),
        if (!data.isConversation) Triple(Icons.Rounded.Schedule, LiveTone.MUTED, tr("Pending: ${s.pending}")) else null,
        if (s.rounds > 0) Triple(Icons.Rounded.Replay, LiveTone.MUTED, tr("Round ${s.rounds}")) else null,
        if (s.seconds > 0) Triple(Icons.Rounded.Timer, LiveTone.MUTED, liveDuration(s.seconds)) else null,
        if (s.tokens > 0) Triple(Icons.Rounded.Toll, LiveTone.MUTED, "${liveTokens(s.tokens)} tokens") else null,
    )
    FlowRow(Modifier.padding(top = 6.dp), horizontalArrangement = Arrangement.spacedBy(6.dp), verticalArrangement = Arrangement.spacedBy(6.dp)) {
        chips.forEach { (icon, tone, text) ->
            val color = liveToneColor(tone)
            Surface(shape = CircleShape, color = GeminiSurfaceContainer, border = BorderStroke(1.dp, GeminiOutlineVariant)) {
                Row(Modifier.padding(horizontal = 10.dp, vertical = 5.dp), verticalAlignment = Alignment.CenterVertically,
                    horizontalArrangement = Arrangement.spacedBy(5.dp)) {
                    Icon(icon, contentDescription = null, tint = color, modifier = Modifier.size(14.dp))
                    RawText(text, style = MaterialTheme.typography.labelMedium, color = GeminiText, maxLines = 1)
                }
            }
        }
    }
}

/** CAP-8: the orchestrator's home, its tasks running, planned and closed, and the scheduled tasks that continue it. */
@Composable
private fun LiveHome(data: OrchestrationLiveView, selected: LiveSelection?, onPick: (LiveSelection) -> Unit) {
    val lanes = data.participants.associate { it.id to it.lane }
    val folds = LocalLiveFolds.current
    Column(verticalArrangement = Arrangement.spacedBy(4.dp)) {
        listOf(
            LiveHomeGroup("running", "In progress", data.home.running, "Nothing running."),
            LiveHomeGroup("planned", "Planned", data.home.planned, "Nothing waiting."),
            LiveHomeGroup("closed", "Closed", data.home.closed, "Nothing closed yet."),
        ).forEach { group ->
            val tasks = liveHomeTasks(data, group.ids)
            // 73: under «Planned», the tasks of the plan waiting for «Go ahead» (none of them has run).
            val planned = if (group.key == "planned") data.home.plan?.items.orEmpty() else emptyList()
            // Each group folds with its count («Closed · 29» starts folded past 5); a long one shows its 5 newest.
            val count = tasks.size + planned.size
            val open = folds.isOpen(group.key, count)
            LiveFoldHeader(tr(group.title), count, open, { folds.toggle(group.key, count) }, small = true)
            if (!open) return@forEach
            if (tasks.isEmpty() && planned.isEmpty()) Text(group.empty, style = MaterialTheme.typography.bodySmall, color = GeminiTextMuted)
            LiveLimited(group.key, tasks, newestFirst = true, tasks = true) { shown ->  // C-67: every group newest first
                LiveTaskLines(shown, { lanes[it] ?: 0 }, selected, onPick)
            }
            planned.forEach { item ->
                Row(Modifier.fillMaxWidth().heightIn(min = 38.dp).padding(horizontal = 10.dp, vertical = 6.dp),
                    verticalAlignment = Alignment.CenterVertically, horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                    Icon(Icons.AutoMirrored.Rounded.PlaylistAddCheck, contentDescription = null, tint = GeminiTextMuted, modifier = Modifier.size(16.dp))
                    LiveWhoTag(item.executorId.ifBlank { "—" }, lanes[item.executorId] ?: 0, Modifier.widthIn(max = 110.dp))
                    RawText(item.title, Modifier.weight(1f), style = MaterialTheme.typography.bodySmall, color = GeminiText,
                        maxLines = 2, overflow = TextOverflow.Ellipsis)
                    val waits = item.after.orEmpty().takeIf { it.isNotEmpty() }?.let { " · " + tr("Waits for: ${it.joinToString(", ")}") }.orEmpty()
                    RawText(tr("Step ${item.step}") + waits, style = MaterialTheme.typography.labelSmall, color = GeminiTextMuted)
                }
            }
        }
        val scheduledOpen = folds.isOpen("scheduled")
        if (data.home.scheduled.isNotEmpty()) {
            LiveFoldHeader(tr("Scheduled"), data.home.scheduled.size, scheduledOpen, { folds.toggle("scheduled") }, small = true)
        }
        if (data.home.scheduled.isNotEmpty() && scheduledOpen) {
            data.home.scheduled.forEach { scheduled ->
                Row(verticalAlignment = Alignment.CenterVertically, horizontalArrangement = Arrangement.spacedBy(6.dp)) {
                    Icon(Icons.Rounded.EventRepeat, contentDescription = null, tint = GeminiTextMuted, modifier = Modifier.size(16.dp))
                    RawText(scheduled.prompt.orEmpty(), Modifier.weight(1f), style = MaterialTheme.typography.bodySmall, color = GeminiText,
                        maxLines = 2, overflow = TextOverflow.Ellipsis)
                    RawText(liveStamp(scheduled.nextRun), style = MaterialTheme.typography.labelSmall, color = GeminiTextMuted)
                }
            }
        }
    }
}

/** One group of the home: its fold key, title, task ids and what it says when empty. */
private data class LiveHomeGroup(val key: String, val title: String, val ids: List<String>, val empty: String)

/** ORQ-VISTA-2: task rows with a header («Today», «Yesterday» or the date) each time the day changes. */
@Composable
internal fun LiveTaskLines(tasks: List<LiveTask>, laneOf: (String) -> Int, selected: LiveSelection?, onPick: (LiveSelection) -> Unit) {
    val today = java.time.LocalDate.now()
    liveTasksByDay(tasks).forEach { (day, group) ->
        if (day != null) {
            Text(tr(liveDayLabel(day, today, AppLanguage.locale)), Modifier.padding(start = 4.dp, top = 4.dp),
                style = MaterialTheme.typography.labelMedium, color = GeminiTextMuted)
        }
        group.forEach { task ->
            LiveTaskLine(task, laneOf(task.executorId), selected?.let { it.task && it.id == task.id } == true) {
                onPick(LiveSelection(true, task.id))
            }
        }
    }
}

/** One task in a list: its state's dot, its executor, its title with how it ended, how long and how many files, and its time. */
@Composable
internal fun LiveTaskLine(task: LiveTask, lane: Int, selected: Boolean, onClick: () -> Unit) {
    Row(
        Modifier.fillMaxWidth().heightIn(min = 38.dp).clip(RoundedCornerShape(10.dp))
            .background(if (selected) GeminiPrimaryContainer.copy(alpha = 0.5f) else GeminiSurfaceLow)
            .clickable(role = Role.Button, onClick = onClick).padding(horizontal = 10.dp, vertical = 6.dp),
        verticalAlignment = Alignment.CenterVertically, horizontalArrangement = Arrangement.spacedBy(8.dp),
    ) {
        Box(Modifier.size(9.dp).clip(CircleShape).background(liveStateColor(task.state)))
        // FALLA 7b: a queued task of a chain has no executor yet: no empty name (and no gap) before its title.
        if (liveTaskWho(task).isNotBlank()) LiveWhoTag(liveTaskWho(task), lane, Modifier.widthIn(max = 110.dp))
        Column(Modifier.weight(1f)) {
            RawText(task.title, style = MaterialTheme.typography.bodySmall, color = GeminiText, maxLines = 2, overflow = TextOverflow.Ellipsis)
            RawText(liveTaskFacts(task), style = MaterialTheme.typography.labelSmall, color = liveStateColor(task.state),
                maxLines = 1, overflow = TextOverflow.Ellipsis)
        }
        // 74: a task that still waits for others of its turn says for which ones.
        val meta = when {
            task.state == "queued" && task.after.isNotEmpty() -> tr("Waits for: ${task.after.joinToString(", ")}")
            task.open -> liveRunningText(task)  // C-61: how long it has been working
            else -> liveStamp(task.endedAt ?: task.startedAt ?: task.createdAt)
        }
        RawText(meta, Modifier.widthIn(max = 160.dp), style = MaterialTheme.typography.labelSmall, color = GeminiTextMuted,
            maxLines = 2, overflow = TextOverflow.Ellipsis)
        LiveStopIcon(task)  // C-64
    }
}
