package dev.sergiomoral.loro.util

import dev.sergiomoral.loro.data.RunStepSummary
import dev.sergiomoral.loro.ui.i18n.AppLanguage
import dev.sergiomoral.loro.ui.i18n.tr
import java.time.OffsetDateTime
import java.time.ZonedDateTime
import java.time.format.DateTimeFormatter

/** One task the server is working on, as the ongoing notice tells it. */
internal data class LiveTask(
    /** The conversation, or «engine@folder» for a new one that has no id yet. */
    val key: String,
    val conversationId: String,
    val workdir: String,
    /** The project's name ("" when the owner keeps notices private). */
    val project: String,
    val engine: String,
    val model: String,
    /** What it does now, in a few words: «Reading MEMORY.md»; "" while it thinks. */
    val step: String,
    /** What it waits for from the owner: "permission", "question", "loop" or "". */
    val waiting: String,
    val startedMs: Long,
    /** Executors of an orchestration working in parallel, and their engines. */
    val working: Int = 0,
    val workingEngines: List<String> = emptyList(),
    /** The permission it waits for, so the notice's buttons answer that one. */
    val permissionId: String = "",
)

/** The quota that counts for an engine and model, as the server decides it. */
internal data class QuotaReading(val percent: Int, val resetAt: String)

internal object LiveNotice {
    const val MAX_LINES = 4
    const val LOW_QUOTA = 20
    private const val MAX_OBJECT = 40

    private val ENGINE_NAMES = mapOf("claude" to "Claude", "codex" to "Codex", "agy" to "Antigravity", "opencode" to "OpenCode")

    fun engineName(id: String): String = when (id) {
        "orchestrator" -> tr("Orchestrator")
        else -> ENGINE_NAMES[id] ?: id.replaceFirstChar { it.uppercase() }
    }

    /** «Reading MEMORY.md», «Running ./gradlew test»: the verb the server names the tool with and what it works on. */
    fun stepPhrase(step: RunStepSummary?): String {
        if (step == null) return ""
        val verb = tr(step.label.ifBlank { step.toolName }).trim()
        val command = tidyCommand(step.command)
        val target = when {
            command.isNotBlank() -> command
            step.paths.isNotEmpty() -> fileName(step.paths.first())
            looksLikePath(step.detail) -> fileName(step.detail)
            else -> clip(step.detail.replace(Regex("\\s+"), " ").trim())
        }
        return listOf(verb, target).filter { it.isNotBlank() }.joinToString(" ")
    }

    /** A command in a few words: without the `cd folder &&` it starts with, and the home folder as «~». */
    fun tidyCommand(raw: String): String = clip(
        raw.trim().replace('\n', ' ')
            .replace(Regex("""^cd\s+\S+\s*&&\s*"""), "")
            .replace(Regex("""/Users/[^/\s]+/"""), "~/")
            .replace(Regex("""/home/[^/\s]+/"""), "~/"),
    )

    private fun looksLikePath(text: String): Boolean = text.isNotBlank() && !text.trim().contains(' ') && ('/' in text || '\\' in text)

    private fun fileName(path: String): String = clip(path.trim().trimEnd('/', '\\').substringAfterLast('/').substringAfterLast('\\'))

    /** Cut at a word when it can, with «…», never in the middle of a path segment shown as garbage. */
    private fun clip(text: String): String {
        if (text.length <= MAX_OBJECT) return text
        val cut = text.take(MAX_OBJECT)
        val space = cut.lastIndexOf(' ')
        return (if (space > MAX_OBJECT / 2) cut.take(space) else cut).trimEnd() + "…"
    }

    fun waitingLabel(kind: String): String = when (kind) {
        "permission" -> tr("Waiting for your permission")
        "question" -> tr("Has a question for you")
        "loop" -> tr("May be going in circles")
        else -> ""
    }

    /** What a task does now: what it waits for, its executors, its step or «Thinking…». */
    fun doing(task: LiveTask, withStep: Boolean = true): String = when {
        task.waiting.isNotBlank() -> waitingLabel(task.waiting)
        task.working > 1 -> tr("${task.working} executors working")
        !withStep -> ""
        else -> task.step.ifBlank { tr("Thinking…") }
    }

