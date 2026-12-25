package dev.sergiomoral.loro.ui

import dev.sergiomoral.loro.util.ModelNames
import dev.sergiomoral.loro.data.ActivityCost
import dev.sergiomoral.loro.data.LiveMessage
import dev.sergiomoral.loro.data.LiveHome
import dev.sergiomoral.loro.data.LiveParticipant
import dev.sergiomoral.loro.data.LiveRun
import dev.sergiomoral.loro.data.LiveSummary
import dev.sergiomoral.loro.data.LiveTask
import dev.sergiomoral.loro.data.LiveTaskTeam
import dev.sergiomoral.loro.data.LiveTeamLimits
import dev.sergiomoral.loro.data.OrchestrationLiveView
import dev.sergiomoral.loro.data.QuotaSpent
import dev.sergiomoral.loro.ui.i18n.tr
import java.time.Instant
import java.time.LocalDate
import java.time.OffsetDateTime
import java.time.ZoneId
import java.time.format.DateTimeFormatter
import java.time.format.DateTimeParseException
import java.time.format.TextStyle
import java.util.Locale

/*
 * ORQ-VISTA: the pure part of the «Live view» (no Compose), the same rules as the web (orchestrator-live.js), so
 * unit tests can check the graph and the wording on their own.
 */

internal fun liveCardCanGoBack(wide: Boolean, hasSelection: Boolean, hasHistory: Boolean): Boolean =
    hasSelection && (!wide || hasHistory)

internal fun isoMillis(value: String?): Long {
    if (value.isNullOrBlank()) return 0
    return try {
        OffsetDateTime.parse(value).toInstant().toEpochMilli()
    } catch (_: DateTimeParseException) {
        try { Instant.parse(value).toEpochMilli() } catch (_: DateTimeParseException) { 0 }
    }
}

/** The colour family of a state, painted by the screen with theme colours. */
internal enum class LiveTone { PRIMARY, SUCCESS, WARNING, ERROR, QUOTA, MUTED }

/** The words (in English, translated by the screen), tone and whether it is finished, per state code. */
internal data class LiveStateInfo(val words: String, val tone: LiveTone, val finished: Boolean)

internal fun liveState(code: String): LiveStateInfo = when (code) {
    "queued" -> LiveStateInfo("Queued", LiveTone.MUTED, false)
    "running" -> LiveStateInfo("In progress", LiveTone.PRIMARY, false)
    "working" -> LiveStateInfo("At work", LiveTone.PRIMARY, false)
    "waiting_tasks" -> LiveStateInfo("Waiting for its tasks", LiveTone.PRIMARY, false)
    "waiting_answer" -> LiveStateInfo("Waiting for an answer", LiveTone.WARNING, false)
    "waiting_quota" -> LiveStateInfo("Waiting for quota", LiveTone.QUOTA, false)
    "done_waiting" -> LiveStateInfo("Done, waiting for the rest", LiveTone.SUCCESS, false) // its engine ended; the batch reports together
    "done" -> LiveStateInfo("Completed", LiveTone.SUCCESS, true)
    "done_with_problems" -> LiveStateInfo("Done with problems", LiveTone.WARNING, true)
    "failed", "not_done" -> LiveStateInfo("Failed", LiveTone.ERROR, true)
    "stopped" -> LiveStateInfo("Stopped", LiveTone.MUTED, true)
    "not_started" -> LiveStateInfo("Not started", LiveTone.MUTED, true)  // 74: only as a timeline detail
    else -> LiveStateInfo("Idle", LiveTone.MUTED, true)
}

/** 72: a task held by the owner's permission says so, not «Waiting for an answer» (English, the screen translates). */
internal fun liveTaskStateWords(task: LiveTask): String =
    if (task.state == "waiting_answer" && task.now?.waiting == true) "Waiting for your permission" else liveState(task.state).words

/** 72: the same for an executor whose task waits for the owner's permission. */
internal fun liveParticipantStateWords(p: LiveParticipant, tasks: List<LiveTask>): String {
    val mine = p.taskIds.ifEmpty { listOfNotNull(p.taskId) }
    val permission = !p.isPrincipal && p.state == "waiting_answer" && tasks.any { task ->
        (task.id in mine || task.executorId == p.id) && task.state == "waiting_answer" && task.now?.waiting == true
    }
    return if (permission) "Waiting for your permission" else liveState(p.state).words
}

