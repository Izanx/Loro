package dev.sergiomoral.loro.ui

import org.junit.Assert.assertEquals
import org.junit.Test

class ChatPlaceholderTest {
    @Test
    fun theWelcomeScreenDoesNotFlashWhileSomethingIsBeingBrought() {
        assertEquals(ChatContent.Loading, chatContent(false, startingUp = true, loadingHistory = false, refreshingAConversation = false))
        assertEquals(ChatContent.Loading, chatContent(false, startingUp = false, loadingHistory = true, refreshingAConversation = false))
        assertEquals(ChatContent.Loading, chatContent(false, startingUp = false, loadingHistory = false, refreshingAConversation = true))
    }

    @Test
    fun aNewConversationGreetsAndMessagesAlwaysWin() {
        assertEquals(ChatContent.Welcome, chatContent(false, startingUp = false, loadingHistory = false, refreshingAConversation = false))
        assertEquals(ChatContent.Messages, chatContent(true, startingUp = true, loadingHistory = true, refreshingAConversation = true))
    }
}
