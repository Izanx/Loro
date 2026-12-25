package dev.sergiomoral.loro.ui.components

import dev.sergiomoral.loro.util.ModelNames
import androidx.compose.foundation.clickable
import androidx.compose.ui.semantics.heading
import androidx.compose.ui.semantics.semantics
import androidx.compose.ui.semantics.Role
import androidx.compose.foundation.BorderStroke
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.layout.width
import androidx.compose.material.icons.rounded.Diversity3
import androidx.compose.material.icons.rounded.Badge
import dev.sergiomoral.loro.ui.theme.GeminiBlue
import androidx.compose.foundation.layout.fillMaxHeight
import androidx.compose.foundation.layout.ExperimentalLayoutApi
import androidx.compose.foundation.layout.FlowRow
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.foundation.text.KeyboardOptions
import androidx.compose.foundation.verticalScroll
import androidx.compose.material.icons.rounded.SmartToy
import androidx.compose.material.icons.rounded.Add
import androidx.compose.material.icons.rounded.EventRepeat
import androidx.compose.material.icons.rounded.Edit
import androidx.compose.material.icons.rounded.PlayArrow
import androidx.compose.material.icons.rounded.Stop
import androidx.compose.material.icons.rounded.History
import androidx.compose.material.icons.rounded.ToggleOff
import androidx.compose.material.icons.rounded.ToggleOn
import androidx.compose.material.icons.rounded.Delete
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.rounded.Check
import androidx.compose.material.icons.rounded.Close
import androidx.compose.material3.Icon
import androidx.compose.material3.IconButton
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.Surface
import androidx.compose.runtime.Composable
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.saveable.rememberSaveable
import androidx.compose.runtime.rememberCoroutineScope
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.text.input.KeyboardType
import androidx.compose.ui.unit.dp
import dev.sergiomoral.loro.data.ModelItem
import androidx.compose.material.icons.automirrored.rounded.VolumeUp
import dev.sergiomoral.loro.data.PostLastReport
import dev.sergiomoral.loro.data.PostMandate
import dev.sergiomoral.loro.data.PostReport
import dev.sergiomoral.loro.data.ScheduledTask
import dev.sergiomoral.loro.network.LoroApiClient
import dev.sergiomoral.loro.ui.i18n.Text
import dev.sergiomoral.loro.ui.i18n.tr
import dev.sergiomoral.loro.ui.theme.GeminiError
import dev.sergiomoral.loro.ui.theme.GeminiOutlineVariant
import dev.sergiomoral.loro.ui.theme.GeminiSurfaceContainer
import dev.sergiomoral.loro.ui.theme.GeminiSurfaceLow
import dev.sergiomoral.loro.ui.theme.GeminiText
import dev.sergiomoral.loro.ui.theme.GeminiTextMuted
import kotlinx.coroutines.CancellationException
import kotlinx.coroutines.launch
import kotlinx.serialization.json.JsonArray
import kotlinx.serialization.json.JsonPrimitive
import kotlinx.serialization.json.buildJsonObject

private val DAYS = listOf("Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday")

/** What wakes a post besides its time: the server watches them with code, never a model. */
internal val TEAM_EVENTS = listOf(
    "day_start" to "When my day starts", "commit" to "A new commit", "branch" to "A change of branch",
    "check_failed" to "A check of the project fails", "disk_low" to "The disk is almost full",
    "quota_low" to "An engine is running out of quota",
)

/** «Wakes on: a new commit, …» for a post's card; empty when nothing but its time wakes it. */
internal fun eventsText(task: ScheduledTask): String {
    val chosen = TEAM_EVENTS.filter { it.first in task.events }.joinToString(", ") { tr(it.second).lowercase() }
    if (chosen.isEmpty()) return ""
    return "${tr(if (task.kind == "event") "Wakes on" else "Also wakes on")}: $chosen"
}

/** When a task runs, in words. */
internal fun scheduleText(task: ScheduledTask): String = when (task.kind) {
    "event" -> tr("Only when something happens")
    "daily" -> "${tr("Every day")} ${task.time}"
    "weekly" -> "${tr(DAYS.getOrElse(task.weekday) { "Monday" })} ${task.time}"
    "hours" -> "${tr("Hours between runs")}: ${task.every}"
    else -> "${tr("Once")} · ${task.at.replace('T', ' ')}"
}

