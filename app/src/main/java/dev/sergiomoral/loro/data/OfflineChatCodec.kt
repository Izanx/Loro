package dev.sergiomoral.loro.data

import kotlinx.serialization.Serializable
import kotlinx.serialization.encodeToString
import kotlinx.serialization.json.Json

/** Most messages kept per conversation in the offline copy (the latest ones). */
const val OFFLINE_MAX_MESSAGES = 300

private const val OFFLINE_MAX_OUTPUT_CHARS = 4000
private val offlineJson = Json { ignoreUnknownKeys = true }

@Serializable
internal data class OfflineStep(
    val index: Int = 0,
    val title: String = "",
    val detail: String = "",
    val output: String = "",
    val isDone: Boolean = true,
    val kind: String = "tool",
    val toolName: String = "",
    val rawDetail: String = "",
    val paths: List<String> = emptyList(),
    val command: String = "",
    val exitCode: Int? = null,
    val phase: String = "",
    val startedMs: Long = 0L,
    val endedMs: Long = 0L,
)

/** What the copy keeps of a message: text, essential steps and the cards under it, never binary attachments, images or
 *  secrets. What waits for an answer (questions, changes to apply) is not kept: only the server knows if it still does. */
@Serializable
internal data class OfflineMessage(
    val role: String = "ASSISTANT",
    val text: String = "",
    val steps: List<OfflineStep> = emptyList(),
    /** Images and files of the owner, names only: the files themselves stay on the Mac. */
    val fileNames: List<String> = emptyList(),
    /** Files the agent sent: their card, which downloads from the Mac. */
    val files: List<DownloadableFile> = emptyList(),
    val checklist: List<ChecklistStep> = emptyList(),
    val subagents: List<SubagentBadge> = emptyList(),
    val artifacts: List<ArtifactRef> = emptyList(),
    val proof: ProofBook? = null,
    val contract: TaskContract? = null,
    val tokensUsed: Long? = null,
    val processedTokensUsed: Long? = null,
    val durationSeconds: Int? = null,
    val createdMs: Long = 0L,
    val compacted: Boolean = false,
    val turnOutcome: ChatTurnOutcome? = null,
    val errorKind: String = "",
)

@Serializable
internal data class OfflineChat(val version: Int = 1, val messages: List<OfflineMessage> = emptyList())

private fun AgentStep.toOffline() = OfflineStep(
    index, title, detail, output.take(OFFLINE_MAX_OUTPUT_CHARS), isDone, kind, toolName, rawDetail, paths, command,
    exitCode, phase, startedMs, endedMs,
)

private fun OfflineStep.toStep() = AgentStep(
    index = index, title = title, detail = detail, output = output, isDone = true, kind = kind, toolName = toolName,
    rawDetail = rawDetail, paths = paths, command = command, exitCode = exitCode, phase = phase,
    startedMs = startedMs, endedMs = endedMs,
)

/** Messages worth keeping: finished ones, not the system banners, the last [OFFLINE_MAX_MESSAGES] of them. */
internal fun offlineWorthKeeping(messages: List<ChatMessage>): List<ChatMessage> =
    messages.filter { !it.isStreaming && it.role != MessageRole.SYSTEM }.takeLast(OFFLINE_MAX_MESSAGES)

internal fun encodeOfflineChat(messages: List<ChatMessage>): ByteArray {
    val stored = offlineWorthKeeping(messages).map { m ->
        OfflineMessage(
            role = m.role.name, text = m.text, steps = m.steps.map { it.toOffline() },
            fileNames = m.imageNames + m.remoteImageUrls.map { it.second },
            files = m.downloadableFiles, checklist = m.checklist, subagents = m.subagents, artifacts = m.artifacts,
            proof = m.proof, contract = m.contract,
            tokensUsed = m.tokensUsed, processedTokensUsed = m.processedTokensUsed,
            durationSeconds = m.durationSeconds, createdMs = m.createdMs, compacted = m.compacted,
            turnOutcome = m.turnOutcome, errorKind = m.errorKind,
        )
    }
    return offlineJson.encodeToString(OfflineChat(messages = stored)).toByteArray(Charsets.UTF_8)
}

internal fun decodeOfflineChat(raw: ByteArray, newId: () -> String): List<ChatMessage>? = runCatching {
    offlineJson.decodeFromString<OfflineChat>(String(raw, Charsets.UTF_8)).messages.map { m ->
        ChatMessage(
            id = newId(), role = MessageRole.entries.firstOrNull { it.name == m.role } ?: MessageRole.ASSISTANT,
            text = m.text, steps = m.steps.map { it.toStep() }, imageNames = m.fileNames, restoredFromHistory = true,
            downloadableFiles = m.files, checklist = m.checklist, subagents = m.subagents, artifacts = m.artifacts,
            proof = m.proof, contract = m.contract,
            tokensUsed = m.tokensUsed, processedTokensUsed = m.processedTokensUsed,
            durationSeconds = m.durationSeconds, createdMs = m.createdMs, compacted = m.compacted,
            turnOutcome = m.turnOutcome, errorKind = m.errorKind,
        )
    }
}.getOrNull()