    /** Waiting for the owner first; then the oldest first. */
    fun ordered(tasks: List<LiveTask>): List<LiveTask> =
        tasks.sortedWith(compareBy<LiveTask> { it.waiting.isBlank() }.thenBy { it.startedMs })

    /** The title: the project with one task, how many with several. */
    fun title(tasks: List<LiveTask>): String = when (tasks.size) {
        0 -> tr("Loro working")
        1 -> tasks.first().project.ifBlank { tr("Loro working") }
        else -> tr("${tasks.size} tasks running")
    }

    /** One line per task, «Project · what it does», at most four and «and N more». */
    fun lines(tasks: List<LiveTask>, withStep: Boolean = true): List<String> {
        val sorted = ordered(tasks)
        val shown = sorted.take(MAX_LINES).map { task ->
            val name = task.project.ifBlank { engineName(task.engine) }
            listOf(name, doing(task, withStep)).filter { it.isNotBlank() }.joinToString(" · ")
        }
        val more = sorted.size - shown.size
        return if (more > 0) shown + tr("and $more more") else shown
    }

    /** The engines whose quota counts now (an orchestration counts the engines of its executors), with their model. */
    fun enginesInUse(tasks: List<LiveTask>): List<Pair<String, String>> = ordered(tasks).flatMap { task ->
        if (task.engine == "orchestrator") task.workingEngines.map { it to "" } else listOf(task.engine to task.model)
    }.distinctBy { it.first }

    /**
     * The engine line of one task, «Claude · Opus 5.6 · 62 % of quota, resets at 18:40»; or, with several engines, each one
     * with its quota, the one with least margin first, «Little quota left: Codex 12 % · Claude 62 %».
     */
    fun quotaLine(tasks: List<LiveTask>, quotas: Map<String, QuotaReading?>, now: ZonedDateTime = ZonedDateTime.now()): String {
        val engines = enginesInUse(tasks)
        if (tasks.size == 1 && engines.size <= 1) {
            val task = tasks.first()
            val reading = engines.firstOrNull()?.let { quotas[it.first] }
            val parts = mutableListOf(engineName(task.engine))
            if (task.engine != "orchestrator") modelName(task.model).takeIf { it.isNotBlank() }?.let { parts += it }
            reading?.let { parts += quotaText(it, now) }
            return parts.joinToString(" · ")
        }
        val known = engines.mapNotNull { (id, _) -> quotas[id]?.let { id to it } }.sortedBy { it.second.percent }
        if (known.isEmpty()) return engines.joinToString(" · ") { engineName(it.first) }
        val text = known.joinToString(" · ") { (id, q) -> "${engineName(id)} ${q.percent} %" }
        return if (known.first().second.percent < LOW_QUOTA) "${tr("Little quota left")}: $text" else text
    }

    /** The name its engine gives the model (its id when no list named it); the engine's own default says nothing. */
    internal fun modelName(model: String): String =
        if (model.isBlank() || model.equals("default", ignoreCase = true)) "" else ModelNames.current(model)

    private fun quotaText(reading: QuotaReading, now: ZonedDateTime): String {
        if (reading.percent < LOW_QUOTA) return tr("Little quota left: ${reading.percent} %")
        val reset = runCatching { OffsetDateTime.parse(reading.resetAt).atZoneSameInstant(now.zone) }.getOrNull()
        val percent = reading.percent
        if (reset == null || !reset.isAfter(now)) return tr("$percent % of quota")
        val time = reset.format(DateTimeFormatter.ofPattern("HH:mm"))
        return when (reset.toLocalDate()) {
            now.toLocalDate() -> tr("$percent % of quota, resets at $time")
            now.toLocalDate().plusDays(1) -> tr("$percent % of quota, resets tomorrow at $time")
            else -> tr("$percent % of quota, resets on ${reset.format(DateTimeFormatter.ofPattern("d MMM", AppLanguage.locale))}")
        }
    }

