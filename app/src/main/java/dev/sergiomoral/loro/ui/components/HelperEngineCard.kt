package dev.sergiomoral.loro.ui.components

import androidx.compose.ui.unit.dp
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.text.KeyboardActions
import androidx.compose.foundation.text.KeyboardOptions
import androidx.compose.material3.MaterialTheme
import androidx.compose.runtime.Composable
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.saveable.rememberSaveable
import androidx.compose.runtime.setValue
import androidx.compose.ui.Modifier
import androidx.compose.ui.text.input.ImeAction
import dev.sergiomoral.loro.data.AutomationSetting
import dev.sergiomoral.loro.ui.i18n.Text
import dev.sergiomoral.loro.ui.i18n.tr
import dev.sergiomoral.loro.ui.theme.GeminiText

/** «No engine» and the installed engines; one chosen before and not installed now stays, marked, so it is not lost. */
internal fun helperEngineChoices(setting: AutomationSetting): List<Pair<String, String>> = buildList {
    add("" to tr("No engine"))
    addAll(setting.dayAfterEngines)
    val chosen = setting.helperEngine.orEmpty()
    if (chosen.isNotEmpty() && setting.dayAfterEngines.none { it.first == chosen }) add(chosen to "$chosen · ${tr("not installed")}")
}

/** The helper engine: who writes Loro's small texts. A server without it shows nothing; the model only once an engine is chosen. */
@Composable
internal fun HelperEngineCard(setting: AutomationSetting, onEngine: (String) -> Unit, onModel: (String) -> Unit) {
    val chosen = setting.helperEngine ?: return
    SettingsCard {
        Text("Helper engine", style = MaterialTheme.typography.titleMedium, color = GeminiText)
        SettingsNote(
            "Who writes Loro’s small texts: commit messages, conversation summaries and names, and rules from your corrections. With no engine, each one uses the conversation’s engine. It never reviews work.",
        )
        Text("Engine", style = MaterialTheme.typography.titleSmall, color = GeminiText)
        LoroSegmented(helperEngineChoices(setting), chosen, onEngine)
        if (chosen.isNotEmpty()) {
            var model by rememberSaveable(setting.helperModel) { mutableStateOf(setting.helperModel) }
            Text("Model", style = MaterialTheme.typography.titleSmall, color = GeminiText)
            LoroTextField(
                value = model,
                onValueChange = { model = it.take(120).replace("\n", "") },
                modifier = Modifier.fillMaxWidth(),
                placeholder = { Text("Cheapest") },
                singleLine = true,
                keyboardOptions = KeyboardOptions(imeAction = ImeAction.Done),
                keyboardActions = KeyboardActions(onDone = { if (model.trim() != setting.helperModel) onModel(model.trim()) }),
                trailingIcon = if (model.trim() != setting.helperModel) {
                    { LoroTextButton(onClick = { onModel(model.trim()) }, modifier = Modifier.padding(end = 6.dp)) { Text("Save") } }
                } else null,
            )
        }
    }
}
