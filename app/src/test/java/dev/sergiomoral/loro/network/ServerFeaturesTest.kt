package dev.sergiomoral.loro.network

import org.junit.Assert.assertNull
import org.junit.Assert.assertTrue
import org.junit.Test

class ServerFeaturesTest {

    @Test
    fun a_server_with_everything_gets_no_notice() {
        val all = listOf("client_message_id", "pending_kind", "voice_mode", "notify_webhook")
        assertNull(ServerFeatures.notice(all))
    }

    @Test
    fun an_old_server_is_named_without_failing() {
        val notice = ServerFeatures.notice(emptyList())
        assertTrue(notice!!.contains("no tiene"))
        assertTrue(notice.contains("avisos fuera de la app"))
    }
}
