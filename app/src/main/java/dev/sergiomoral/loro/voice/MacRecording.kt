package dev.sergiomoral.loro.voice

import android.annotation.SuppressLint
import android.media.AudioFormat
import android.media.AudioRecord
import android.media.MediaRecorder
import java.io.ByteArrayOutputStream
import java.io.IOException
import java.nio.ByteBuffer
import java.nio.ByteOrder
import kotlin.coroutines.coroutineContext
import kotlin.math.sqrt
import kotlinx.coroutines.ensureActive

private const val RECORD_RATE = 16_000
private const val BLOCK_SAMPLES = 1_600 // 100 ms
private const val BLOCK_MS = 100L
private const val MAX_RECORDING_MS = 10 * 60_000L // well under what the server accepts

/** Tells, block by block, when the person has finished speaking. */
internal class SpeechEndDetector(private val silenceMs: Long, private val startGraceMs: Long) {
    enum class State { Listening, Ended, NothingHeard }

    var heard = false
        private set
    private var floor = START_FLOOR

    /** How long it has been quiet since the last speech block. */
    var quietMs = 0L
        private set

    /** [level] is the loudness (RMS) of a block of 16-bit samples lasting [ms]. */
    fun add(level: Double, ms: Long): State {
        // Once the person has begun, soft words and dips still count as speech: asking for the same loudness as
        // to start made a quiet half sentence look like the end and cut it.
        val threshold = if (heard) maxOf(MIN_SPEECH * SOFT, floor * ABOVE_NOISE_SOFT) else maxOf(MIN_SPEECH, floor * ABOVE_NOISE)
        if (level > threshold) {
            heard = true
            quietMs = 0
        } else {
            quietMs += ms
            // The floor follows the room, not the speaker: after speech began, soft words must not raise it.
            if (!heard) floor = (floor * 0.9 + level * 0.1).coerceAtMost(MAX_FLOOR)
            else if (level < floor * NEAR_FLOOR) floor = floor * 0.99 + level * 0.01
        }
        return when {
            heard && quietMs >= silenceMs -> State.Ended
            !heard && quietMs >= startGraceMs -> State.NothingHeard
            else -> State.Listening
        }
    }

    private companion object {
        const val START_FLOOR = 200.0
        const val MAX_FLOOR = 2_000.0
        const val MIN_SPEECH = 500.0
        const val ABOVE_NOISE = 2.5
        const val SOFT = 0.6
        const val ABOVE_NOISE_SOFT = 1.6
        const val NEAR_FLOOR = 1.5
    }
}

private const val KEPT_SILENCE_MS = 400L
private const val BYTES_PER_MS = RECORD_RATE * 2 / 1000

/**
 * The wait for the end of the sentence is not speech: sending it makes the Mac decode seconds of nothing.
 * Keeps [KEPT_SILENCE_MS] of it so the last word is not cut.
 */
internal fun withoutLongSilence(pcm: ByteArray, quietMs: Long): ByteArray {
    val drop = ((quietMs - KEPT_SILENCE_MS) * BYTES_PER_MS).coerceAtLeast(0L).toInt() and 1.inv()
    return if (drop <= 0 || drop >= pcm.size) pcm else pcm.copyOf(pcm.size - drop)
}

/** 16-bit mono PCM wrapped as a WAV file, which is what the server transcribes. */
internal fun wavOf(pcm: ByteArray, rate: Int = RECORD_RATE): ByteArray {
    val header = ByteBuffer.allocate(44).order(ByteOrder.LITTLE_ENDIAN)
    header.put("RIFF".toByteArray()).putInt(36 + pcm.size).put("WAVE".toByteArray())
    header.put("fmt ".toByteArray()).putInt(16).putShort(1).putShort(1)
    header.putInt(rate).putInt(rate * 2).putShort(2).putShort(16)
    header.put("data".toByteArray()).putInt(pcm.size)
    return header.array() + pcm
}

/**
 * Records until the speaker pauses, or [stopRequested] says "that's all". Returns the WAV, or null when
 * nothing was said. The audio stays in memory: it is never written to a file.
 */
@SuppressLint("MissingPermission") // the screen asks for the microphone before dictation starts
internal suspend fun recordSpeech(
    detector: SpeechEndDetector,
    stopRequested: () -> Boolean,
    onBlock: (rms: Double) -> Unit,
): ByteArray? {
    val minimum = AudioRecord.getMinBufferSize(RECORD_RATE, AudioFormat.CHANNEL_IN_MONO, AudioFormat.ENCODING_PCM_16BIT)
    val record = AudioRecord(
        MediaRecorder.AudioSource.VOICE_RECOGNITION, RECORD_RATE, AudioFormat.CHANNEL_IN_MONO,
        AudioFormat.ENCODING_PCM_16BIT, maxOf(minimum, BLOCK_SAMPLES * 4)
    )
    try {
        if (record.state != AudioRecord.STATE_INITIALIZED) throw IOException("microphone not available")
        record.startRecording()
        val block = ShortArray(BLOCK_SAMPLES)
        val pcm = ByteArrayOutputStream()
        var elapsed = 0L
        var state = SpeechEndDetector.State.Listening
        while (state == SpeechEndDetector.State.Listening && !stopRequested() && elapsed < MAX_RECORDING_MS) {
            coroutineContext.ensureActive()
            val read = record.read(block, 0, block.size)
            if (read <= 0) throw IOException("microphone stopped")
            var squares = 0.0
            val bytes = ByteBuffer.allocate(read * 2).order(ByteOrder.LITTLE_ENDIAN)
            for (i in 0 until read) {
                squares += block[i].toDouble() * block[i]
                bytes.putShort(block[i])
            }
            pcm.write(bytes.array())
            elapsed += BLOCK_MS
            val rms = sqrt(squares / read)
            onBlock(rms)
            state = detector.add(rms, BLOCK_MS)
        }
        return if (detector.heard) wavOf(withoutLongSilence(pcm.toByteArray(), detector.quietMs)) else null
    } finally {
        runCatching { record.stop() }
        record.release()
    }
}
