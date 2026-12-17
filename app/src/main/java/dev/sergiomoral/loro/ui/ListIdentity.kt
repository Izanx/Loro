package dev.sergiomoral.loro.ui

/**
 * Tells when the chat list is a different list. A new conversation gets its id from the server while
 * the first answer is being written: that is still the same list, and starting it over made the screen
 * blink and jump back to the end in the middle of the answer.
 */
class ListIdentity {
    private var lastId: String? = null
    private var hadUnnamedTurn = false

    /** Changes only when another conversation is opened. */
    var generation = 0
        private set

    fun observe(conversationId: String?, hasMessages: Boolean, isStreaming: Boolean = false) {
        if (conversationId != lastId) {
            val becameKnown = lastId == null && hadUnnamedTurn && hasMessages
            if (!becameKnown) generation++
            lastId = conversationId
        }
        hadUnnamedTurn = conversationId == null && hasMessages && isStreaming
    }
}
