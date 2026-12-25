package dev.sergiomoral.loro.data

import kotlinx.serialization.SerialName
import kotlinx.serialization.Serializable

@Serializable
data class ChecklistStep(
    val title: String = "",
    val status: String = "pending"
)

@Serializable
data class QuestionItem(
    val question: String = "",
    val options: List<String> = emptyList(),
    @SerialName("is_multi_select") val isMultiSelect: Boolean = false,
    /** C-44: the option the agent recommends (empty when none). */
    val recommended: String = "",
    /** C-44: the agent also accepts an answer in the user's own words, written in the composer. */
    @SerialName("allow_free_text") val allowFreeText: Boolean = false,
)

/** The last thing a subagent did: a tool already worded by the server, with its file or command. */
@Serializable
data class SubagentAction(
    val label: String = "",
    val detail: String = "",
    @SerialName("tool_name") val toolName: String = "",
)

/**
 * A subagent of a turn (the `subagent` event, `active_run.subagents` and the `subagents` of a history message, all the
 * same shape). Every field after [stepCount] is new (SUB-1) and optional, so an older server still parses.
 */
@Serializable
data class SubagentBadge(
    val id: String = "",
    val role: String = "",
    @SerialName("type_name") val typeName: String = "",
    val done: Boolean = false,
    val detail: String = "",
    @SerialName("step_count") val stepCount: Int = 0,
    /** "running" | "done" | "failed"; blank when the server predates it (then [done] says). */
    val state: String = "",
    @SerialName("started_at") val startedAt: String? = null,
    @SerialName("ended_at") val endedAt: String? = null,
    @SerialName("last_action") val lastAction: SubagentAction? = null,
    @SerialName("tool_count") val toolCount: Int = 0,
    val tokens: Long = 0,
    /** Its final report (4000 characters at most), only once it ended. */
    val report: String? = null,
    @SerialName("report_truncated") val reportTruncated: Boolean = false,
) {
    val running: Boolean get() = if (state.isNotBlank()) state == "running" else !done
    val failed: Boolean get() = state == "failed"
}

@Serializable
data class ArtifactRef(
    val path: String = "",
    val name: String = ""
)

@Serializable
data class ArtifactContentResponse(
    val path: String = "",
    val name: String = "",
    val content: String = ""
)

@Serializable
data class UploadedImage(
    val id: String,
    val filename: String,
    val path: String = ""
)

@Serializable
data class UploadResponse(
    val images: List<UploadedImage> = emptyList()
)

@Serializable
data class DownloadableFile(
    val id: String,
    val name: String = "",
    val filename: String = "",
    val size: Long = 0,
    @SerialName("is_image") val isImage: Boolean = false,
    val url: String = ""
) {
    val displayName: String get() = filename.ifBlank { name }.ifBlank { id }
    val looksLikeImage: Boolean
        get() = isImage || displayName.lowercase().let {
            it.endsWith(".png") || it.endsWith(".jpg") || it.endsWith(".jpeg") || it.endsWith(".webp") || it.endsWith(".gif")
        }
}

@Serializable
data class CompactHint(
    val percent: Int = 0,
    val tokens: Long = 0,
    @SerialName("can_compact") val canCompact: Boolean = false,
    val engine: String = "",
)

/** How full the conversation's window is after a turn (the meter next to the model). */
@Serializable
data class ContextGauge(
    val tokens: Long = 0,
    val window: Long = 0,
    val percent: Int = 0,
) {
    /** From here the conversation gets expensive and slow: worth compacting. */
    val needsCompaction: Boolean get() = percent >= 70 || tokens >= 200_000
}

@Serializable
data class SandboxDraft(
    val id: String = "",
    val files: List<String> = emptyList(),
    val diff: String = "",
    val state: String? = null,
    /** Set when the changes were left in a Git branch instead of waiting for approval. */
    val branch: String = "",
    @SerialName("branch_failed") val branchFailed: Boolean = false,
) {
    val needsApproval: Boolean get() = branch.isEmpty()
}

