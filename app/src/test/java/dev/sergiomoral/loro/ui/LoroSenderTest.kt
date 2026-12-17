package dev.sergiomoral.loro.ui

import dev.sergiomoral.loro.data.OrchestrationLiveView
import kotlinx.serialization.json.Json
import org.junit.Assert.assertEquals
import org.junit.Test

/** C-72b: the server signs its own team lines as «loro»; older servers signed them «voxnode» (compat). */
class LoroSenderTest {
    private val json = Json { ignoreUnknownKeys = true; isLenient = true }

    @Test
    fun bothSignaturesAreShownAsLoro() {
        assertEquals("Loro", liveWho("loro"))
        assertEquals("Loro", liveWho("voxnode")) // compat
    }

    @Test
    fun anOlderServerLineIsReadLikeANewOne() {
        val old = "voxnode" // compat: how servers before the rename signed the second line
        val view = json.decodeFromString(OrchestrationLiveView.serializer(), """
            {"orchestration_id": "o1", "tasks": [],
             "messages": [{"kind": "team_notice", "from": "loro", "to": "codex-1", "detail": "board_closed", "text": ""},
                          {"kind": "team_notice", "from": "$old", "to": "codex-1", "detail": "board_closed", "text": ""}]}
        """)
        assertEquals(listOf("Loro", "Loro"), view.messages.map { liveWho(it.from) })
        assertEquals(2, liveMessagesFor(view, "codex-1").size)
    }
}
