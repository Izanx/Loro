package dev.sergiomoral.loro.ui

import org.junit.Assert.assertFalse
import org.junit.Assert.assertTrue
import org.junit.Test

class CompactEnginesTest {
    @Test
    fun claudeAndAntigravityCanShortenTheirConversation() {
        assertTrue(engineCanCompact("claude"))
        assertTrue(engineCanCompact("agy"))
    }

    @Test
    fun codexOpenCodeAndConnectorsStartANewOne() {
        assertFalse(engineCanCompact("codex"))
        assertFalse(engineCanCompact("opencode"))
        assertFalse(engineCanCompact("my-connector"))
        assertFalse(engineCanCompact(""))
    }
}
