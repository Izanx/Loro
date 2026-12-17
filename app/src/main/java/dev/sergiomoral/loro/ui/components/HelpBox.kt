package dev.sergiomoral.loro.ui.components

import androidx.compose.foundation.layout.Arrangement
import dev.sergiomoral.loro.ui.loroClipboard
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.foundation.text.selection.SelectionContainer
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.Surface
import dev.sergiomoral.loro.ui.i18n.Text
import androidx.compose.runtime.Composable
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.setValue
import androidx.compose.ui.Modifier
import androidx.compose.ui.text.AnnotatedString
import androidx.compose.ui.unit.dp
import dev.sergiomoral.loro.data.HelpStep
import dev.sergiomoral.loro.ui.theme.GeminiSurfaceHigh
import dev.sergiomoral.loro.ui.theme.GeminiText
import dev.sergiomoral.loro.ui.theme.GeminiTextMuted
import dev.sergiomoral.loro.ui.theme.LoroMono

/** Collapsible step-by-step help; commands can be copied to run them on the server computer. */
@Composable
fun HelpBox(title: String, steps: List<HelpStep>, startOpen: Boolean = false) {
    if (steps.isEmpty()) return
    var open by remember(steps) { mutableStateOf(startOpen) }
    val clipboard = loroClipboard()
    Column(verticalArrangement = Arrangement.spacedBy(6.dp)) {
        LoroTextButton(onClick = { open = !open }) { Text(if (open) "Hide help" else title) }
        if (!open) return@Column
        steps.filter { it.text.isNotBlank() || it.command.isNotBlank() }.forEach { step ->
            if (step.text.isNotBlank()) {
                Text(step.text, style = MaterialTheme.typography.bodySmall, color = GeminiTextMuted)
            }
            if (step.command.isNotBlank()) {
                Surface(shape = RoundedCornerShape(10.dp), color = GeminiSurfaceHigh) {
                    Column(Modifier.fillMaxWidth().padding(horizontal = 10.dp, vertical = 8.dp)) {
                        SelectionContainer {
                            Text(step.command, style = MaterialTheme.typography.bodySmall, fontFamily = LoroMono, color = GeminiText)
                        }
                        LoroTextButton(onClick = { clipboard.setText(AnnotatedString(step.command)) }) { Text("Copy") }
                    }
                }
            }
        }
    }
}
