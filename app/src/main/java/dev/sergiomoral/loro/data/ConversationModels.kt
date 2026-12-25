package dev.sergiomoral.loro.data

import kotlinx.serialization.SerialName
import kotlinx.serialization.Serializable

@Serializable
data class ConversationItem(
    val id: String,
    val modified: String = "",
    val title: String = "",
    val pinned: Boolean = false,
    val archived: Boolean = false,
    val running: Boolean = false,
    @SerialName("has_unread") val hasUnread: Boolean = false,
    /** Epoch seconds of the last use; 0 when the engine does not say. */
    @SerialName("last_used") val lastUsed: Long = 0,
    @SerialName("match_snippet") val matchSnippet: String = "",
    /** Engine of a search hit (only set by the all-engines search). */
    val engine: String = "",
    /** Project the conversation works in; empty when the engine does not say. */
    val workdir: String = "",
    /** CAP-2: an orchestration's tasks, nested under it in the list (newest first). */
    val children: List<ConversationChild> = emptyList(),
    /** CAP-3: what the project's folder has changed (only on rows that work and on the newest of each project). */
    val changes: ProjectChanges? = null,
)

/** CAP-2: one task of an orchestration, as a child of its row in the conversation list. */
@Serializable
data class ConversationChild(
    @SerialName("delegation_id") val delegationId: String = "",
    @SerialName("executor_id") val executorId: String = "",
    val engine: String = "",
    val title: String = "",
    @SerialName("started_at") val startedAt: String = "",
    @SerialName("ended_at") val endedAt: String? = null,
    /** running, waiting, queued, done, done_with_problems, not_done, failed or stopped. */
    val state: String = "",
    /** The final review of the orchestration (it has no title of its own). */
    val review: Boolean = false,
) {
    val live: Boolean get() = state == "running" || state == "waiting"
}

@Serializable
data class DesktopConversationItem(
    val id: String,
    val modified: String = "",
    val title: String = "",
    val workdir: String = ""
)

@Serializable
data class DesktopConversationsResponse(
    val conversations: List<DesktopConversationItem> = emptyList()
)

@Serializable
data class ImportConversationResponse(
    val ok: Boolean = false,
    @SerialName("conversation_id") val conversationId: String = "",
    val title: String = "",
    val workdir: String = ""
)

@Serializable
data class ConversationsResponse(
    @SerialName("active_conversation_id") val activeConversationId: String? = null,
    val conversations: List<ConversationItem> = emptyList()
)

@Serializable
data class TranscriptMessage(
    val role: String,
    val text: String,
    val attachments: List<DownloadableFile> = emptyList(),
    val steps: List<ActiveRunStep> = emptyList(),
    val checklist: List<ChecklistStep> = emptyList(),
    val questions: List<QuestionItem> = emptyList(),
    val subagents: List<SubagentBadge> = emptyList(),
    val artifacts: List<ArtifactRef> = emptyList(),
    /** Changes of this conversation's separate copy that still wait to be applied. */
    val sandbox: SandboxDraft? = null,
    /** The checks this answer claimed, beside what proves them. */
    val proof: ProofBook? = null,
    val contract: TaskContract? = null,
    val tokens: Long = 0,
    @SerialName("processed_tokens") val processedTokens: Long = 0,
    @SerialName("duration_seconds") val durationSeconds: Double? = null,
    @SerialName("started_at") val startedAt: String = "",
    @SerialName("created_at") val createdAt: String = "",
    /** CAP-18: the first message after the conversation's context was compacted. */
    val compacted: Boolean = false,
    @SerialName("turn_outcome") val turnOutcome: String? = null,
    @SerialName("error_kind") val errorKind: String = "",
)

@Serializable
data class ConversationMessagesResponse(
    @SerialName("conversation_id") val conversationId: String,
    val messages: List<TranscriptMessage> = emptyList(),
    /** Loro started this conversation by itself to review a change («Automatic review»). */
    @SerialName("automatic_review") val automaticReview: Boolean = false,
    /** «Automatic review» or «Cross review», already in the server's language. */
    @SerialName("review_label") val reviewLabel: String = "",
    /** It works in a copy of the project apart: what it changes waits there to be applied («Separate copy»). */
    @SerialName("in_copy") val inCopy: Boolean = false,
)

