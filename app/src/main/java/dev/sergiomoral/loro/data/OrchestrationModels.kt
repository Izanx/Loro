package dev.sergiomoral.loro.data

import kotlinx.serialization.SerialName
import kotlinx.serialization.Serializable

@Serializable
data class OrchestrationItem(
    val id: String = "",
    val title: String = "",
    val workdir: String = "",
    @SerialName("principal_engine") val principalEngine: String = "",
    @SerialName("executor_engine") val executorEngine: String? = null,
    val running: Boolean = false,
    val children: List<ConversationChild> = emptyList(),
)

@Serializable
data class OrchestrationList(val orchestrations: List<OrchestrationItem> = emptyList())

@Serializable
data class OrchestrationMessageMeta(
    val engine: String = "",
    /** On the principal's answer: how the adversarial review of its change ended ("passed", "fixed"…); empty for none. */
    @SerialName("review_state") val reviewState: String = "",
    @SerialName("executor_id") val executorId: String = "",
    val reason: String = "",
    @SerialName("selection_reason") val selectionReason: String = "",
    val round: Int = 0,
    val files: List<String> = emptyList(),
    val skipped: Boolean = false,
    val failed: Boolean = false,
    /** C-64, on a report: the owner stopped the task with «Stop» (not a failure of its engine). */
    @SerialName("stopped_by_owner") val stoppedByOwner: Boolean = false,
    val substitution: Boolean = false,
    @SerialName("quota_guard") val quotaGuard: Boolean = false,
    val usage: UsageInfo? = null,
    @SerialName("delegation_id") val delegationId: String = "",
    /** The model that really ran (empty when the engine did not say). */
    val model: String = "",
    /** A final review, not a task report. */
    val review: Boolean = false,
    /** C-44: the card the principal asked the user with (loro_ask_user). */
    val questions: List<QuestionItem> = emptyList(),
    /** C-47: files the principal sent (SEND_FILE or loro_send_file), offered as downloads. */
    val attachments: List<DownloadableFile> = emptyList(),
    /** C-48, on a «notice»: "fresh" (new conversation of the principal) or "compacted". */
    val context: String = "",
    /** 68, on a report: how the task ended (done, done_with_problems, not_done, "" not said); null before 68. */
    val status: String? = null,
    /** CAP-11, on a parallel report: its changes reached the project, and how many of its commits came as commits. */
    val applied: Boolean = false,
    val commits: Int = 0,
    /** 73, on the principal's answer: the plan it proposed, with its status. */
    val plan: OrchestrationPlan? = null,
    /** 67, on the answer of «Several versions»: the versions, with their status. */
    val versions: OrchestrationVersions? = null,
    /** 74, on a «delegation» or «waiting» message: the titles of the tasks of its turn it waits (or waited) for. */
    @SerialName("after_titles") val afterTitles: List<String> = emptyList(),
    /** ORQ-VISTA-2, on a «delegation» message: the short title the principal gave the task (empty: none). */
    @SerialName("title") val taskTitle: String = "",
    /** CAP-13, on a «team» message: what kind of team message, who answered, its options and its question. */
    val kind: String = "",
    val by: String = "",
    val options: List<String> = emptyList(),
    val question: String = "",
)

/**
 * 73: the plan the principal proposes before anything is delegated. [status]: "pending" (waits for the user),
 * "approved", "replaced" (the user asked for changes) or "cancelled". Tasks of the same [OrchestrationPlanItem.step]
 * may run at the same time.
 */
@Serializable
data class OrchestrationPlan(
    val id: String = "",
    val status: String = "",
    val rounds: Int = 0,
    @SerialName("max_rounds") val maxRounds: Int = 0,
    val items: List<OrchestrationPlanItem> = emptyList(),
) {
    val waiting: Boolean get() = status == "pending"
}

@Serializable
data class OrchestrationPlanItem(
    val n: Int = 0,
    val step: Int = 0,
    val title: String = "",
    val instruction: String = "",
    @SerialName("executor_id") val executorId: String = "",
    val engine: String = "",
    val model: String = "",
    /** Why nobody can take it right now ("" when an executor was found). */
    val unavailable: String = "",
    /** 74: the numbers ([n]) of the tasks it waits for. */
    val after: List<Int>? = null,
)

