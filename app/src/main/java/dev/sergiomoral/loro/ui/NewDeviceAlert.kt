package dev.sergiomoral.loro.ui

import androidx.compose.foundation.BorderStroke
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.heightIn
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.statusBarsPadding
import androidx.compose.material3.Button
import androidx.compose.material3.ButtonDefaults
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.OutlinedButton
import androidx.compose.material3.Surface
import androidx.compose.runtime.Composable
import androidx.compose.ui.Modifier
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.semantics.LiveRegionMode
import androidx.compose.ui.semantics.liveRegion
import androidx.compose.ui.semantics.semantics
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.unit.dp
import dev.sergiomoral.loro.data.NewDeviceInfo
import dev.sergiomoral.loro.ui.i18n.Text
import dev.sergiomoral.loro.ui.i18n.tr
import dev.sergiomoral.loro.ui.theme.WarningBannerInk
import dev.sergiomoral.loro.ui.theme.GeminiWarning

private val AlertInk get() = WarningBannerInk

/**
 * Loud banner for a device that was just paired and nobody confirmed: it stays until the owner says «It is mine» or
 * revokes it, so a code that leaked cannot be used unnoticed.
 */
@Composable
internal fun NewDeviceAlert(device: NewDeviceInfo, more: Int, onMine: () -> Unit, onRevoke: () -> Unit, modifier: Modifier = Modifier) {
    val level = if (device.scope == "readonly") tr("read-only access") else tr("full access")
    Surface(
        color = GeminiWarning,
        contentColor = AlertInk,
        shadowElevation = 12.dp,
        border = BorderStroke(2.dp, AlertInk),
        modifier = modifier.fillMaxWidth().semantics { liveRegion = LiveRegionMode.Assertive },
    ) {
        Column(Modifier.statusBarsPadding().padding(horizontal = 16.dp, vertical = 12.dp), verticalArrangement = Arrangement.spacedBy(8.dp)) {
            Text(
                tr("A new device was paired:") + " «${device.name}» ($level).",
                style = MaterialTheme.typography.titleSmall,
                fontWeight = FontWeight.Bold,
            )
            val tail = if (more > 0) " · " + tr("$more more waiting") else ""
            Text(tr("If it was not you, revoke it now.") + tail, style = MaterialTheme.typography.bodySmall)
            Row(horizontalArrangement = Arrangement.spacedBy(10.dp)) {
                OutlinedButton(
                    onClick = onMine,
                    border = BorderStroke(2.dp, AlertInk),
                    colors = ButtonDefaults.outlinedButtonColors(containerColor = Color.White, contentColor = AlertInk),
                    modifier = Modifier.heightIn(min = 48.dp),
                ) { Text(tr("It is mine"), fontWeight = FontWeight.Bold) }
                Button(
                    onClick = onRevoke,
                    colors = ButtonDefaults.buttonColors(containerColor = AlertInk, contentColor = Color.White),
                    modifier = Modifier.heightIn(min = 48.dp),
                ) { Text(tr("Revoke"), fontWeight = FontWeight.Bold) }
            }
        }
    }
}
