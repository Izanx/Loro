package dev.sergiomoral.loro.voice

import dev.sergiomoral.loro.ui.i18n.tr

internal class SpeechStreamBuffer(private val enqueueSpeak: (String) -> Unit) {
    private val streamBuffer = StringBuilder()
    private var inCodeBlock = false
    private var isFirstChunkInTurn = true

    private var proposalReached = false

    fun resetStreamBuffer() {
        clear()
        isFirstChunkInTurn = true
    }

    fun appendStreamingDelta(delta: String) {
        if (delta.isEmpty()) return
        VoiceTimeline.mark("first_text")
        streamBuffer.append(delta)
        processStreamBuffer(flushAll = false)
    }

    fun flushStreamingBuffer() {
        processStreamBuffer(flushAll = true)
        clear()
    }

    fun clear() {
        proposalReached = false
        streamBuffer.clear()
        inCodeBlock = false
    }

    private fun processStreamBuffer(flushAll: Boolean) {
        while (streamBuffer.isNotEmpty() && processNextChunk(flushAll)) {
            // Keep consuming complete chunks until the remaining text needs another delta.
        }
    }

    private fun processNextChunk(flushAll: Boolean): Boolean {
        val current = streamBuffer.toString()
        if (proposalReached) {
            streamBuffer.clear()
            return false
        }
        if (inCodeBlock) return skipCodeBlock(current, flushAll)

        val proposal = proposalStart(current)
        if (proposal >= 0) {
            speakNonBlank(current.substring(0, proposal))
            proposalReached = true
            streamBuffer.clear()
            return false
        }

        val openIdx = current.indexOf(CODE_FENCE)
        if (openIdx >= 0) {
            speakNonBlank(current.substring(0, openIdx))
            enqueueSpeak(tr("Check the code block on screen."))
            streamBuffer.delete(0, openIdx + CODE_FENCE.length)
            inCodeBlock = true
            return true
        }

        if (flushAll) {
            speakNonBlank(current)
            streamBuffer.clear()
            return false
        }
        return speakNextSentence(current)
    }

    private fun skipCodeBlock(current: String, flushAll: Boolean): Boolean {
        val closeIdx = current.indexOf(CODE_FENCE)
        if (closeIdx >= 0) {
            streamBuffer.delete(0, closeIdx + CODE_FENCE.length)
            inCodeBlock = false
            return true
        }
        // Keep enough characters to detect a closing fence split across two deltas.
        if (flushAll) streamBuffer.clear()
        else streamBuffer.delete(0, (current.length - (CODE_FENCE.length - 1)).coerceAtLeast(0))
        return false
    }

    private fun speakNextSentence(current: String): Boolean {
        val safeLimit = when {
            current.endsWith("``") -> current.length - 2
            current.endsWith("`") -> current.length - 1
            else -> current.length
        }
        if (safeLimit <= 0) return false
        val boundaryIdx = findSentenceBoundary(current.substring(0, safeLimit), isFirstChunkInTurn)
        if (boundaryIdx < 0) return false

        val sentence = current.substring(0, boundaryIdx + 1)
        streamBuffer.delete(0, boundaryIdx + 1)
        if (sentence.isNotBlank()) {
            isFirstChunkInTurn = false
            enqueueSpeak(sentence)
        }
        return true
    }

    private fun speakNonBlank(text: String) {
        if (text.isNotBlank()) enqueueSpeak(text)
    }

    private companion object {
        const val CODE_FENCE = "```"
    }

    private fun findSentenceBoundary(text: String, fastFirstChunk: Boolean): Int {
        // Only split on real sentence endings so prosody stays natural and fluid (no mid-sentence stops)
        val minPeriodIdx = if (fastFirstChunk) 20 else 36
        val minBreakIdx = if (fastFirstChunk) 14 else 24
        for (i in text.indices) {
            val c = text[i]
            if (c == '\n' || c == '?' || c == '!') {
                if (i >= minBreakIdx) return i
            } else if (c == '.') {
                val nextIsSpaceOrEnd = i == text.lastIndex || text[i + 1].isWhitespace()
                if (nextIsSpaceOrEnd && i >= minPeriodIdx) return i
            }
        }
        // Only split very long paragraphs (> 220 chars) at a natural clause boundary
        if (text.length >= 220) {
            for (i in text.lastIndex downTo 100) {
                val c = text[i]
                if (c == ';' || c == ':' || c == ',') return i
            }
        }
        return -1
    }
}