/** The headline of the view: what the orchestration is doing as a whole. */
internal fun liveHeadline(state: String, conversation: Boolean = false): String = when (state) {
    "running" -> if (conversation) "The agent is working" else "The principal is working"
    "background" -> "Working in the background"
    "waiting_answer" -> "Waiting for your answer"
    else -> "Nothing working now"
}

/** One timeline entry of a task card in words (English, the screen translates): what happened and its detail. */
internal fun liveTimelineText(kind: String, detail: String?): Pair<String, String> {
    val words = when (kind) {
        "created" -> "Delegated"
        "started" -> "Started work"
        "attempt_failed" -> "Attempt failed"
        "finished" -> "Delivered"
        "applied" -> "Changes applied"
        "patch_kept" -> "Changes kept in a patch"
        "commits" -> "Commits linked"
        "scope_warning" -> "Touched outside its scope"
        "stopped_by_owner" -> "Stopped by you"  // C-64: the owner's reason as detail
        else -> kind
    }
    val shown = when (kind) {
        "finished" -> tr(liveState(detail.orEmpty()).words)
        "applied" -> tr("${detail.orEmpty()} file(s)")
        "commits" -> tr("${detail.orEmpty()} commit(s)")
        else -> detail.orEmpty()
    }
    return tr(words) to shown
}

/** «Principal», «You», «Loro», «Team» or the executor's id: who says something in the team conversation. */
internal fun liveWho(id: String): String = when (id) {
    "principal" -> tr("Principal")
    "owner" -> tr("You")
    "loro", "voxnode" -> "Loro" // compat: servers before the rename sign as «voxnode»
    "team" -> tr("Team")
    "" -> tr("Executor")
    else -> id
}

/** The name of a participant: «Principal» or its executor id. */
internal fun liveName(p: LiveParticipant): String =
    if (p.isPrincipal) tr("Principal") else p.name?.takeIf { it.isNotBlank() } ?: p.id

/** Free = an executor with nothing in hand (idle, no task). The principal always stays with those who work. */
internal fun liveIsFree(p: LiveParticipant): Boolean =
    !p.isPrincipal && p.state == "idle" && p.taskIds.isEmpty() && p.taskId == null

/** Who works and who is free among those listed, each in its order (the web's `splitPeople`). */
internal fun liveSplitParticipants(people: List<LiveParticipant>): Pair<List<LiveParticipant>, List<LiveParticipant>> {
    val (free, busy) = liveTeamPeople(people).partition(::liveIsFree)
    return busy to free
}

/** Who works on a task, for its tag: the executor's id, or the type of a conversation's subagent ("Explore"). */
internal fun liveTaskWho(task: LiveTask): String =
    if (task.isSubagent) task.typeName.orEmpty().ifBlank { tr("Subagent") } else task.executorId

/**
 * The team conversation, or only what [only] says and hears: its own lines, those addressed to it and, for an
 * executor, every line about one of its tasks. Newest first (C-67).
 */
internal fun liveMessagesFor(view: OrchestrationLiveView, only: String = ""): List<LiveMessage> {
    val mine = if (only.isEmpty() || only == "principal") emptySet() else view.tasks.filter { it.executorId == only }.map { it.id }.toSet()
    val said = if (only.isEmpty()) view.messages
    else view.messages.filter { it.from == only || it.to == only || (it.taskId != null && it.taskId in mine) }
    return liveNewestFirst(said) { it.at }
}

/** CAP-8: the tasks of one group of the home (running, planned or closed), newest first (C-67; `tasks` go oldest first). */
internal fun liveHomeTasks(view: OrchestrationLiveView, ids: List<String>): List<LiveTask> {
    val place = view.tasks.withIndex().associate { (index, task) -> task.id to index }
    val byId = view.tasks.associateBy { it.id }
    return ids.mapNotNull { byId[it] }.sortedByDescending { place[it.id] ?: -1 }
}

/** A short duration: «45 s», «12 min», «2 h 5 min» (English, translated by the caller). */
internal fun liveDuration(seconds: Long): String {
    val s = seconds.coerceAtLeast(0)
    if (s < 60) return "$s s"
    val m = (s + 30) / 60
    return if (m < 60) "$m min" else "${m / 60} h ${m % 60} min"
}