@Serializable
data class WsEvent(
    val type: String,
    /** The turn began with the saved state of the task (first event and end of the turn). */
    @SerialName("task_state_resumed") val taskStateResumed: Boolean = false,
    @SerialName("conversation_id") val conversationId: String? = null,
    val model: String? = null,
    val workdir: String? = null,
    val text: String? = null,
    val state: String? = null,
    @SerialName("step_state") val stepState: String? = null,
    @SerialName("step_index") val stepIndex: Int? = null,
    @SerialName("tool_name") val toolName: String? = null,
    /** `loop_suspected`: how many times the same command failed the same way. */
    val count: Int? = null,
    val label: String? = null,
    val detail: String? = null,
    val output: String? = null,
    val response: String? = null,
    val attachments: List<DownloadableFile> = emptyList(),
    val usage: UsageInfo? = null,
    @SerialName("duration_seconds") val durationSeconds: Double? = null,
    val message: String? = null,
    val steps: List<ChecklistStep> = emptyList(),
    val questions: List<QuestionItem> = emptyList(),
    val role: String? = null,
    val id: String? = null,
    val seq: Int? = null,
    val level: String? = null,
    @SerialName("type_name") val typeName: String? = null,
    val done: Boolean? = null,
    @SerialName("step_count") val stepCount: Int? = null,
    /** `subagent` (SUB-1): the rest of its state; `status` of a tool: when it began and ended (ISO). */
    @SerialName("started_at") val startedAt: String? = null,
    @SerialName("ended_at") val endedAt: String? = null,
    @SerialName("last_action") val lastAction: SubagentAction? = null,
    @SerialName("tool_count") val toolCount: Int? = null,
    val tokens: Long? = null,
    val report: String? = null,
    @SerialName("report_truncated") val reportTruncated: Boolean? = null,
    val path: String? = null,
    val name: String? = null,
    @SerialName("request_id") val requestId: String? = null,
    /** `permission_resolved`: what was answered, maybe on another device. */
    val approved: Boolean? = null,
    /** `permission_resolved`: why it was answered without the user ("unanswered": nobody did in time, 72). */
    val code: String? = null,
    /** Orchestration events: "principal" or "executor" (72: an executor's permission names its engine). */
    @SerialName("agent_role") val agentRole: String? = null,
    /** 72, `permission_request` of an executor: its engine and the order its task started in. */
    @SerialName("executor_engine") val executorEngine: String? = null,
    @SerialName("ask_order") val askOrder: Int? = null,
    /** UX-1, `permission_request`: the whole command, why the agent asks, and whether a rejection note is heard. */
    val full: String? = null,
    @SerialName("can_explain") val canExplain: Boolean = false,
    /** `accepted`: the server already had this send. */
    val duplicate: Boolean = false,
    val title: String? = null,
    val paths: List<String> = emptyList(),
    val command: String? = null,
    @SerialName("exit_code") val exitCode: Int? = null,
    @SerialName("turn_id") val turnId: String? = null,
    /** On errors: "quota" | "auth" | "other" | "unknown" (server/loro_api/quota_errors.py). */
    @SerialName("error_kind") val errorKind: String? = null,
    /** On errors: the agent ran commands or edited files before failing. */
    @SerialName("had_effects") val hadEffects: Boolean = false,
    /** On done of a task: how its tests, lint and build went, in a sentence. */
    @SerialName("spoken_checks") val spokenChecks: String? = null,
    /** "It took 2 minutes." for a turn over a minute, said after the answer. */
    @SerialName("spoken_took") val spokenTook: String? = null,
    /** On errors: the conversation could go on in a new one that works in a copy. */
    @SerialName("can_copy") val canCopy: Boolean = false,
    /** On done of a read-only turn (its project was busy): the agent needs to change files (C-32). */
    @SerialName("needs_write") val needsWrite: Boolean = false,
    /** On done: the conversation fills much of the model's memory. */
    @SerialName("compact_hint") val compactHint: CompactHint? = null,
    /** On done: how full the model's window is. */
    @SerialName("context_usage") val contextUsage: dev.sergiomoral.loro.data.ContextGauge? = null,
    /** On done: "edits" | "turns" when the conversation looks like sustained work. */
    @SerialName("task_suggestion") val taskSuggestion: String? = null,
    /** On done: memories the agent proposed this turn, stored as pending for the user to review. */
    @SerialName("memory_proposals") val memoryProposals: List<MemoryEntry> = emptyList(),
    @SerialName("skill_proposals") val skillProposals: List<SkillProposal> = emptyList(),
    /** On done: other things the agent left for the owner to review, such as a proposed orchestrator profile (C-54). */
    @SerialName("owner_notices") val ownerNotices: List<OwnerNotice> = emptyList(),
    /** On done: the proof book of the answer (the checks it claimed and what proves them). */
    val proof: ProofBook? = null,
    /** On done: the task contract as this turn left it (Loro ran its commands). */
    val contract: TaskContract? = null,
    /** `owner_notice` (C-59): one notice for the owner, whatever chat is on screen (an engine out of quota). */
    val notice: OwnerNotice? = null,
    val sandbox: SandboxDraft? = null,
    /** `queue`: the waiting messages. `activity`: what each conversation is doing. Decoded by type. */
    val items: kotlinx.serialization.json.JsonArray = kotlinx.serialization.json.JsonArray(emptyList()),
    /** `queue`: why it is not going out ("" when it is). */
    val paused: String = "",
    /** `queue_started`: the queued message the server is sending now. */
    val item: ServerQueueItem? = null,
    /** Several turns can work at once: socket events carry the id of the send (or queued message) of theirs. */
    @SerialName("stream_id") val streamId: String? = null,
    /** `orchestration_update`: whose background work ended; `running` when the principal is already reading the report. */
    @SerialName("orchestration_id") val orchestrationId: String? = null,
    /** `team` (64): the executors of that orchestration working in the background now. */
    val team: List<TeamRow> = emptyList(),
    /** `accepted`: which send. */
    @SerialName("client_message_id") val clientMessageId: String? = null,
    /** `retrying` (UX-5): false once the retried request answered. */
    val active: Boolean? = null,
    /** `retrying`: why the engine retries ("rate_limit", "overloaded", "server_error"…). */
    val reason: String? = null,
    val attempt: Int? = null,
    @SerialName("max_retries") val maxRetries: Int? = null,
    @SerialName("error_status") val errorStatus: Int? = null,
)

