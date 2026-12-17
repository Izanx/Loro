package dev.sergiomoral.loro.network

import kotlinx.serialization.json.JsonPrimitive
import kotlinx.serialization.json.buildJsonObject
import okhttp3.Protocol
import okhttp3.Request
import okhttp3.Response
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertNull
import org.junit.Assert.assertTrue
import org.junit.Test

/** C-72b: the headers the app sends and reads after the app was renamed Loro, and what it still accepts (compat). */
class LoroHeadersTest {
    private val request = Request.Builder().url("http://127.0.0.1:8775/status").build()

    private fun answer(vararg headers: Pair<String, String>): Response {
        val builder = Response.Builder().request(request).protocol(Protocol.HTTP_1_1).code(409).message("Conflict")
        headers.forEach { (name, value) -> builder.addHeader(name, value) }
        return builder.build()
    }

    @Test
    fun theLanguageGoesInTheLoroHeader() {
        val sent = request.withLoroLanguage("en")
        assertEquals("en", sent.header("X-Loro-Lang"))
        assertNull(sent.header("X-Vox" + "Node-Lang")) // compat: the old header is no longer sent
    }

    @Test
    fun theErrorIsReadFromTheLoroHeader() {
        assertEquals("orchestration_working", answer("X-Loro-Error" to "orchestration_working").loroErrorCode())
    }

    @Test
    fun anOlderServerErrorIsStillRead() {
        // compat: a server from before the rename sends the legacy error header.
        assertEquals("stops_orchestration", answer("X-Vox" + "Node-Error" to "stops_orchestration").loroErrorCode()) // compat
    }

    @Test
    fun theNewHeaderWinsAndNoHeaderGivesNothing() {
        val both = answer("X-Loro-Error" to "new", "X-Vox" + "Node-Error" to "old") // compat
        assertEquals("new", both.loroErrorCode())
        assertNull(answer().loroErrorCode())
    }

    @Test
    fun bothKnowledgeExportKeysAreAccepted() {
        assertTrue(isKnowledgeExport(buildJsonObject { put("loro_knowledge", JsonPrimitive(1)) }))
        assertTrue(isKnowledgeExport(buildJsonObject { put("voxnode_knowledge", JsonPrimitive(1)) })) // compat
        assertFalse(isKnowledgeExport(buildJsonObject { put("memories", JsonPrimitive(1)) }))
        assertFalse(isKnowledgeExport(null))
    }
}
