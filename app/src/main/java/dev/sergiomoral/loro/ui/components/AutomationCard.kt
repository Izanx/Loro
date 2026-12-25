package dev.sergiomoral.loro.ui.components

import androidx.compose.ui.unit.dp
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.text.KeyboardActions
import androidx.compose.foundation.text.KeyboardOptions
import androidx.compose.ui.text.input.ImeAction
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.rounded.Add
import androidx.compose.material.icons.rounded.Remove
import androidx.compose.material3.Icon
import androidx.compose.material3.MaterialTheme
import androidx.compose.runtime.Composable
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import dev.sergiomoral.loro.data.AutomationNumbers
import dev.sergiomoral.loro.ui.LOOP_MAX_ATTEMPTS
import dev.sergiomoral.loro.ui.automationStep
import dev.sergiomoral.loro.ui.LOOP_MIN_ATTEMPTS
import dev.sergiomoral.loro.ui.loopAttemptsStep
import dev.sergiomoral.loro.ui.theme.GeminiText
import dev.sergiomoral.loro.ui.theme.GeminiTextMuted
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.saveable.rememberSaveable
import androidx.compose.runtime.setValue
import dev.sergiomoral.loro.data.AutomationSetting
import dev.sergiomoral.loro.ui.i18n.Text
import dev.sergiomoral.loro.ui.i18n.tr