private fun statusText(status: String): String = when (status) {
    "reported" -> tr("Reported")
    "started" -> tr("Started")
    "failed" -> tr("Failed")
    "stopped" -> tr("Stopped at its time limit")
    "cancelled" -> tr("Stopped")
    "no_git" -> tr("The project no longer has Git")
    "unchanged" -> tr("Skipped: the project has not changed")
    "throttled" -> tr("Skipped: it used its runs for now")
    else -> tr("It could not start")
}

/** What a post may do, in one line: whether it changes files and its limits. */
internal fun mandateText(mandate: PostMandate?): String {
    val m = mandate ?: PostMandate()
    val write = if (m.write == "copy") tr("Can change files in its copy") else tr("Reads only")
    val audit = if (m.audit) " · " + tr("Audited by another maker") else ""
    val free = if (m.freeNetwork) " · " + tr("Free network") else ""
    return "$write · ${tr("Up to {} runs a day").replace("{}", m.maxRunsDay.toString())} · ${tr("{} min each").replace("{}", m.maxMinutes.toString())}$audit$free"
}

/** «Bots»: posts (a name, a mandate, a report) and plain scheduled tasks, each run in a copy of the project (AUT-01). */
@OptIn(ExperimentalLayoutApi::class)
@Composable
fun ScheduledTasksScreen(
    api: LoroApiClient.Maintenance,
    project: String,
    engines: List<Pair<String, String>>,
    activeEngine: String,
    onClose: () -> Unit,
    onListen: (String) -> Unit = {},
    onOpenConversation: (conversationId: String, engine: String) -> Unit = { _, _ -> },
) {
    var tasks by remember { mutableStateOf(emptyList<ScheduledTask>()) }
    var error by remember { mutableStateOf("") }
    var loaded by remember { mutableStateOf(false) }
    var creating by remember { mutableStateOf(false) }
    var creatingPost by remember { mutableStateOf(false) }
    var templates by remember { mutableStateOf(emptyList<ScheduledTask>()) }
    // What a post looks after: its template's description, else the first line of its instructions.
    val roleOf: (ScheduledTask) -> String = { post -> templates.firstOrNull { it.id == post.template }?.description?.takeIf { it.isNotBlank() } ?: post.prompt.lineSequence().firstOrNull().orEmpty() }
    var fromTemplate by remember { mutableStateOf<ScheduledTask?>(null) }
    var editing by remember { mutableStateOf<ScheduledTask?>(null) }
    var deleting by remember { mutableStateOf<ScheduledTask?>(null) }
    var history by remember { mutableStateOf<Pair<String, dev.sergiomoral.loro.data.PostHistory>?>(null) }
    var botId by rememberSaveable { mutableStateOf<String?>(null) }  // the bot whose page is open
    var botHistory by remember { mutableStateOf<dev.sergiomoral.loro.data.PostHistory?>(null) }
    val scope = rememberCoroutineScope()

    fun act(failed: (String) -> Unit = { error = it }, block: suspend () -> Unit) {
        scope.launch {
            try {
                error = ""
                block()
                tasks = api.tasks()
                loaded = true
            } catch (e: CancellationException) {
                throw e
            } catch (e: Exception) {
                failed(e.message.orEmpty())
            }
        }
    }

    LaunchedEffect(Unit) {
        act { }
        // An older server has no templates: the daily report is still offered, as before.
        templates = api.teamTemplates() ?: listOf(secretaryPreset(activeEngine).copy(id = "secretary"))
    }

    FullScreenLayer(GeminiSurfaceLow, onClose) {
        Column(Modifier.fillMaxSize().padding(horizontal = 16.dp, vertical = 10.dp)) {
            Row(Modifier.fillMaxWidth(), verticalAlignment = Alignment.CenterVertically) {
                Icon(Icons.Rounded.Diversity3, null, Modifier.size(24.dp), tint = GeminiBlue)
                Spacer(Modifier.width(10.dp))
                Column(Modifier.weight(1f)) {
                    Text("Bots", Modifier.semantics { heading() }, style = MaterialTheme.typography.titleMedium, color = GeminiText)
                    Text("Posts and tasks that work on their own", style = MaterialTheme.typography.bodySmall, color = GeminiTextMuted)
                }
                IconButton(onClick = onClose) { Icon(Icons.Rounded.Close, tr("Close"), tint = GeminiTextMuted) }
            }
            Column(Modifier.weight(1f).verticalScroll(rememberScrollState()), verticalArrangement = Arrangement.spacedBy(10.dp)) {
                if (error.isNotEmpty()) Text(error, color = GeminiError)
                PanelSectionHead(Icons.Rounded.SmartToy, "Posts") {
                    LoroActionButton(Icons.Rounded.Add, "New post", { creatingPost = true }, LoroButtonStyle.Primary)
                }
                PanelExplanation("A post looks after something on its own: you give it a name, what it takes care of and how far it may go. It works in a copy of the project and Loro closes Git's push to it. Engine makers may limit automatic use of subscriptions, so keep the limits small.")
                val posts = tasks.filter { it.isPost }
                if (loaded && posts.isEmpty()) Text("No posts yet.", style = MaterialTheme.typography.bodyMedium, color = GeminiTextMuted)
                BotBoard(posts, roleOf) { botId = it.id }
                val offered = templates.filter { !it.isSecretary || posts.none { post -> post.isSecretary } }
                if (loaded && offered.isNotEmpty()) {
                    Text("Or start from a template (it is created disabled):", style = MaterialTheme.typography.bodySmall, color = GeminiTextMuted)
                    FlowRow(horizontalArrangement = Arrangement.spacedBy(6.dp), verticalArrangement = Arrangement.spacedBy(6.dp)) {
                        offered.forEach { template ->
                            // Already in the owner's language (the server translates it).
                            TemplateChip(template) { fromTemplate = template.copy(engine = activeEngine) }
                        }
                    }
                }
                Spacer(Modifier.size(6.dp))
                PanelSectionHead(Icons.Rounded.EventRepeat, "Scheduled tasks") {
                    LoroActionButton(Icons.Rounded.Add, "New task", { creating = true })
                }
                PanelExplanation("They run in a copy of the project: what they change waits for your approval. The computer must be on; a run missed while it slept happens once on waking.")
                PlainTasks(tasks.filterNot { it.isPost }, sayNone = loaded && error.isEmpty(), onEdit = { editing = it }, onRun = { act { if (it.working) api.stopTask(it.id) else api.runTask(it.id) } },
                    onToggle = { act { api.enableTask(it.id, !it.enabled) } }, onDelete = { deleting = it })
                Spacer(Modifier.size(6.dp))
                ModelComparisonSection(api, project, engines, activeEngine)
            }
        }
    }

    if (creating || creatingPost) {
        NewTaskDialog(project, engines, activeEngine, null, api, asPost = creatingPost,
            onDismiss = { creating = false; creatingPost = false }) { fields, saved, failed ->
            act(failed) { api.createTask(fields); saved(); creating = false; creatingPost = false }
        }
    }
    fromTemplate?.let { template ->
        NewTaskDialog(project, engines, activeEngine, template, api, asPost = true, fresh = true,
            onDismiss = { fromTemplate = null }) { fields, saved, failed ->
            act(failed) { api.createTask(fields); saved(); fromTemplate = null }
        }
    }
    editing?.let { task ->
        NewTaskDialog(task.project, engines, task.engine, task, api, asPost = task.isPost, onDismiss = { editing = null }) { fields, saved, failed ->
            act(failed) { api.editTask(task.id, fields); saved(); editing = null }
        }
    }
    history?.let { (name, lived) -> PostHistoryDialog(name, lived) { history = null } }
    BotPageHost(tasks.firstOrNull { it.id == botId }, botHistory, api, role = tasks.firstOrNull { it.id == botId }?.let(roleOf).orEmpty(),
        onHistory = { botHistory = it }, onClose = { botId = null },
        actions = { task -> BotActions(
            onRun = { act { api.runTask(task.id) } }, onStop = { act { api.stopTask(task.id) } }, onToggle = { act { api.enableTask(task.id, !task.enabled) } },
            onEdit = { editing = task }, onDelete = { deleting = task },
            onListen = { onListen("${task.name}. ${task.lastReport?.text.orEmpty()}") },
            onAnswer = { accept -> act { api.answerProposal(task.id, accept) } },
            onOpenConversation = { cid -> botId = null; onClose(); onOpenConversation(cid, task.engine) },
            onHistory = { botHistory?.let { history = task.name to it } },
        ) })
    FollowWorking(tasks.any { it.working }) { act { } }
    deleting?.let { task ->
        ConfirmGitDialog(if (task.isPost) "Delete this post?" else "Delete this task?", task.prompt.take(200), "Delete", onDismiss = { deleting = null }) {
            deleting = null
            act { api.deleteTask(task.id) }
        }
    }
}

