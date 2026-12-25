package dev.sergiomoral.loro.ui.components

import dev.sergiomoral.loro.ui.foldIcon
import androidx.compose.foundation.BorderStroke
import androidx.compose.ui.semantics.contentDescription
import androidx.compose.ui.semantics.heading
import androidx.compose.ui.semantics.semantics
import androidx.compose.ui.semantics.Role
import androidx.compose.foundation.background
import androidx.compose.foundation.clickable
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.ColumnScope
import androidx.compose.foundation.layout.ExperimentalLayoutApi
import androidx.compose.foundation.layout.FlowRow
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.heightIn
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.layout.widthIn
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.shape.CircleShape
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.foundation.verticalScroll
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.automirrored.rounded.ArrowBack
import androidx.compose.material.icons.automirrored.rounded.Assignment
import androidx.compose.material.icons.automirrored.rounded.Chat
import androidx.compose.material.icons.automirrored.rounded.Reply
import androidx.compose.material.icons.automirrored.rounded.HelpOutline
import androidx.compose.material.icons.automirrored.rounded.StickyNote2
import androidx.compose.material.icons.rounded.AssignmentTurnedIn
import androidx.compose.material.icons.rounded.Block
import androidx.compose.material.icons.rounded.Error
import androidx.compose.material.icons.rounded.StopCircle
import androidx.compose.material.icons.rounded.Gavel
import androidx.compose.material.icons.rounded.PanTool
import androidx.compose.material.icons.rounded.TaskAlt
import androidx.compose.material.icons.rounded.Groups
import androidx.compose.material.icons.rounded.Info
import androidx.compose.material.icons.rounded.Insights
import androidx.compose.material.icons.rounded.Person
import androidx.compose.material.icons.rounded.RateReview
import androidx.compose.material.icons.rounded.Report
import androidx.compose.material.icons.rounded.SmartToy
import androidx.compose.material.icons.rounded.SwapHoriz
import androidx.compose.material.icons.rounded.Warning
import androidx.compose.material3.Icon
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.Surface
import androidx.compose.runtime.Composable
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.layout.onSizeChanged
import androidx.compose.ui.draw.clip
import androidx.compose.ui.graphics.vector.ImageVector
import androidx.compose.ui.text.style.TextOverflow
import androidx.compose.ui.unit.dp
import dev.sergiomoral.loro.data.EngineItem
import dev.sergiomoral.loro.data.LiveMessage
import dev.sergiomoral.loro.data.LiveParticipant
import dev.sergiomoral.loro.data.LiveTask
import dev.sergiomoral.loro.data.OrchestrationLiveView
import dev.sergiomoral.loro.ui.i18n.Text
import dev.sergiomoral.loro.ui.i18n.tr
import dev.sergiomoral.loro.ui.liveClock
import dev.sergiomoral.loro.ui.liveStamp
import dev.sergiomoral.loro.ui.liveDecisionState
import dev.sergiomoral.loro.ui.liveMessageTags
import dev.sergiomoral.loro.ui.liveMessageText
import dev.sergiomoral.loro.ui.liveTeamCounts
import dev.sergiomoral.loro.ui.liveMessageKey
import dev.sergiomoral.loro.ui.liveMessagesFor
import dev.sergiomoral.loro.ui.liveNewestFirst
import dev.sergiomoral.loro.ui.liveModelLine
import dev.sergiomoral.loro.ui.liveName
import dev.sergiomoral.loro.ui.liveSplitParticipants
import dev.sergiomoral.loro.ui.liveTeamLabel
import dev.sergiomoral.loro.ui.liveTeamPeople
import dev.sergiomoral.loro.ui.liveTaskWho
import dev.sergiomoral.loro.ui.liveTokens
import dev.sergiomoral.loro.ui.liveTimelineText
import dev.sergiomoral.loro.ui.liveWho
import dev.sergiomoral.loro.ui.liveTaskStateWords
import dev.sergiomoral.loro.ui.liveParticipantStateWords
import dev.sergiomoral.loro.ui.theme.GeminiBlue
import dev.sergiomoral.loro.ui.theme.GeminiOutlineVariant
import dev.sergiomoral.loro.ui.theme.GeminiSurfaceContainer
import dev.sergiomoral.loro.ui.theme.GeminiSurfaceLow
import dev.sergiomoral.loro.ui.theme.GeminiText
import dev.sergiomoral.loro.ui.theme.GeminiTextMuted
import dev.sergiomoral.loro.ui.theme.LoroMono
import androidx.compose.material3.Text as RawText

