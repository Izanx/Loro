package dev.sergiomoral.loro.voice

import android.content.BroadcastReceiver
import android.content.Context
import android.content.Intent
import android.content.IntentFilter
import android.media.AudioManager
import android.media.ToneGenerator
import android.os.Handler
import android.os.Looper
import androidx.core.content.ContextCompat
import kotlinx.coroutines.CoroutineExceptionHandler
import kotlinx.coroutines.CoroutineScope
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.Job
import kotlinx.coroutines.SupervisorJob
import kotlinx.coroutines.cancel
import kotlinx.coroutines.delay
import kotlinx.coroutines.flow.StateFlow
import kotlinx.coroutines.launch

class VoiceManager(private val context: Context) {
    private val mainHandler = Handler(Looper.getMainLooper())
    // While dictating, the recogniser takes the audio itself: that is not an interruption.
    private val speechFocus by lazy {
        SpeechAudioFocus(context) {
            mainHandler.post { if (!dictation.dictationActive && isSpeaking.value) stopSpeaking() }
        }
    }
    private var conversationHold = false
    private var focusReleaseJob: Job? = null

    /** A Live conversation keeps the music paused while listening, thinking and answering. */
    fun holdConversationAudio(hold: Boolean) {
        conversationHold = hold
        updateAudioFocus(isSpeaking.value)
    }

    private fun updateAudioFocus(speaking: Boolean) {
        focusReleaseJob?.cancel()
        if (conversationHold || speaking) {
            speechFocus.acquire()
            return
        }
        // A short pause between sentences must not bring the music back for an instant.
        focusReleaseJob = scope.launch {
            delay(FOCUS_RELEASE_DELAY_MS)
            speechFocus.release()
        }
    }

    /** True when what is being said comes out of speakers the microphone cannot cancel (a car, Bluetooth speakers). */
    fun speakersReachTheMic(): Boolean {
        val manager = context.getSystemService(Context.AUDIO_SERVICE) as? AudioManager ?: return false
        return isEchoingOutput(manager.getDevices(AudioManager.GET_DEVICES_OUTPUTS).map { it.type })
    }

    // Headphones or Bluetooth taken off: the answer must not carry on through the speaker (VOZ-01).
    private val becomingNoisy = object : BroadcastReceiver() {
        override fun onReceive(context: Context, intent: Intent) {
            if (intent.action == AudioManager.ACTION_AUDIO_BECOMING_NOISY) mainHandler.post { stopSpeaking() }
        }
    }

    init {
        ContextCompat.registerReceiver(
            context,
            becomingNoisy,
            IntentFilter(AudioManager.ACTION_AUDIO_BECOMING_NOISY),
            ContextCompat.RECEIVER_NOT_EXPORTED,
        )
    }
    // Whatever escapes a voice coroutine is logged instead of closing the app.
    private val scope = CoroutineScope(
        SupervisorJob() + Dispatchers.Main.immediate +
            CoroutineExceptionHandler { _, error -> dev.sergiomoral.loro.util.LocalDiagnostics.log("Voz", "Unexpected: ${error.message}") },
    )

    private val playback = SpeechPlayback(context, mainHandler, scope)
    private val bargeInMonitor = VoiceBargeInMonitor(context, mainHandler, scope, playback::isLearningEcho)
    private val dictation = VoiceDictation(
        context, mainHandler, scope, bargeInMonitor::stopBargeInMonitorAndAwait, ::stopSpeaking,
    )

    val isListening: StateFlow<Boolean> = dictation.isListening
    val isSpeaking: StateFlow<Boolean> = playback.isSpeaking
    val isTranscribing: StateFlow<Boolean> = dictation.isTranscribing
    val rmsDb: StateFlow<Float> = dictation.rmsDb
    val localVoices: StateFlow<List<LocalVoiceOption>> = playback.localVoices

    init {
        // Follow what is being said, whatever voice says it.
        scope.launch { isSpeaking.collect { updateAudioFocus(it) } }
        playback.start()
    }

    fun setTranscriber(value: (suspend (ByteArray) -> String)?) = dictation.setTranscriber(value)

    fun setNeuralConfig(enabled: Boolean, fetcher: (suspend (String) -> ByteArray?)?) =
        playback.setNeuralConfig(enabled, fetcher)

    fun setLocalVoiceName(name: String) = playback.setLocalVoiceName(name)

    fun updateTtsParams(rate: Float, pitch: Float) = playback.updateTtsParams(rate, pitch)

    fun setOnAllSpokenListener(listener: (() -> Unit)?) = playback.setOnAllSpokenListener(listener)

    fun setOnPlaybackStartedListener(listener: (() -> Unit)?) = playback.setOnPlaybackStartedListener(listener)

    fun resetStreamBuffer() = playback.stream.resetStreamBuffer()

    fun appendStreamingDelta(delta: String) = playback.stream.appendStreamingDelta(delta)

    fun flushStreamingBuffer() = playback.stream.flushStreamingBuffer()

    fun unspokenSentences(): List<String> = playback.unspokenSentences()

    /** Says again what an interruption cut (the one in progress is repeated from its start). */
    fun resumeSpeaking(sentences: List<String>) = playback.resumeSpeaking(sentences)

    fun cleanTextForTts(text: String): String = playback.cleanTextForTts(text)

    fun stopSpeaking() = playback.stopSpeaking()

    /** A short beep: what was heard has just been sent. */
    fun playSendTone() {
        runCatching {
            val tone = ToneGenerator(AudioManager.STREAM_MUSIC, SEND_TONE_VOLUME)
            tone.startTone(ToneGenerator.TONE_PROP_BEEP, SEND_TONE_MS)
            Handler(Looper.getMainLooper()).postDelayed({ tone.release() }, SEND_TONE_MS * 3L)
        }
    }

    fun speakOneShot(text: String) = playback.speakOneShot(text)

    /** Adds to what is already being said (a summary right after the answer), without cutting it. */
    fun speakNext(text: String) = playback.speakNext(text)

    fun startBargeInMonitor(onVoiceDetected: () -> Unit) = bargeInMonitor.startBargeInMonitor(onVoiceDetected)

    fun stopBargeInMonitor() = bargeInMonitor.stopBargeInMonitor()

    fun setSpeechSilenceSeconds(seconds: Float) = dictation.setSpeechSilenceSeconds(seconds)

    fun startDictation(
        onPartial: (String) -> Unit = {},
        onFinal: (String) -> Unit,
        onError: (String) -> Unit,
    ) = dictation.startDictation(onPartial, onFinal, onError)

    /** Ends the dictation and delivers what was heard. Returns false when there was nothing to send. */
    fun stopDictation(): Boolean = dictation.stopDictation()

    /** Cancels any dictation and discards what was heard. */
    fun stopListening() = dictation.stopListening()

    fun destroy() {
        runCatching { context.unregisterReceiver(becomingNoisy) }
        dictation.invalidateDictation()
        stopBargeInMonitor()
        stopSpeaking()
        conversationHold = false
        focusReleaseJob?.cancel()
        speechFocus.release()  // the delayed release dies with the scope: give the music back now
        playback.closeQueue()
        scope.cancel()
        playback.shutdownTts()
        dictation.destroyRecognizer()
    }

    companion object {
        private const val SEND_TONE_VOLUME = 50
        private const val SEND_TONE_MS = 120
        const val SILENCE_TIMEOUT = "Timed out waiting for speech"
        const val NOT_UNDERSTOOD = "Heard voice but no text"
        private const val FOCUS_RELEASE_DELAY_MS = 1_500L
    }
}
