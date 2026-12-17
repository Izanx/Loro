package dev.sergiomoral.loro.voice

import android.media.AudioDeviceInfo
import org.junit.Assert.assertFalse
import org.junit.Assert.assertTrue
import org.junit.Test

class EchoingOutputTest {
    @Test
    fun carsAndBluetoothSpeakersCannotBeInterruptedByVoice() {
        assertTrue(isEchoingOutput(listOf(AudioDeviceInfo.TYPE_BUILTIN_SPEAKER, AudioDeviceInfo.TYPE_BLUETOOTH_A2DP)))
        assertTrue(isEchoingOutput(listOf(AudioDeviceInfo.TYPE_BUS)))
        assertFalse(isEchoingOutput(listOf(AudioDeviceInfo.TYPE_BUILTIN_SPEAKER, AudioDeviceInfo.TYPE_BUILTIN_EARPIECE)))
        assertFalse(isEchoingOutput(listOf(AudioDeviceInfo.TYPE_WIRED_HEADSET)))
    }

    @Test
    fun overTheSpeakerTheInterruptionIsStricterThanWithHeadphones() {
        val speaker = listOf(AudioDeviceInfo.TYPE_BUILTIN_SPEAKER, AudioDeviceInfo.TYPE_BUILTIN_EARPIECE)
        val headphones = listOf(AudioDeviceInfo.TYPE_BUILTIN_SPEAKER, AudioDeviceInfo.TYPE_WIRED_HEADSET)
        assertTrue(interruptionNeedsCare(speaker))
        assertFalse(interruptionNeedsCare(headphones))
        assertFalse(interruptionNeedsCare(listOf(AudioDeviceInfo.TYPE_USB_HEADSET)))
        // 0.5 s of voice over the speaker, 0.15 s with headphones.
        assertTrue(interruptionFrames(true) * 30 >= 500)
        assertTrue(interruptionFrames(false) * 30 <= 150)
    }
}