/*
 * ORQ-VISTA cards (CAP-9): a task's card (now, «Done means», C-65 «Activity», report, notes, timeline) and a
 * participant's card (quota, now, questions and answers, its tasks and what it says and hears); the team
 * conversation's lines; and the team pill over the chat (CAP-12).
 */

/** The card of what is selected, or (wide screens) the hint to tap something. */
@Composable
internal fun LiveCardPane(
    data: OrchestrationLiveView?,
    selected: LiveSelection?,
    engines: List<EngineItem>,
    modifier: Modifier,
    onBack: (() -> Unit)?,
    onPick: (LiveSelection) -> Unit,
) {
    val task = selected?.takeIf { it.task }?.let { s -> data?.tasks?.firstOrNull { it.id == s.id } }
    val person = selected?.takeIf { !it.task }?.let { s -> data?.participants?.firstOrNull { it.id == s.id } }
    Surface(modifier, color = GeminiSurfaceLow) {
        Column(Modifier.verticalScroll(rememberScrollState()).padding(16.dp), verticalArrangement = Arrangement.spacedBy(12.dp)) {
            when {
                data != null && task != null -> LiveTaskCard(task, data, engines, onBack)
                data != null && person != null -> LiveParticipantCard(person, data, engines, onBack, onPick)
                else -> LiveEmpty("Tap a participant or a task to see its card.")
            }
        }
    }
}

@Composable
private fun LiveCardHead(title: String, lane: Int, subtitle: String, state: String, onBack: (() -> Unit)?, stateWords: String = "") {
    Row(verticalAlignment = Alignment.Top, horizontalArrangement = Arrangement.spacedBy(4.dp)) {
        if (onBack != null) NamedIconButton(name = tr("Back"), onClick = onBack) {
            Icon(Icons.AutoMirrored.Rounded.ArrowBack, contentDescription = tr("Back"), tint = GeminiTextMuted)
        }
        Column(Modifier.weight(1f).padding(top = 6.dp), verticalArrangement = Arrangement.spacedBy(4.dp)) {
            RawText(title, style = MaterialTheme.typography.titleSmall, color = if (lane >= 0) laneColor(lane) else GeminiText)
            if (subtitle.isNotBlank()) RawText(subtitle, style = MaterialTheme.typography.bodySmall, color = GeminiTextMuted)
            LiveStatePill(state, words = stateWords)
        }
    }
}

/** A titled section of a card; with a [fold] key it folds (remembered) and its header says [count]. */
@Composable
private fun LiveSection(title: String, fold: String? = null, count: Int? = null, content: @Composable ColumnScope.() -> Unit) {
    Column(verticalArrangement = Arrangement.spacedBy(4.dp)) {
        if (fold == null) {
            Text(title, Modifier.semantics { heading() }, style = MaterialTheme.typography.labelLarge, color = GeminiText)
            content()
            return@Column
        }
        val folds = LocalLiveFolds.current
        val open = folds.isOpen(fold, count ?: 0)
        LiveFoldHeader(tr(title), count, open, { folds.toggle(fold, count ?: 0) }, small = true)
        if (open) content()
    }
}

@Composable
private fun Body(text: String, muted: Boolean = false, mono: Boolean = false) {
    RawText(text, style = MaterialTheme.typography.bodySmall, color = if (muted) GeminiTextMuted else GeminiText,
        fontFamily = if (mono) LoroMono else null)
}