/** The scheduled tasks that are not posts, or that there are none. */
@Composable
private fun PlainTasks(
    tasks: List<ScheduledTask>, sayNone: Boolean, onEdit: (ScheduledTask) -> Unit, onRun: (ScheduledTask) -> Unit,
    onToggle: (ScheduledTask) -> Unit, onDelete: (ScheduledTask) -> Unit,
) {
    if (sayNone && tasks.isEmpty()) {
        Text("No scheduled tasks yet. Create one to have a prompt run by itself.", style = MaterialTheme.typography.bodyMedium, color = GeminiTextMuted)
    }
    tasks.forEach { task -> TeamCard(task, { onEdit(task) }, { onRun(task) }, { onToggle(task) }, { onDelete(task) }) }
}

@OptIn(ExperimentalLayoutApi::class)
@Composable
private fun TeamCard(
    task: ScheduledTask, onEdit: () -> Unit, onRun: () -> Unit, onToggle: () -> Unit, onDelete: () -> Unit,
) {
    Surface(
        shape = RoundedCornerShape(16.dp), color = GeminiSurfaceContainer,
        border = BorderStroke(1.dp, GeminiOutlineVariant),
    ) {
        Column(Modifier.fillMaxWidth().padding(14.dp), verticalArrangement = Arrangement.spacedBy(4.dp)) {
            androidx.compose.material3.Text(
                task.prompt, maxLines = 3, color = GeminiText,
                modifier = Modifier.clickable(role = Role.Button, onClick = onEdit),
            )
            androidx.compose.material3.Text(
                "${scheduleText(task)} · ${task.project.substringAfterLast('/')} · ${dev.sergiomoral.loro.data.EngineNames.of(task.engine)}${modelSuffix(task)}",
                style = MaterialTheme.typography.labelSmall, color = GeminiTextMuted,
            )
            val next = when {
                !task.enabled -> tr("Disabled")
                task.kind == "event" -> tr("Waiting for something to happen")
                else -> "${tr("Next")}: ${task.nextRun.replace('T', ' ')}"
            }
            val last = if (task.lastRun.isEmpty()) "" else
                " · ${tr("Last")}: ${task.lastRun.replace('T', ' ')} (${statusText(task.lastStatus)})"
            androidx.compose.material3.Text(next + last, style = MaterialTheme.typography.labelSmall, color = GeminiTextMuted)
            FlowRow(horizontalArrangement = Arrangement.spacedBy(6.dp)) {
                LoroActionButton(Icons.Rounded.Edit, "View and edit", onEdit)
                LoroActionButton(if (task.working) Icons.Rounded.Stop else Icons.Rounded.PlayArrow, if (task.working) "Stop" else "Run now", onRun)
                LoroActionButton(if (task.enabled) Icons.Rounded.ToggleOff else Icons.Rounded.ToggleOn, if (task.enabled) "Disable" else "Enable", onToggle)
                LoroActionButton(Icons.Rounded.Delete, "Delete", onDelete, LoroButtonStyle.Danger)
            }
        }
    }
}

