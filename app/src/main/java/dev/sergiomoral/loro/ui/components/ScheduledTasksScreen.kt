package dev.sergiomoral.loro.ui.components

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
import androidx.compose.material.icons.rounded.Schedule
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
import kotlinx.serialization.json.JsonPrimitive
import kotlinx.serialization.json.buildJsonObject

private val DAYS = listOf("Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday")

/** When a task runs, in words. */
internal fun scheduleText(task: ScheduledTask): String = when (task.kind) {
    "daily" -> "${tr("Every day")} ${task.time}"
    "weekly" -> "${tr(DAYS.getOrElse(task.weekday) { "Monday" })} ${task.time}"
    "hours" -> "${tr("Hours between runs")}: ${task.every}"
    else -> "${tr("Once")} · ${task.at.replace('T', ' ')}"
}

private fun statusText(status: String): String = when (status) {
    "started" -> tr("Started")
    "no_git" -> tr("The project no longer has Git")
    "unchanged" -> tr("Skipped: the project has not changed")
    else -> tr("It could not start")
}

/** Prompts that run on their own, each in a copy of the project (AUT-01). */
@OptIn(ExperimentalLayoutApi::class)
@Composable
fun ScheduledTasksScreen(
    api: LoroApiClient.Maintenance,
    project: String,
    engines: List<Pair<String, String>>,
    activeEngine: String,
    onClose: () -> Unit,
) {
    var tasks by remember { mutableStateOf(emptyList<ScheduledTask>()) }
    var error by remember { mutableStateOf("") }
    var loaded by remember { mutableStateOf(false) }
    var creating by remember { mutableStateOf(false) }
    var editing by remember { mutableStateOf<ScheduledTask?>(null) }
    var deleting by remember { mutableStateOf<ScheduledTask?>(null) }
    val scope = rememberCoroutineScope()

    fun act(block: suspend () -> Unit) {
        scope.launch {
            try {
                error = ""
                block()
                tasks = api.tasks()
                loaded = true
            } catch (e: CancellationException) {
                throw e
            } catch (e: Exception) {
                error = e.message.orEmpty()
            }
        }
    }

    LaunchedEffect(Unit) { act { } }

    FullScreenLayer(GeminiSurfaceLow, onClose) {
        Column(Modifier.fillMaxSize().padding(horizontal = 16.dp, vertical = 10.dp)) {
            Row(Modifier.fillMaxWidth(), verticalAlignment = Alignment.CenterVertically) {
                Icon(Icons.Rounded.Schedule, null, Modifier.size(24.dp), tint = GeminiBlue)
                Spacer(Modifier.width(10.dp))
                Column(Modifier.weight(1f)) {
                    Text("Scheduled tasks", Modifier.semantics { heading() }, style = MaterialTheme.typography.titleMedium, color = GeminiText)
                    Text("Prompts that run on their own", style = MaterialTheme.typography.bodySmall, color = GeminiTextMuted)
                }
                IconButton(onClick = onClose) { Icon(Icons.Rounded.Close, tr("Close"), tint = GeminiTextMuted) }
            }
            Column(Modifier.weight(1f).verticalScroll(rememberScrollState()), verticalArrangement = Arrangement.spacedBy(10.dp)) {
                Text(
                    "They run in a copy of the project: what they change waits for your approval. The computer must be on; a run missed while it slept happens once on waking.",
                    style = MaterialTheme.typography.bodySmall, color = GeminiTextMuted,
                )
                LoroTextButton(onClick = { creating = true }, style = LoroButtonStyle.Primary) { Text("New task") }
                if (error.isNotEmpty()) Text(error, color = GeminiError)
                if (loaded && tasks.isEmpty() && error.isEmpty()) {
                    Text("No scheduled tasks yet. Create one to have a prompt run by itself.", style = MaterialTheme.typography.bodyMedium, color = GeminiTextMuted)
                }
                tasks.forEach { task ->
                    Surface(
                        shape = RoundedCornerShape(16.dp), color = GeminiSurfaceContainer,
                        border = BorderStroke(1.dp, GeminiOutlineVariant),
                    ) {
                        Column(Modifier.fillMaxWidth().padding(14.dp), verticalArrangement = Arrangement.spacedBy(4.dp)) {
                            androidx.compose.material3.Text(
                                task.prompt, maxLines = 3, color = GeminiText,
                                modifier = Modifier.clickable(role = Role.Button) { editing = task },
                            )
                            androidx.compose.material3.Text(
                                "${scheduleText(task)} · ${task.project.substringAfterLast('/')} · ${task.engine}",
                                style = MaterialTheme.typography.labelSmall, color = GeminiTextMuted,
                            )
                            val next = if (task.enabled) "${tr("Next")}: ${task.nextRun.replace('T', ' ')}" else tr("Paused")
                            val last = if (task.lastRun.isEmpty()) "" else
                                " · ${tr("Last")}: ${task.lastRun.replace('T', ' ')} (${statusText(task.lastStatus)})"
                            androidx.compose.material3.Text(
                                next + last, style = MaterialTheme.typography.labelSmall, color = GeminiTextMuted,
                            )
                            FlowRow(horizontalArrangement = Arrangement.spacedBy(6.dp)) {
                                LoroTextButton(onClick = { editing = task }) { Text("View and edit") }
                                LoroTextButton(onClick = { act { api.runTask(task.id) } }) { Text("Run now") }
                                LoroTextButton(onClick = { act { api.enableTask(task.id, !task.enabled) } }) {
                                    Text(if (task.enabled) "Pause" else "Resume")
                                }
                                LoroTextButton(onClick = { deleting = task }, style = LoroButtonStyle.Danger) { Text("Delete") }
                            }
                        }
                    }
                }
            }
        }
    }

    if (creating) NewTaskDialog(project, engines, activeEngine, null, api, onDismiss = { creating = false }) { fields ->
        creating = false
        act { api.createTask(fields) }
    }
    editing?.let { task ->
        NewTaskDialog(task.project, engines, task.engine, task, api, onDismiss = { editing = null }) { fields ->
            editing = null
            act { api.editTask(task.id, fields) }
        }
    }
    deleting?.let { task ->
        ConfirmGitDialog("Delete this task?", task.prompt.take(200), "Delete", onDismiss = { deleting = null }) {
            deleting = null
            act { api.deleteTask(task.id) }
        }
    }
}

