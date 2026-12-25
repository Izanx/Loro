package dev.sergiomoral.loro.ui

import dev.sergiomoral.loro.ui.i18n.tr
import androidx.lifecycle.viewModelScope
import dev.sergiomoral.loro.data.MessageRole
import dev.sergiomoral.loro.util.catchingNonCancellation
import dev.sergiomoral.loro.voice.VoiceDictionary
import dev.sergiomoral.loro.voice.VoiceDecision
import dev.sergiomoral.loro.voice.voiceOptionIndex
import dev.sergiomoral.loro.voice.voicePermissionDecision
import dev.sergiomoral.loro.ui.components.LivePhase
import dev.sergiomoral.loro.voice.VoiceManager
import kotlinx.coroutines.delay
import kotlinx.coroutines.flow.first
import kotlinx.coroutines.flow.map
import kotlinx.coroutines.flow.update
import kotlinx.coroutines.launch
import kotlinx.coroutines.withTimeoutOrNull

// Dictation, the live voice mode and the sandbox and sharing switches.
// Functions of MainViewModel, moved out of MainViewModel.kt (tarea 19).

// --- Dictation (marks lastTurnWasVoice = true) ---
fun MainViewModel.toggleDictation(onSystemSpeechFallback: (() -> Unit)? = null) {
    if (voice.isTranscribing.value) return  // a tap while the recording is being transcribed must not start another one
    if (_uiState.value.isDictating || voice.isListening.value) {
        voice.stopDictation()
        _uiState.update { it.copy(isDictating = false) }
    } else {
        sendAfterDictation = false  // a new dictation never inherits a «send» left from one that wrote nothing
        val baseInput = _uiState.value.inputText
        _uiState.update { it.copy(isDictating = true) }
        voice.startDictation(
            onFinal = { spokenText ->
            val finalText = VoiceDictionary.apply(spokenText, dictionaryFor(_uiState.value))
                val prefix = if (baseInput.isBlank()) "" else "$baseInput "
                setLastTurnWasVoice(true)
                applyDictationResult(prefix + finalText)
            },
            onError = { err ->
                sendAfterDictation = false
                _uiState.update { it.copy(isDictating = false) }
                if (err == "FALLBACK_STT_11" && onSystemSpeechFallback != null) {
                    onSystemSpeechFallback()
                } else {
                    _uiState.update {
                        it.copy(bannerMessage = dictationProblem(err))
                    }
                }
            }
        )
    }
}

/** What the owner reads when a dictation ends without text. Silence is not a slow server, which is what its «timed out» read as. */
internal fun dictationProblem(error: String): String = when (error) {
    "FALLBACK_STT_11" -> tr("Voice service disconnected (check Google Speech Services)")
    VoiceManager.SILENCE_TIMEOUT -> tr("No voice was heard. Tap the microphone and speak.")
    VoiceManager.NOT_UNDERSTOOD -> tr("Your voice was heard, but not the words. Try again.")
    else -> error
}

fun MainViewModel.onSystemSpeechResult(text: String) {
    val clean = text.trim()
    if (clean.isEmpty()) return
    setLastTurnWasVoice(true)
    if (_uiState.value.isLiveMode) {
        _uiState.update { it.copy(liveTranscript = clean) }
        sendPrompt(clean)
    } else {
        val baseInput = _uiState.value.inputText
        val prefix = if (baseInput.isBlank()) "" else "$baseInput "
        applyDictationResult(prefix + clean)
    }
}

internal fun MainViewModel.applyDictationResult(text: String) {
    _uiState.update { it.copy(isDictating = false) }
    onInputTextChange(text)
    val sendNow = sendAfterDictation || _uiState.value.settings.client.autoSendDictation
    sendAfterDictation = false
    if (sendNow) sendCurrentMessage()
}

// --- Loro Live Continuous Voice Mode ---
fun MainViewModel.startLiveMode() {
    livePausedByUser = false
    voice.holdConversationAudio(true)
    voice.stopSpeaking()
    voice.stopListening()
    setLastTurnWasVoice(true)
    _uiState.update {
        it.copy(isDictating = false, isLiveMode = true, liveTranscript = "", liveResponseSnippet = "", liveAttachments = emptyList())
    }
    voice.setOnAllSpokenListener {
        val st = _uiState.value
        if (st.isLiveMode && st.settings.handsFreeLive && !st.isStreaming) {
            startLiveListening()
        }
    }
    startLiveListening()
}