/** A compact count of tokens: «950», «12.3k», «1.2M». */
internal fun liveTokens(n: Long): String = when {
    n >= 1_000_000 -> String.format(java.util.Locale.US, "%.1fM", n / 1_000_000.0)
    n >= 1_000 -> String.format(java.util.Locale.US, "%.1fk", n / 1_000.0)
    else -> n.toString()
}

private val liveClockFormat = DateTimeFormatter.ofPattern("HH:mm")

/** The local hour of an ISO time, or "" when there is none. */
internal fun liveClock(iso: String?, zone: ZoneId = ZoneId.systemDefault()): String {
    val ms = isoMillis(iso)
    return if (ms <= 0) "" else liveClockFormat.format(Instant.ofEpochMilli(ms).atZone(zone))
}

private val liveDateFormat = DateTimeFormatter.ofPattern("dd/MM HH:mm")

/** C-63: «14:05», or «11/12 14:05» when it is not [today]. */
internal fun liveStamp(iso: String?, today: LocalDate = LocalDate.now(), zone: ZoneId = ZoneId.systemDefault()): String {
    val ms = isoMillis(iso)
    if (ms <= 0) return ""
    val at = Instant.ofEpochMilli(ms).atZone(zone)
    return if (at.toLocalDate() == today) liveClockFormat.format(at) else liveDateFormat.format(at)
}

/** C-61: «In progress · 22 min» since [iso] (English, the screen translates), counted on the phone. */
internal fun liveRunningFor(iso: String?, nowMs: Long = System.currentTimeMillis()): String {
    val start = isoMillis(iso)
    val minutes = if (start <= 0) 0 else ((nowMs - start) / 60_000).coerceAtLeast(0)
    return if (minutes < 60) "In progress · $minutes min" else "In progress · ${minutes / 60} h ${minutes % 60} min"
}

/** C-61: «Editing app.js» for the short list under «Right now»: a path as its file name. */
internal fun liveShortDetail(detail: String?): String {
    val d = detail.orEmpty().trim()
    return if (d.contains('/') && !d.contains(' ')) d.trimEnd('/').substringAfterLast('/') else d
}

/** «engine name · model», without empty parts. */
internal fun liveModelLine(engineName: String, model: String): String =
    listOf(engineName, ModelNames.current(model)).filter { it.isNotBlank() }.joinToString(" · ")

/** CAP-12: what the team pill says, «Team · N» with N executors. */
internal fun liveTeamLabel(executors: Int): String = tr("Team · $executors")

/** 71: «≈12% of Claude Code quota (Claude · 5h)»: points of an engine's window used meanwhile, always approximate. */
internal fun liveQuotaWords(q: QuotaSpent, engineName: String): String {
    val where = listOfNotNull(q.group, q.window).filter { it.isNotBlank() }.joinToString(" · ")
    return if (where.isNotEmpty()) tr("≈${q.percent}% of $engineName quota ($where)") else tr("≈${q.percent}% of $engineName quota")
}

/** 71: «12.3k tokens (in 10.0k · out 2.3k)», or just the total when the split is unknown. */
internal fun liveTokenWords(tokens: Long, input: Long, output: Long): String =
    if (input > 0 || output > 0) tr("${liveTokens(tokens)} tokens (in ${liveTokens(input)} · out ${liveTokens(output)})")
    else tr("${liveTokens(tokens)} tokens")

/** 71: one line for a whole orchestration (a row of «Activity»): its tokens, each executor's and the quota. */
internal fun liveCostLine(cost: ActivityCost, engineName: (String) -> String): String = buildList {
    add(tr("${liveTokens(cost.tokens)} tokens"))
    if (cost.principalTokens > 0) add(tr("Principal: ${liveTokens(cost.principalTokens)} tokens"))
    cost.executors.forEach { add(tr("${it.id.orEmpty()}: ${liveTokens(it.tokens)} tokens")) }
    cost.quota.forEach { add(liveQuotaWords(it, engineName(it.engine))) }
}.joinToString(" · ")

/** 71: what is said under a quota figure: it is approximate and why. */
internal const val LIVE_QUOTA_APPROXIMATE =
    "Approximate: quota readings come in steps and include anything else the account did meanwhile."