@Serializable
data class ActiveRunStep(
    val kind: String = "tool",
    @SerialName("tool_name") val toolName: String = "",
    /** What the server calls this tool; empty with older servers. */
    val label: String = "",
    val detail: String = "",
    val text: String = "",
    val output: String = "",
    val paths: List<String> = emptyList(),
    val command: String = "",
    @SerialName("exit_code") val exitCode: Int? = null,
    @SerialName("step_state") val stepState: String = "",
    /** Position in the whole turn, the one live events use (the list holds only the latest steps). */
    @SerialName("step_index") val stepIndex: Int? = null,
    @SerialName("started_at") val startedAt: String = "",
    @SerialName("ended_at") val endedAt: String = "",
)

@Serializable
data class ActiveRunInfo(
    val running: Boolean = false,
    @SerialName("pending_permission_id") val pendingPermissionId: String? = null,
    @SerialName("pending_permission_nonce") val pendingPermissionNonce: String? = null,
    /** What the run waits for: "permission", "question" or "none" (AVI-02). */
    @SerialName("pending_kind") val pendingKind: String = "none",
    @SerialName("conversation_id") val conversationId: String? = null,
    /** Whose conversation it is, so «Follow» opens it with its own engine (None for an orchestration, and older servers). */
    val engine: String? = null,
    @SerialName("started_at") val startedAt: String? = null,
    val prompt: String = "",
    val status: String = "",
    val text: String = "",
    val steps: List<ActiveRunStep> = emptyList(),
    val checklist: List<ChecklistStep> = emptyList(),
    val questions: List<QuestionItem> = emptyList(),
    val subagents: List<SubagentBadge> = emptyList(),
    val artifacts: List<ArtifactRef> = emptyList(),
    /** Tasks the agent left in the background and the turn waits for after answering; 0 with older servers. */
    @SerialName("waiting_background") val waitingBackground: Int = 0,
    /** The card «it repeats itself» waiting for the owner; null with a server that does not have the detective. */
    @SerialName("loop_notice") val loopNotice: LoopNotice? = null,
    /** The turn began with the saved state of the task (the chip); false with an older server. */
    @SerialName("task_state_resumed") val taskStateResumed: Boolean = false,
    @SerialName("background_labels") val backgroundLabels: List<String> = emptyList()
)

// --- Turns cut off by a server restart (docs/design/tareas-relevo-memoria.md §5) ---

@Serializable
data class InterruptedRun(
    val id: String,
    val engine: String,
    @SerialName("conversation_id") val conversationId: String? = null,
    val workdir: String? = null,
    val prompt: String = "",
    @SerialName("had_effects") val hadEffects: Int = 0,
    @SerialName("started_at") val startedAt: String = "",
    /** The next step the agent saved for this conversation, when it saved one («It saved where it was: …»). */
    @SerialName("saved_next") val savedNext: String = "",
)

@Serializable
data class InterruptedRunsResponse(val runs: List<InterruptedRun> = emptyList())

@Serializable
data class SavedPrompt(
    val id: String = "",
    val title: String = "",
    val content: String = "",
    val project: String = "",
    @SerialName("created_at") val createdAt: String = "",
    @SerialName("updated_at") val updatedAt: String = "",
)

@Serializable
data class SavedPromptsResponse(
    val prompts: List<SavedPrompt> = emptyList(),
    val project: String = "",
)

@Serializable
data class SavedPromptResponse(
    val prompt: SavedPrompt = SavedPrompt(),
)

@Serializable
data class SlashCommandItem(
    val cmd: String = "",
    val desc: String = "",
    val kind: String = "local",
    val group: String = "loro",
    val content: String = "",
    @SerialName("prompt_id") val promptId: String = "",
)

@Serializable
data class SlashCommandsResponse(
    val engine: String = "agy",
    val commands: List<SlashCommandItem> = emptyList(),
)

@Serializable
data class LocalCommandResponse(
    val handled: Boolean = false,
    val kind: String = "local",
    val title: String = "",
    val text: String = "",
    val action: String = "",
    @SerialName("exit_code") val exitCode: Int? = null,
    /** Pending Git changes, only for `/estado`. */
    val changes: Int? = null,
    /** How tests or lint went, in a sentence. */
    @SerialName("spoken_summary") val spokenSummary: String? = null,
)

/** 54: a conversation's notes and summary. [summarySource] is "local" or "model"; strings are empty when there is nothing. */
@Serializable
data class ConversationNotes(
    val notes: String = "",
    @SerialName("include_notes") val includeNotes: Boolean = false,
    val summary: String = "",
    @SerialName("summary_source") val summarySource: String = "",
    @SerialName("summary_at") val summaryAt: String = "",
)

@Serializable
data class TitleRegenerated(val title: String = "", val source: String = "local")
