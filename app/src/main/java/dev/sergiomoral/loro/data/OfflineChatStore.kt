package dev.sergiomoral.loro.data

import android.content.Context
import java.io.File
import java.security.MessageDigest
import java.util.UUID

/** Most conversations kept offline per node (the most recently opened ones). */
const val OFFLINE_MAX_CONVERSATIONS = 20

/**
 * The encrypted offline copy of the latest conversations (UX-8): one file per node and conversation under [root],
 * named by a hash so no id or path leaks into the file system. Does file work: call it off the main thread.
 */
class OfflineChatStore(
    private val root: File,
    private val cipher: OfflineChatCipher,
    private val maxConversations: Int = OFFLINE_MAX_CONVERSATIONS,
    private val now: () -> Long = System::currentTimeMillis,
) {
    private fun nodeFolder(nodeId: String) = File(root, hash(nodeId))
    private fun file(nodeId: String, conversationId: String) = File(nodeFolder(nodeId), hash(conversationId) + ".bin")

    /** Replaces the copy of a conversation with [messages] and forgets the oldest ones beyond the limit. */
    @Synchronized
    fun save(nodeId: String, conversationId: String, messages: List<ChatMessage>) {
        if (nodeId.isBlank() || conversationId.isBlank()) return
        if (offlineWorthKeeping(messages).isEmpty()) return
        val data = cipher.encrypt(encodeOfflineChat(messages)) ?: return
        val target = file(nodeId, conversationId)
        runCatching {
            target.parentFile?.mkdirs()
            val temp = File(target.parentFile, target.name + ".tmp")
            temp.writeBytes(data)
            if (!temp.renameTo(target)) { target.delete(); temp.renameTo(target) }
            target.setLastModified(now())
            prune(nodeId)
        }
    }

    /** The saved messages, or null when there is no copy or it cannot be read; a damaged copy is deleted. */
    @Synchronized
    fun load(nodeId: String, conversationId: String): List<ChatMessage>? {
        val source = file(nodeId, conversationId)
        if (!source.isFile) return null
        val messages = runCatching { source.readBytes() }.getOrNull()
            ?.let(cipher::decrypt)
            ?.let { decodeOfflineChat(it) { UUID.randomUUID().toString() } }
        if (messages == null) source.delete()
        return messages
    }

    fun has(nodeId: String, conversationId: String): Boolean = file(nodeId, conversationId).isFile

    @Synchronized
    fun delete(nodeId: String, conversationId: String) {
        file(nodeId, conversationId).delete()
    }

    /** Forgets everything of one node (it was removed or its session closed). */
    @Synchronized
    fun deleteNode(nodeId: String) {
        nodeFolder(nodeId).deleteRecursively()
    }

    @Synchronized
    fun clear() {
        root.deleteRecursively()
    }

    private fun prune(nodeId: String) {
        val copies = nodeFolder(nodeId).listFiles { f -> f.name.endsWith(".bin") }.orEmpty()
        copies.sortedByDescending { it.lastModified() }.drop(maxConversations).forEach { it.delete() }
    }

    private fun hash(id: String): String =
        MessageDigest.getInstance("SHA-256").digest(id.toByteArray()).joinToString("") { "%02x".format(it) }.take(32)

    companion object {
        @Volatile private var shared: OfflineChatStore? = null

        /** The one store of the app, encrypted with the Keystore key. */
        fun of(context: Context): OfflineChatStore = shared ?: synchronized(this) {
            shared ?: OfflineChatStore(
                File(context.applicationContext.filesDir, "offline_chat"),
                OfflineChatCipher(TokenCrypto::getOrCreateKey),
            ).also { shared = it }
        }
    }
}