/** The secretary as it is offered: it reads only, once a day, ten minutes at most. */
internal fun secretaryPreset(engine: String) = ScheduledTask(
    id = "", name = tr("Secretary"), template = "secretary", prompt = tr("Daily report"), engine = engine, mode = "plan",
    kind = "daily", time = "08:30", mandate = PostMandate(write = "none", maxRunsHour = 1, maxRunsDay = 2, maxMinutes = 10, maxFiles = 1),
    report = PostReport(notify = true, voice = false),
)

@Composable
private fun LeaveForm(shown: Boolean, onStay: () -> Unit, onLeave: () -> Unit) {
    if (shown) ConfirmGitDialog("Discard what you wrote?", tr("What you wrote in this form will be lost."), "Discard", onDismiss = onStay, onConfirm = onLeave)
}

/** Why the server refused the form, on top of what was written. */
@Composable
private fun FormRefusal(why: String) {
    if (why.isNotEmpty()) Text(why, style = MaterialTheme.typography.bodyMedium, color = GeminiError)
}

private fun canSend(sending: Boolean, prompt: String, name: String, asPost: Boolean): Boolean =
    !sending && prompt.isNotBlank() && (!asPost || name.isNotBlank())

/** The fields that say when a task runs, for the kind chosen. */
@Composable
private fun WhenFields(
    kind: String, weekday: Int, onWeekday: (Int) -> Unit, time: String, onTime: (String) -> Unit,
    at: String, onAt: (String) -> Unit, every: String, onEvery: (String) -> Unit,
) {
    if (kind == "weekly") LoroSegmented(DAYS.mapIndexed { index, day -> index to day.take(3) }, weekday, onWeekday)
    if (kind == "daily" || kind == "weekly") {
        LoroTextField(time, onTime, singleLine = true, label = { Text("Time (HH:MM)") })
    }
    if (kind == "once") LoroTextField(at, onAt, singleLine = true, label = { Text("Date and time (once)") })
    if (kind == "hours") LoroTextField(
        every, onEvery, singleLine = true, label = { Text("Hours between runs") },
        keyboardOptions = KeyboardOptions(keyboardType = KeyboardType.Number),
    )
}