@Composable
private fun LiveTaskCard(task: LiveTask, data: OrchestrationLiveView, engines: List<EngineItem>, onBack: (() -> Unit)?) {
    val lane = data.participants.firstOrNull { it.id == task.executorId }?.lane ?: 0
    val subtitle = listOfNotNull(
        liveTaskWho(task).ifBlank { null },
        liveModelLine(engineNameOf(engines, task.engine), task.model).ifBlank { null },
        if (task.round > 0) tr("Round ${task.round}") else null,
        task.area?.ifBlank { null },
        if (task.isSubagent && task.tokens > 0) "${liveTokens(task.tokens)} tokens" else null,
    ).joinToString(" · ")
    LiveCardHead(task.title.ifBlank { task.id }, lane, subtitle, task.state, onBack,
        stateWords = if (task.stoppedByOwner) tr("Stopped by you") else tr(liveTaskStateWords(task)))
    LiveTaskNow(task)
    if (task.state == "waiting_quota" && !task.resetAt.isNullOrBlank()) {
        LiveSection("Waiting for quota") { Body(tr("Back at ${liveClock(task.resetAt)}")) }
    }
    if (!task.isSubagent) LiveDoneMeans(task)
    if (task.executorId.isNotBlank() && task.state != "queued") LiveSection("Activity", fold = "card-activity") { LiveTaskActivity(task) }  // C-65
    task.report?.let { LiveReportSection(task.id, it) }
    task.cost?.takeIf { hasCost(it.tokens, it.quota, it.stoppedByBudget) }?.let { cost ->
        LiveSection("Cost") { CostCardLines(cost.tokens, cost.inputTokens, cost.outputTokens, cost.quota, engines, cost.stoppedByBudget) }
    }
    if (!task.isSubagent) LiveTaskTeamSection(task, data)
    if (task.notes.isNotEmpty()) {
        LiveSection("Team board notes", fold = "card-notes", count = task.notes.size) {
            liveNewestFirst(task.notes) { it.at }.forEach { note ->  // C-67: newest first, as Markdown
                LiveLine(liveStamp(note.at)) { LiveLongText("bnote:${task.id}:${note.at}", note.text) }
            }
        }
    }
    LiveSection("Timeline", fold = "card-timeline", count = task.timeline.size) {
        task.timeline.asReversed().forEach { entry ->  // C-67: newest first
            val (words, detail) = liveTimelineText(entry.kind, entry.detail)
            LiveLine(words + if (detail.isNotBlank()) " · $detail" else "", liveStamp(entry.at))
        }
    }
    if (!task.isSubagent) LiveSection("Full instruction", fold = "card-instruction") { LiveLongText("instr:${task.id}", task.instruction) }  // folded by default
}


/** C-61/C-64: how long it has been working, «Stop», its real step with its last actions, and «Stopped by you». */
@Composable
private fun LiveTaskNow(task: LiveTask) {
    if (task.open) {
        Body(liveRunningText(task), muted = true)  // C-61: counted on the phone
        val tools = LocalLiveTaskTools.current
        if (task.executorId.isNotBlank() && !tools.conversation) LoroTextButton(style = LoroButtonStyle.Danger, onClick = { tools.stop(task) }, autoIcon = false) {
            Icon(Icons.Rounded.StopCircle, contentDescription = null, modifier = Modifier.size(16.dp))
            Text("Stop", Modifier.padding(start = 6.dp))
        }
    }
    if (task.after.isNotEmpty()) Body(tr("Waits for: ${task.after.joinToString(", ")}"), muted = true)  // 74
    val now = task.now
    val doing = listOfNotNull(
        if (now?.waiting == true) tr("Waiting for your permission") else null,
        if (now?.stalled == true) tr("No recent sign") else null,
        now?.progress?.ifBlank { null },
        now?.step?.ifBlank { null },
    )
    // C-61: the real step and, under it, its last actions.
    if (doing.isNotEmpty() || now?.recent.orEmpty().isNotEmpty()) LiveSection("Doing now", fold = "card-now") {
        if (doing.isNotEmpty()) RawText(doing.joinToString(" · "), style = MaterialTheme.typography.bodyMedium, color = GeminiText)
        LiveActionList(now?.recent.orEmpty(), short = true)
    }
    if (task.stoppedByOwner) LiveSection("Stopped by you") {  // C-64
        Body(task.stopReason?.takeIf { it.isNotBlank() }?.let { tr("Reason:") + " " + it } ?: tr("Without a reason: the principal asks you."))
    }
}