/** Opened from outside the app: give the connection a moment before the first words. */
fun MainViewModel.startLiveWhenReady() {
    viewModelScope.launch {
        withTimeoutOrNull(LIVE_CONNECT_WAIT_MS) { _uiState.first { it.isConnected } }
        if (!_uiState.value.isLiveMode) startLiveMode()
    }
}

fun MainViewModel.startLiveListening() {
    if (!_uiState.value.isLiveMode) return
    // Something is about to be sent or written down: reopening the microphone by itself would drop it.
    if (liveSendJob?.isActive == true || voice.isTranscribing.value) return
    livePausedByUser = false
    voice.holdConversationAudio(true)
    voice.startDictation(
        onPartial = { partial ->
            if (_uiState.value.isLiveMode) {
                _uiState.update { it.copy(liveTranscript = partial) }
            }
        },
        onFinal = { spokenText ->
            val finalText = VoiceDictionary.apply(spokenText, dictionaryFor(_uiState.value))
            dev.sergiomoral.loro.voice.VoiceTimeline.mark("text_ready")
            falseBargeIns = 0  // real words: the next answer may be interrupted again
            silentRounds = 0
            bargeResumeJob?.cancel()
            if (!_uiState.value.isLiveMode) return@startDictation
            setLastTurnWasVoice(true)
            _uiState.update { it.copy(liveTranscript = finalText) }
            val pendingPermMsg = _uiState.value.messages.lastOrNull {
                it.permissionRequest != null && it.permissionRequest.resolved == null
            }
            val decision = voicePermissionDecision(finalText)
            val lastOptions = _uiState.value.messages.lastOrNull { it.role == MessageRole.ASSISTANT }
                ?.questions?.firstOrNull()?.options.orEmpty()
            val picked = voiceOptionIndex(finalText, lastOptions.size)
            if (picked != null && pendingPermMsg?.permissionRequest == null) {
                sendQuickPrompt(lastOptions[picked])  // same as tapping the option (VOZ-11)
                return@startDictation
            }
            if (pendingPermMsg?.permissionRequest != null && decision == VoiceDecision.Approve) {
                // «Approved» is said when the Mac has it, not before: a cancelled fingerprint must not sound like a yes (ADV-10).
                respondPermission(pendingPermMsg.id, pendingPermMsg.permissionRequest.requestId, true) { voice.speakOneShot(tr("Approved")) }
                return@startDictation
            }
            if (pendingPermMsg?.permissionRequest != null && decision == VoiceDecision.Reject) {
                respondPermission(pendingPermMsg.id, pendingPermMsg.permissionRequest.requestId, false) { voice.speakOneShot(tr("Rejected")) }
                return@startDictation
            }
            sendFromLive(finalText)
        },
        onError = { errMsg -> onLiveListeningError(errMsg) }
    )
}

/** After this many silences in a row Live really pauses instead of reopening the microphone for ever (C-86). */
private const val SILENT_ROUNDS_BEFORE_PAUSE = 3

private fun MainViewModel.onLiveListeningError(errMsg: String) {
    _uiState.update { it.copy(liveTranscript = "") }
    if (!_uiState.value.isLiveMode) return
    when (errMsg) {
        VoiceManager.SILENCE_TIMEOUT, VoiceManager.NOT_UNDERSTOOD -> {
            silentRounds++
            if (errMsg == VoiceManager.NOT_UNDERSTOOD) {
                _uiState.update { it.copy(bannerMessage = tr("I heard you but could not make out the words. Say it again.")) }
            }
            if (silentRounds >= SILENT_ROUNDS_BEFORE_PAUSE) {
                silentRounds = 0
                livePausedByUser = true
                voice.holdConversationAudio(false)
                _uiState.update { it.copy(bannerMessage = tr("Paused for silence. Tap the microphone to carry on.")) }
                return
            }
            viewModelScope.launch {
                delay(300L)
                val st = _uiState.value
                if (st.isLiveMode && st.settings.handsFreeLive && !st.isStreaming && !voice.isSpeaking.value && !voice.isListening.value) {
                    startLiveListening()
                }
            }
        }
        else -> {
            val userMsg = if (errMsg == "FALLBACK_STT_11") tr("Voice service disconnected (check Google Speech Services)") else errMsg
            _uiState.update { it.copy(bannerMessage = userMsg) }
        }
    }
}