/** A switch with its words beside it. */
@Composable
private fun SwitchRow(label: String, checked: Boolean, shown: Boolean = true, onChange: (Boolean) -> Unit) {
    if (shown) Row(verticalAlignment = Alignment.CenterVertically, horizontalArrangement = Arrangement.spacedBy(10.dp)) {
        LoroSwitch(checked, onChange, label = label)
        Text(label, Modifier.weight(1f))
    }
}

/** A template is born paused (the owner resumes it): what it does, and that. */
@Composable
private fun TemplateNote(description: String) {
    if (description.isNotBlank()) {
        androidx.compose.material3.Text(description, style = MaterialTheme.typography.bodySmall, color = GeminiText)
    }
    Text("It is created disabled: look it over and enable it from its card when it suits you.",
        style = MaterialTheme.typography.bodySmall, color = GeminiTextMuted)
}

/** What else wakes a post: one switch per event. */
@Composable
private fun EventFields(events: List<String>, onEvents: (List<String>) -> Unit) {
    Text(
        "It also acts when one of these happens (Loro watches them without spending quota; what comes within five minutes goes together):",
        style = MaterialTheme.typography.labelMedium, color = GeminiTextMuted,
    )
    TEAM_EVENTS.forEach { (id, label) ->
        val change = { on: Boolean -> onEvents(TEAM_EVENTS.map { it.first }.filter { if (it == id) on else it in events }) }
        // The whole row switches it: the words are the bigger target.
        Row(
            Modifier.fillMaxWidth().clickable(role = Role.Switch) { change(id !in events) },
            verticalAlignment = Alignment.CenterVertically, horizontalArrangement = Arrangement.spacedBy(10.dp),
        ) {
            LoroSwitch(id in events, change, label = label)
            Text(label, Modifier.weight(1f))
        }
    }
}

/** The post part of the form: what it may do, its limits and how it reports. */
/** « · Opus 5.6»: the model it uses, as its engine names it; nothing with the engine's own. */
internal fun modelSuffix(task: ScheduledTask): String =
    ModelNames.current(task.model.orEmpty()).let { if (it.isBlank()) "" else " · $it" }

@Composable
private fun PostFields(
    mandate: PostMandate, onMandate: (PostMandate) -> Unit,
    report: PostReport, onReport: (PostReport) -> Unit,
    readsOnly: Boolean = false,
    zones: String = "", onZones: (String) -> Unit = {},
    avatar: String = "", onAvatar: (String) -> Unit = {},
) {
    AvatarPicker(avatar, onAvatar)
    if (!readsOnly) {
        Text("What it may do", style = MaterialTheme.typography.labelMedium, color = GeminiTextMuted)
        LoroSegmented(listOf("none" to "Read and report only", "copy" to "Change files in its copy"), mandate.write, { onMandate(mandate.copy(write = it)) })
    }
    val limits = listOfNotNull(
        Triple("Runs per hour at most", mandate.maxRunsHour) { v: Int -> mandate.copy(maxRunsHour = v) },
        Triple("Runs per day at most", mandate.maxRunsDay) { v: Int -> mandate.copy(maxRunsDay = v) },
        Triple("Minutes per run at most", mandate.maxMinutes) { v: Int -> mandate.copy(maxMinutes = v) },
        if (readsOnly) null else Triple("Files changed per run at most", mandate.maxFiles) { v: Int -> mandate.copy(maxFiles = v) },
    )
    limits.forEach { (label, value, change) ->
        LoroTextField(
            value.toString(), { text -> text.filter { it.isDigit() }.take(3).toIntOrNull()?.let { onMandate(change(it)) } },
            Modifier.fillMaxWidth(), singleLine = true, label = { Text(label) },
            keyboardOptions = KeyboardOptions(keyboardType = KeyboardType.Number),
        )
    }
    if (!readsOnly && mandate.write == "copy") {  // autonomy, given by hand: where it applies without asking
        LoroTextField(zones, onZones, Modifier.fillMaxWidth(), singleLine = true,
            label = { Text("Folders where it applies its changes by itself (empty: it always asks)") },
            placeholder = { androidx.compose.material3.Text("docs, app/src/main/res") })
        Row(verticalAlignment = Alignment.CenterVertically, horizontalArrangement = Arrangement.spacedBy(10.dp)) {
            LoroSwitch(mandate.audit, { onMandate(mandate.copy(audit = it)) }, label = AUDIT_LABEL)
            Text(AUDIT_LABEL, Modifier.weight(1f))
        }
    }
    Row(verticalAlignment = Alignment.CenterVertically, horizontalArrangement = Arrangement.spacedBy(10.dp)) {
        LoroSwitch(mandate.freeNetwork, { onMandate(mandate.copy(freeNetwork = it)) }, label = FREE_NETWORK_LABEL)
        Text(FREE_NETWORK_LABEL, Modifier.weight(1f))
    }
    if (mandate.freeNetwork) PanelExplanation(tr(FREE_NETWORK_NOTE))
    Row(verticalAlignment = Alignment.CenterVertically, horizontalArrangement = Arrangement.spacedBy(10.dp)) {
        LoroSwitch(report.notify, { onReport(report.copy(notify = it)) }, label = "Tell me on the phone when it reports")
        Text("Tell me on the phone when it reports", Modifier.weight(1f))
    }
    Row(verticalAlignment = Alignment.CenterVertically, horizontalArrangement = Arrangement.spacedBy(10.dp)) {
        LoroSwitch(report.voice, { onReport(report.copy(voice = it)) }, label = "Read its report aloud")
        Text("Read its report aloud", Modifier.weight(1f))
    }
}

