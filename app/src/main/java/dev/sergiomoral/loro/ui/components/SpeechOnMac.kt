package dev.sergiomoral.loro.ui.components

import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Row
import androidx.compose.material3.MaterialTheme
import androidx.compose.runtime.Composable
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.Stable
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.rememberCoroutineScope
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.unit.dp
import dev.sergiomoral.loro.data.SpeechModel
import dev.sergiomoral.loro.data.SpeechStatus
import dev.sergiomoral.loro.network.LoroApiClient
import dev.sergiomoral.loro.ui.i18n.Text
import dev.sergiomoral.loro.ui.theme.GeminiText
import dev.sergiomoral.loro.ui.theme.GeminiTextMuted
import dev.sergiomoral.loro.util.catchingNonCancellation
import kotlinx.coroutines.CoroutineScope
import kotlinx.coroutines.delay
import kotlinx.coroutines.launch

private const val POLL_MS = 2_000L

/** What the server has downloaded for speech, shared by the rows of the voice settings. */
@Stable
class SpeechModelsState(private val speech: LoroApiClient.Speech?, private val scope: CoroutineScope) {
    var status by mutableStateOf<SpeechStatus?>(null)
        private set
    var failed by mutableStateOf(false)
        private set

    /** The voices of the Mac, once its voice model is downloaded: (id, name). */
    var voices by mutableStateOf<List<Pair<String, String>>>(emptyList())
        private set

    val downloading get() = status?.models?.values?.any { it.downloading } == true

    suspend fun refresh() {
        val api = speech ?: return
        catchingNonCancellation { api.status() }.onSuccess { status = it; failed = false }.onFailure { failed = true }
        val installed = status?.models?.get("voice")?.installed == true
        if (!installed) voices = emptyList()
        else if (voices.isEmpty()) catchingNonCancellation { api.voices() }.onSuccess { voices = it }
    }

    fun change(id: String, download: Boolean) {
        val api = speech ?: return
        scope.launch {
            catchingNonCancellation { api.change(id, download) }.onSuccess { status = it; if (!download) voices = emptyList() }.onFailure { failed = true }
        }
    }
}

@Composable
fun rememberSpeechModels(speech: LoroApiClient.Speech?): SpeechModelsState {
    val scope = rememberCoroutineScope()
    val state = remember(speech) { SpeechModelsState(speech, scope) }
    LaunchedEffect(state, state.downloading) {
        do {
            state.refresh()
            delay(POLL_MS)
        } while (state.downloading)
    }
    return state
}

/** One downloadable model: what it is, whether it is on the Mac, and the button to get or remove it. */
@Composable
fun SpeechModelRow(id: String, name: String, models: SpeechModelsState) {
    val status = models.status
    when {
        models.failed && status == null -> Note("Connect to the server to see its speech models.")
        status == null -> Note("Loading…")
        !status.available -> Note("This installation cannot run speech models")
        else -> status.models[id]?.let { model -> ModelRow(name, model) { models.change(id, download = !model.installed) } }
    }
}

@Composable
private fun Note(text: String) {
    Text(text, style = MaterialTheme.typography.bodySmall, color = GeminiTextMuted)
}

@Composable
private fun ModelRow(name: String, model: SpeechModel, onChange: () -> Unit) {
    val megabytes = model.size / 1_000_000
    Row(verticalAlignment = Alignment.CenterVertically, horizontalArrangement = Arrangement.spacedBy(8.dp)) {
        Column(Modifier.weight(1f)) {
            Text(name, style = MaterialTheme.typography.bodyMedium, color = GeminiText)
            Note(
                when {
                    model.downloading -> "Downloading… ${(model.received * 100 / model.size.coerceAtLeast(1)).coerceAtMost(99)} %"
                    model.installed -> "Downloaded · $megabytes MB"
                    model.error.isNotBlank() -> "The download failed: ${model.error}"
                    else -> "$megabytes MB"
                }
            )
        }
        if (!model.downloading) {
            LoroTextButton(onClick = onChange, style = if (model.installed) LoroButtonStyle.Danger else LoroButtonStyle.Tonal) {
                Text(if (model.installed) "Remove" else "Download")
            }
        }
    }
}
