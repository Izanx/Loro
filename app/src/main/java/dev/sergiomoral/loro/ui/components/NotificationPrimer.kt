package dev.sergiomoral.loro.ui.components

import androidx.compose.foundation.BorderStroke
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.Surface
import androidx.compose.runtime.Composable
import androidx.compose.ui.Modifier
import androidx.compose.ui.unit.dp
import dev.sergiomoral.loro.ui.i18n.Text
import dev.sergiomoral.loro.ui.theme.GeminiOutlineVariant
import dev.sergiomoral.loro.ui.theme.GeminiSurfaceLow
import dev.sergiomoral.loro.ui.theme.GeminiText
import dev.sergiomoral.loro.ui.theme.GeminiTextMuted

/** UX-18: before the system asks for permission to notify, say what the notices are and show one. */
@Composable
internal fun NotificationPrimer(onAllow: () -> Unit, onLater: () -> Unit) {
    LoroAlertDialog(
        onDismissRequest = onLater,
        title = { Text("Notices from Loro") },
        text = {
            Column(verticalArrangement = Arrangement.spacedBy(12.dp)) {
                Text("Loro tells you when an agent finishes, needs your approval or asks something, so you do not have to watch the screen. This is how a notice looks:")
                Surface(
                    shape = RoundedCornerShape(16.dp),
                    color = GeminiSurfaceLow,
                    border = BorderStroke(1.dp, GeminiOutlineVariant),
                    modifier = Modifier.fillMaxWidth(),
                ) {
                    Column(Modifier.padding(12.dp), verticalArrangement = Arrangement.spacedBy(2.dp)) {
                        Text("Loro finished · 2m 5s", style = MaterialTheme.typography.labelLarge, color = GeminiText)
                        Text("Tests pass. Tap to open the conversation.", style = MaterialTheme.typography.bodySmall, color = GeminiTextMuted)
                    }
                }
                Text("You can change this later in Settings, Alerts.", style = MaterialTheme.typography.bodySmall, color = GeminiTextMuted)
            }
        },
        confirmButton = { LoroTextButton(onClick = onAllow) { Text("Allow notices") } },
        dismissButton = { LoroTextButton(onClick = onLater) { Text("Not now") } },
    )
}