@Composable
private fun NewTaskDialog(
    project: String,
    engines: List<Pair<String, String>>,
    activeEngine: String,
    initial: ScheduledTask?,
    api: LoroApiClient.Maintenance,
    asPost: Boolean = false,
    fresh: Boolean = initial == null,
    onDismiss: () -> Unit,
    /** Sends the form; it stays open, with what was written, until `saved`, and shows what `failed` says. */
    onCreate: (fields: kotlinx.serialization.json.JsonObject, saved: () -> Unit, failed: (String) -> Unit) -> Unit,
) {
    var prompt by rememberSaveable { mutableStateOf(initial?.prompt.orEmpty()) }
    var name by rememberSaveable { mutableStateOf(initial?.name.orEmpty()) }
    var mandate by remember { mutableStateOf(initial?.mandate ?: PostMandate()) }
    var report by remember { mutableStateOf(initial?.report ?: PostReport()) }
    var events by remember { mutableStateOf(initial?.events.orEmpty()) }
    var avatar by rememberSaveable { mutableStateOf(initialAvatar(initial)) }
    var zones by rememberSaveable { mutableStateOf(initial?.mandate?.applyZones.orEmpty().joinToString(", ")) }
    var engine by rememberSaveable { mutableStateOf(activeEngine) }
    var mode by rememberSaveable { mutableStateOf(initial?.mode ?: "auto") }
    var model by rememberSaveable { mutableStateOf(initial?.model.orEmpty()) }
    var effort by rememberSaveable { mutableStateOf(initial?.effort.orEmpty()) }
    var models by remember { mutableStateOf(emptyList<ModelItem>()) }
    var modelMenu by rememberSaveable { mutableStateOf(false) }
    LaunchedEffect(engine) {
        // ADU-12: a list that could not be loaded must not blank the model the task already has.
        val loaded = api.modelsOf(engine)
        models = loaded.orEmpty()
        model = ModelNames.kept(loaded, model, sameEngine = engine == activeEngine && model == initial?.model.orEmpty())
    }
    var kind by rememberSaveable { mutableStateOf(initial?.kind ?: "daily") }
    var time by rememberSaveable { mutableStateOf(initial?.time?.ifBlank { "09:00" } ?: "09:00") }
    var weekday by rememberSaveable { mutableStateOf(initial?.weekday ?: 0) }
    var at by rememberSaveable {
        mutableStateOf(initial?.at?.takeIf { it.isNotBlank() }?.replace('T', ' ')
            ?: (java.time.LocalDate.now().plusDays(1).toString() + " 09:00"))
    }
    var every by rememberSaveable { mutableStateOf((initial?.every ?: 6).toString()) }
    var sameConversation by rememberSaveable { mutableStateOf(initial?.sameConversation ?: false) }
    var onlyIfChanged by rememberSaveable { mutableStateOf(initial?.onlyIfChanged ?: false) }
    var sending by remember { mutableStateOf(false) }
    var refused by remember { mutableStateOf("") }
    var leaving by rememberSaveable { mutableStateOf(false) }
    val written = listOf<Any>(prompt, name, mandate, report, events, avatar, zones, engine, mode, effort, kind, time, weekday, at, every, sameConversation, onlyIfChanged)
    val atStart = rememberSaveable { written.toString() }
    val edited = written.toString() != atStart
    LeaveForm(leaving, onStay = { leaving = false }, onLeave = { leaving = false; onDismiss() })
    LoroAlertDialog(
        // A swipe or «Back» must not throw away a long form: with something written it asks (V5).
        onDismissRequest = { if (edited) leaving = true else onDismiss() },
        keepOpen = edited,
        title = { Text(formTitle(asPost, fresh)) },
        text = {
            Column(Modifier.verticalScroll(rememberScrollState()), verticalArrangement = Arrangement.spacedBy(8.dp)) {
                FormRefusal(refused)
                if (isTemplate(fresh, initial)) TemplateNote(initial?.description.orEmpty())
                if (asPost) LoroTextField(name, { name = it }, Modifier.fillMaxWidth(), singleLine = true, placeholder = { Text("Name of the post") })
                val secretary = initial?.isSecretary == true
                LoroTextField(prompt, { prompt = it }, Modifier.fillMaxWidth(), minLines = 3,
                    label = { Text(promptLabel(asPost, secretary)) })
                if (asPost) PostFields(mandate, { mandate = it }, report, { report = it }, readsOnly = secretary, zones, { zones = it }, avatar, { avatar = it })
                LoroSegmented(engines, engine, { engine = it })
                Box {
                    LoroTextButton(onClick = { modelMenu = true }) {
                        androidx.compose.material3.Text(tr("Model") + ": " + (models.firstOrNull { it.id == model }?.name ?: ModelNames.current(model).ifBlank { tr("Default") }), maxLines = 1)
                    }
                    LoroDropdownMenu(modelMenu, { modelMenu = false }) {
                        LoroMenuItem(tr("Default"), Icons.Rounded.Check, { model = ""; modelMenu = false })
                        models.forEach { item -> LoroMenuItem(item.name, Icons.Rounded.Check, { model = item.id; modelMenu = false }) }
                    }
                }
                LoroSegmented(listOf("" to "Default", "low" to "Low", "medium" to "Medium", "high" to "High"), effort, { effort = it })
                LoroSegmented(listOf("auto" to "Auto", "accept-edits" to "Accept Edits", "plan" to "Plan"), mode, { mode = it })
                LoroSegmented(
                    listOf("once" to "Once", "daily" to "Every day", "weekly" to "Every week", "hours" to "Every few hours") +
                        if (asPost) listOf("event" to "Only when something happens") else emptyList(),
                    kind, { kind = it },
                )
                WhenFields(kind, weekday, { weekday = it }, time, { time = it }, at, { at = it }, every, { every = it })
                if (asPost) EventFields(events) { events = it }
                SwitchRow("Always continue in the same conversation", sameConversation) { sameConversation = it }
                // A single run has no last run to compare with.
                SwitchRow("Only if the project has changed since the last run", onlyIfChanged, shown = kind != "once") { onlyIfChanged = it }
            }
        },
        dismissButton = { LoroTextButton(onClick = onDismiss) { Text("Cancel") } },
        confirmButton = {
            LoroTextButton(style = LoroButtonStyle.Primary, enabled = canSend(sending, prompt, name, asPost), onClick = {
                sending = true
                refused = ""
                onCreate(taskFields(
                    TaskDraft(prompt, project, engine, model, effort, mode, kind, time, weekday, at, every, sameConversation, onlyIfChanged,
                        paused = isTemplate(fresh, initial)),
                    if (asPost) PostDraft(name, mandate.copy(applyZones = zonesOf(zones)), report, initial?.template.orEmpty(), events, avatar) else null,
                ), { sending = false }, { why -> sending = false; refused = why })
            }) { Text(if (fresh) "Create" else "Save") }
        },
    )
}