@Composable
private fun NewTaskDialog(
    project: String,
    engines: List<Pair<String, String>>,
    activeEngine: String,
    initial: ScheduledTask?,
    api: LoroApiClient.Maintenance,
    onDismiss: () -> Unit,
    onCreate: (kotlinx.serialization.json.JsonObject) -> Unit,
) {
    var prompt by rememberSaveable { mutableStateOf(initial?.prompt.orEmpty()) }
    var engine by rememberSaveable { mutableStateOf(activeEngine) }
    var mode by rememberSaveable { mutableStateOf(initial?.mode ?: "auto") }
    var model by rememberSaveable { mutableStateOf(initial?.model.orEmpty()) }
    var effort by rememberSaveable { mutableStateOf(initial?.effort.orEmpty()) }
    var models by remember { mutableStateOf(emptyList<ModelItem>()) }
    var modelMenu by rememberSaveable { mutableStateOf(false) }
    LaunchedEffect(engine) {
        // ADU-12: a list that could not be loaded must not blank the model the task already has.
        val loaded = api.modelsOf(engine)
        if (loaded != null) {
            models = loaded
            if (models.none { it.id == model }) model = ""
        }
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
    LoroAlertDialog(
        onDismissRequest = onDismiss,
        title = { Text(if (initial == null) "New task" else "Edit task") },
        text = {
            Column(Modifier.verticalScroll(rememberScrollState()), verticalArrangement = Arrangement.spacedBy(8.dp)) {
                LoroTextField(prompt, { prompt = it }, Modifier.fillMaxWidth(), minLines = 3, label = { Text("What to ask") })
                LoroSegmented(engines, engine, { engine = it })
                Box {
                    LoroTextButton(onClick = { modelMenu = true }) {
                        androidx.compose.material3.Text(tr("Model") + ": " + (models.firstOrNull { it.id == model }?.name ?: model.ifBlank { tr("Default") }), maxLines = 1)
                    }
                    LoroDropdownMenu(modelMenu, { modelMenu = false }) {
                        LoroMenuItem(tr("Default"), Icons.Rounded.Check, { model = ""; modelMenu = false })
                        models.forEach { item -> LoroMenuItem(item.name, Icons.Rounded.Check, { model = item.id; modelMenu = false }) }
                    }
                }
                LoroSegmented(listOf("" to "Default", "low" to "Low", "medium" to "Medium", "high" to "High"), effort, { effort = it })
                LoroSegmented(listOf("auto" to "Auto", "accept-edits" to "Accept Edits", "plan" to "Plan"), mode, { mode = it })
                LoroSegmented(
                    listOf("once" to "Once", "daily" to "Every day", "weekly" to "Every week", "hours" to "Every few hours"),
                    kind, { kind = it },
                )
                if (kind == "weekly") LoroSegmented(DAYS.mapIndexed { index, day -> index to day.take(3) }, weekday, { weekday = it })
                if (kind == "daily" || kind == "weekly") {
                    LoroTextField(time, { time = it }, singleLine = true, label = { Text("Time (HH:MM)") })
                }
                if (kind == "once") LoroTextField(at, { at = it }, singleLine = true, label = { Text("Date and time (once)") })
                if (kind == "hours") LoroTextField(
                    every, { every = it }, singleLine = true, label = { Text("Hours between runs") },
                    keyboardOptions = KeyboardOptions(keyboardType = KeyboardType.Number),
                )
                Row(verticalAlignment = Alignment.CenterVertically, horizontalArrangement = Arrangement.spacedBy(10.dp)) {
                    LoroSwitch(sameConversation, { sameConversation = it }, label = "Always continue in the same conversation")
                    Text("Always continue in the same conversation", Modifier.weight(1f))
                }
                Row(verticalAlignment = Alignment.CenterVertically, horizontalArrangement = Arrangement.spacedBy(10.dp)) {
                    LoroSwitch(onlyIfChanged, { onlyIfChanged = it }, label = "Only if the project has changed since the last run")
                    Text("Only if the project has changed since the last run", Modifier.weight(1f))
                }
            }
        },
        dismissButton = { LoroTextButton(onClick = onDismiss) { Text("Cancel") } },
        confirmButton = {
            LoroTextButton(style = LoroButtonStyle.Primary, enabled = prompt.isNotBlank(), onClick = {
                onCreate(buildJsonObject {
                    put("prompt", JsonPrimitive(prompt.trim()))
                    put("project", JsonPrimitive(project))
                    put("engine", JsonPrimitive(engine))
                    put("model", JsonPrimitive(model.ifBlank { null }))
                    put("effort", JsonPrimitive(effort.ifBlank { null }))
                    put("mode", JsonPrimitive(mode))
                    put("kind", JsonPrimitive(kind))
                    put("time", JsonPrimitive(time.trim()))
                    put("weekday", JsonPrimitive(weekday))
                    put("at", JsonPrimitive(at.trim().replace(' ', 'T')))
                    put("every", JsonPrimitive(every.toIntOrNull() ?: 1))
                    put("same_conversation", JsonPrimitive(sameConversation))
                    put("only_if_changed", JsonPrimitive(onlyIfChanged))
                })
            }) { Text(if (initial == null) "Create" else "Save") }
        },
    )
}