/** CAP-13: Loro's own team lines carry a code (`detail` of a «team_notice»), worded here (English, the screen translates). */
internal fun liveTeamNotice(detail: String?): String = when (detail) {
    "timeout" -> "No answer in time: it chooses the most prudent option"
    "owner_timeout" -> "No answer from you in time: that part stopped"
    "owner_dismissed" -> "You left it for later: that part stopped"
    "board_closed" -> "The team board closed for this round"
    else -> "Team notice"
}

/** CAP-13: a decision taken without an answer, «Pending review» until the principal closes it. */
internal fun liveDecisionState(status: String): LiveStateInfo =
    if (status == "closed") LiveStateInfo("Reviewed", LiveTone.SUCCESS, true) else LiveStateInfo("Pending review", LiveTone.WARNING, false)

/** CAP-13: the text of a line of the team conversation, as it should read (agents' texts stay as written). */
internal fun liveMessageText(m: LiveMessage): String = when (m.kind) {
    "team_notice" -> tr(liveTeamNotice(m.detail))
    "decision" -> {
        val chosen = m.text.ifBlank { tr("(not stated)") }
        val asked = m.question.orEmpty()
        (if (asked.isBlank()) chosen else "$asked → $chosen") + if (m.files.isEmpty()) "" else "\n" + m.files.joinToString(", ")
    }
    "decision_closed" -> m.text.ifBlank { tr("Decision reviewed") }
    else -> m.text  // the server already ends a clipped text with «…» (C-67: «Show more» reads it whole)
}

/** CAP-13: the small tags of a team line: it reached you as a card, it was heard while working. */
internal fun liveMessageTags(m: LiveMessage): List<String> = listOfNotNull(
    if (m.toOwner) tr("Card for you") else null,
    if (m.delivered == "injected") tr("Heard while working") else null,
)

/** CAP-13: «Questions: 2/5 · Messages from the principal: 1/5 · Board notes: 0/5» for a task card. */
internal fun liveTeamCounts(team: LiveTaskTeam, limits: LiveTeamLimits): String =
    listOf(
        tr("Questions: ${team.questions}/${limits.questions}"),
        tr("Messages from the principal: ${team.writes}/${limits.writes}"),
        tr("Board notes: ${team.notes}/${limits.notes}"),
    ).joinToString(" · ")

// ---------- ORQ-VISTA-2: the «Worktree» view, its runs, the task rows and the badge ----------

/** The task states of «In progress» and «Planned» in the home. */
private val LIVE_RUNNING_STATES = setOf("running", "waiting_answer")
private val LIVE_PLANNED_STATES = setOf("queued", "waiting_quota")

/**
 * The run «Current run» shows: [chosen] if it still runs, else the newest running one, else the last one; null
 * when the orchestration has none. The same rule as the web (`pickRun`).
 */
internal fun livePickRun(runs: List<LiveRun>, current: List<Int>, chosen: Int?): LiveRun? {
    val running = current.filter { id -> runs.any { it.id == id } }
    if (chosen != null && chosen in running) return runs.first { it.id == chosen }
    running.maxOrNull()?.let { newest -> return runs.first { it.id == newest } }
    return runs.maxByOrNull { it.id }  // the newest, whatever the order the server lists them in
}

/** The runs still running, newest first: the chips to switch between them. */
internal fun liveRunningRuns(view: OrchestrationLiveView): List<LiveRun> =
    view.currentRuns.mapNotNull { id -> view.runs.firstOrNull { it.id == id } }.sortedByDescending { it.id }

