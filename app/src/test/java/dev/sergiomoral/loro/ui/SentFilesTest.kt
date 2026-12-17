package dev.sergiomoral.loro.ui

import dev.sergiomoral.loro.data.DownloadableFile
import org.junit.Assert.assertEquals
import org.junit.Test

/** C-82: the files the principal sent in one answer of the orchestrator. */
class SentFilesTest {
    private fun apk(id: String) = DownloadableFile(id = id, name = "app-play-debug.apk", filename = "app-play-debug.apk")

    @Test
    fun aFileSentAgainReplacesTheEarlierCard() {
        val merged = withSentFiles(listOf(apk("old")), listOf(apk("new")))
        assertEquals(listOf("new"), merged.map { it.id })
    }

    @Test
    fun differentFilesAreAllKept() {
        val shot = DownloadableFile(id = "s", filename = "captura.png")
        val merged = withSentFiles(listOf(shot), listOf(apk("a")))
        assertEquals(listOf("s", "a"), merged.map { it.id })
    }

    @Test
    fun theSameFileTwiceIsShownOnce() {
        val merged = withSentFiles(listOf(apk("a")), listOf(apk("a")))
        assertEquals(listOf("a"), merged.map { it.id })
    }
}
