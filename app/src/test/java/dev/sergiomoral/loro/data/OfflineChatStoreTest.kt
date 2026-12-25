package dev.sergiomoral.loro.data

import java.io.File
import javax.crypto.KeyGenerator
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertNotNull
import org.junit.Assert.assertNull
import org.junit.Assert.assertTrue
import org.junit.Rule
import org.junit.Test
import org.junit.rules.TemporaryFolder

class OfflineChatStoreTest {
    @get:Rule val folder = TemporaryFolder()

    private val key = KeyGenerator.getInstance("AES").apply { init(256) }.generateKey()
    private val cipher = OfflineChatCipher { key }
    private var clock = 1000L

    private fun store(max: Int = 20) = OfflineChatStore(File(folder.root, "offline"), cipher, max) { clock++ }

    private fun chat(vararg texts: String) = texts.mapIndexed { i, t ->
        ChatMessage(id = "m$i", role = if (i % 2 == 0) MessageRole.USER else MessageRole.ASSISTANT, text = t)
    }

    @Test fun cipherRoundTripsAndRejectsOtherKeyOrDamage() {
        val sealed = cipher.encrypt("hello".toByteArray())!!
        // The format: a 12-byte IV, the ciphertext and a 16-byte tag (the Keystore picks the IV itself).
        assertEquals(12 + 5 + 16, sealed.size)
        assertEquals("hello", String(cipher.decrypt(sealed)!!))
        assertNull(OfflineChatCipher { KeyGenerator.getInstance("AES").apply { init(256) }.generateKey() }.decrypt(sealed))
        sealed[sealed.size - 1] = (sealed.last() + 1).toByte()
        assertNull(cipher.decrypt(sealed))
        assertNull(cipher.decrypt(ByteArray(5)))
    }

    @Test fun savesEncryptedAndLoadsBack() {
        val s = store()
        val steps = listOf(AgentStep(index = 0, title = "Ran tests", output = "ok", isDone = true, command = "pytest"))
        s.save("node", "c1", chat("secret question", "answer").let { it.dropLast(1) + it.last().copy(steps = steps, tokensUsed = 5) })
        val raw = File(folder.root, "offline").walkTopDown().filter { it.isFile }.first().readBytes()
        assertFalse(String(raw).contains("secret question"))
        val loaded = s.load("node", "c1")!!
        assertEquals(listOf("secret question", "answer"), loaded.map { it.text })
        assertEquals(MessageRole.ASSISTANT, loaded[1].role)
        assertEquals("pytest", loaded[1].steps.single().command)
        assertEquals(5L, loaded[1].tokensUsed)
    }

    @Test fun reopeningShowsTheSentFilesAndTheCardsOfTheAnswer() {
        val s = store()
        val answer = ChatMessage(
            id = "a", role = MessageRole.ASSISTANT, text = "Here it is",
            downloadableFiles = listOf(DownloadableFile(id = "f1", filename = "app.apk", size = 9)),
            proof = ProofBook(claims = listOf(ProofClaim(kind = "tests", state = "verified"))),
            contract = TaskContract(),
        )
        s.save("n", "c", listOf(answer))
        val loaded = s.load("n", "c")!!.single()
        assertEquals(answer.downloadableFiles, loaded.downloadableFiles)
        assertEquals(answer.proof, loaded.proof)
        assertEquals(answer.contract, loaded.contract)
        assertTrue(loaded.imageNames.isEmpty())
    }

    @Test fun aCopySavedByAnOlderVersionStillOpens() {
        val old = """{"version":1,"messages":[{"role":"ASSISTANT","text":"hi","fileNames":["app.apk"]}]}"""
        val loaded = decodeOfflineChat(old.toByteArray()) { "id" }!!.single()
        assertEquals(listOf("app.apk"), loaded.imageNames)
        assertNull(loaded.proof)
    }

    @Test fun skipsStreamingAndSystemMessagesAndKeepsOnlyTheLast300() {
        val s = store()
        val many = (0 until 350).map { ChatMessage(id = "$it", role = MessageRole.USER, text = "t$it") } +
            ChatMessage(id = "s", role = MessageRole.SYSTEM, text = "banner") +
            ChatMessage(id = "x", role = MessageRole.ASSISTANT, text = "partial", isStreaming = true)
        s.save("n", "c", many)
        val loaded = s.load("n", "c")!!
        assertEquals(OFFLINE_MAX_MESSAGES, loaded.size)
        assertEquals("t349", loaded.last().text)
        assertEquals("t50", loaded.first().text)
    }

    @Test fun keepsOnlyTheMostRecentConversationsPerNode() {
        val s = store(max = 3)
        listOf("a", "b", "c", "d").forEach { s.save("n", it, chat("hi $it")) }
        s.save("other", "z", chat("hi"))
        assertNull(s.load("n", "a"))
        assertNotNull(s.load("n", "b"))
        s.save("n", "b", chat("hi b again"))
        s.save("n", "e", chat("hi e"))
        assertNull(s.load("n", "c"))
        assertTrue(s.has("n", "b"))
        assertTrue(s.has("other", "z"))
    }

    @Test fun deletesOneConversationOneNodeOrEverything() {
        val s = store()
        s.save("n1", "a", chat("x")); s.save("n1", "b", chat("x")); s.save("n2", "a", chat("x"))
        s.delete("n1", "a")
        assertFalse(s.has("n1", "a")); assertTrue(s.has("n1", "b"))
        s.deleteNode("n1")
        assertFalse(s.has("n1", "b")); assertTrue(s.has("n2", "a"))
        s.clear()
        assertFalse(s.has("n2", "a"))
    }

    @Test fun aDamagedCopyIsDroppedAndNothingEmptyIsSaved() {
        val s = store()
        s.save("n", "c", chat("x"))
        File(folder.root, "offline").walkTopDown().filter { it.isFile }.forEach { it.writeBytes(ByteArray(40)) }
        assertNull(s.load("n", "c"))
        assertFalse(s.has("n", "c"))
        s.save("n", "empty", emptyList())
        assertFalse(s.has("n", "empty"))
    }
}