private const val FREE_NETWORK_LABEL = "Free network: its turns skip the network filter"
private const val FREE_NETWORK_NOTE =
    "Loro can no longer stop it from publishing: write in «What it takes care of» what it may not do, for example «Do not publish anything»."
private const val AUDIT_LABEL =
    "Auditor of another maker: before its changes reach you, an engine of another maker tries to break them (spends more quota)"

/** A new post opened from a template: it is created paused. */
/** The face the form starts with: the post's own, else the one its name gives (so saving keeps what the card shows). */
private fun initialAvatar(initial: ScheduledTask?): String = initial?.takeIf { it.name.isNotBlank() || it.avatar.isNotBlank() }?.let(::avatarOf).orEmpty()

/** The bot's page, with its history loaded when it opens. */
@Composable
private fun BotPageHost(
    task: ScheduledTask?, history: dev.sergiomoral.loro.data.PostHistory?, api: LoroApiClient.Maintenance,
    onHistory: (dev.sergiomoral.loro.data.PostHistory?) -> Unit, onClose: () -> Unit, actions: (ScheduledTask) -> BotActions,
    role: String = "",
) {
    if (task == null) return
    LaunchedEffect(task.id, task.lastRun, task.working) {
        onHistory(runCatching { api.postHistory(task.id) }.getOrNull())
    }
    BotPage(task, history, onClose, actions(task), role)
}

