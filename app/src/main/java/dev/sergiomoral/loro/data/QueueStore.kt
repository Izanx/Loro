package dev.sergiomoral.loro.data

import android.content.Context
import kotlinx.serialization.json.decodeFromJsonElement
import kotlinx.serialization.json.jsonArray
import android.net.Uri
import java.io.File
import kotlinx.serialization.Serializable
import kotlinx.serialization.encodeToString
import kotlinx.serialization.json.Json

@Serializable
internal data class StoredAttachment(
    val uri: String,
    val filename: String,
    val isImage: Boolean = false,
    val serverId: String? = null,
)

/** What is kept of a queued prompt (CONV-02). */
@Serializable
internal data class StoredPrompt(
    val prompt: String,
    val conversationId: String? = null,
    val engine: String = "",
    val nodeId: String = "",
    val workdir: String = "",
    val wasVoice: Boolean = false,
    val id: String = "",
    val attachments: List<StoredAttachment> = emptyList(),
    val model: String? = null,
    val mode: String? = null,
    val effort: String? = null,
)

private val queueJson = Json { ignoreUnknownKeys = true }  // ADR-15: a field added by a newer version must not empty the queue

internal fun encodeQueue(queue: List<StoredPrompt>): String = queueJson.encodeToString(queue)

/** Entry by entry: one damaged prompt is lost, not the whole queue. */
internal fun decodeQueue(raw: String): List<StoredPrompt> {
    val entries = runCatching { queueJson.parseToJsonElement(raw).jsonArray }.getOrNull() ?: return emptyList()
    return entries.mapNotNull { runCatching { queueJson.decodeFromJsonElement<StoredPrompt>(it) }.getOrNull() }
}

/**
 * The queue on disk. The permission to read a picked file ends with the process, so every attachment not yet
 * uploaded is copied into the app's own storage; copies nobody references any more are deleted.
 */
class QueueStore(private val context: Context) {
    private val prefs = context.getSharedPreferences("loro_queue", Context.MODE_PRIVATE)
    private val folder = File(context.filesDir, "queue")

    fun load(): List<QueuedPrompt> = decodeQueue(prefs.getString("queue", "[]").orEmpty()).map { stored ->
        QueuedPrompt(
            id = stored.id.ifBlank { java.util.UUID.randomUUID().toString() },
            prompt = stored.prompt, conversationId = stored.conversationId, engine = stored.engine,
            nodeId = stored.nodeId, workdir = stored.workdir, wasVoice = stored.wasVoice, held = true,
            model = stored.model, mode = stored.mode, effort = stored.effort,
            attachments = stored.attachments.map {
                PendingAttachment(Uri.parse(it.uri), it.filename, it.isImage, it.serverId)
            },
        )
    }

    /** Does file work: call it off the main thread. */
    fun save(queue: List<QueuedPrompt>) {
        val kept = mutableSetOf<String>()
        val stored = queue.map { item ->
            StoredPrompt(
                item.prompt, item.conversationId, item.engine, item.nodeId, item.workdir, item.wasVoice, item.id,
                item.attachments.mapIndexedNotNull { index, attachment -> keep(item.id, index, attachment, kept) },
                item.model, item.mode, item.effort,
            )
        }
        prefs.edit().putString("queue", encodeQueue(stored)).apply()
        folder.listFiles()?.filterNot { it.name in kept }?.forEach { it.delete() }
    }

    private fun keep(promptId: String, index: Int, attachment: PendingAttachment, kept: MutableSet<String>): StoredAttachment? {
        val uri = if (attachment.serverId != null) {
            attachment.localUri
        } else {
            val copy = File(folder, "$promptId-$index")
            val copied = attachment.localUri == Uri.fromFile(copy) || runCatching {
                folder.mkdirs()
                context.contentResolver.openInputStream(attachment.localUri)!!.use { input ->
                    copy.outputStream().use { input.copyTo(it) }
                }
            }.isSuccess
            if (!copied) return null
            kept += copy.name
            Uri.fromFile(copy)
        }
        return StoredAttachment(uri.toString(), attachment.filename, attachment.isImage, attachment.serverId)
    }
}