/** CAP-9 «Done means»: the check it must run and what it must not touch. */
@Composable
private fun LiveDoneMeans(task: LiveTask) {
    LiveSection("Done means") {
        val check = task.verification.orEmpty()
        val keep = task.constraints.orEmpty()
        if (check.isBlank() && keep.isBlank()) Body(tr("No check was asked for this task."), muted = true)
        if (check.isNotBlank()) { Body(tr("Check:"), muted = true); Body(check, mono = true) }
        if (keep.isNotBlank()) { Body(tr("Do not touch:"), muted = true); Body(keep) }
    }
}

/** CAP-13: what the task said to the team (against its limits) and its decisions taken without an answer. */
@Composable
private fun LiveTaskTeamSection(task: LiveTask, data: OrchestrationLiveView) {
    val team = task.team?.takeIf { it.questions + it.writes + it.notes > 0 || it.decisions.isNotEmpty() } ?: return
    LiveSection("Team", fold = "card-team") {
        Body(liveTeamCounts(team, data.team.limits), muted = true)
        liveNewestFirst(team.decisions) { it.at }.forEach { LiveDecisionItem(it, data, onTask = {}) }
    }
}

/** «Changes applied to the project. 2 commit(s) linked.»: how the report's changes ended, without what its text
 *  already says (a parallel report ends with «Changes applied to the project.»; Observación 3). */
internal fun liveReportOutcome(report: dev.sergiomoral.loro.data.LiveReport): String = listOfNotNull(
    when {
        // C-67: «applied» with no file changed is not news (its text already says «No file changes»).
        report.applied == true && report.files.isNotEmpty() -> tr("Changes applied to the project.")
        !report.patch.isNullOrBlank() -> tr("Changes kept in a patch.")
        else -> null
    },
    if (report.commits > 0) tr("${report.commits} commit(s) linked.") else null,
    if (report.conflicts.isNotEmpty()) tr("${report.conflicts.size} file(s) in conflict.") else null,
).filterNot { it in report.text }.joinToString(" ")

@Composable
private fun LiveReportSection(taskId: String, report: dev.sergiomoral.loro.data.LiveReport) {
    LiveSection("Report", fold = "card-report") {
        LiveLongText("report:$taskId", report.text, clipped = report.truncated)  // C-67: Markdown, «Show more» reads it whole
        val outcome = liveReportOutcome(report)
        if (outcome.isNotBlank()) Body(outcome, muted = true)
        report.files.forEach { Body("· $it", mono = true) }
    }
}

/** A line of text with its time on the right. */
@Composable
private fun LiveLine(text: String, time: String) {
    LiveLine(time) { RawText(text, style = MaterialTheme.typography.bodySmall, color = GeminiText) }
}

/** Something (C-67: a formatted text) with its time on the right. */
@Composable
private fun LiveLine(time: String, content: @Composable () -> Unit) {
    Row(horizontalArrangement = Arrangement.spacedBy(8.dp)) {
        Box(Modifier.weight(1f)) { content() }
        if (time.isNotBlank()) RawText(time, style = MaterialTheme.typography.labelSmall, color = GeminiTextMuted)
    }
}

