package dev.sergiomoral.loro.ui.components

import androidx.compose.foundation.BorderStroke
import androidx.compose.ui.semantics.Role
import androidx.compose.foundation.clickable
import androidx.compose.foundation.horizontalScroll
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.ExperimentalLayoutApi
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.shape.CircleShape
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.material3.HorizontalDivider
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.Surface
import androidx.compose.runtime.Composable
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableFloatStateOf
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.clip
import androidx.compose.ui.unit.dp
import dev.sergiomoral.loro.data.AppSettings
import dev.sergiomoral.loro.data.ClientPreferences
import dev.sergiomoral.loro.data.MAX_SEND_COUNTDOWN_SECONDS
import dev.sergiomoral.loro.data.SpeechDetail
import dev.sergiomoral.loro.network.LoroApiClient
import dev.sergiomoral.loro.voice.LocalVoiceOption
import dev.sergiomoral.loro.ui.i18n.Text
import dev.sergiomoral.loro.ui.theme.GeminiBlue
import dev.sergiomoral.loro.ui.theme.GeminiOnPrimaryContainer
import dev.sergiomoral.loro.ui.theme.GeminiOutlineVariant
import dev.sergiomoral.loro.ui.theme.GeminiPrimaryContainer
import dev.sergiomoral.loro.ui.theme.GeminiSurfaceContainer
import dev.sergiomoral.loro.ui.theme.GeminiSurfaceLow
import dev.sergiomoral.loro.ui.theme.GeminiText
import dev.sergiomoral.loro.ui.theme.GeminiTextMuted
import dev.sergiomoral.loro.ui.theme.GeminiViolet
import dev.sergiomoral.loro.ui.theme.GeminiWarning
import dev.sergiomoral.loro.ui.theme.LoroMono
import java.util.Locale

/** Where the reading voice comes from. */
private enum class VoiceSource { Phone, Mac, Online }

private const val MAC_VOICE_PREFIX = "local"
private const val DEFAULT_MAC_VOICE = "local:ef_dora"
private const val DEFAULT_ONLINE_VOICE = "es-ES-AlvaroNeural"

private val ONLINE_VOICES = listOf(
    "es-ES-AlvaroNeural" to "Álvaro (ES)", "es-ES-ElviraNeural" to "Elvira (ES)",
    "es-ES-XimenaNeural" to "Ximena (ES)", "es-MX-DaliaNeural" to "Dalia (MX)",
)

private fun AppSettings.voiceSource() = when {
    !useNeuralVoice -> VoiceSource.Phone
    neuralVoiceId.startsWith(MAC_VOICE_PREFIX) -> VoiceSource.Mac
    else -> VoiceSource.Online
}

/**
 * Voice tab, in the order a person thinks of it: how Loro hears you, how it speaks to you,
 * Live mode and the words the microphone gets wrong.
 */
@OptIn(ExperimentalLayoutApi::class)
@Composable
internal fun VoiceSettingsPage(
    settings: AppSettings,
    activeProject: String,
    speech: LoroApiClient.Speech?,
    localVoices: List<LocalVoiceOption>,
    onTestVoice: (useNeural: Boolean, neuralId: String, localName: String, rate: Float, pitch: Float) -> Unit,
    change: ((AppSettings) -> AppSettings) -> Unit,
) {
    val client = settings.client
    val update: ((ClientPreferences) -> ClientPreferences) -> Unit = { edit -> change { it.copy(client = edit(it.client)) } }
    val models = rememberSpeechModels(speech)
    HearingCard(settings, models, change, update)
    SpeakingCard(settings, models, localVoices, onTestVoice, change, update)
    LiveCard(settings, change, update)
    WordsCard(client, activeProject, update)
    LoroTextButton(onClick = {
        change {
            val defaults = AppSettings()
            it.copy(
                useNeuralVoice = defaults.useNeuralVoice, neuralVoiceId = defaults.neuralVoiceId,
                localVoiceName = defaults.localVoiceName, ttsRate = defaults.ttsRate,
                ttsPitch = defaults.ttsPitch, autoReadTts = defaults.autoReadTts,
                autoSpeakOnVoice = defaults.autoSpeakOnVoice, handsFreeLive = defaults.handsFreeLive,
                keepScreenOnLive = defaults.keepScreenOnLive, speechSilenceSeconds = defaults.speechSilenceSeconds,
                client = it.client.copy(
                    voiceInterruptions = true, autoSendDictation = false, macDictation = false,
                    speechDetail = SpeechDetail.All, sendCountdownSeconds = 2
                )
            )
        }
    }) { Text("Reset voice and dictation") }
}