@Serializable
data class ServerQueueAttachment(
    val id: String,
    val filename: String = "",
    @SerialName("is_image") val isImage: Boolean = false,
)

/** A message waiting in the server's queue, shared with the web (CONV-02). */
@Serializable
data class ServerQueueItem(
    val id: String,
    val prompt: String,
    val engine: String = "",
    val workdir: String = "",
    @SerialName("conversation_id") val conversationId: String? = null,
    val model: String? = null,
    val mode: String? = null,
    val effort: String? = null,
    val attachments: List<ServerQueueAttachment> = emptyList(),
    @SerialName("voice_mode") val voiceMode: Boolean = false,
    /** Only when sending: keep it waiting until the user lets the queue go on. */
    val hold: Boolean = false,
    /** The user holds this one back; the server sends the others. */
    val paused: Boolean = false,
    /** UX-12: why it waits, as the server's code (empty when it is about to go out or the server is older). */
    @SerialName("waiting_for") val waitingFor: String = "",
)

data class AgentStep(
    val index: Int,
    val title: String,
    val detail: String = "",
    val output: String = "",
    val isDone: Boolean = false,
    val kind: String = "tool",
    val toolName: String = "",
    val rawDetail: String = "",
    val paths: List<String> = emptyList(),
    val command: String = "",
    val exitCode: Int? = null,
    /** C-93: stable identity of an executor's live step (task + attempt + step); blank for the other steps. */
    val key: String = "",
    val phase: String = "",
    /** Orchestrator: the task whose report and conversation can be opened. */
    val delegationId: String = "",
    /** Orchestrator (68): how that task ended, as the server's code; null when the report does not carry one. */
    val taskStatus: String? = null,
    /** CAP-11: an orchestrator event line ([kind] "event"): "success", "warning", "error" or "" for its colour. */
    val tone: String = "",
    /** CAP-11: what follows the line, muted (the model that ran and its tokens). */
    val note: String = "",
    /** When the step began and last moved (epoch ms); 0 when unknown. */
    val startedMs: Long = 0L,
    val endedMs: Long = 0L,
    /** The final review's real steps, folded inside its one step (kind "review"); empty for any other step. */
    val children: List<AgentStep> = emptyList(),
)

enum class MessageRole {
    USER, ASSISTANT, SYSTEM
}

