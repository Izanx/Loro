package dev.sergiomoral.loro.voice

import android.content.Context
import android.media.AudioAttributes
import android.media.AudioFocusRequest
import android.media.AudioManager
import android.os.Build

/**
 * Audio focus for the voice (VOZ-01). While Loro talks, or during a whole Live conversation, music pauses;
 * when a call or another app takes the audio, [onLost] stops the speech; on release the music comes back.
 */
class SpeechAudioFocus(context: Context, private val onLost: () -> Unit) {
    private val audioManager = context.applicationContext.getSystemService(Context.AUDIO_SERVICE) as? AudioManager
    private var request: AudioFocusRequest? = null
    private var held = false

    private val listener = AudioManager.OnAudioFocusChangeListener { change ->
        when (change) {
            AudioManager.AUDIOFOCUS_LOSS -> {
                held = false  // gone for good: ask again next time
                onLost()
            }
            AudioManager.AUDIOFOCUS_LOSS_TRANSIENT -> onLost()
            else -> Unit  // ducking is handled by the system
        }
    }

    /** Asks for the audio to speak. Returns false if the system refuses; the speech still plays. */
    fun acquire(): Boolean {
        val manager = audioManager ?: return true
        if (held) return true
        if (Build.VERSION.SDK_INT < Build.VERSION_CODES.O) {
            held = true
            @Suppress("DEPRECATION")
            return manager.requestAudioFocus(listener, AudioManager.STREAM_MUSIC, AudioManager.AUDIOFOCUS_GAIN_TRANSIENT) ==
                AudioManager.AUDIOFOCUS_REQUEST_GRANTED
        }
        val focus = AudioFocusRequest.Builder(AudioManager.AUDIOFOCUS_GAIN_TRANSIENT)
            .setAudioAttributes(
                AudioAttributes.Builder()
                    .setUsage(AudioAttributes.USAGE_ASSISTANT)
                    .setContentType(AudioAttributes.CONTENT_TYPE_SPEECH)
                    .build()
            )
            .setOnAudioFocusChangeListener(listener)
            .build()
        request = focus
        held = manager.requestAudioFocus(focus) == AudioManager.AUDIOFOCUS_REQUEST_GRANTED
        return held
    }

    fun release() {
        val manager = audioManager ?: return
        if (!held) return
        held = false
        if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.O) {
            request?.let { manager.abandonAudioFocusRequest(it) }
            request = null
        } else {
            @Suppress("DEPRECATION")
            manager.abandonAudioFocus(listener)
        }
    }
}