fun MainViewModel.toggleLiveMic() {
    if (voice.isListening.value) {
        // Tapping while listening means "that's all": send it. With nothing heard it is a pause.
        livePausedByUser = !voice.stopDictation()
        if (livePausedByUser) voice.holdConversationAudio(false)
    } else {
        interruptAndListen()
    }
}

fun MainViewModel.stopLiveActivity() {
    cancelLiveSend()
    livePausedByUser = true
    voice.holdConversationAudio(false)
    voice.stopBargeInMonitor()
    voice.stopListening()
    voice.stopSpeaking()
    if (_uiState.value.isStreaming) {
        api.sendCancel(_uiState.value.activeConversationId, _uiState.value.activeWorkdir)
    }
}

fun MainViewModel.setProjectSharing(shared: Boolean) {
    val s = _uiState.value.settings
    val current = _uiState.value.projectSharing ?: return
    _uiState.update { it.copy(projectSharing = current.copy(shared = shared)) }
    viewModelScope.launch {
        catchingNonCancellation { api.setProjectSharing(activeBaseUrl(s), s.apiToken, current.path, shared) }.onFailure { err ->
            _uiState.update { it.copy(projectSharing = current, bannerMessage = "Error: ${err.message}") }
        }
    }
}

fun MainViewModel.setSandboxTurns(enabled: Boolean) {
    val s = _uiState.value.settings
    val base = activeBaseUrl(s)
    _uiState.update { it.copy(sandboxTurns = enabled) }
    viewModelScope.launch {
        catchingNonCancellation { api.setSandboxTurns(base, s.apiToken, enabled) }.onFailure { err ->
            _uiState.update { it.copy(sandboxTurns = !enabled, bannerMessage = err.message ?: tr("Could not change sandbox")) }
        }
    }
}

fun MainViewModel.setCopyChangesInBranch(inBranch: Boolean) {
    val s = _uiState.value.settings
    _uiState.update { it.copy(copyChangesInBranch = inBranch) }
    viewModelScope.launch {
        catchingNonCancellation { api.setCopyChangesInBranch(activeBaseUrl(s), s.apiToken, inBranch) }.onFailure { err ->
            _uiState.update { it.copy(copyChangesInBranch = !inBranch, bannerMessage = err.localizedMessage) }
        }
    }
}

fun MainViewModel.resolveSandbox(msgId: String, sandboxId: String, apply: Boolean, reason: String = "") {
    val s = _uiState.value.settings
    val base = activeBaseUrl(s)
    viewModelScope.launch {
        catchingNonCancellation {
            if (apply) api.applySandbox(base, s.apiToken, sandboxId)
            else api.discardSandbox(base, s.apiToken, sandboxId, reason)
        }.onSuccess {
            _uiState.update { st ->
                st.copy(
                    messages = st.messages.map { m ->
                        if (m.id == msgId && m.sandbox != null) {
                            m.copy(sandbox = m.sandbox.copy(state = if (apply) "applied" else "discarded"))
                        } else m
                    }
                )
            }
        }.onFailure { err ->
            _uiState.update { it.copy(bannerMessage = err.message ?: tr("Could not resolve the draft")) }
        }
    }
}

fun MainViewModel.closeLiveMode() {
    cancelLiveSend()
    voice.holdConversationAudio(false)
    setLastTurnWasVoice(false)
    _uiState.update {
        it.copy(
            isLiveMode = false,
            liveTranscript = "",
            liveResponseSnippet = "",
            liveAttachments = emptyList(),
            queuedPrompts = it.queuedPrompts.map { q -> q.copy(wasVoice = false) }
        )
    }
    releaseHeldText()
    voice.setOnAllSpokenListener(null)
    voice.stopBargeInMonitor()
    voice.stopListening()
    voice.stopSpeaking()
}

/**
 * What Live shows. Between two listening passes the microphone is closed for a moment (a silence timeout restarts it
 * by itself): that gap is not «Paused», which is only what the owner chose.
 */
internal fun livePhaseOf(
    listening: Boolean, transcribing: Boolean, streaming: Boolean, speaking: Boolean, pausedByOwner: Boolean,
): LivePhase = when {
    listening -> LivePhase.LISTENING
    transcribing -> LivePhase.TRANSCRIBING
    streaming && !speaking -> LivePhase.THINKING
    speaking -> LivePhase.SPEAKING
    pausedByOwner -> LivePhase.IDLE
    else -> LivePhase.LISTENING
}