@Composable
private fun VoiceCard(title: String, subtitle: String, content: @Composable () -> Unit) {
    Surface(
        modifier = Modifier.fillMaxWidth(),
        shape = RoundedCornerShape(24.dp),
        color = GeminiSurfaceLow,
        border = BorderStroke(1.dp, GeminiOutlineVariant)
    ) {
        Column(Modifier.padding(16.dp), verticalArrangement = Arrangement.spacedBy(12.dp)) {
            Column {
                Text(title, style = MaterialTheme.typography.titleMedium, color = GeminiText)
                Text(subtitle, style = MaterialTheme.typography.bodySmall, color = GeminiTextMuted)
            }
            content()
        }
    }
}

/** What the way of hearing or speaking in use is like (only that one: the pill above already names the others). */
@Composable
private fun Compare(options: List<Triple<String, String, Boolean>>) {
    options.firstOrNull { it.third }?.let { (_, text, _) ->
        Text(text, style = MaterialTheme.typography.bodySmall, color = GeminiTextMuted)
    }
}

@Composable
private fun Hint(text: String) {
    Text(text, style = MaterialTheme.typography.bodySmall, color = GeminiTextMuted)
}

@Composable
private fun HearingCard(
    settings: AppSettings,
    models: SpeechModelsState,
    change: ((AppSettings) -> AppSettings) -> Unit,
    update: ((ClientPreferences) -> ClientPreferences) -> Unit,
) {
    val client = settings.client
    var silence by remember(settings.speechSilenceSeconds) { mutableFloatStateOf(settings.speechSilenceSeconds) }
    VoiceCard("How I hear you", "What turns your voice into text.") {
        LoroSegmented(
            listOf(false to "Phone (Google)", true to "Mac (Whisper)"),
            client.macDictation,
            { on -> update { it.copy(macDictation = on) } }
        )
        Compare(
            listOf(
                Triple("Phone (Google)", "Instant: the words appear as you speak, on the device. It is less accurate: it often gets names, technical words and accents wrong, and it uses Google's service.", !client.macDictation),
                Triple("Mac (Whisper)", "A little slower: the text appears a second or two after you finish speaking. Much more accurate with names, technical words and accents. It runs on your Mac and the audio never leaves your network.", client.macDictation),
            )
        )
        SpeechModelRow("dictation", "Dictation with Whisper", models)
        HorizontalDivider(color = GeminiOutlineVariant)
        SliderRow("Pause before closing the microphone", String.format(Locale.US, "%.1f s", silence), GeminiBlue) {
            LoroSlider(
                value = silence,
                onValueChange = { silence = kotlin.math.round(it * 2f) / 2f },
                onValueChangeFinished = { val value = silence.coerceIn(1.0f, 8.0f); change { it.copy(speechSilenceSeconds = value) } },
                valueRange = 1.0f..8.0f,
                accentColor = GeminiBlue,
                label = { String.format(Locale.US, "%.1f s", it) }
            )
        }
        SwitchRow("Send when dictation ends", "Sends the text when you finish dictating", client.autoSendDictation) { value ->
            update { it.copy(autoSendDictation = value) }
        }
        Text("Wait before sending in Live", style = MaterialTheme.typography.titleSmall, color = GeminiText)
        LoroSegmented(
            (0..MAX_SEND_COUNTDOWN_SECONDS).map { it to if (it == 0) "No wait" else "$it s" },
            client.sendCountdownSeconds,
            { v -> update { it.copy(sendCountdownSeconds = v) } }
        )
        Hint("Time to cancel or correct what was heard before it is sent.")
    }
}