/** The case bank: one switch, and (with a project open) how many tasks it keeps and a button to delete them. */
@Composable
internal fun AutomationCard(
    setting: AutomationSetting?,
    project: String,
    count: Int?,
    onChange: (Boolean) -> Unit,
    onLoadCount: (String) -> Unit,
    onDelete: (String) -> Unit,
    onStaleChange: (Boolean) -> Unit = {},
    onLoopWatchChange: (Boolean) -> Unit = {},
    onLoopAttemptsChange: (Int) -> Unit = {},
    onTaskStateChange: (Boolean) -> Unit = {},
    onDayAfterChange: (Boolean) -> Unit = {},
    onDayAfterEngineChange: (String) -> Unit = {},
    onDayAfterModelChange: (String) -> Unit = {},
    onCrossReviewChange: (Boolean) -> Unit = {},
    onOpenOrchestrator: () -> Unit = {},
    onLearnCorrectionsChange: (Boolean) -> Unit = {},
    onNumberChange: (String, Int) -> Unit = { _, _ -> },
) {
    LaunchedEffect(project, setting?.caseBank) { if (setting != null) onLoadCount(project) }
    // An older server has no such setting: nothing to show.
    if (setting == null) return
    var confirming by rememberSaveable { mutableStateOf(false) }
    SettingsCard {
        SwitchRow(
            title = "Keep a record of finished tasks",
            subtitle = "Loro remembers what was asked, the state of the project before and after, and what you did with the result, so later it can measure what works. It stays on this computer and uses no AI.",
            checked = setting.caseBank,
            onCheckedChange = onChange,
        )
        if (project.isNotBlank() && count != null) {
            SettingsNote("$count tasks kept for this project")  // the translation is a pattern: `{}` is the number
            LoroTextButton(style = LoroButtonStyle.Danger, enabled = count > 0, onClick = { confirming = true }) { Text("Delete them") }
        }
        // A server that has the record but not this switch (an older one) shows only the first.
        setting.staleMemories?.let { on ->
            SwitchRow(
                title = "Flag memories that may be outdated",
                subtitle = "When the files a memory talks about change, Loro stops sending it in full and asks you to check it.",
                checked = on,
                onCheckedChange = onStaleChange,
            )
        }
        // The saved state of long tasks: a server without it shows nothing here.
        setting.taskState?.let { on ->
            SwitchRow(
                title = "Save where long tasks stand",
                subtitle = "Agents write down their progress so a task can go on after a quota cut, a restart or a change of model.",
                checked = on,
                onCheckedChange = onTaskStateChange,
            )
        }
        // The review of big changes: a server without it shows nothing; its engine and model only while it is on.
        setting.dayAfter?.let { on ->
            SwitchRow(
                title = "Review big changes afterwards",
                subtitle = "After a large change, a cheaper agent reads it in a copy of the project and tells you only if it finds something. It uses quota.",
                checked = on,
                onCheckedChange = onDayAfterChange,
            )
            if (on) DayAfterOptions(setting, onDayAfterEngineChange, onDayAfterModelChange, onNumberChange)
        }
        // The adversarial review of the orchestrator: a server without it shows nothing here.
        setting.crossReview?.let { on ->
            SwitchRow(
                title = "Adversarial cross review",
                subtitle = "In the orchestrator, another engine tries to break each change before you see it, and the author fixes what is proven. It uses more quota.",
                checked = on,
                onCheckedChange = onCrossReviewChange,
            )
            // Loro never turns «Final review» on for the owner: it says it is needed and where.
            if (setting.crossReviewNeedsFinalReview) {
                SettingsNote("Needs “Final review” turned on in the orchestrator profile.")
                LoroTextButton(onClick = onOpenOrchestrator) { Text("Open the orchestrator settings") }
            }
        }
        // Rules from the owner's corrections: a server without it shows nothing here. The text must say an engine is asked.
        setting.learnCorrections?.let { on ->
            SwitchRow(
                title = "Propose rules from my corrections",
                subtitle = "When you reject similar changes several times, Loro proposes a short rule for you to approve. Your notes stay on this computer; one short request is sent to the engine you choose to word the rule.",
                checked = on,
                onCheckedChange = onLearnCorrectionsChange,
            )
        }
        // The loop detective: older servers have neither (nothing is shown); with the number alone missing, only the switch.
        setting.loopWatch?.let { on ->
            SwitchRow(
                title = "Watch for loops",
                subtitle = "When the agent runs the same command, it fails the same way again and again and it edits files in between, Loro tells you. It only tells you: it never stops anything by itself.",
                checked = on,
                onCheckedChange = onLoopWatchChange,
            )
            setting.loopAttempts?.let { attempts -> AttemptsStepper(attempts, on, onLoopAttemptsChange) }
        }
        // What the automatic jobs leave for the owner and when the quiet work is done: a server without them shows nothing.
        setting.quotaFloor?.let { floor ->
            NumberStepper(
                title = "Quota kept for you", suffix = "%", value = floor, name = AutomationNumbers.QUOTA_FLOOR, step = 5,
                explanation = "Percent of an engine’s quota that automatic jobs (reviews, the nightly check, model comparisons, the helper engine and rules from your corrections) never touch. When an engine has less left than this, they leave it alone. 0 means they may use it all.",
                onChange = onNumberChange,
            )
        }
        if (setting.nightFrom != null && setting.nightTo != null) {
            SettingsNote("Night hours")
            SettingsNote("When Loro does its quiet work: the nightly engine check starts at the first hour, and new models are compared inside the window. Use the hours your computer is on and you are not working. The window may cross midnight (for example from 23 to 5).")
            NumberStepper(title = "From (hour)", value = setting.nightFrom, name = AutomationNumbers.NIGHT_FROM, wrap = true, onChange = onNumberChange)
            NumberStepper(title = "To (hour)", value = setting.nightTo, name = AutomationNumbers.NIGHT_TO, wrap = true, onChange = onNumberChange)
        }
    }
    if (confirming) {
        LoroAlertDialog(
            onDismissRequest = { confirming = false },
            title = { Text("Delete the record of this project?") },
            text = { Text("The tasks kept for this project and their references in its repository will be deleted. It cannot be undone.") },
            confirmButton = {
                LoroTextButton(style = LoroButtonStyle.Danger, onClick = { confirming = false; onDelete(project) }) { Text("Delete them") }
            },
            dismissButton = { LoroTextButton(onClick = { confirming = false }) { Text("Cancel") } },
        )
    }
}

/** A whole number of the section with its explanation: one step less or more, inside what the server accepts. */
@Composable
private fun NumberStepper(
    title: String, value: Int, name: String, onChange: (String, Int) -> Unit,
    explanation: String? = null, suffix: String = "", step: Int = 1, wrap: Boolean = false,
) {
    val range = AutomationNumbers.RANGES.getValue(name)
    Row(Modifier.fillMaxWidth(), horizontalArrangement = Arrangement.SpaceBetween, verticalAlignment = Alignment.CenterVertically) {
        Text(title, Modifier.weight(1f), style = MaterialTheme.typography.bodyMedium, color = GeminiText)
        NamedIconButton(name = tr("Fewer"), onClick = { onChange(name, automationStep(value, -1, step, range, wrap)) }, enabled = wrap || value > range.first) {
            Icon(Icons.Rounded.Remove, contentDescription = tr("Fewer"), tint = GeminiTextMuted)
        }
        Text("$value$suffix", style = MaterialTheme.typography.titleMedium, color = GeminiText)
        NamedIconButton(name = tr("More"), onClick = { onChange(name, automationStep(value, 1, step, range, wrap)) }, enabled = wrap || value < range.last) {
            Icon(Icons.Rounded.Add, contentDescription = tr("More"), tint = GeminiTextMuted)
        }
    }
    explanation?.let { SettingsNote(it) }
}

