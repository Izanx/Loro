package dev.sergiomoral.loro.voice

import android.content.Context
import android.media.AudioAttributes
import android.media.MediaPlayer
import android.os.Handler
import android.speech.tts.TextToSpeech
import android.speech.tts.UtteranceProgressListener
import dev.sergiomoral.loro.ui.i18n.AppLanguage
import dev.sergiomoral.loro.ui.i18n.tr
import dev.sergiomoral.loro.util.catchingNonCancellation
import java.io.File
import java.util.Locale
import java.util.UUID
import java.util.concurrent.atomic.AtomicInteger
import kotlin.coroutines.resume
import kotlinx.coroutines.CoroutineScope
import kotlinx.coroutines.Deferred
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.async
import kotlinx.coroutines.channels.Channel
import kotlinx.coroutines.flow.MutableStateFlow
import kotlinx.coroutines.flow.StateFlow
import kotlinx.coroutines.flow.asStateFlow
import kotlinx.coroutines.launch
import kotlinx.coroutines.suspendCancellableCoroutine
import kotlinx.coroutines.sync.withPermit
import kotlinx.coroutines.withContext

data class LocalVoiceOption(
    val name: String,
    val label: String,
    val isNetwork: Boolean
)

internal class SpeechPlayback(
    private val context: Context,
    private val mainHandler: Handler,
    private val scope: CoroutineScope,
) {
    private var tts: TextToSpeech? = null
    private var ttsReady = false
    private var ttsRate = 1.05f
    private var ttsPitch = 0.98f

    private var useNeuralVoice = true
    private var neuralFetcher: (suspend (String) -> ByteArray?)? = null
    private var activePlayer: MediaPlayer? = null

    /** Goes up at every stop: what was started before it is dropped, not played late (ADR-04). */
    private val stopEpoch = java.util.concurrent.atomic.AtomicInteger()

    /** What the consumer waits on while a neural sentence plays: stopping resumes it, or the queue stays blocked for good. */
    @Volatile private var playing: kotlinx.coroutines.CancellableContinuation<Boolean>? = null

    private val _isSpeaking = MutableStateFlow(false)
    val isSpeaking: StateFlow<Boolean> = _isSpeaking.asStateFlow()

    private val _localVoices = MutableStateFlow<List<LocalVoiceOption>>(emptyList())
    val localVoices: StateFlow<List<LocalVoiceOption>> = _localVoices.asStateFlow()

    private var preferredLocalVoiceName: String = ""

    private val pendingUtterances = AtomicInteger(0)
    private var onAllSpokenCallback: (() -> Unit)? = null
    private var onPlaybackStartedCallback: (() -> Unit)? = null

    /** When the audio of the answer last started: the interruption monitor learns the echo of its first moments. */
    @Volatile private var playbackStartedAt = 0L

    /** What was queued and not finished, in order, so a false interruption can pick the reading up again. */
    private val unspoken = java.util.concurrent.ConcurrentLinkedDeque<String>()

    fun unspokenSentences(): List<String> = unspoken.toList()

    /** Says again what an interruption cut (the one in progress is repeated from its start). */
    fun resumeSpeaking(sentences: List<String>) {
        sentences.forEach { enqueueSpeak(it) }
    }

    val stream = SpeechStreamBuffer(::enqueueSpeak)

    private data class NeuralItem(
        val fallbackText: String,
        val audioDeferred: Deferred<ByteArray?>
    )

    private val neuralQueue = Channel<NeuralItem>(Channel.UNLIMITED)
    private val prefetchGate = kotlinx.coroutines.sync.Semaphore(2)

    fun start() {
        initTts()
        startNeuralConsumer()
    }

    private fun startNeuralConsumer() {
        val queue = neuralQueue
        scope.launch {
            var preloaded: Pair<MediaPlayer, File>? = null
            for (item in queue) {
                val epoch = stopEpoch.get()
                val prepared = preloaded ?: run {
                    val bytes = catchingNonCancellation { item.audioDeferred.await() }.getOrNull()
                    if (bytes != null && bytes.size >= 64) preparePlayerFromBytes(bytes) else null
                }
                preloaded = null

                // Stop was pressed (or the user cut in) while this one was being fetched: it must not sound now (ADR-04).
                if (epoch != stopEpoch.get()) {
                    prepared?.let { (player, tmpFile) -> runCatching { player.release() }; tmpFile.delete() }
                    continue
                }
                if (prepared != null) {
                    val (player, tmpFile) = prepared
                    VoiceTimeline.mark("audio_fetched")
                    val played = playPreparedPlayer(player, tmpFile)
                    when {
                        epoch != stopEpoch.get() -> Unit  // stopped while playing: nothing more to say
                        played -> markOneUtteranceDone()
                        else -> speakWithLocalTtsOnly(item.fallbackText)
                    }
                } else {
                    speakWithLocalTtsOnly(item.fallbackText)
                }
            }
        }
    }

    private suspend fun preparePlayerFromBytes(bytes: ByteArray): Pair<MediaPlayer, File>? =
        withContext(Dispatchers.IO) {
            val tmpFile = File(context.cacheDir, "tts_${UUID.randomUUID()}.mp3")
            try {
                tmpFile.writeBytes(bytes)
                val player = MediaPlayer().apply {
                    setAudioAttributes(
                        AudioAttributes.Builder()
                            .setContentType(AudioAttributes.CONTENT_TYPE_SPEECH)
                            .setUsage(AudioAttributes.USAGE_ASSISTANT)
                            .build()
                    )
                    setDataSource(tmpFile.absolutePath)
                    prepare()
                }
                player to tmpFile
            } catch (_: Exception) {
                tmpFile.delete()
                null
            }
        }

    private suspend fun playPreparedPlayer(player: MediaPlayer, tmpFile: File): Boolean =
        withContext(Dispatchers.IO) {
            try {
                suspendCancellableCoroutine { cont ->
                    playing = cont
                    player.setOnCompletionListener { mp ->
                        mp.release()
                        if (activePlayer === mp) activePlayer = null
                        if (cont.isActive) cont.resume(true)
                    }
                    player.setOnErrorListener { mp, _, _ ->
                        mp.release()
                        if (activePlayer === mp) activePlayer = null
                        if (cont.isActive) cont.resume(false)
                        true
                    }
                    activePlayer = player
                    player.start()
                    playbackStartedAt = System.currentTimeMillis()
                    VoiceTimeline.mark(VoiceTimeline.AUDIO_START)
                    onPlaybackStartedCallback?.let { cb -> mainHandler.post { cb() } }
                    cont.invokeOnCancellation {
                        runCatching {
                            player.stop()
                            player.release()
                        }
                        if (activePlayer === player) activePlayer = null
                    }
                }
            } catch (_: Exception) {
                runCatching { player.release() }
                false
            } finally {
                playing = null
                tmpFile.delete()
            }
        }

    private fun initTts() {
        tts = TextToSpeech(context.applicationContext) { status ->
            if (status == TextToSpeech.SUCCESS) {
                val engine = tts ?: return@TextToSpeech
                val esEs = Locale("es", "ES")
                val res = engine.setLanguage(esEs)
                if (res == TextToSpeech.LANG_MISSING_DATA || res == TextToSpeech.LANG_NOT_SUPPORTED) {
                    engine.setLanguage(Locale("es"))
                }
                // Include Google Network/Neural high-quality Spanish voices!
                val spanishVoices = engine.voices
                    ?.filter { it.locale.language == "es" }
                    ?.sortedWith(
                        compareByDescending<android.speech.tts.Voice> { it.locale.country == "ES" }
                            .thenByDescending { it.quality }
                            .thenByDescending { it.isNetworkConnectionRequired }
                    )
                    .orEmpty()

                _localVoices.value = spanishVoices.take(8).mapIndexed { idx, v ->
                    val tag = if (v.isNetworkConnectionRequired) tr("Network") else tr("Local")
                    val region = v.locale.country.ifBlank { "ES" }
                    val shortCode = v.name.substringAfter("-x-").substringBefore("-").uppercase()
                    val label = if (shortCode.isNotBlank() && shortCode != v.name.uppercase()) {
                        "${tr("Voice")} ${idx + 1} ($region • $shortCode • $tag)"
                    } else {
                        "${tr("Voice")} ${idx + 1} ($region • $tag)"
                    }
                    LocalVoiceOption(v.name, label, v.isNetworkConnectionRequired)
                }

                val chosen = spanishVoices.firstOrNull { it.name == preferredLocalVoiceName }
                    ?: spanishVoices.firstOrNull()
                if (chosen != null) {
                    engine.voice = chosen
                }
                engine.setSpeechRate(ttsRate)
                engine.setPitch(ttsPitch)
                engine.setOnUtteranceProgressListener(object : UtteranceProgressListener() {
                    override fun onStart(utteranceId: String?) {
                        playbackStartedAt = System.currentTimeMillis()
                        VoiceTimeline.mark(VoiceTimeline.AUDIO_START)
                        _isSpeaking.value = true
                        onPlaybackStartedCallback?.let { cb -> mainHandler.post { cb() } }
                    }

                    override fun onDone(utteranceId: String?) {
                        markOneUtteranceDone()
                    }

                    @Deprecated("Deprecated in Java")
                    override fun onError(utteranceId: String?) {
                        markOneUtteranceDone()
                    }
                })
                ttsReady = true
            }
        }
    }

    private fun markOneUtteranceDone() {
        unspoken.pollFirst()
        val remaining = pendingUtterances.decrementAndGet().coerceAtLeast(0)
        if (remaining == 0) {
            _isSpeaking.value = false
            val cb = onAllSpokenCallback
            if (cb != null) {
                mainHandler.post { cb() }
            }
        }
    }

    fun setNeuralConfig(enabled: Boolean, fetcher: (suspend (String) -> ByteArray?)?) {
        useNeuralVoice = enabled
        neuralFetcher = fetcher
    }

    fun setLocalVoiceName(name: String) {
        preferredLocalVoiceName = name
        val engine = tts
        if (ttsReady && engine != null && name.isNotBlank()) {
            val match = engine.voices?.firstOrNull { it.name == name }
            if (match != null) {
                engine.voice = match
            }
        }
    }

    fun updateTtsParams(rate: Float, pitch: Float) {
        ttsRate = rate.coerceIn(0.5f, 2.0f)
        ttsPitch = pitch.coerceIn(0.5f, 2.0f)
        if (ttsReady) {
            tts?.setSpeechRate(ttsRate)
            tts?.setPitch(ttsPitch)
        }
    }

    fun setOnAllSpokenListener(listener: (() -> Unit)?) {
        onAllSpokenCallback = listener
    }

    fun setOnPlaybackStartedListener(listener: (() -> Unit)?) {
        onPlaybackStartedCallback = listener
    }

    private fun enqueueSpeak(rawText: String) {
        val cleaned = cleanTextForTts(rawText)
        if (cleaned.isBlank()) return

        VoiceTimeline.mark("tts_requested")
        unspoken.addLast(cleaned)
        pendingUtterances.incrementAndGet()
        _isSpeaking.value = true

        val fetcher = neuralFetcher
        if (useNeuralVoice && fetcher != null) {
            // At most two are asked of the server at a time, in the order of the text: a long answer is not
            // thrown at the voice all at once, and what is dropped (stopped speaking) is not left half done.
            // ADR-27: a request that hangs gives null (the local voice), not silence for the rest of the answer.
            val deferred = scope.async(Dispatchers.IO) { prefetchGate.withPermit { kotlinx.coroutines.withTimeoutOrNull(8_000) { fetcher(cleaned) } } }
            neuralQueue.trySend(NeuralItem(cleaned, deferred))
        } else {
            speakWithLocalTtsOnly(cleaned)
        }
    }

    private fun speakWithLocalTtsOnly(cleaned: String) {
        val engine = tts
        if (!ttsReady || engine == null) {
            markOneUtteranceDone()
            return
        }
        // Touching the language or the voice while sentences are queued makes the engine restart and cut what it is
        // saying, so only do it when the language really changed (that also drops the chosen voice: choose it again).
        if (engine.voice?.locale?.language != AppLanguage.locale.language) {
            engine.setLanguage(AppLanguage.locale)
            engine.voices?.firstOrNull { it.name == preferredLocalVoiceName && it.locale.language == AppLanguage.locale.language }
                ?.let { engine.voice = it }
        }
        val utteranceId = UUID.randomUUID().toString()
        engine.speak(cleaned, TextToSpeech.QUEUE_ADD, null, utteranceId)
    }

    fun cleanTextForTts(text: String): String = speakableText(text)

    fun stopSpeaking() {
        stopEpoch.incrementAndGet()
        unspoken.clear()
        stream.clear()
        pendingUtterances.set(0)
        _isSpeaking.value = false

        // Cancel queued fetches before stopping the current audio.
        while (true) {
            val item = neuralQueue.tryReceive().getOrNull() ?: break
            item.audioDeferred.cancel()
        }
        runCatching {
            activePlayer?.stop()
            activePlayer?.release()
        }
        activePlayer = null
        // Neither `stop()` nor `release()` fires the player's listeners: without this the consumer waits for ever.
        playing?.let { if (it.isActive) it.resume(false) }
        tts?.stop()
    }

    fun speakOneShot(text: String) {
        stopSpeaking()
        val spoken = tr(text)
        if (spoken.length <= ONE_SHOT_MAX_CHARS) {
            enqueueSpeak(spoken)
        } else {
            // A long text is said sentence by sentence, like an answer arriving: the first one starts in a moment
            // instead of the whole text being made (and waited for) as a single piece.
            stream.resetStreamBuffer()
            stream.appendStreamingDelta(spoken)
            stream.flushStreamingBuffer()
        }
    }

    /** Adds to what is already being said (a summary right after the answer), without cutting it. */
    fun speakNext(text: String) {
        enqueueSpeak(tr(text))
    }

    fun isLearningEcho(now: Long): Boolean =
        _isSpeaking.value && now - playbackStartedAt < INTERRUPTION_GRACE_MS

    fun closeQueue() {
        neuralQueue.close()
    }

    fun shutdownTts() {
        tts?.shutdown()
        tts = null
    }

    private companion object {
        /** A text up to this long is made as one piece; a longer one, sentence by sentence. */
        const val ONE_SHOT_MAX_CHARS = 220
    }
}
