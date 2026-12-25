package dev.sergiomoral.loro.voice

import android.Manifest
import android.content.Context
import android.content.pm.PackageManager
import android.media.AudioDeviceInfo
import android.media.AudioFormat
import android.media.AudioManager
import android.media.AudioRecord
import android.media.MediaRecorder
import android.media.audiofx.AcousticEchoCanceler
import android.media.audiofx.NoiseSuppressor
import android.os.Handler
import androidx.core.content.ContextCompat
import java.util.concurrent.atomic.AtomicBoolean
import kotlin.math.sqrt
import kotlinx.coroutines.CoroutineScope
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.Job
import kotlinx.coroutines.isActive
import kotlinx.coroutines.launch
import kotlinx.coroutines.withTimeoutOrNull

private val ECHOING_OUTPUTS = setOf(
    AudioDeviceInfo.TYPE_BLUETOOTH_A2DP,
    AudioDeviceInfo.TYPE_BUS,
    AudioDeviceInfo.TYPE_AUX_LINE,
    AudioDeviceInfo.TYPE_LINE_ANALOG,
    AudioDeviceInfo.TYPE_USB_ACCESSORY,
    AudioDeviceInfo.TYPE_HDMI,
)

/** Bluetooth audio, a car or external speakers: interrupting by voice would hear the answer itself. */
internal fun isEchoingOutput(types: List<Int>): Boolean = types.any { it in ECHOING_OUTPUTS }

private val PRIVATE_OUTPUTS = setOf(
    AudioDeviceInfo.TYPE_WIRED_HEADSET,
    AudioDeviceInfo.TYPE_WIRED_HEADPHONES,
    AudioDeviceInfo.TYPE_USB_HEADSET,
    AudioDeviceInfo.TYPE_BLUETOOTH_SCO,
    AudioDeviceInfo.TYPE_HEARING_AID,
)

/**
 * C-85: without headphones the answer comes out of the phone's own speaker and the microphone hears it, so your voice
 * must last longer and the first moments of each answer are ignored. With headphones a short burst is enough.
 */
internal fun interruptionNeedsCare(types: List<Int>): Boolean = types.none { it in PRIVATE_OUTPUTS }

/** Loud frames (30 ms each) in a row that count as a voice: 0.5 s over a speaker, 0.15 s with headphones. */
internal fun interruptionFrames(careful: Boolean): Int = if (careful) 17 else 5

/** The first moments of an answer are the loudest echo: they are learnt as noise, not taken as a voice. */
internal const val INTERRUPTION_GRACE_MS = 1_500L

internal class VoiceBargeInMonitor(
    private val context: Context,
    private val mainHandler: Handler,
    private val scope: CoroutineScope,
    private val isLearningEcho: (Long) -> Boolean,
) {
    private var bargeInJob: Job? = null
    @Volatile
    private var activeBargeInRecord: AudioRecord? = null

    private fun interruptionIsDelicate(): Boolean {
        val manager = context.getSystemService(Context.AUDIO_SERVICE) as? AudioManager ?: return true
        return interruptionNeedsCare(manager.getDevices(AudioManager.GET_DEVICES_OUTPUTS).map { it.type })
    }

    fun startBargeInMonitor(onVoiceDetected: () -> Unit) {
        if (bargeInJob?.isActive == true) return
        if (ContextCompat.checkSelfPermission(context, Manifest.permission.RECORD_AUDIO) != PackageManager.PERMISSION_GRANTED) {
            return
        }

        val triggered = AtomicBoolean(false)
        bargeInJob = scope.launch(Dispatchers.IO) {
            val sampleRate = 16000
            val frameSamples = 480 // 30ms
            val minBuf = AudioRecord.getMinBufferSize(
                sampleRate,
                AudioFormat.CHANNEL_IN_MONO,
                AudioFormat.ENCODING_PCM_16BIT
            )
            if (minBuf <= 0) return@launch
            val bufferSize = maxOf(minBuf, frameSamples * 2 * 4)

            val record = createBargeInAudioRecord(sampleRate, bufferSize) ?: return@launch
            activeBargeInRecord = record
            var aec: AcousticEchoCanceler? = null
            var ns: NoiseSuppressor? = null

            try {
                if (AcousticEchoCanceler.isAvailable()) {
                    aec = runCatching { AcousticEchoCanceler.create(record.audioSessionId) }.getOrNull()
                    aec?.enabled = true
                }
                if (NoiseSuppressor.isAvailable()) {
                    ns = runCatching { NoiseSuppressor.create(record.audioSessionId) }.getOrNull()
                    ns?.enabled = true
                }

                record.startRecording()
                val buf = ShortArray(frameSamples)
                val startedAt = System.currentTimeMillis()
                val detector = BargeInDetector(interruptionFrames(interruptionIsDelicate()))

                while (isActive && !triggered.get()) {
                    val read = record.read(buf, 0, buf.size)
                    if (read < 0) break
                    if (read > 0) {
                        var sumSq = 0.0
                        for (i in 0 until read) {
                            val s = buf[i].toDouble()
                            sumSq += s * s
                        }
                        val now = System.currentTimeMillis()
                        val learning = now - startedAt < 350L || isLearningEcho(now)
                        if (detector.add(sqrt(sumSq / read), learning)) triggered.set(true)
                    }
                }
            } catch (_: SecurityException) {
                // Ignore if permission was revoked
            } catch (_: Exception) {
                // Ignore audio read errors on stop/release
            } finally {
                if (activeBargeInRecord === record) {
                    activeBargeInRecord = null
                }
                runCatching { aec?.release() }
                runCatching { ns?.release() }
                runCatching { record.stop() }
                runCatching { record.release() }
            }

            if (triggered.get()) {
                mainHandler.post { onVoiceDetected() }
            }
        }
    }

    @android.annotation.SuppressLint("MissingPermission")  // asked before starting; without it runCatching gives none
    private fun createBargeInAudioRecord(sampleRate: Int, bufferSize: Int): AudioRecord? {
        val sources = intArrayOf(
            MediaRecorder.AudioSource.VOICE_COMMUNICATION,
            MediaRecorder.AudioSource.MIC
        )
        for (source in sources) {
            val candidate = runCatching {
                AudioRecord(
                    source,
                    sampleRate,
                    AudioFormat.CHANNEL_IN_MONO,
                    AudioFormat.ENCODING_PCM_16BIT,
                    bufferSize
                )
            }.getOrNull()
            if (candidate != null && candidate.state == AudioRecord.STATE_INITIALIZED) {
                return candidate
            }
            runCatching { candidate?.release() }
        }
        return null
    }

    fun stopBargeInMonitor() {
        val job = bargeInJob
        bargeInJob = null
        job?.cancel()
        runCatching { activeBargeInRecord?.stop() }
    }

    suspend fun stopBargeInMonitorAndAwait() {
        val job = bargeInJob
        stopBargeInMonitor()
        if (job != null && job.isActive) {
            // ADR-29: two open recorders make the second one hear silence on some phones, so wait longer
            // for the first to be released before the dictation starts.
            withTimeoutOrNull(250L) { job.join() } ?: withTimeoutOrNull(600L) { job.join() }
        }
    }
}