@Composable
private fun LiveParticipantCard(
    p: LiveParticipant, data: OrchestrationLiveView, engines: List<EngineItem>, onBack: (() -> Unit)?, onPick: (LiveSelection) -> Unit,
) {
    val mine = data.tasks.filter { it.executorId == p.id }
    val subtitle = liveModelLine(engineNameOf(engines, p.engine), p.model) + if (p.removed) " · " + tr("No longer in the profile") else ""
    LiveCardHead(liveName(p), p.lane, subtitle, p.state, onBack, stateWords = tr(liveParticipantStateWords(p, data.tasks)))
    p.quota?.let { quota -> LiveSection("Quota") { ParticipantQuotaLine(quota) } }
    (if (p.isPrincipal) data.cost?.principal else data.cost?.executors?.firstOrNull { it.id == p.id })
        ?.takeIf { hasCost(it.tokens, it.quota) }
        ?.let { part -> LiveSection("Cost") { CostCardLines(part.tokens, part.inputTokens, part.outputTokens, part.quota, engines) } }
    if (p.state == "waiting_quota" && !p.resetAt.isNullOrBlank()) {
        LiveSection("Waiting for quota") { Body(tr("Back at ${liveClock(p.resetAt)}")) }
    }
    // C-63: every task it works on now, each one opening its card.
    val working = (p.taskIds.ifEmpty { listOfNotNull(p.taskId) }).mapNotNull { id -> mine.firstOrNull { it.id == id } }
    if (p.isPrincipal && !p.step.isNullOrBlank()) LiveSection("Doing now", fold = "card-now") { Body(p.step) }
    if (!p.isPrincipal && working.isNotEmpty()) {
        LiveSection("Doing now", fold = "card-now") {
            working.forEach { task -> LiveTaskLine(task, p.lane, false) { onPick(LiveSelection(true, task.id)) } }
        }
    }
    if (p.isPrincipal && data.questions.isNotEmpty() && !data.isConversation) {
        LiveSection("Questions and answers", fold = "p-qa", count = data.questions.size) {
            // C-67: newest first, as Markdown
            LiveLimited("p-qa", liveNewestFirst(data.questions) { it.at }, newestFirst = true) { shown ->
                shown.forEach { item ->
                    item.questions.forEachIndexed { index, q -> LiveLongText("qa:${item.seq}:$index", q.question) }
                    val answer = item.answer
                    if (answer == null) Body(tr("Not answered yet"), muted = true)
                    else { Body(tr("Answer:"), muted = true); LiveLongText("qa:${item.seq}:answer", answer.text) }
                }
            }
        }
    }
    if (!p.isPrincipal) {
        LiveSection("Its tasks", fold = "p-tasks", count = mine.size) {
            if (mine.isEmpty()) Body(tr("No tasks yet."), muted = true)
            LiveLimited("p-tasks", mine.asReversed(), newestFirst = true, tasks = true) { shown ->
                LiveTaskLines(shown, { p.lane }, null, onPick)
            }
        }
    }
    val said = liveMessagesFor(data, p.id)
    if (!data.isConversation) LiveSection("What it says and hears", fold = "p-says", count = said.size) {
        if (said.isEmpty()) Body(tr("Nothing said yet."), muted = true)
        LiveLimited("p-says", said, newestFirst = true) { shown ->  // C-67: newest first
            shown.forEach { LiveMessageItem(it, data, onTask = { id -> onPick(LiveSelection(true, id)) }) }
        }
    }
}

/** Team lines Loro words itself (no Markdown in them). */
private val LIVE_PLAIN_KINDS = setOf("team_notice", "decision", "decision_closed")

private fun liveKindIcon(kind: String): ImageVector = when (kind) {
    "owner" -> Icons.Rounded.Person
    "principal" -> Icons.Rounded.SmartToy
    "question" -> Icons.AutoMirrored.Rounded.HelpOutline
    "instruction" -> Icons.AutoMirrored.Rounded.Assignment
    "report" -> Icons.Rounded.AssignmentTurnedIn
    "failure" -> Icons.Rounded.Report
    "review" -> Icons.Rounded.RateReview
    "not_launched" -> Icons.Rounded.Block
    "note" -> Icons.AutoMirrored.Rounded.StickyNote2
    "warning" -> Icons.Rounded.Warning
    "substitution" -> Icons.Rounded.SwapHoriz
    "error" -> Icons.Rounded.Error
    // CAP-13: what the team says to each other
    "board_note" -> Icons.AutoMirrored.Rounded.StickyNote2
    "team_question" -> Icons.AutoMirrored.Rounded.HelpOutline
    "team_answer" -> Icons.AutoMirrored.Rounded.Reply
    "team_message" -> Icons.AutoMirrored.Rounded.Chat
    "owner_card" -> Icons.Rounded.PanTool
    "owner_answer" -> Icons.Rounded.Person
    "decision" -> Icons.Rounded.Gavel
    "decision_closed" -> Icons.Rounded.TaskAlt
    else -> Icons.Rounded.Info
}