    /** The few characters of the status bar chip on Android 16: what needs the owner, how many, or the verb. */
    fun chipText(tasks: List<LiveTask>): String {
        val waiting = ordered(tasks).firstOrNull()?.waiting.orEmpty()
        return when {
            waiting == "permission" -> tr("Permission")
            waiting == "question" -> tr("Question")
            tasks.size > 1 -> tasks.size.toString()
            else -> tasks.firstOrNull()?.step?.substringBefore(' ').orEmpty()
        }
    }

    /**
     * The tasks of the last reading that ended. A new conversation is listed first without an id («engine@folder») and
     * then with it: that is the same task going on, not one that ended.
     */
    fun ended(before: Map<String, LiveTask>, now: Map<String, LiveTask>): List<LiveTask> = before.filter { (key, task) ->
        key !in now && !(task.conversationId.isBlank() &&
            now.values.any { it.key !in before && it.engine == task.engine && it.workdir == task.workdir })
    }.values.toList()

    /** The lowest quota of the engines in use is below the warning line. */
    fun lowQuota(tasks: List<LiveTask>, quotas: Map<String, QuotaReading?>): Boolean =
        enginesInUse(tasks).any { (id, _) -> (quotas[id]?.percent ?: 100) < LOW_QUOTA }
}

/**
 * The tasks of a status reading. A 0.8.7 server lists each one with its step; an older one lists only where they work, and
 * the step comes from the run the session shows. [private] hides the project names (Settings › Notifications).
 */
internal fun liveTasks(status: dev.sergiomoral.loro.data.StatusResponse, private: Boolean): List<LiveTask> {
    val active = status.activeRun?.takeIf { it.running }
    fun startedMs(stamp: String?): Long =
        stamp?.let { runCatching { OffsetDateTime.parse(it).toInstant().toEpochMilli() }.getOrNull() } ?: 0L
    fun projectName(path: String): String =
        if (private) "" else path.trimEnd('/', '\\').substringAfterLast('/').substringAfterLast('\\')
    fun activeStep(): RunStepSummary? = active?.steps?.lastOrNull { it.kind != "thought" }?.let {
        RunStepSummary(label = it.label, toolName = it.toolName, command = it.command, detail = it.detail, paths = it.paths)
    }
    val runs = status.runs.filter { it.running || it.pendingKind != "none" }
    if (runs.isEmpty()) {
        if (active == null) return emptyList()
        val cid = active.conversationId.orEmpty()
        return listOf(LiveTask(
            key = cid.ifBlank { "session" }, conversationId = cid, workdir = status.session.workdir,
            project = projectName(status.session.workdir), engine = status.session.engine, model = status.session.model,
            step = LiveNotice.stepPhrase(activeStep()), waiting = waitingOf(active.pendingKind, active.loopNotice != null),
            startedMs = startedMs(active.startedAt), permissionId = active.pendingPermissionId.orEmpty(),
        ))
    }
    return runs.map { run ->
        val cid = run.conversationId.orEmpty()
        val shown = active != null && cid.isNotBlank() && active.conversationId == cid
        LiveTask(
            key = cid.ifBlank { "${run.engine}@${run.workdir}" }, conversationId = cid, workdir = run.workdir,
            project = projectName(run.project.ifBlank { run.workdir }), engine = run.engine, model = run.model,
            step = LiveNotice.stepPhrase(run.step ?: if (shown) activeStep() else null),
            waiting = waitingOf(run.pendingKind, shown && active?.loopNotice != null),
            startedMs = startedMs(run.startedAt ?: if (shown) active?.startedAt else null),
            working = run.working, workingEngines = run.workingEngines,
            permissionId = (run.pendingPermissionId ?: if (shown) active?.pendingPermissionId else null).orEmpty(),
        )
    }
}

private fun waitingOf(pendingKind: String, loop: Boolean): String = when {
    pendingKind == "permission" || pendingKind == "question" -> pendingKind
    loop -> "loop"
    else -> ""
}
