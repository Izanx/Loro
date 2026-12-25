package dev.sergiomoral.loro.ui

import androidx.compose.material.icons.rounded.Refresh
import androidx.compose.material.icons.Icons
import androidx.compose.foundation.BorderStroke
import androidx.compose.ui.semantics.Role
import androidx.compose.foundation.clickable
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.shape.CircleShape
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.material.icons.rounded.Description
import androidx.compose.material3.Icon
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.SnackbarData
import androidx.compose.material3.Surface
import androidx.compose.runtime.Composable
import androidx.compose.runtime.remember
import androidx.compose.runtime.staticCompositionLocalOf
import androidx.compose.ui.platform.ClipboardManager
import androidx.compose.ui.platform.LocalClipboardManager
import androidx.compose.ui.text.AnnotatedString
import dev.sergiomoral.loro.ui.i18n.tr
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.clip
import androidx.compose.ui.semantics.contentDescription
import androidx.compose.ui.unit.dp
import dev.sergiomoral.loro.ui.i18n.Text
import dev.sergiomoral.loro.ui.theme.GeminiBlue
import dev.sergiomoral.loro.ui.theme.GeminiOutlineVariant
import dev.sergiomoral.loro.ui.theme.GeminiSurfaceContainer
import dev.sergiomoral.loro.ui.theme.GeminiText
import dev.sergiomoral.loro.ui.theme.LoroBrandIcon

/** The app's own snackbar: rounded card with the parrot and an optional action. */
@Composable
internal fun LoroSnackbar(data: SnackbarData) {
    Surface(
        shape = RoundedCornerShape(16.dp),
        color = GeminiSurfaceContainer,
        border = BorderStroke(1.dp, GeminiOutlineVariant),
        shadowElevation = 6.dp,
        modifier = Modifier
            .padding(horizontal = 16.dp, vertical = 10.dp)
            .fillMaxWidth()
    ) {
        Row(
            modifier = Modifier.padding(horizontal = 14.dp, vertical = 12.dp),
            verticalAlignment = Alignment.CenterVertically,
            horizontalArrangement = Arrangement.spacedBy(10.dp)
        ) {
            Icon(
                imageVector = LoroBrandIcon,
                contentDescription = null,
                tint = GeminiBlue,
                modifier = Modifier.size(18.dp)
            )
            Text(
                text = data.visuals.message,
                style = MaterialTheme.typography.bodyMedium,
                color = GeminiText,
                modifier = Modifier.weight(1f)
            )
            data.visuals.actionLabel?.let { action ->
                Row(
                    verticalAlignment = Alignment.CenterVertically,
                    horizontalArrangement = Arrangement.spacedBy(6.dp),
                    modifier = Modifier
                        .clip(CircleShape)
                        .clickable(role = Role.Button) { data.performAction() }
                        .padding(horizontal = 8.dp, vertical = 4.dp),
                ) {
                    // The only notice with an action is the lost connection («Retry»).
                    Icon(Icons.Rounded.Refresh, contentDescription = null, tint = GeminiBlue, modifier = Modifier.size(18.dp))
                    Text(text = action, style = MaterialTheme.typography.labelLarge, color = GeminiBlue)
                }
            }
        }
    }
}

/** Shows the app's own notice (the card with the parrot) from anywhere in the screen; set by the main screen. */
internal val LocalLoroNotice = staticCompositionLocalOf<(String) -> Unit> { {} }

/** The clipboard of the screen: copying says «Copied» with the app's own notice instead of leaving it to the system. */
@Composable
internal fun loroClipboard(): ClipboardManager {
    val base = LocalClipboardManager.current
    val notice = LocalLoroNotice.current
    return remember(base, notice) {
        object : ClipboardManager by base {
            override fun setText(annotatedString: AnnotatedString) {
                base.setText(annotatedString)
                notice(tr("Copied"))
            }
        }
    }
}