@Serializable
data class OrchestrationMessage(
    val role: String = "",
    val text: String = "",
    val meta: OrchestrationMessageMeta = OrchestrationMessageMeta(),
)

@Serializable
data class OrchestrationDetail(
    val orchestration: OrchestrationItem = OrchestrationItem(),
    val messages: List<OrchestrationMessage> = emptyList(),
    val running: Boolean = false,
    /** Tasks still working on their own. */
    val background: Int = 0,
    /** When the oldest of them started (ISO); the bar counts from here. */
    @SerialName("background_since") val backgroundSince: String? = null,
    /** Changes of its separate copy that still wait to be applied. */
    val sandbox: SandboxDraft? = null,
    /** C-48: how full the principal's conversation is, and the «long conversation» notice of its last answer. */
    @SerialName("context_usage") val contextUsage: ContextGauge? = null,
    @SerialName("compact_hint") val compactHint: CompactHint? = null,
    /** C-51: one summary per batch that delegated something, oldest first. */
    val batches: List<BatchSummary> = emptyList(),
    /** 64: what each executor working in the background is doing now. */
    val team: List<TeamRow> = emptyList(),
)

/** 64: one executor working in the background, as the server keeps it live (the `team` socket event). */
@Serializable
data class TeamRow(
    @SerialName("delegation_id") val delegationId: String = "",
    @SerialName("executor_id") val executorId: String = "",
    val engine: String = "",
    val model: String = "",
    val title: String = "",
    @SerialName("started_at") val startedAt: String = "",
    /** The current tool step, already in the server's language. */
    val step: String = "",
    /** The last note it sent with loro_report_progress. */
    val progress: String = "",
    /** It waits for a permission. */
    val waiting: Boolean = false,
    /** CAP-27: when it last gave a sign (a step, text or a progress note). */
    @SerialName("last_signal_at") val lastSignalAt: String = "",
    /** CAP-27: after how long without a sign it counts as quiet (the server's provisional threshold). */
    @SerialName("stall_seconds") val stallSeconds: Long = 0,
    /** 72: what the executor asks the owner while [waiting], for the card under the answer. */
    val permission: TeamPermission? = null,
    /** 74: a task that waits for others of its turn ([after], their titles); it has no executor yet. */
    val pending: Boolean = false,
    val after: List<String> = emptyList(),
    /** Its engine ended; its report waits for the rest of the batch (no «Stop», no «No sign for»). */
    val finished: Boolean = false,
)

/** 72: a permission an executor working in the background asks the owner for. */
@Serializable
data class TeamPermission(
    @SerialName("request_id") val requestId: String = "",
    val title: String = "",
    val detail: String = "",
    @SerialName("tool_name") val toolName: String = "",
    @SerialName("executor_engine") val executorEngine: String = "",
)

/** C-51: one message of the user and all the work it started, in numbers. */
@Serializable
data class BatchSummary(
    val index: Int = 0,
    val seconds: Long = 0,
    /** New tokens of every agent turn of the batch. */
    val tokens: Long = 0,
    val delegations: Int = 0,
    /** Changes Loro applied by itself. */
    @SerialName("applied_auto") val appliedAuto: Int = 0,
    /** Changes left in a patch for someone to apply. */
    @SerialName("applied_by_hand") val appliedByHand: Int = 0,
    val failed: Int = 0,
    @SerialName("not_launched") val notLaunched: Int = 0,
    val running: Int = 0,
    val retries: Int = 0,
    /** Executor time divided by the batch time. */
    val parallelism: Double = 0.0,
    @SerialName("max_parallel") val maxParallel: Int = 0,
)

