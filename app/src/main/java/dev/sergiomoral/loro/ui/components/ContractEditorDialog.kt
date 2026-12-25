package dev.sergiomoral.loro.ui.components

import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.heightIn
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.verticalScroll
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.rounded.Close
import androidx.compose.material3.Icon
import androidx.compose.material3.MaterialTheme
import androidx.compose.runtime.Composable
import androidx.compose.runtime.mutableStateListOf
import androidx.compose.runtime.remember
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.semantics.semantics
import androidx.compose.ui.semantics.testTag
import androidx.compose.ui.text.font.FontFamily
import androidx.compose.ui.unit.dp
import dev.sergiomoral.loro.data.ContractCriterion
import dev.sergiomoral.loro.ui.CONTRACT_MAX_CRITERIA
import dev.sergiomoral.loro.ui.ContractEditor
import dev.sergiomoral.loro.ui.i18n.Text
import dev.sergiomoral.loro.ui.i18n.tr
import dev.sergiomoral.loro.ui.theme.GeminiError
import dev.sergiomoral.loro.ui.theme.GeminiTextMuted

/** The task contract before it starts: what has to be true and the command that proves it, editable; nothing runs yet. */
@Composable
internal fun ContractEditorDialog(editor: ContractEditor, onDismiss: () -> Unit, onStart: (List<ContractCriterion>) -> Unit) {
    val rows = remember { mutableStateListOf<ContractCriterion>().apply { addAll(editor.criteria) } }
    LoroAlertDialog(
        onDismissRequest = onDismiss,
        modifier = Modifier.semantics { testTag = "contract_editor" },
        title = { Text("Task contract") },
        text = {
            Column(Modifier.heightIn(max = 520.dp).verticalScroll(rememberScrollState()), verticalArrangement = Arrangement.spacedBy(8.dp)) {
                androidx.compose.material3.Text("«${editor.request.take(240)}»", color = GeminiTextMuted, style = MaterialTheme.typography.bodySmall)
                SettingsNote(
                    if (editor.source == "model") {
                        "Proposed by the engine of this conversation. Change whatever you need: you approve what has to be true, not how."
                    } else {
                        "No engine proposed criteria: these are the project’s own checks. Add the ones this task needs."
                    },
                )
                rows.forEachIndexed { index, row -> CriterionRow(row, { rows[index] = it }, { rows.removeAt(index) }) }
                if (rows.size < CONTRACT_MAX_CRITERIA) {
                    LoroTextButton(onClick = { rows.add(ContractCriterion()) }) { Text("Add criterion") }
                }
                SettingsNote("After each answer Loro runs these commands in the project (or its copy). If one fails it asks for a fix, up to 3 rounds. Approving them lets Loro run them.")
                editor.error?.let { androidx.compose.material3.Text(it, color = GeminiError, style = MaterialTheme.typography.bodySmall) }
            }
        },
        confirmButton = {
            LoroTextButton(enabled = !editor.loading, onClick = { onStart(rows.toList()) }) { Text("Start with this contract") }
        },
        dismissButton = { LoroTextButton(onClick = onDismiss) { Text("Cancel") } },
    )
}

@Composable
private fun CriterionRow(row: ContractCriterion, onChange: (ContractCriterion) -> Unit, onRemove: () -> Unit) {
    Column(verticalArrangement = Arrangement.spacedBy(4.dp)) {
        Row(verticalAlignment = Alignment.CenterVertically) {
            LoroTextField(
                value = row.text, onValueChange = { onChange(row.copy(text = it.take(200).replace("\n", " "))) },
                modifier = Modifier.weight(1f), singleLine = true, placeholder = { Text("What has to be true") },
            )
            NamedIconButton(name = tr("Remove criterion"), onClick = onRemove) {
                Icon(Icons.Rounded.Close, contentDescription = tr("Remove criterion"), tint = GeminiTextMuted)
            }
        }
        LoroTextField(
            value = row.command, onValueChange = { onChange(row.copy(command = it.take(500).replace("\n", " "))) },
            modifier = Modifier.fillMaxWidth(), singleLine = true, placeholder = { Text("Command that proves it (exits 0)") },
            textStyle = MaterialTheme.typography.bodyMedium.copy(fontFamily = FontFamily.Monospace),
        )
    }
}