/** The view cut to one run: its tasks, participants, messages, cost, summary and what waits in it (web `runView`). */
internal fun liveRunView(view: OrchestrationLiveView, run: LiveRun): OrchestrationLiveView {
    val ids = run.tasks.toSet()
    val tasks = view.tasks.filter { it.id in ids }
    val count = { states: Set<String> -> tasks.count { it.state in states } }
    val decisions = view.team.decisions.filter { it.taskId in ids }
    return view.copy(
        tasks = tasks,
        tasksTotal = tasks.size,
        participants = view.participants.filter { it.id in run.participants },
        messages = view.messages.filter { it.run == run.id },
        cost = run.cost,
        summary = LiveSummary(
            tasks = tasks.size, done = count(setOf("done")), doneWithProblems = count(setOf("done_with_problems")),
            failed = count(setOf("failed")), stopped = count(setOf("stopped")), running = count(LIVE_RUNNING_STATES),
            pending = count(LIVE_PLANNED_STATES), rounds = tasks.maxOfOrNull { it.round } ?: 0, seconds = run.seconds,
            tokens = run.cost?.tokens ?: 0,
        ),
        home = LiveHome(
            running = tasks.filter { it.state in LIVE_RUNNING_STATES }.map { it.id },
            planned = tasks.filter { it.state in LIVE_PLANNED_STATES }.map { it.id },
            closed = tasks.filter { it.state in LIVE_CLOSED_STATES }.asReversed().map { it.id },
            // 73: a plan waiting for «Go ahead» belongs to the newest run, whose principal turn already ended.
            plan = if (run.state == "running" || run.id == view.runs.maxOfOrNull { it.id }) view.home.plan else null,
        ),
        team = view.team.copy(
            decisions = decisions, pendingReview = decisions.count { it.pending },
            ownerQuestions = view.team.ownerQuestions.filter { it.taskId in ids },
        ),
    )
}

/** What waits for the owner in this orchestration: its cards, an unanswered question, a plan, a permission. */
internal fun liveAttention(view: OrchestrationLiveView?): Int {
    view ?: return 0
    return view.team.ownerQuestions.size + (if (view.state == "waiting_answer") 1 else 0) + (if (view.home.plan != null) 1 else 0) +
        view.tasks.count { it.now?.waiting == true }
}

/** How a task ended, in one word (English, the screen translates). */
internal fun liveResultWords(state: String, stoppedByOwner: Boolean = false): String = if (stoppedByOwner) "Result: stopped by you" else when (state) {
    "done" -> "Result: done"
    "done_with_problems" -> "Result: with problems"
    "failed" -> "Result: failed"
    "stopped" -> "Result: stopped"
    "queued" -> "Queued"  // 74: it waits for its turn or for other tasks; it has not started
    "waiting_quota" -> "Waiting for quota"
    else -> "Result: in progress"
}

/** «Done · 4 min · 3 file(s)»: what a task's row says under its title, already translated. */
internal fun liveTaskFacts(task: LiveTask): String {
    val files = task.report?.files?.size ?: 0
    // C-61: one still working says what it does now.
    if (task.open) return listOfNotNull(tr(liveTaskStateWords(task)), task.now?.progress ?: task.now?.step)
        .filter { it.isNotBlank() }.joinToString(" · ")
    return listOfNotNull(
        tr(liveResultWords(task.state, task.stoppedByOwner)),
        if (task.seconds > 0) tr(liveDuration(task.seconds)) else null,
        if (files > 0) tr("$files file(s)") else null,
    ).joinToString(" · ")
}

/** The local day of an ISO time, or null. */
internal fun liveDay(iso: String?, zone: ZoneId = ZoneId.systemDefault()): LocalDate? {
    val ms = isoMillis(iso)
    return if (ms <= 0) null else Instant.ofEpochMilli(ms).atZone(zone).toLocalDate()
}

/** «Today», «Yesterday» (English, the screen translates) or the date in [locale]: the header of a day's tasks. */
internal fun liveDayLabel(day: LocalDate, today: LocalDate, locale: Locale): String = when (day) {
    today -> "Today"
    today.minusDays(1) -> "Yesterday"
    else -> day.dayOfWeek.getDisplayName(TextStyle.FULL, locale) + ", " +
        DateTimeFormatter.ofPattern(if (locale.language == "es") "d 'de' MMMM" else "MMMM d", locale).format(day)
}

/** The tasks in the order given, split by day (a header each time the day changes). */
internal fun liveTasksByDay(tasks: List<LiveTask>, zone: ZoneId = ZoneId.systemDefault()): List<Pair<LocalDate?, List<LiveTask>>> {
    val out = mutableListOf<Pair<LocalDate?, MutableList<LiveTask>>>()
    tasks.forEach { task ->
        val day = liveDay(task.createdAt, zone)
        if (out.isEmpty() || out.last().first != day) out.add(day to mutableListOf())
        out.last().second.add(task)
    }
    return out
}