@Composable
private fun SpeakingCard(
    settings: AppSettings,
    models: SpeechModelsState,
    localVoices: List<LocalVoiceOption>,
    onTestVoice: (Boolean, String, String, Float, Float) -> Unit,
    change: ((AppSettings) -> AppSettings) -> Unit,
    update: ((ClientPreferences) -> ClientPreferences) -> Unit,
) {
    val source = settings.voiceSource()
    var rate by remember(settings.ttsRate) { mutableFloatStateOf(settings.ttsRate) }
    var pitch by remember(settings.ttsPitch) { mutableFloatStateOf(settings.ttsPitch) }
    VoiceCard("How I speak to you", "Who reads the answers aloud.") {
        LoroSegmented(
            listOf(VoiceSource.Phone to "Phone", VoiceSource.Mac to "Mac, no internet", VoiceSource.Online to "Microsoft, internet"),
            source,
            { chosen ->
                change {
                    when (chosen) {
                        VoiceSource.Phone -> it.copy(useNeuralVoice = false)
                        VoiceSource.Mac -> it.copy(
                            useNeuralVoice = true,
                            neuralVoiceId = if (it.neuralVoiceId.startsWith(MAC_VOICE_PREFIX)) it.neuralVoiceId else DEFAULT_MAC_VOICE
                        )
                        VoiceSource.Online -> it.copy(
                            useNeuralVoice = true,
                            neuralVoiceId = if (it.neuralVoiceId.startsWith(MAC_VOICE_PREFIX)) DEFAULT_ONLINE_VOICE else it.neuralVoiceId
                        )
                    }
                }
            }
        )
        Compare(
            listOf(
                Triple("Phone", "Instant and it works without a network. The voice is more robotic and its quality depends on your phone.", source == VoiceSource.Phone),
                Triple("Mac, no internet", "Natural and private: it runs on your Mac without internet. It takes a little longer to start speaking. The Spanish voices have a Latin American accent.", source == VoiceSource.Mac),
                Triple("Microsoft, internet", "The most natural, and it sounds very good in Spanish, with voices from Spain and Latin America. It takes a bit longer to answer because the Mac asks Microsoft's servers: it needs internet and the text leaves your network.", source == VoiceSource.Online),
            )
        )
        when (source) {
            VoiceSource.Phone -> if (localVoices.isNotEmpty()) {
                VoiceChips(localVoices.map { it.name to it.label }, settings.localVoiceName.ifBlank { localVoices.first().name }) { name ->
                    change { it.copy(localVoiceName = name) }
                }
            }
            VoiceSource.Mac -> {
                VoiceChips(models.voices, settings.neuralVoiceId) { id -> change { it.copy(neuralVoiceId = id) } }
                SpeechModelRow("voice", "Natural voice without internet (Kokoro)", models)
            }
            VoiceSource.Online -> VoiceChips(ONLINE_VOICES, settings.neuralVoiceId) { id -> change { it.copy(neuralVoiceId = id) } }
        }
        Row(Modifier.fillMaxWidth(), horizontalArrangement = Arrangement.End) {
            LoroTextButton(onClick = {
                onTestVoice(settings.useNeuralVoice, settings.neuralVoiceId, settings.localVoiceName, rate, pitch)
            }) { Text("Test voice") }
        }
        SliderRow("TTS speed", String.format(Locale.US, "%.2f×", rate), GeminiBlue) {
            LoroSlider(
                value = rate,
                onValueChange = { rate = it },
                onValueChangeFinished = { val value = rate; change { it.copy(ttsRate = value) } },
                valueRange = 0.7f..1.6f,
                accentColor = GeminiBlue,
                label = { String.format(Locale.US, "%.2f×", it) }
            )
        }
        SliderRow("Voice pitch", String.format(Locale.US, "%.2f×", pitch), GeminiViolet) {
            LoroSlider(
                value = pitch,
                onValueChange = { pitch = it },
                onValueChangeFinished = { val value = pitch; change { it.copy(ttsPitch = value) } },
                valueRange = 0.7f..1.4f,
                accentColor = GeminiViolet,
                label = { String.format(Locale.US, "%.2f×", it) }
            )
        }
        HorizontalDivider(color = GeminiOutlineVariant)
        SwitchRow("Voice auto-reply", "Speak back when using the microphone", settings.autoSpeakOnVoice) { value ->
            change { it.copy(autoSpeakOnVoice = value) }
        }
        SwitchRow("Auto read aloud (TTS)", "Also read when typing", settings.autoReadTts) { value ->
            change { it.copy(autoReadTts = value) }
        }
        Text("What is read aloud", style = MaterialTheme.typography.titleSmall, color = GeminiText)
        LoroSegmented(
            listOf(SpeechDetail.All to "Everything", SpeechDetail.Summary to "The result", SpeechDetail.Alerts to "Only alerts"),
            settings.client.speechDetail,
            { v -> update { it.copy(speechDetail = v) } }
        )
        Hint(
            when (settings.client.speechDetail) {
                SpeechDetail.All -> "The answer as it is written, and what the agent is doing."
                SpeechDetail.Summary -> "The final answer, and anything waiting for your decision."
                SpeechDetail.Alerts -> "Only errors, permissions, questions and changes to approve."
            }
        )
    }
}

@Composable
private fun LiveCard(
    settings: AppSettings,
    change: ((AppSettings) -> AppSettings) -> Unit,
    update: ((ClientPreferences) -> ClientPreferences) -> Unit,
) {
    VoiceCard("Live mode", "Talking with Loro without touching the screen.") {
        SwitchRow("Hands-free Live mode", "Reopen the microphone after speaking", settings.handsFreeLive) { value ->
            change { it.copy(handsFreeLive = value) }
        }
        SwitchRow("Keep screen on in Live", "Stops the phone locking during the conversation", settings.keepScreenOnLive) { value ->
            change { it.copy(keepScreenOnLive = value) }
        }
        if (!settings.keepScreenOnLive) {
            Text(
                "If the screen locks, Android may cut the microphone: Live would stop hearing you and you could lose what you say until you unlock.",
                style = MaterialTheme.typography.bodySmall,
                color = GeminiWarning
            )
        }
        SwitchRow("Interrupt by speaking", "Lets your voice stop the reading in Live", settings.client.voiceInterruptions) { value ->
            update { it.copy(voiceInterruptions = value) }
        }
    }
}

