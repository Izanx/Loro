package dev.sergiomoral.loro.ui.components

import android.os.Build
import dev.sergiomoral.loro.ui.loroClipboard
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.rounded.WifiOff
import androidx.compose.material3.MaterialTheme
import androidx.compose.runtime.Composable
import androidx.compose.ui.Modifier
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.text.AnnotatedString
import dev.sergiomoral.loro.ui.i18n.Text
import dev.sergiomoral.loro.ui.i18n.tr
import dev.sergiomoral.loro.ui.theme.GeminiText
import dev.sergiomoral.loro.ui.theme.GeminiTextMuted

private val CHECKS = listOf(
    "1. The computer is on, awake, and Loro shows its icon in the menu bar.",
    "2. Phone and computer are on the same network, or Tailscale is connected on both.",
    "3. The address in Settings is the one Loro shows, with port 8765 unless you changed it.",
)

/** What to check when the server cannot be reached, and a summary to paste when asking for help (UI-05). */
@Composable
fun NotConnectingSheet(error: String, onOpenSettings: () -> Unit, onDismiss: () -> Unit) {
    val clipboard = loroClipboard()
    val context = LocalContext.current
    val version = runCatching { context.packageManager.getPackageInfo(context.packageName, 0).versionName }.getOrNull().orEmpty()
    LoroBottomSheet(title = "Not connecting?", icon = Icons.Rounded.WifiOff, subtitle = "Check these three things", onDismiss = onDismiss) {
        CHECKS.forEach { Text(it, style = MaterialTheme.typography.bodyMedium, color = GeminiText) }
        Text(error, style = MaterialTheme.typography.bodySmall, color = GeminiTextMuted)
        LoroTextButton(onClick = onOpenSettings, style = LoroButtonStyle.Primary, modifier = Modifier.fillMaxWidth()) {
            Text("Connection settings")
        }
        LoroTextButton(
            onClick = {
                // No address and no key: only what helps to understand the failure.
                clipboard.setText(AnnotatedString(
                    "${tr("Connection summary")}\nLoro $version · Android ${Build.VERSION.RELEASE}\n$error"
                ))
            },
            modifier = Modifier.fillMaxWidth(),
        ) { Text("Copy summary") }
    }
}
