package dev.sergiomoral.loro.ui

import org.junit.Assert.assertEquals
import org.junit.Test

class ListIdentityTest {
    @Test
    fun aNewChatGettingItsIdKeepsTheSameList() {
        val identity = ListIdentity()
        identity.observe(null, hasMessages = false)
        val start = identity.generation
        identity.observe(null, hasMessages = true, isStreaming = true) // the user's message and the answer being written
        identity.observe("abc", hasMessages = true) // the server names the conversation
        assertEquals(start, identity.generation)
    }

    @Test
    fun openingFromWelcomeResetsTheListWhenHistoryIsAlreadyAvailable() {
        val identity = ListIdentity()
        identity.observe(null, hasMessages = false)
        val start = identity.generation
        identity.observe("abc", hasMessages = true)
        assertEquals(start + 1, identity.generation)
    }

    @Test
    fun openingAnotherConversationIsAnotherList() {
        val identity = ListIdentity()
        identity.observe("abc", hasMessages = true)
        val first = identity.generation
        identity.observe("def", hasMessages = true)
        assertEquals(first + 1, identity.generation)
        identity.observe(null, hasMessages = false) // a new chat
        assertEquals(first + 2, identity.generation)
    }
}