/** «Failures before telling you»: a control of steps from 2 to 10 (each button is a full touch target). */
@Composable
private fun AttemptsStepper(attempts: Int, enabled: Boolean, onChange: (Int) -> Unit) {
    Row(Modifier.fillMaxWidth(), horizontalArrangement = Arrangement.SpaceBetween, verticalAlignment = Alignment.CenterVertically) {
        Text("Failures before telling you", Modifier.weight(1f), style = MaterialTheme.typography.bodyMedium, color = GeminiText)
        NamedIconButton(name = tr("Fewer"), onClick = { onChange(loopAttemptsStep(attempts, -1)) }, enabled = enabled && attempts > LOOP_MIN_ATTEMPTS) {
            Icon(Icons.Rounded.Remove, contentDescription = tr("Fewer"), tint = GeminiTextMuted)
        }
        Text(attempts.toString(), style = MaterialTheme.typography.titleMedium, color = GeminiText)
        NamedIconButton(name = tr("More"), onClick = { onChange(loopAttemptsStep(attempts, 1)) }, enabled = enabled && attempts < LOOP_MAX_ATTEMPTS) {
            Icon(Icons.Rounded.Add, contentDescription = tr("More"), tint = GeminiTextMuted)
        }
    }
}

/** The engine («Automatic» or one available) and the model («Cheapest» when empty) of the review, and today's count. */
@Composable
private fun DayAfterOptions(
    setting: AutomationSetting, onEngine: (String) -> Unit, onModel: (String) -> Unit, onNumber: (String, Int) -> Unit,
) {
    val engines = buildList {
        add("" to tr("Automatic"))
        addAll(setting.dayAfterEngines)
        // Chosen before and not available now: still shown, so the choice is not lost without a word.
        if (setting.dayAfterEngine.isNotEmpty() && setting.dayAfterEngines.none { it.first == setting.dayAfterEngine }) {
            add(setting.dayAfterEngine to setting.dayAfterEngine)
        }
    }
    Text("Engine", style = MaterialTheme.typography.titleSmall, color = GeminiText)
    LoroSegmented(engines, setting.dayAfterEngine, onEngine)
    var model by rememberSaveable(setting.dayAfterModel) { mutableStateOf(setting.dayAfterModel) }
    Text("Model", style = MaterialTheme.typography.titleSmall, color = GeminiText)
    LoroTextField(
        value = model,
        onValueChange = { model = it.take(120).replace("\n", "") },
        modifier = Modifier.fillMaxWidth(),
        placeholder = { Text("Cheapest") },
        singleLine = true,
        keyboardOptions = KeyboardOptions(imeAction = ImeAction.Done),
        keyboardActions = KeyboardActions(onDone = { if (model.trim() != setting.dayAfterModel) onModel(model.trim()) }),
        trailingIcon = if (model.trim() != setting.dayAfterModel) {
            { LoroTextButton(onClick = { onModel(model.trim()) }, modifier = Modifier.padding(end = 6.dp)) { Text("Save") } }
        } else null,
    )
    setting.bigChangeFiles?.let {
        NumberStepper(
            title = "Large change: files", value = it, name = AutomationNumbers.BIG_FILES,
            explanation = "A change counts as large when it touches this many files…", onChange = onNumber,
        )
    }
    setting.bigChangeLines?.let {
        NumberStepper(
            title = "Large change: lines", value = it, name = AutomationNumbers.BIG_LINES, step = 50,
            explanation = "…or changes this many lines (either one is enough). Raise them to be reviewed less often and spend less quota.",
            onChange = onNumber,
        )
    }
    SettingsNote("Today: ${setting.dayAfterToday} automatic reviews")  // the translation is a pattern: `{}` is the number
}
