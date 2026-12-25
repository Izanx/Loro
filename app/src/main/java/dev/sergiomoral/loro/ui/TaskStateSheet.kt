package dev.sergiomoral.loro.ui

import androidx.compose.foundation.BorderStroke
import androidx.compose.foundation.clickable
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.heightIn
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.shape.CircleShape
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.rounded.History
import androidx.compose.material3.Icon
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.Surface
import androidx.compose.runtime.Composable
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.rememberCoroutineScope
import androidx.compose.runtime.saveable.rememberSaveable
import androidx.compose.runtime.setValue
import androidx.compose.runtime.staticCompositionLocalOf
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.semantics.Role
import androidx.compose.ui.unit.dp
import dev.sergiomoral.loro.data.ChatMessage
import dev.sergiomoral.loro.data.TaskState
import dev.sergiomoral.loro.ui.components.LoroBottomSheet
import dev.sergiomoral.loro.ui.components.LoroButtonStyle
import dev.sergiomoral.loro.ui.components.LoroTextButton
import dev.sergiomoral.loro.ui.i18n.Text
import dev.sergiomoral.loro.ui.theme.GeminiOutlineVariant
import dev.sergiomoral.loro.ui.theme.GeminiSurfaceContainer
import dev.sergiomoral.loro.ui.theme.GeminiText
import dev.sergiomoral.loro.ui.theme.GeminiTextMuted
import kotlinx.coroutines.launch

/** What the sheet reads and forgets; given by the activity (so the rows keep their signatures). */
internal val LocalTaskStateLoad = staticCompositionLocalOf<suspend () -> Result<TaskState?>> { { Result.success(null) } }
internal val LocalTaskStateForget = staticCompositionLocalOf<suspend () -> Result<Unit>> { { Result.success(Unit) } }

/** «Resumed from the saved state»: under the message of the owner whose turn began with it; a tap opens the read-only sheet. */
@Composable
internal fun TaskStateChip(msg: ChatMessage) {
    if (!msg.resumedState) return
    var open by rememberSaveable(msg.id) { mutableStateOf(false) }
    Box(Modifier.fillMaxWidth(), contentAlignment = Alignment.CenterEnd) {
        Surface(
            shape = CircleShape, color = GeminiSurfaceContainer, border = BorderStroke(1.dp, GeminiOutlineVariant),
            modifier = Modifier.heightIn(min = 32.dp).clickable(role = Role.Button) { open = true },
        ) {
            Row(Modifier.padding(horizontal = 12.dp, vertical = 6.dp), horizontalArrangement = Arrangement.spacedBy(6.dp), verticalAlignment = Alignment.CenterVertically) {
                Icon(Icons.Rounded.History, contentDescription = null, tint = GeminiTextMuted, modifier = Modifier.size(14.dp))
                Text("Resumed from the saved state", style = MaterialTheme.typography.labelMedium, color = GeminiTextMuted)
            }
        }
    }
    if (open) TaskStateSheet { open = false }
}

/** Goal, what is done, what failed and the next step, with «Forget this state». A 404 says it short and drops the chip. */
@Composable
private fun TaskStateSheet(onDismiss: () -> Unit) {
    val load = LocalTaskStateLoad.current
    val forget = LocalTaskStateForget.current
    val scope = rememberCoroutineScope()
    var loading by remember { mutableStateOf(true) }
    var state by remember { mutableStateOf<TaskState?>(null) }
    var failure by remember { mutableStateOf<String?>(null) }
    LaunchedEffect(Unit) {
        load().onSuccess { state = it }.onFailure { failure = it.localizedMessage.orEmpty().ifBlank { "Could not read the saved state." } }
        loading = false
        if (state == null && failure == null) forget()  // it is gone: no message keeps the chip
    }
    LoroBottomSheet(title = "Saved state of the task", icon = Icons.Rounded.History, onDismiss = onDismiss) {
        val shown = state
        when {
            loading -> Text("Loading…", color = GeminiTextMuted)
            failure != null -> Text(failure.orEmpty(), color = GeminiTextMuted)
            shown == null -> Text("There is no saved state any more.", color = GeminiTextMuted)
            else -> {
                taskStateSections(shown).forEach { (title, lines) ->
                    Column(verticalArrangement = Arrangement.spacedBy(4.dp)) {
                        Text(title, style = MaterialTheme.typography.labelLarge, color = GeminiTextMuted)
                        lines.forEach { Text("• $it", style = MaterialTheme.typography.bodyMedium, color = GeminiText) }
                    }
                }
                LoroTextButton(
                    onClick = { scope.launch { forget(); onDismiss() } }, style = LoroButtonStyle.Danger,
                ) { Text("Forget this state") }
            }
        }
    }
}
