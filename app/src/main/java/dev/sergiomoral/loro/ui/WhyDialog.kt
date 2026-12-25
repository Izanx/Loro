package dev.sergiomoral.loro.ui

import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.runtime.Composable
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.saveable.rememberSaveable
import androidx.compose.runtime.setValue
import androidx.compose.runtime.staticCompositionLocalOf
import androidx.compose.ui.Modifier
import dev.sergiomoral.loro.ui.components.LoroAlertDialog
import dev.sergiomoral.loro.ui.components.LoroButtonStyle
import dev.sergiomoral.loro.ui.components.LoroTextButton
import dev.sergiomoral.loro.ui.components.LoroTextField
import dev.sergiomoral.loro.ui.i18n.Text

/** Whether to ask «Why?» when the owner discards changes or goes back (Settings › Automation › «Propose rules from my
 *  corrections»); read when the button is pressed. */
internal val LocalAskWhy = staticCompositionLocalOf<() -> Boolean> { { false } }

internal const val MAX_WHY = 300

/** «Why?» before discarding or going back: optional (empty is fine); the action happens whatever is written. */
@Composable
internal fun WhyDialog(title: String, ok: String, onDismiss: () -> Unit, onConfirm: (String) -> Unit) {
    var reason by rememberSaveable { mutableStateOf("") }
    LoroAlertDialog(
        onDismissRequest = onDismiss,
        title = { Text(title) },
        text = {
            LoroTextField(
                value = reason,
                onValueChange = { reason = it.take(MAX_WHY) },
                modifier = Modifier.fillMaxWidth(),
                placeholder = { Text("Why? (optional, helps Loro not repeat it)") },
                maxLines = 4,
            )
        },
        confirmButton = { LoroTextButton(style = LoroButtonStyle.Danger, onClick = { onConfirm(reason.trim()) }) { Text(ok) } },
        dismissButton = { LoroTextButton(onClick = onDismiss) { Text("Cancel") } },
    )
}