@Composable
private fun WordsCard(client: ClientPreferences, activeProject: String, update: ((ClientPreferences) -> ClientPreferences) -> Unit) {
    var newSpoken by remember { mutableStateOf("") }
    var newWritten by remember { mutableStateOf("") }
    val projectName = activeProject.substringAfterLast('/').ifBlank { "" }
    val dictionary = if (activeProject.isNotBlank()) client.voiceDictionaryByProject[activeProject].orEmpty() else client.voiceDictionary
    // Writes to the active project's dictionary; without a project, to the general one.
    val writeDictionary: (Map<String, String>) -> Unit = { entries ->
        update {
            if (activeProject.isNotBlank()) it.copy(voiceDictionaryByProject = it.voiceDictionaryByProject + (activeProject to entries))
            else it.copy(voiceDictionary = entries)
        }
    }
    VoiceCard("Voice commands and words", "Orders you can say, and words the microphone gets wrong.") {
        Hint("Voice commands: “open the terminal”, “show the changes”, “open the files”, “switch to project X” or “what is waiting for me”.")
        Text("Words the microphone gets wrong", style = MaterialTheme.typography.titleSmall, color = GeminiText)
        Hint(
            if (projectName.isNotBlank()) "Only for “$projectName”. What you say → how it should be written. E.g. “box node” → “Loro”."
            else "For all projects. What you say → how it should be written. E.g. “box node” → “Loro”."
        )
        dictionary.forEach { (spoken, written) ->
            Row(verticalAlignment = Alignment.CenterVertically, horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                Text("$spoken → $written", modifier = Modifier.weight(1f), color = GeminiText, style = MaterialTheme.typography.bodyMedium)
                LoroTextButton(onClick = { writeDictionary(dictionary - spoken) }, style = LoroButtonStyle.Danger) { Text("Remove") }
            }
        }
        LoroTextField(value = newSpoken, onValueChange = { newSpoken = it.take(40) }, placeholder = { Text("What you say") }, singleLine = true, modifier = Modifier.fillMaxWidth())
        LoroTextField(value = newWritten, onValueChange = { newWritten = it.take(40) }, placeholder = { Text("How it is written") }, singleLine = true, modifier = Modifier.fillMaxWidth())
        LoroTextButton(
            onClick = {
                val spoken = newSpoken.trim().lowercase()
                val written = newWritten.trim()
                if (spoken.isNotEmpty() && written.isNotEmpty() && dictionary.size < 50) {
                    writeDictionary(dictionary + (spoken to written))
                    newSpoken = ""
                    newWritten = ""
                }
            },
            enabled = newSpoken.isNotBlank() && newWritten.isNotBlank()
        ) { Text("Add") }
    }
}

@Composable
private fun SliderRow(label: String, value: String, accent: androidx.compose.ui.graphics.Color, slider: @Composable () -> Unit) {
    Column {
        Row(Modifier.fillMaxWidth(), horizontalArrangement = Arrangement.SpaceBetween) {
            Text(label, style = MaterialTheme.typography.labelMedium, color = GeminiText)
            Text(value, style = MaterialTheme.typography.labelSmall, fontFamily = LoroMono, color = accent)
        }
        slider()
    }
}

@Composable
private fun VoiceChips(options: List<Pair<String, String>>, selectedId: String, onPick: (String) -> Unit) {
    Row(Modifier.fillMaxWidth().horizontalScroll(rememberScrollState()), horizontalArrangement = Arrangement.spacedBy(8.dp)) {
        options.forEach { (id, label) ->
            val selected = selectedId == id
            Surface(
                shape = CircleShape,
                color = if (selected) GeminiPrimaryContainer else GeminiSurfaceContainer,
                border = BorderStroke(1.dp, if (selected) GeminiBlue.copy(alpha = 0.55f) else GeminiOutlineVariant),
                modifier = Modifier.clip(CircleShape).clickable(role = Role.Button) { onPick(id) }
            ) {
                Text(
                    text = label,
                    style = MaterialTheme.typography.labelMedium,
                    color = if (selected) GeminiOnPrimaryContainer else GeminiTextMuted,
                    modifier = Modifier.padding(horizontal = 12.dp, vertical = 7.dp)
                )
            }
        }
    }
}