data class PermissionRequestInfo(
    val requestId: String = "",
    val toolName: String = "",
    val detail: String = "",
    val title: String = "",
    val resolved: Boolean? = null,
    /** The answer is on its way: the buttons wait until the Mac confirms it (or says why not). */
    val sending: Boolean = false,
    /** 72: the name of the executor's engine when a delegated executor asks; blank for the chat's own agent. */
    val asker: String = "",
    /** 72: the order its task started in; several executors waiting are shown in this order. */
    val order: Int = 0,
    /** 72: denied because nobody answered in time. */
    val unanswered: Boolean = false,
    /** UX-1: the whole command, why the agent asks and the paths it touches, shown on demand before approving. */
    val full: String = "",
    val reason: String = "",
    val paths: List<String> = emptyList(),
    /** UX-1: the engine hears a note on a rejection («Reject and say what to do»). */
    val canExplain: Boolean = false,
)

@Serializable
enum class ChatTurnOutcome { DONE, CANCELLED, ERROR, QUOTA }

data class ChatMessage(
    val id: String,
    val role: MessageRole,
    val text: String,
    val isStreaming: Boolean = false,
    val statusHint: String? = null,
    val steps: List<AgentStep> = emptyList(),
    val editedFiles: List<String> = emptyList(),
    val imageNames: List<String> = emptyList(),
    val imageUris: List<android.net.Uri> = emptyList(),
    val remoteImageUrls: List<Pair<String, String>> = emptyList(),
    val downloadableFiles: List<DownloadableFile> = emptyList(),
    val tokensUsed: Long? = null,
    val processedTokensUsed: Long? = null,
    val durationSeconds: Int? = null,
    /** When the running turn began (epoch ms), for the live stopwatch; 0 when unknown. */
    val turnStartedMs: Long = 0L,
    /** When the message was sent or finished (epoch ms); 0 when the server gave no time. */
    val createdMs: Long = System.currentTimeMillis(),
    val checklist: List<ChecklistStep> = emptyList(),
    val questions: List<QuestionItem> = emptyList(),
    val subagents: List<SubagentBadge> = emptyList(),
    val artifacts: List<ArtifactRef> = emptyList(),
    val permissionRequest: PermissionRequestInfo? = null,
    /** 72: requests of other executors waiting behind [permissionRequest], in the order of their tasks. */
    val permissionQueue: List<PermissionRequestInfo> = emptyList(),
    val sandbox: SandboxDraft? = null,
    /** 73: the orchestrator's plan, waiting for «Go ahead» or already answered. */
    val plan: OrchestrationPlan? = null,
    /** 67: «Several versions», waiting for the owner's choice or already resolved. */
    val versions: OrchestrationVersions? = null,
    val turnOutcome: ChatTurnOutcome? = null,
    val restoredFromHistory: Boolean = false,
    /** CAP-18: the context was compacted just before this message. */
    val compacted: Boolean = false,
    /** UX-3: the server's kind of the error that ended the turn («auth», «quota»…); empty when unknown. */
    val errorKind: String = "",
    /** Reconnection can see a pending permission before its card has been replayed. */
    val pendingPermissionId: String? = null,
    /** The card «looks like it is repeating itself», while the turn works and nobody answered it. */
    val loopNotice: LoopNotice? = null,
    /** An orchestrator answer whose change another engine tried to break: how it ended (the badge); empty for none. */
    val reviewState: String = "",
    /** The checks the answer claimed, beside what proves them; null when it claimed none. */
    val proof: ProofBook? = null,
    /** The task contract after this answer: what passed and what failed; null without a contract. */
    val contract: TaskContract? = null,
    /** What the owner's answer did («Sent to the agent»…): the card shows it until the turn ends. */
    val loopSent: String? = null,
    /** A message of the owner whose turn began with the saved state of the task: it shows the chip «Resumed from the saved state». */
    val resumedState: Boolean = false,
)

data class PendingAttachment(
    val localUri: android.net.Uri,
    val filename: String,
    val isImage: Boolean = false,
    val serverId: String? = null
)

data class QueuedPrompt(
    val id: String = java.util.UUID.randomUUID().toString(),
    val prompt: String,
    val attachments: List<PendingAttachment> = emptyList(),
    val wasVoice: Boolean = false,
    val conversationId: String? = null,
    val engine: String = "",
    val nodeId: String = "",
    val workdir: String = "",
    /** What it was written with: it goes out with these, whatever is on screen then. Null: the server decides. */
    val model: String? = null,
    val mode: String? = null,
    val effort: String? = null,
    /** Kept from before the app closed: it goes out only when the user says so. */
    val held: Boolean = false,
    /** The user holds this one back; the others go on. */
    val paused: Boolean = false,
)