@Serializable
data class OrchestrationEvent(
    val type: String = "",
    /** On done: how the adversarial review of the change ended; empty when there was none. */
    @SerialName("review_state") val reviewState: String = "",
    @SerialName("delegation_id") val delegationId: String = "",
    /** On done: tasks left working on their own. */
    val background: Int = 0,
    val text: String = "",
    val message: String = "",
    val instruction: String = "",
    val engine: String = "",
    @SerialName("executor_id") val executorId: String = "",
    /** On the final reviewer's steps: the engine that reviews. */
    @SerialName("executor_engine") val executorEngine: String = "",
    val reason: String = "",
    @SerialName("selection_reason") val selectionReason: String = "",
    @SerialName("agent_role") val agentRole: String = "",
    @SerialName("orchestration_id") val orchestrationId: String = "",
    /** On "orchestration": the folder the orchestration works in. */
    val workdir: String = "",
    @SerialName("request_id") val requestId: String = "",
    @SerialName("request_nonce") val requestNonce: String = "",
    @SerialName("tool_name") val toolName: String = "",
    val label: String = "",
    val detail: String = "",
    @SerialName("error_kind") val errorKind: String = "",
    /** On "substitution": the engine that ran out of quota and the one that takes over. */
    @SerialName("from") val fromEngine: String = "",
    @SerialName("to") val toEngine: String = "",
    val role: String = "",
    val round: Int = 0,
    val files: List<String> = emptyList(),
    @SerialName("step_index") val stepIndex: Int? = null,
    /** C-93: counts from 0 and goes up each time a task's executor is replaced; absent means 0. */
    val attempt: Int = 0,
    @SerialName("step_state") val stepState: String = "",
    val model: String = "",
    val review: Boolean = false,
    /** C-64, on a report: the owner stopped the task with «Stop». */
    @SerialName("stopped_by_owner") val stoppedByOwner: Boolean = false,
    val usage: UsageInfo? = null,
    /** 68, on a report: how the task ended, as the server's code. */
    val status: String? = null,
    /** CAP-11, on a parallel report: its changes reached the project, and how many of its commits came as commits. */
    val applied: Boolean = false,
    val commits: Int = 0,
    val output: String = "",
    val paths: List<String> = emptyList(),
    val command: String = "",
    @SerialName("exit_code") val exitCode: Int? = null,
    val state: String = "",
    /** C-48: on «context_notice», what happened to the principal's conversation and whether Loro did it alone. */
    val context: String = "",
    val auto: Boolean = false,
    /** C-48, on done: the principal's meter and notice, or the notice that reset them. */
    @SerialName("context_usage") val contextUsage: ContextGauge? = null,
    @SerialName("compact_hint") val compactHint: CompactHint? = null,
    @SerialName("context_notice") val contextNotice: OrchestrationContextNotice? = null,
    /** 73, on «plan» and on the done of a plan turn: the plan waiting for the user. */
    val plan: OrchestrationPlan? = null,
    /** 67, on «versions»: the versions waiting for the owner's choice. */
    val versions: OrchestrationVersions? = null,
    /** 74, on «delegation» and «delegation_waiting»: the titles of the tasks of its turn it waits for. */
    @SerialName("after_titles") val afterTitles: List<String> = emptyList(),
    /** ORQ-VISTA-2, on «delegation»: the short title the principal gave the task (empty: none). */
    @SerialName("title") val taskTitle: String = "",
    /** CAP-13, on «team_message»: the kind of team message, who answered, its options and question. */
    val kind: String = "",
    val by: String = "",
    val options: List<String> = emptyList(),
    val question: String = "",
)

@Serializable
data class OrchestrationContextNotice(val context: String = "", val message: String = "", val auto: Boolean = false)

@Serializable
data class PendingProposalsInfo(
    val memories: Int = 0,
    val skills: Int = 0,
    val orchestrator: Int = 0,
    val total: Int = 0
)

/** What an executor was asked, its full report and its conversation. */
@Serializable
data class DelegationDetail(
    val engine: String = "",
    val instruction: String = "",
    val report: String = "",
    val messages: List<TranscriptMessage> = emptyList(),
    /** C-65: what a task still working said and did so far, oldest first; null once it ended. */
    val activity: List<LiveAction>? = null,
)
