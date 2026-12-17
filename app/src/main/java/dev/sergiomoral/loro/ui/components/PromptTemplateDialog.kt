package dev.sergiomoral.loro.ui.components

import androidx.compose.foundation.layout.Arrangement
import dev.sergiomoral.loro.ui.loroClipboard
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.verticalScroll
import androidx.compose.runtime.Composable
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateMapOf
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.rememberUpdatedState
import androidx.compose.runtime.setValue
import androidx.compose.ui.Modifier
import androidx.compose.ui.unit.dp
import dev.sergiomoral.loro.network.LoroApiClient
import dev.sergiomoral.loro.ui.i18n.Text
import dev.sergiomoral.loro.util.catchingNonCancellation

private val VARIABLE = Regex("""\{\{\s*([^{}\n]{1,40}?)\s*\}\}""")

internal fun templateVariables(content: String): List<String> =
    VARIABLE.findAll(content).map { it.groupValues[1] }.distinct().toList()

internal fun fillTemplate(content: String, values: Map<String, String>): String =
    VARIABLE.replace(content) { values[it.groupValues[1]].orEmpty() }

/** The variables Loro fills by itself, in either language. */
internal fun automaticVariable(name: String): String? = when (name.lowercase()) {
    "project", "proyecto" -> "project"
    "branch", "rama" -> "branch"
    "clipboard", "portapapeles" -> "clipboard"
    else -> null
}

/** Fills in the {{variables}} of a saved prompt; without any it passes straight through. */
@Composable
fun PromptTemplateDialog(
    content: String,
    workdir: String,
    workspace: LoroApiClient.Workspace,
    onDismiss: () -> Unit,
    onFilled: (String) -> Unit,
) {
    val clipboard = loroClipboard()
    val values = remember(content) { mutableStateMapOf<String, String>() }
    var asked by remember(content) { mutableStateOf<List<String>?>(null) }
    val filled by rememberUpdatedState(onFilled)

    LaunchedEffect(content) {
        val names = templateVariables(content)
        val unknown = names.filter { name ->
            val value = when (automaticVariable(name)) {
                "project" -> workdir.trimEnd('/').substringAfterLast('/')
                "clipboard" -> clipboard.getText()?.text.orEmpty()
                "branch" -> catchingNonCancellation { workspace.gitStatus().branch }.getOrDefault("")
                else -> ""
            }
            if (value.isNotEmpty()) values[name] = value
            value.isEmpty()
        }
        if (unknown.isEmpty()) filled(fillTemplate(content, values)) else asked = unknown
    }

    val names = asked ?: return
    LoroAlertDialog(
        onDismissRequest = onDismiss,
        title = { Text("Fill in the template") },
        text = {
            Column(Modifier.verticalScroll(rememberScrollState()), verticalArrangement = Arrangement.spacedBy(8.dp)) {
                names.forEach { name ->
                    LoroTextField(values[name].orEmpty(), { values[name] = it }, Modifier.fillMaxWidth(),
                        label = { androidx.compose.material3.Text(name) })
                }
            }
        },
        dismissButton = { LoroTextButton(onClick = onDismiss) { Text("Cancel") } },
        confirmButton = {
            LoroTextButton(style = LoroButtonStyle.Primary, onClick = { onFilled(fillTemplate(content, values)) }) {
                Text("Use")
            }
        },
    )
}
