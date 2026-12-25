package dev.sergiomoral.loro.ui

import androidx.compose.foundation.BorderStroke
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.rounded.Autorenew
import androidx.compose.material.icons.rounded.Block
import androidx.compose.material.icons.rounded.Cancel
import androidx.compose.material.icons.rounded.CheckCircle
import androidx.compose.material.icons.rounded.TaskAlt
import androidx.compose.material3.Icon
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.Surface
import androidx.compose.runtime.Composable
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.graphics.vector.ImageVector
import androidx.compose.ui.semantics.semantics
import androidx.compose.ui.semantics.testTag
import androidx.compose.ui.text.font.FontFamily
import androidx.compose.ui.unit.dp
import dev.sergiomoral.loro.data.ContractCheck
import dev.sergiomoral.loro.data.TaskContract
import dev.sergiomoral.loro.ui.i18n.tr
import dev.sergiomoral.loro.ui.theme.GeminiError
import dev.sergiomoral.loro.ui.theme.GeminiOutlineVariant
import dev.sergiomoral.loro.ui.theme.GeminiSuccess
import dev.sergiomoral.loro.ui.theme.GeminiSurfaceContainer
import dev.sergiomoral.loro.ui.theme.GeminiText
import dev.sergiomoral.loro.ui.theme.GeminiTextMuted
import dev.sergiomoral.loro.ui.theme.GeminiWarning

/** The command of a criterion, and its exit code when it failed: «test -f a.txt · código 1». */
internal fun contractCommandLine(check: ContractCheck): String =
    if (check.ok) check.command else "${check.command} · ${tr("code {}").replace("{}", check.code.toString())}"

@Composable
private fun statusLook(status: String): Pair<ImageVector, Color> = when (status) {
    "met" -> Icons.Rounded.TaskAlt to GeminiSuccess
    "failed" -> Icons.Rounded.Cancel to GeminiError
    "cancelled" -> Icons.Rounded.Block to GeminiTextMuted
    else -> Icons.Rounded.Autorenew to GeminiWarning
}

/** Under an answer (its texts come translated from the server, so the plain Text shows them as they are): the task contract after it, each criterion with what its command gave; nothing without a contract. */
@Composable
internal fun ContractCard(contract: TaskContract?) {
    if (contract == null || contract.results.isEmpty()) return
    val (icon, tone) = statusLook(contract.status)
    Surface(shape = RoundedCornerShape(12.dp), color = GeminiSurfaceContainer, border = BorderStroke(1.dp, GeminiOutlineVariant),
        modifier = Modifier.semantics { testTag = "task_contract" }) {
        Column(Modifier.padding(horizontal = 12.dp, vertical = 8.dp), verticalArrangement = Arrangement.spacedBy(6.dp)) {
            Row(verticalAlignment = Alignment.CenterVertically, horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                Icon(icon, contentDescription = null, tint = tone, modifier = Modifier.size(16.dp))
                androidx.compose.material3.Text(contract.heading, color = GeminiText, style = MaterialTheme.typography.labelLarge)
            }
            androidx.compose.material3.Text(contract.line, color = GeminiTextMuted, style = MaterialTheme.typography.bodySmall)
            contract.results.forEach { check ->
                Row(verticalAlignment = Alignment.Top, horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                    Icon(if (check.ok) Icons.Rounded.CheckCircle else Icons.Rounded.Cancel, contentDescription = null,
                        tint = if (check.ok) GeminiSuccess else GeminiError, modifier = Modifier.size(16.dp).padding(top = 1.dp))
                    Column {
                        androidx.compose.material3.Text(check.text, color = GeminiText, style = MaterialTheme.typography.bodySmall)
                        androidx.compose.material3.Text(contractCommandLine(check), color = GeminiTextMuted, fontFamily = FontFamily.Monospace,
                            style = MaterialTheme.typography.labelSmall)
                        if (check.output.isNotBlank()) {
                            androidx.compose.material3.Text(check.output.takeLast(OUTPUT_SHOWN), color = GeminiTextMuted, fontFamily = FontFamily.Monospace,
                                style = MaterialTheme.typography.labelSmall, maxLines = 8)
                        }
                    }
                }
            }
        }
    }
}

private const val OUTPUT_SHOWN = 400