private fun isTemplate(fresh: Boolean, initial: ScheduledTask?): Boolean = fresh && initial?.enabled == false

private fun promptLabel(asPost: Boolean, secretary: Boolean): String = when {
    secretary -> "What else the report should tell you"
    asPost -> "What it takes care of"
    else -> "What to ask"
}

private fun formTitle(asPost: Boolean, new: Boolean): String = when {
    asPost && new -> "New post"
    asPost -> "Edit post"
    new -> "New task"
    else -> "Edit task"
}

/** What the task form holds, as the server expects it. */
internal data class TaskDraft(
    val prompt: String, val project: String, val engine: String, val model: String, val effort: String, val mode: String,
    val kind: String, val time: String, val weekday: Int, val at: String, val every: String,
    val sameConversation: Boolean, val onlyIfChanged: Boolean, val paused: Boolean = false,
)

internal data class PostDraft(
    val name: String, val mandate: PostMandate, val report: PostReport, val template: String = "",
    val events: List<String> = emptyList(),
    val avatar: String = "",
)

/** The body of POST/PUT /schedules. A plain task sends an empty name, so a post edited into a task stops being one. */
internal fun taskFields(task: TaskDraft, post: PostDraft?): kotlinx.serialization.json.JsonObject = buildJsonObject {
    put("name", JsonPrimitive(post?.name?.trim().orEmpty()))
    if (post != null) {
        put("template", JsonPrimitive(post.template))
        put("mandate", buildJsonObject {
            put("write", JsonPrimitive(post.mandate.write))
            put("max_runs_hour", JsonPrimitive(post.mandate.maxRunsHour))
            put("max_runs_day", JsonPrimitive(post.mandate.maxRunsDay))
            put("max_minutes", JsonPrimitive(post.mandate.maxMinutes))
            put("max_files", JsonPrimitive(post.mandate.maxFiles))
            val zones = if (post.mandate.write == "copy") post.mandate.applyZones else emptyList()
            put("apply_zones", JsonArray(zones.map { JsonPrimitive(it) }))
            put("audit", JsonPrimitive(post.mandate.write == "copy" && post.mandate.audit))
            put("free_network", JsonPrimitive(post.mandate.freeNetwork))
        })
        put("report", buildJsonObject {
            put("notify", JsonPrimitive(post.report.notify))
            put("voice", JsonPrimitive(post.report.voice))
        })
        put("events", JsonArray(post.events.map { JsonPrimitive(it) }))
        if (post.avatar.isNotBlank()) put("avatar", JsonPrimitive(post.avatar))
    }
    put("prompt", JsonPrimitive(task.prompt.trim()))
    put("project", JsonPrimitive(task.project))
    put("engine", JsonPrimitive(task.engine))
    put("model", JsonPrimitive(task.model.ifBlank { null }))
    put("effort", JsonPrimitive(task.effort.ifBlank { null }))
    put("mode", JsonPrimitive(task.mode))
    put("kind", JsonPrimitive(task.kind))
    put("time", JsonPrimitive(task.time.trim()))
    put("weekday", JsonPrimitive(task.weekday))
    put("at", JsonPrimitive(task.at.trim().replace(' ', 'T')))
    put("every", JsonPrimitive(task.every.toIntOrNull() ?: 1))
    put("same_conversation", JsonPrimitive(task.sameConversation))
    put("only_if_changed", JsonPrimitive(task.onlyIfChanged))
    if (task.paused) put("enabled", JsonPrimitive(false))  // a template is created paused
}
