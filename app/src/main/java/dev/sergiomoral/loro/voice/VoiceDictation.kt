package dev.sergiomoral.loro.voice

import android.content.ComponentName
import android.content.Context
import android.content.Intent
import android.os.Bundle
import android.os.Handler
import android.speech.RecognitionListener
import android.speech.RecognitionService
import android.speech.RecognizerIntent
import android.speech.SpeechRecognizer
import dev.sergiomoral.loro.ui.i18n.AppLanguage
import dev.sergiomoral.loro.ui.i18n.tr
import java.io.IOException
import kotlinx.coroutines.CancellationException
import kotlinx.coroutines.CoroutineScope
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.Job
import kotlinx.coroutines.delay
import kotlinx.coroutines.flow.MutableStateFlow
import kotlinx.coroutines.flow.StateFlow
import kotlinx.coroutines.flow.asStateFlow
import kotlinx.coroutines.isActive
import kotlinx.coroutines.launch
import kotlinx.coroutines.withContext
import kotlinx.coroutines.withTimeoutOrNull
import kotlinx.coroutines.withTimeoutOrNull

internal class VoiceDictation(
    private val context: Context,
    private val mainHandler: Handler,
    private val scope: CoroutineScope,
    private val stopBargeInMonitorAndAwait: suspend () -> Unit,
    private val stopSpeaking: () -> Unit,
) {
    private var speechRecognizer: SpeechRecognizer? = null

    @Volatile
    var dictationActive = false
        private set
    private var dictation: DictationSession? = null
    /** Bumped on every start/stop so a start still waiting for the barge-in monitor is discarded. */
    private var dictationRequest = 0
    private var silenceWatchdogJob: Job? = null
    private var dictationOnFinal: ((String) -> Unit)? = null
    private var dictationOnError: ((String) -> Unit)? = null
    private var dictationOnPartial: ((String) -> Unit)? = null

    private val _isListening = MutableStateFlow(false)
    val isListening: StateFlow<Boolean> = _isListening.asStateFlow()

    /** Writes down a recording on the server; null while the phone's own recognizer is used. */
    private var transcriber: (suspend (ByteArray) -> String)? = null
    private var macDictation: Job? = null
    @Volatile private var macStopRequested = false
    @Volatile private var macHeard = false

    private val _isTranscribing = MutableStateFlow(false)
    val isTranscribing: StateFlow<Boolean> = _isTranscribing.asStateFlow()

    fun setTranscriber(value: (suspend (ByteArray) -> String)?) {
        transcriber = value
    }

    private val _rmsDb = MutableStateFlow(0f)
    val rmsDb: StateFlow<Float> = _rmsDb.asStateFlow()

    private fun resolveRecognitionComponent(): ComponentName? {
        return runCatching {
            val services = context.packageManager.queryIntentServices(
                Intent(RecognitionService.SERVICE_INTERFACE),
                0
            )
            // Only Google's own services, or else the one the user chose in the system settings (null): any other
            // app that declares a RecognitionService must not receive the dictation audio (ADR-28).
            val preferred = services.firstOrNull {
                val pkg = it.serviceInfo.packageName
                pkg == "com.google.android.tts" || pkg == "com.google.android.googlequicksearchbox"
            }
            preferred?.serviceInfo?.let { ComponentName(it.packageName, it.name) }
        }.getOrNull()
    }

    private var speechSilenceSeconds: Float = 4.0f

    fun setSpeechSilenceSeconds(seconds: Float) {
        speechSilenceSeconds = seconds.coerceIn(1.0f, 8.0f)
    }

    fun startDictation(
        onPartial: (String) -> Unit = {},
        onFinal: (String) -> Unit,
        onError: (String) -> Unit,
    ) {
        val request = ++dictationRequest
        val onMac = transcriber
        if (onMac != null) {
            startMacDictation(onMac, onPartial, onFinal, onError)
            return
        }
        scope.launch {
            stopBargeInMonitorAndAwait()
            if (request != dictationRequest) return@launch
            dictationActive = true
            val session = DictationSession((speechSilenceSeconds * 1000L).toLong(), System.currentTimeMillis())
            dictation = session
            dictationOnPartial = onPartial
            dictationOnFinal = onFinal
            dictationOnError = onError
            silenceWatchdogJob?.cancel()
            silenceWatchdogJob = scope.launch {
                while (isActive && dictationActive) {
                    delay(200L)
                    if (dictationActive && session.isSilent(System.currentTimeMillis())) {
                        finishDictation(manual = false)
                        break
                    }
                }
            }
            startDictationPass(retryOnDisconnect = true)
        }
    }

    private fun startMacDictation(
        transcribe: suspend (ByteArray) -> String,
        onPartial: (String) -> Unit,
        onFinal: (String) -> Unit,
        onError: (String) -> Unit,
    ) {
        cancelMacDictation()
        macDictation = scope.launch {
            stopBargeInMonitorAndAwait()
            stopSpeaking()
            macStopRequested = false
            macHeard = false
            _isListening.value = true
            val silenceMs = (speechSilenceSeconds * 1000L).toLong()
            val detector = SpeechEndDetector(silenceMs, maxOf(silenceMs, START_GRACE_MS))
            try {
                val wav = withContext(Dispatchers.IO) {
                    recordSpeech(detector, { macStopRequested }) { rms ->
                        _rmsDb.value = (rms / RMS_PER_DB).toFloat().coerceIn(0f, 12f)
                        if (detector.heard && !macHeard) {
                            macHeard = true
                            mainHandler.post { onPartial("…") }
                        }
                    }
                }
                _isListening.value = false
                _rmsDb.value = 0f
                if (wav != null) VoiceTimeline.begin("speech_end")
                if (wav == null) {
                    _isTranscribing.value = false
                    if (!macStopRequested) onError(VoiceManager.SILENCE_TIMEOUT)
                    return@launch
                }
                _isTranscribing.value = true
                // A server that never answers must not leave «transcribing» on for good (ADR-26).
                val text = withTimeoutOrNull(TRANSCRIBE_TIMEOUT_MS) { transcribe(wav).trim() }
                _isTranscribing.value = false
                if (text == null) {
                    onError(tr("The Mac took too long to transcribe. Try again."))
                    return@launch
                }
                // Voice was heard but no text came out of it: say so instead of waiting in silence again.
                if (text.isNotEmpty()) onFinal(text) else onError(VoiceManager.NOT_UNDERSTOOD)
            } catch (cancelled: CancellationException) {
                throw cancelled
            } catch (error: Exception) {
                // Not only IOException: an answer that is not JSON (a captive portal), a malformed address or a revoked
                // microphone permission would otherwise reach the default handler and close the app (ADR-26).
                resetMacState()
                onError(tr("Could not dictate on the Mac: ${error.message.orEmpty()}"))
            }
        }
    }

    private fun resetMacState() {
        _isListening.value = false
        _isTranscribing.value = false
        _rmsDb.value = 0f
    }

    private fun cancelMacDictation() {
        val job = macDictation ?: return
        macDictation = null
        job.cancel()
        resetMacState()
    }

    /** Ends the dictation and delivers what was heard. Returns false when there was nothing to send. */
    fun stopDictation(): Boolean {
        dictationRequest++
        if (macDictation?.isActive == true) {
            macStopRequested = true
            // From the tap on: the text is on its way, so the screen can say so without a gap.
            if (macHeard) _isTranscribing.value = true
            return macHeard
        }
        return finishDictation(manual = true)
    }

    private fun finishDictation(manual: Boolean): Boolean {
        if (!dictationActive) return false
        VoiceTimeline.begin("speech_end")
        dictationActive = false
        silenceWatchdogJob?.cancel()
        silenceWatchdogJob = null
        val onFinal = dictationOnFinal
        val onError = dictationOnError
        dictationOnFinal = null
        dictationOnError = null
        dictationOnPartial = null
        val fullText = dictation?.text.orEmpty()
        dictation = null
        // Detach the recognizer now: its late callbacks are ignored by the identity check.
        val recognizer = speechRecognizer
        speechRecognizer = null
        mainHandler.post {
            _isListening.value = false
            _rmsDb.value = 0f
            runCatching { recognizer?.destroy() }
            if (fullText.isNotEmpty()) {
                onFinal?.invoke(fullText)
            } else if (!manual) {
                onError?.invoke(VoiceManager.SILENCE_TIMEOUT)
            }
        }
        return fullText.isNotEmpty()
    }

    private fun startDictationPass(retryOnDisconnect: Boolean) {
        mainHandler.post {
            if (!dictationActive) return@post
            if (!SpeechRecognizer.isRecognitionAvailable(context)) {
                dictationActive = false
                silenceWatchdogJob?.cancel()
                _isListening.value = false
                dictationOnError?.invoke(tr("Speech recognition is not available on this device"))
                return@post
            }
            stopSpeaking()
            runCatching { speechRecognizer?.destroy() }
            val comp = resolveRecognitionComponent()
            val recognizer = runCatching {
                if (comp != null) {
                    SpeechRecognizer.createSpeechRecognizer(context, comp)
                } else {
                    SpeechRecognizer.createSpeechRecognizer(context)
                }
            }.getOrNull()
            if (recognizer == null) { // the recognition service disappeared between the check and now (ADR-29)
                dictationActive = false
                silenceWatchdogJob?.cancel()
                _isListening.value = false
                dictationOnError?.invoke(tr("Speech recognition is not available on this device"))
                return@post
            }
            speechRecognizer = recognizer

            recognizer.setRecognitionListener(object : RecognitionListener {
                /** Callbacks of a destroyed or replaced recognizer must not touch the dictation. */
                private fun stale() = !dictationActive || recognizer !== speechRecognizer

                private fun restart(delayMs: Long, retryOnDisconnect: Boolean) {
                    dictation?.commitPartial()
                    mainHandler.postDelayed({
                        if (dictationActive && recognizer === speechRecognizer) startDictationPass(retryOnDisconnect)
                    }, delayMs)
                }

                override fun onReadyForSpeech(params: Bundle?) {
                    if (!stale()) _isListening.value = true
                }

                override fun onBeginningOfSpeech() {
                    if (!stale()) dictation?.onSpeechStart(System.currentTimeMillis())
                }

                override fun onRmsChanged(rmsdB: Float) {
                    if (stale()) return
                    _rmsDb.value = rmsdB.coerceIn(0f, 12f)
                    if (rmsdB > 4.2f) dictation?.onLoudSound(System.currentTimeMillis())
                }

                override fun onBufferReceived(buffer: ByteArray?) {
                    // Dictation consumes recognition results, so it has no use for the raw buffer.
                }

                override fun onEndOfSpeech() {
                    if (!stale()) _rmsDb.value = 0f
                }

                override fun onError(error: Int) {
                    if (stale() || error == SpeechRecognizer.ERROR_CLIENT) return
                    _rmsDb.value = 0f
                    if (error == 11 && retryOnDisconnect) {
                        restart(250L, retryOnDisconnect = false)
                        return
                    }
                    if (error == SpeechRecognizer.ERROR_NO_MATCH || error == SpeechRecognizer.ERROR_SPEECH_TIMEOUT) {
                        if (dictation?.isSilent(System.currentTimeMillis()) == false) {
                            restart(100L, retryOnDisconnect = true)
                        } else {
                            finishDictation(manual = false)
                        }
                        return
                    }
                    dictationActive = false
                    silenceWatchdogJob?.cancel()
                    _isListening.value = false
                    // Not recoverable: free the recognizer and the callbacks, as finishDictation does (ADR-29).
                    val onError = dictationOnError
                    dictationOnError = null
                    dictationOnFinal = null
                    dictationOnPartial = null
                    dictation = null
                    speechRecognizer = null
                    runCatching { recognizer.destroy() }
                    val msg = when (error) {
                        SpeechRecognizer.ERROR_AUDIO -> tr("Microphone error")
                        SpeechRecognizer.ERROR_INSUFFICIENT_PERMISSIONS -> tr("Microphone permission missing")
                        SpeechRecognizer.ERROR_NETWORK, SpeechRecognizer.ERROR_NETWORK_TIMEOUT -> tr("Speech recognition network error")
                        11 -> "FALLBACK_STT_11"
                        else -> "Error STT ($error)"
                    }
                    onError?.invoke(msg)
                }

                override fun onResults(results: Bundle?) {
                    if (stale()) return
                    _rmsDb.value = 0f
                    val session = dictation ?: return
                    val matches = results?.getStringArrayList(SpeechRecognizer.RESULTS_RECOGNITION)
                    val text = matches?.firstOrNull()?.trim().orEmpty()
                    session.onResult(text, System.currentTimeMillis())
                    if (text.isNotEmpty()) dictationOnPartial?.invoke(session.text)
                    if (session.isSilent(System.currentTimeMillis())) {
                        finishDictation(manual = false)
                    } else {
                        restart(0L, retryOnDisconnect = true)
                    }
                }

                override fun onPartialResults(partialResults: Bundle?) {
                    if (stale()) return
                    val session = dictation ?: return
                    val matches = partialResults?.getStringArrayList(SpeechRecognizer.RESULTS_RECOGNITION)
                    val text = matches?.firstOrNull()?.trim().orEmpty()
                    if (session.onPartial(text, System.currentTimeMillis())) dictationOnPartial?.invoke(session.text)
                }

                override fun onEvent(eventType: Int, params: Bundle?) {
                    // Dictation does not use recognizer-specific events.
                }
            })

            val intent = buildSpeechIntent()
            _isListening.value = true
            recognizer.startListening(intent)
        }
    }

    private fun buildSpeechIntent(): Intent = Intent(RecognizerIntent.ACTION_RECOGNIZE_SPEECH).apply {
        putExtra(RecognizerIntent.EXTRA_CALLING_PACKAGE, context.packageName)
        putExtra(RecognizerIntent.EXTRA_LANGUAGE_MODEL, RecognizerIntent.LANGUAGE_MODEL_FREE_FORM)
        putExtra(RecognizerIntent.EXTRA_LANGUAGE, AppLanguage.locale.toLanguageTag())
        putExtra(RecognizerIntent.EXTRA_LANGUAGE_PREFERENCE, AppLanguage.locale.toLanguageTag())
        putExtra(RecognizerIntent.EXTRA_PARTIAL_RESULTS, true)
        putExtra(RecognizerIntent.EXTRA_MAX_RESULTS, 1)
        val completeMs = (speechSilenceSeconds * 1000L).toLong()
        val possibleMs = (speechSilenceSeconds * 0.75f * 1000L).toLong().coerceAtLeast(1000L)
        putExtra(RecognizerIntent.EXTRA_SPEECH_INPUT_COMPLETE_SILENCE_LENGTH_MILLIS, completeMs)
        putExtra(RecognizerIntent.EXTRA_SPEECH_INPUT_POSSIBLY_COMPLETE_SILENCE_LENGTH_MILLIS, possibleMs)
        putExtra(RecognizerIntent.EXTRA_SPEECH_INPUT_MINIMUM_LENGTH_MILLIS, (completeMs + 4000L).coerceAtLeast(8000L))
    }

    /** Cancels any dictation and discards what was heard. */
    fun stopListening() {
        cancelMacDictation()
        invalidateDictation()
        silenceWatchdogJob = null
        dictation = null
        dictationOnFinal = null
        dictationOnError = null
        dictationOnPartial = null
        mainHandler.post {
            _isListening.value = false
            _rmsDb.value = 0f
            val active = speechRecognizer
            speechRecognizer = null
            runCatching { active?.cancel() }
            runCatching { active?.destroy() }
        }
    }

    fun invalidateDictation() {
        dictationRequest++
        dictationActive = false
        silenceWatchdogJob?.cancel()
    }

    fun destroyRecognizer() {
        mainHandler.post {
            speechRecognizer?.destroy()
            speechRecognizer = null
        }
    }

    private companion object {
        private const val RMS_PER_DB = 400.0 // loudness of the recording, on the scale of the orb
    }
}

private const val TRANSCRIBE_TIMEOUT_MS = 90_000L
