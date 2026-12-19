package dev.sergiomoral.loro.ui.components

import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.material3.MaterialTheme
import androidx.compose.runtime.Composable
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.saveable.rememberSaveable
import androidx.compose.runtime.remember
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.unit.dp
import dev.sergiomoral.loro.ui.i18n.Text

/** Name of a folder for a new project, with Git started in it unless turned off. */
@Composable
fun NewProjectFolderDialog(
    onDismiss: () -> Unit,
    onCreate: (name: String, git: Boolean, failed: (String) -> Unit) -> Unit,
) {
    var name by rememberSaveable { mutableStateOf("") }
    var git by rememberSaveable { mutableStateOf(true) }
    var error by remember { mutableStateOf("") }
    var busy by remember { mutableStateOf(false) }
    LoroAlertDialog(
        onDismissRequest = onDismiss,
        title = { Text("New folder") },
        text = {
            Column(verticalArrangement = Arrangement.spacedBy(10.dp)) {
                LoroTextField(name, { name = it }, Modifier.fillMaxWidth(), singleLine = true,
                    placeholder = { Text("Name") })
                Row(Modifier.fillMaxWidth(), Arrangement.SpaceBetween, Alignment.CenterVertically) {
                    Text("Start Git in it")
                    LoroSwitch(git, { git = it }, label = "Start Git in it")
                }
                if (error.isNotBlank()) Text(error, color = MaterialTheme.colorScheme.error)
            }
        },
        confirmButton = {
            LoroTextButton(
                enabled = name.isNotBlank() && !busy,
                onClick = {
                    busy = true
                    onCreate(name.trim(), git) { error = it; busy = false }
                },
            ) { Text("Create") }
        },
        dismissButton = { LoroTextButton(onClick = onDismiss) { Text("Cancel") } },
    )
}
