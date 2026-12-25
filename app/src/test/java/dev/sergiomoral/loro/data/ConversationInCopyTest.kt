package dev.sergiomoral.loro.data

import kotlinx.serialization.json.Json
import org.junit.Assert.assertFalse
import org.junit.Assert.assertTrue
import org.junit.Test

/** 21-dic: the history says when a conversation works in a copy apart, so the top bar shows «Separate copy». */
class ConversationInCopyTest {
    private val json = Json { ignoreUnknownKeys = true; isLenient = true; coerceInputValues = true }

    @Test
    fun theHistorySaysWhenTheConversationWorksInACopy() {
        val inCopy = json.decodeFromString(ConversationMessagesResponse.serializer(),
            """{"conversation_id":"c1","messages":[],"automatic_review":false,"review_label":"","in_copy":true}""")
        assertTrue(inCopy.inCopy)
    }

    @Test
    fun anOlderServerThatDoesNotSayItMeansNoCopy() {
        val old = json.decodeFromString(ConversationMessagesResponse.serializer(), """{"conversation_id":"c1","messages":[]}""")
        assertFalse(old.inCopy)
    }
}