/** One line of the team conversation: who to whom, when, the text as written and «View task». */
@OptIn(ExperimentalLayoutApi::class)
@Composable
internal fun LiveMessageItem(m: LiveMessage, data: OrchestrationLiveView, onTask: (String) -> Unit) {
    val taskId = m.taskId?.takeIf { id -> data.tasks.any { it.id == id } }
    Surface(shape = RoundedCornerShape(12.dp), color = GeminiSurfaceLow, border = BorderStroke(1.dp, GeminiOutlineVariant)) {
        Column(Modifier.fillMaxWidth().padding(horizontal = 10.dp, vertical = 8.dp), verticalArrangement = Arrangement.spacedBy(4.dp)) {
            FlowRow(horizontalArrangement = Arrangement.spacedBy(6.dp)) {
                Icon(liveKindIcon(m.kind), contentDescription = null, tint = GeminiTextMuted, modifier = Modifier.size(16.dp))
                RawText("${liveWho(m.from)} → ${liveWho(m.to)}", style = MaterialTheme.typography.labelMedium, color = GeminiText)
                RawText(liveStamp(m.at), style = MaterialTheme.typography.labelSmall, color = GeminiTextMuted)
                if (taskId != null) {
                    Text("View task", Modifier.clip(CircleShape).clickable(role = Role.Button) { onTask(taskId) }.padding(horizontal = 6.dp, vertical = 2.dp),
                        style = MaterialTheme.typography.labelMedium, color = GeminiBlue)
                }
            }
            val shown = liveMessageText(m)
            // C-67: what an agent wrote, as Markdown («Show more» when long); Loro's own lines stay plain.
            if (m.kind in LIVE_PLAIN_KINDS) { if (shown.isNotBlank()) RawText(shown, style = MaterialTheme.typography.bodySmall, color = GeminiText) }
            else if (shown.isNotBlank()) LiveLongText(liveMessageKey(m), shown, clipped = m.truncated && m.seq != null)
            // CAP-13: the options it gave, whether it reached you as a card or was heard while working, a decision's state
            if (m.options.isNotEmpty()) RawText(m.options.joinToString(" / "), style = MaterialTheme.typography.bodySmall, color = GeminiTextMuted)
            val tags = liveMessageTags(m) + if (m.kind == "decision") listOf(tr(liveDecisionState(m.status.orEmpty()).words)) else emptyList()
            if (tags.isNotEmpty()) RawText(tags.joinToString(" · "), style = MaterialTheme.typography.labelSmall, color = GeminiTextMuted)
            m.questions.forEach { q ->
                val options = if (q.options.isEmpty()) "" else " — " + q.options.joinToString(" / ")
                MarkdownText(q.question + options, compact = true)
            }
        }
    }
}

/**
 * CAP-12: «Team · N» over the chat of an orchestration with executors (a dot when someone works). A tap unfolds
 * a compact list of the principal and each executor with its state, and «Open the live view».
 */
