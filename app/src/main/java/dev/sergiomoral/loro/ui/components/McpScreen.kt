package dev.sergiomoral.loro.ui.components

import androidx.compose.foundation.BorderStroke
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.imePadding
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.foundation.text.KeyboardOptions
import androidx.compose.foundation.verticalScroll
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.Surface
import dev.sergiomoral.loro.ui.i18n.Text
import androidx.compose.runtime.Composable
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateMapOf
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.text.input.KeyboardType
import androidx.compose.ui.unit.dp
import dev.sergiomoral.loro.data.HelpStep
import dev.sergiomoral.loro.data.McpConfig
import dev.sergiomoral.loro.ui.theme.GeminiBlue
import dev.sergiomoral.loro.ui.theme.GeminiOutlineVariant
import dev.sergiomoral.loro.ui.theme.GeminiSurfaceContainer
import dev.sergiomoral.loro.ui.theme.GeminiText
import dev.sergiomoral.loro.ui.theme.GeminiTextMuted
import dev.sergiomoral.loro.ui.theme.LoroMono

private val ACTION_LABELS = mapOf("lint" to "Lint (check code)", "test" to "Tests", "build" to "Build", "deploy" to "Deploy")

private val MCP_HELP = listOf(
    HelpStep("Write what you would type in a terminal inside the project folder. Examples:"),
    HelpStep("Python", "ruff check ."),
    HelpStep("Node", "npm run lint"),
    HelpStep("Android", "./gradlew --console=plain -q testDebugUnitTest"),
    HelpStep("If you see “command not found”, the program is not in the server PATH: use its full path (on Windows, find it with “where”).", "which ruff"),
    HelpStep("If the action takes longer than the limit, raise it."),
)

/** "MCP tools": tools offered to the agents and the project's lint/test/build/deploy commands. */
@Composable
fun McpScreen(
    data: McpConfig?,
    message: String?,
    onSave: (disabledTools: List<String>, timeout: Int, changedActions: Map<String, String>) -> Unit,
) {
    // Lives inside the Ajustes page (its top bar gives the title and the back arrow), not as a layer of its own.
    Column(Modifier.fillMaxSize().imePadding()) {
        message?.let { Text(it, style = MaterialTheme.typography.bodySmall, color = GeminiBlue) }
        if (data == null) {
            if (message == null) Text("Loading…", style = MaterialTheme.typography.bodyMedium, color = GeminiTextMuted)
        } else {
            McpForm(data, onSave, Modifier.weight(1f))
        }
    }
}

@Composable
private fun McpForm(
    data: McpConfig,
    onSave: (List<String>, Int, Map<String, String>) -> Unit,
    modifier: Modifier,
) {
    // Keyed on the loaded data: after saving, the fields show what the server stored.
    val commands = remember(data) { mutableStateMapOf<String, String>().apply { data.project.actions.forEach { put(it.action, it.command) } } }
    val enabled = remember(data) { mutableStateMapOf<String, Boolean>().apply { data.tools.forEach { put(it.name, it.enabled) } } }
    var timeout by remember(data) { mutableStateOf(data.actionTimeout.toString()) }

    Column(modifier.verticalScroll(rememberScrollState()), verticalArrangement = Arrangement.spacedBy(10.dp)) {
        McpCard {
            Text("Project actions", style = MaterialTheme.typography.titleSmall, color = GeminiText)
            Text(data.project.root, style = MaterialTheme.typography.bodySmall, fontFamily = LoroMono, color = GeminiTextMuted)
            Text("Saved in .loro.json. Terminal commands the agent can run; not used in Plan mode. Empty = autodetect.",
                style = MaterialTheme.typography.bodySmall, color = GeminiTextMuted)
            HelpBox("How to fill it in and what to do if it fails", MCP_HELP)
            data.project.actions.forEach { action ->
                LoroTextField(
                    value = commands[action.action].orEmpty(),
                    onValueChange = { commands[action.action] = it },
                    label = { Text(ACTION_LABELS[action.action] ?: action.action) },
                    placeholder = { Text(if (action.effective.isNotBlank()) "Autodetectado: ${action.effective}" else "Not set") },
                    singleLine = true,
                    modifier = Modifier.fillMaxWidth(),
                )
            }
            LoroTextField(
                value = timeout,
                onValueChange = { timeout = it.filter(Char::isDigit).take(3) },
                label = { Text("Time limit per action (30–900 s)") },
                keyboardOptions = KeyboardOptions(keyboardType = KeyboardType.Number),
                singleLine = true,
                modifier = Modifier.fillMaxWidth(),
            )
        }
        McpCard {
            Text("Available tools", style = MaterialTheme.typography.titleSmall, color = GeminiText)
            data.tools.forEach { tool ->
                Row(verticalAlignment = Alignment.CenterVertically) {
                    androidx.compose.material3.Text(tool.title, Modifier.weight(1f), style = MaterialTheme.typography.bodyMedium, color = GeminiText)
                    LoroSwitch(checked = enabled[tool.name] ?: true, onCheckedChange = { enabled[tool.name] = it }, label = tool.title)
                }
            }
        }
        LoroTextButton(
            style = LoroButtonStyle.Primary,
            modifier = Modifier.fillMaxWidth(),
            onClick = {
                val changed = data.project.actions
                    .filter { commands[it.action].orEmpty().trim() != it.command }
                    .associate { it.action to commands[it.action].orEmpty().trim() }
                onSave(enabled.filterValues { !it }.keys.toList(), timeout.toIntOrNull() ?: data.actionTimeout, changed)
            },
        ) { Text("Save") }
    }
}

@Composable
private fun McpCard(content: @Composable () -> Unit) {
    Surface(shape = RoundedCornerShape(16.dp), color = GeminiSurfaceContainer, border = BorderStroke(1.dp, GeminiOutlineVariant)) {
        Column(Modifier.fillMaxWidth().padding(14.dp), verticalArrangement = Arrangement.spacedBy(8.dp)) { content() }
    }
}