@Composable
internal fun OrchestrationTeamPill(
    executors: Int,
    busy: Boolean,
    open: Boolean,
    data: OrchestrationLiveView?,
    engines: List<EngineItem>,
    onToggle: () -> Unit,
    onOpenLive: () -> Unit,
    onChipHeightChanged: (Int) -> Unit,
    modifier: Modifier = Modifier,
    /** ORQ-VISTA-2: what waits for the owner in this orchestration (and the orchestrator's suggestions). */
    badge: Int = 0,
) {
    Column(modifier, horizontalAlignment = Alignment.End, verticalArrangement = Arrangement.spacedBy(6.dp)) {
        Surface(
            shape = CircleShape, color = GeminiSurfaceContainer, border = BorderStroke(1.dp, GeminiOutlineVariant),
            shadowElevation = 6.dp,
            modifier = Modifier.onSizeChanged { onChipHeightChanged(it.height) }
                .clip(CircleShape).clickable(role = Role.Button, onClickLabel = tr("Team"), onClick = onToggle),
        ) {
            Row(Modifier.padding(horizontal = 12.dp, vertical = 6.dp), verticalAlignment = Alignment.CenterVertically,
                horizontalArrangement = Arrangement.spacedBy(6.dp)) {
                Icon(Icons.Rounded.Groups, contentDescription = null, tint = GeminiTextMuted, modifier = Modifier.size(16.dp))
                RawText(liveTeamLabel(executors), style = MaterialTheme.typography.labelMedium, color = GeminiText, maxLines = 1)
                if (busy) Box(Modifier.size(8.dp).clip(CircleShape).background(GeminiBlue))
                LiveCountBadge(badge)
                Icon(foldIcon(open), contentDescription = null,
                    tint = GeminiTextMuted, modifier = Modifier.size(16.dp))
            }
        }
        if (open) {
            Surface(shape = RoundedCornerShape(16.dp), color = GeminiSurfaceContainer, border = BorderStroke(1.dp, GeminiOutlineVariant),
                shadowElevation = 8.dp, modifier = Modifier.widthIn(max = 340.dp)) {
                Column(Modifier.padding(10.dp), verticalArrangement = Arrangement.spacedBy(6.dp)) {
                    val people = liveTeamPeople(data?.participants.orEmpty())
                    if (people.isEmpty()) Text("Loading…", style = MaterialTheme.typography.bodySmall, color = GeminiTextMuted)
                    if (people.isNotEmpty()) LiveTeamList(people, data?.tasks.orEmpty(), engines)
                    LoroTextButton(onClick = onOpenLive, autoIcon = false) {
                        Icon(Icons.Rounded.Insights, contentDescription = null, modifier = Modifier.size(16.dp))
                        Text("Open the live view", Modifier.padding(start = 6.dp))
                    }
                }
            }
        }
    }
}

/**
 * The popup's participants like the live view's: who works in two columns, the free ones under «Free · N» (folded at
 * first). The fold is the live view's own preference (`live_fold_free`), so it is one choice for both.
 */
@Composable
private fun LiveTeamList(people: List<LiveParticipant>, tasks: List<LiveTask>, engines: List<EngineItem>) {
    val folds = rememberLiveFolds()
    val (busy, free) = liveSplitParticipants(people)
    val freeOpen = folds.isOpen("free")
    Column(verticalArrangement = Arrangement.spacedBy(6.dp)) {
        if (busy.isNotEmpty()) LiveTeamGrid(busy, tasks, engines)
        if (free.isNotEmpty()) {
            LiveFoldHeader(tr("Free"), free.size, freeOpen, { folds.toggle("free") }, small = true)
            if (freeOpen) LiveTeamGrid(free, tasks, engines)
        }
    }
}

/** Two cells per row; an odd last one leaves its half empty. */
@Composable
private fun LiveTeamGrid(people: List<LiveParticipant>, tasks: List<LiveTask>, engines: List<EngineItem>) {
    Column(verticalArrangement = Arrangement.spacedBy(6.dp)) {
        people.chunked(2).forEach { pair ->
            Row(Modifier.fillMaxWidth(), horizontalArrangement = Arrangement.spacedBy(6.dp)) {
                pair.forEach { p -> LiveTeamCell(p, engines, tr(liveParticipantStateWords(p, tasks)), Modifier.weight(1f)) }
                if (pair.size == 1) Spacer(Modifier.weight(1f))
            }
        }
    }
}

/** One line: colour dot, short name and state; the model is not shown (TalkBack reads it). */
@Composable
private fun LiveTeamCell(p: LiveParticipant, engines: List<EngineItem>, stateWords: String, modifier: Modifier) {
    val description = listOf(liveName(p), liveModelLine(engineNameOf(engines, p.engine), p.model), stateWords).filter { it.isNotBlank() }.joinToString(", ")
    Row(
        modifier.heightIn(min = 32.dp).semantics(mergeDescendants = true) { contentDescription = description },
        verticalAlignment = Alignment.CenterVertically, horizontalArrangement = Arrangement.spacedBy(5.dp),
    ) {
        Box(Modifier.size(8.dp).clip(CircleShape).background(laneColor(p.lane)))
        LiveWhoTag(liveName(p), p.lane, Modifier.weight(1f, fill = false))
        LiveStatePill(p.state, words = stateWords)
    }
}
