package dev.sergiomoral.loro.data

import kotlinx.serialization.SerialName
import kotlinx.serialization.Serializable

/**
 * ORQ-VISTA: everything the «Live view» of an orchestration shows (`GET /orchestrations/{id}/live`, shape in the
 * endpoint's docstring). States and kinds are codes the app words; texts written by agents come as written.
 * Every field the server may send as null is nullable here, so one missing value never loses the whole view.
 */
@Serializable
data class OrchestrationLiveView(
    @SerialName("orchestration_id") val orchestrationId: String = "",
    val title: String = "",
    val workdir: String = "",
    @SerialName("generated_at") val generatedAt: String? = null,
    /** "running" | "background" | "waiting_answer" | "idle". */
    val state: String = "idle",
    val background: Int = 0,
    val participants: List<LiveParticipant> = emptyList(),
    val tasks: List<LiveTask> = emptyList(),
    @SerialName("tasks_total") val tasksTotal: Int = 0,
    val summary: LiveSummary = LiveSummary(),
    /** 71: what the orchestration cost, in tokens and (approximately) in quota. */
    val cost: OrchestrationCost? = null,
    val questions: List<LiveQuestions> = emptyList(),
    val messages: List<LiveMessage> = emptyList(),
    @SerialName("messages_total") val messagesTotal: Int = 0,
    val home: LiveHome = LiveHome(),
    /** CAP-13: what the team said and what waits for a review or for the owner. */
    val team: LiveTeam = LiveTeam(),
    /** ORQ-VISTA-2: one run per message of the owner, oldest first, and the ids of those still running. */
    val runs: List<LiveRun> = emptyList(),
    @SerialName("current_runs") val currentRuns: List<Int> = emptyList(),
    /** SUB-1: "conversation" when it is the team of subagents of an ordinary chat (`GET /conversations/{id}/team`). */
    val source: String = "",
) {
    val isConversation: Boolean get() = source == "conversation"
}

/**
 * SUB-1: the actions of one subagent (`GET /conversations/{id}/team/tasks/{task}/activity`), its last 60, oldest first.
 * The lines have the shape of [LiveAction].
 */
@Serializable
data class ConversationTeamActivity(
    @SerialName("task_id") val taskId: String = "",
    val live: Boolean = false,
    val state: String = "unknown",
    val activity: List<LiveAction> = emptyList(),
)

/** SUB-1: what a subagent did last, as the team view carries it. */
@Serializable
data class LiveLastAction(
    val label: String = "",
    val detail: String = "",
    @SerialName("tool_name") val toolName: String = "",
)

/** ORQ-VISTA-2: a message of the owner with everything it set off (its tasks, the principal's turn, the review). */
@Serializable
data class LiveRun(
    /** The [LiveTask.batch] of its tasks and the [LiveMessage.run] of its messages. */
    val id: Int = 0,
    /** The start of the owner's message, as written. */
    val title: String = "",
    @SerialName("started_at") val startedAt: String? = null,
    @SerialName("ended_at") val endedAt: String? = null,
    val seconds: Long = 0,
    /** "running" | "done" | "done_with_problems" | "failed" | "stopped". */
    val state: String = "done",
    val tasks: List<String> = emptyList(),
    val participants: List<String> = emptyList(),
    val cost: OrchestrationCost? = null,
)

/** CAP-13: the team's decisions taken without an answer, the questions waiting for the owner and the limits. */
@Serializable
data class LiveTeam(
    val decisions: List<LiveDecision> = emptyList(),
    @SerialName("pending_review") val pendingReview: Int = 0,
    @SerialName("open_questions") val openQuestions: Int = 0,
    @SerialName("owner_questions") val ownerQuestions: List<LiveOwnerQuestion> = emptyList(),
    val limits: LiveTeamLimits = LiveTeamLimits(),
)

/** A decision an executor took without an answer; [status] "pending_review" until the principal closes it. */
@Serializable
data class LiveDecision(
    val id: String = "",
    @SerialName("task_id") val taskId: String? = null,
    @SerialName("executor_id") val executorId: String = "",
    @SerialName("question_id") val questionId: String? = null,
    val question: String = "",
    val chosen: String = "",
    val stated: Boolean = true,
    val files: List<String> = emptyList(),
    val at: String? = null,
    val status: String = "pending_review",
    val note: String? = null,
    @SerialName("closed_at") val closedAt: String? = null,
) {
    val pending: Boolean get() = status != "closed"
}

/** A question of the team that only the owner can answer (a card in «Waiting for you»). */
@Serializable
data class LiveOwnerQuestion(
    val id: String = "",
    @SerialName("task_id") val taskId: String? = null,
    @SerialName("executor_id") val executorId: String = "",
    val question: String = "",
    val asked: String? = null,
    val options: List<String> = emptyList(),
    val at: String? = null,
    /** No answer in time: that part of the task stopped. */
    val stopped: Boolean = false,
)

@Serializable
data class LiveTeamLimits(
    val questions: Int = 5,
    val writes: Int = 5,
    val notes: Int = 5,
    @SerialName("round_messages") val roundMessages: Int = 20,
)

/** CAP-13: what one task said to the team, and its decisions. */
@Serializable
data class LiveTaskTeam(
    val questions: Int = 0,
    val writes: Int = 0,
    val notes: Int = 0,
    val decisions: List<LiveDecision> = emptyList(),
    @SerialName("pending_review") val pendingReview: Int = 0,
)

/** One lane of the graph: the principal (lane 0) or an executor. */
@Serializable
data class LiveParticipant(
    val id: String = "",
    /** "principal" | "executor". */
    val role: String = "executor",
    val engine: String = "",
    val model: String = "",
    val lane: Int = 0,
    /** SUB-1: a subagent of a conversation: its description (shown instead of the id), "subagent" and its type. */
    val name: String? = null,
    val kind: String? = null,
    @SerialName("type_name") val typeName: String? = null,
    /** "working" | "waiting_tasks" | "waiting_answer" | "waiting_quota" | "idle". */
    val state: String = "idle",
    @SerialName("task_id") val taskId: String? = null,
    /** C-63: every task it works on now, newest first (several at once in parallel). */
    @SerialName("task_ids") val taskIds: List<String> = emptyList(),
    val tasks: Int = 0,
    /** The principal's current tool, already a label. */
    val step: String? = null,
    @SerialName("reset_at") val resetAt: String? = null,
    /** An executor no longer in the profile that still has tasks here. */
    val removed: Boolean = false,
    /** Listed in «Team»: in the current profile or still on a task. An old server sends none: all are listed. */
    val listed: Boolean = true,
    val quota: ParticipantQuota? = null,
) {
    val isPrincipal: Boolean get() = role == "principal"
}

@Serializable
data class LiveTask(
    val id: String = "",
    @SerialName("executor_id") val executorId: String = "",
    val engine: String = "",
    val model: String = "",
    val title: String = "",
    val instruction: String = "",
    val round: Int = 0,
    val batch: Int = 0,
    val parallel: Boolean = false,
    @SerialName("queued_after") val queuedAfter: String? = null,
    val area: String? = null,
    val scope: List<String> = emptyList(),
    val writes: Boolean = true,
    val reason: String? = null,
    /** CAP-9 «Done means»: the check the executor must run, and what it must not touch. */
    val verification: String? = null,
    val constraints: String? = null,
    /** "queued" | "running" | "waiting_answer" | "waiting_quota" | "done" | "done_with_problems" | "failed" | "stopped". */
    val state: String = "stopped",
    /** As the executor reported it (68): "done" | "done_with_problems" | "not_done" | "". */
    val status: String? = null,
    @SerialName("created_at") val createdAt: String? = null,
    @SerialName("started_at") val startedAt: String? = null,
    @SerialName("ended_at") val endedAt: String? = null,
    val seconds: Long = 0,
    val attempts: Int = 0,
    @SerialName("reset_at") val resetAt: String? = null,
    val now: LiveTaskNow? = null,
    val report: LiveReport? = null,
    val notes: List<LiveNote> = emptyList(),
    val timeline: List<LiveTimelineEntry> = emptyList(),
    /** 71: its tokens and the quota it used (approximate). */
    val cost: TaskCost? = null,
    /** 74: the titles of the tasks of its turn it waits (or waited) for. */
    val after: List<String> = emptyList(),
    /** CAP-13: its questions, the principal's messages, its notes and decisions. */
    val team: LiveTaskTeam? = null,
    /** C-64: the owner stopped it from its card, with this reason ("" without one). */
    @SerialName("stopped_by_owner") val stoppedByOwner: Boolean = false,
    @SerialName("stop_reason") val stopReason: String? = null,
    /** SUB-1: only a subagent of a conversation has them (the orchestrator's tasks send no `type_name`). */
    @SerialName("type_name") val typeName: String? = null,
    @SerialName("last_action") val lastAction: LiveLastAction? = null,
    @SerialName("tool_count") val toolCount: Int = 0,
    val tokens: Long = 0,
) {
    val isSubagent: Boolean get() = typeName != null
    /** It still works (and can be stopped). */
    val open: Boolean get() = state == "running" || state == "waiting_answer"
}

/** What a working task is doing now. */
@Serializable
data class LiveTaskNow(
    val step: String? = null,
    val progress: String? = null,
    val waiting: Boolean? = null,
    @SerialName("last_signal_at") val lastSignalAt: String? = null,
    val stalled: Boolean? = null,
    /** C-61: the actions before [step], newest first (at most 5). */
    val recent: List<LiveAction> = emptyList(),
    /** C-65: what it said and did so far, oldest first (its «Activity»). */
    val activity: List<LiveAction> = emptyList(),
)

/** C-61/C-65: one action of an executor: a tool with its file or command, or what it said. */
@Serializable
data class LiveAction(
    /** "tool" | "text". */
    val kind: String = "tool",
    /** The tool, already worded in the request's language. */
    val label: String? = null,
    val icon: String? = null,
    val detail: String? = null,
    /** "running" | "done" | "failed". */
    val state: String? = null,
    val text: String? = null,
    val at: String? = null,
    /** C-67: the phone's key of its text for «Show more» (not sent by the server). */
    @kotlinx.serialization.Transient val key: String = "",
)

@Serializable
data class LiveReport(
    val text: String = "",
    val truncated: Boolean = false,
    val files: List<String> = emptyList(),
    val applied: Boolean? = null,
    val patch: String? = null,
    val commits: Int = 0,
    val conflicts: List<String> = emptyList(),
    @SerialName("outside_kept") val outsideKept: List<String> = emptyList(),
    @SerialName("error_kind") val errorKind: String? = null,
    val usage: Map<String, Long> = emptyMap(),
    @SerialName("conversation_id") val conversationId: String? = null,
)

@Serializable
data class LiveNote(val text: String = "", val at: String? = null)

@Serializable
data class LiveTimelineEntry(
    /** "created" | "started" | "attempt_failed" | "finished" | "applied" | "patch_kept" | "commits" | "scope_warning". */
    val kind: String = "",
    val at: String? = null,
    val detail: String? = null,
)

@Serializable
data class LiveSummary(
    val tasks: Int = 0,
    val done: Int = 0,
    @SerialName("done_with_problems") val doneWithProblems: Int = 0,
    val failed: Int = 0,
    val stopped: Int = 0,
    val running: Int = 0,
    val pending: Int = 0,
    val rounds: Int = 0,
    val batches: Int = 0,
    @SerialName("started_at") val startedAt: String? = null,
    @SerialName("last_activity_at") val lastActivityAt: String? = null,
    val seconds: Long = 0,
    @SerialName("busy_seconds") val busySeconds: Long = 0,
    val tokens: Long = 0,
    @SerialName("input_tokens") val inputTokens: Long = 0,
    @SerialName("output_tokens") val outputTokens: Long = 0,
)

/** The principal's questions to the owner (a card) and the answer, if any. */
@Serializable
data class LiveQuestions(
    val seq: Int? = null,
    val at: String? = null,
    val questions: List<QuestionItem> = emptyList(),
    val answer: LiveAnswer? = null,
)

@Serializable
data class LiveAnswer(val text: String = "", val at: String? = null)

/** One line of the team conversation. */
@Serializable
data class LiveMessage(
    /** "owner" | "principal" | "question" | "instruction" | "report" | "failure" | "review" | "not_launched" | "note"
     * | "warning" | "substitution" | "error" | "notice". */
    val kind: String = "notice",
    /** "owner" | "principal" | "loro" | "team" | an executor id. */
    val from: String = "",
    val to: String = "",
    val seq: Int? = null,
    val at: String? = null,
    val text: String = "",
    val truncated: Boolean = false,
    @SerialName("task_id") val taskId: String? = null,
    val status: String? = null,
    val questions: List<QuestionItem> = emptyList(),
    val about: String? = null,
    // CAP-13 team talk: "board_note" | "team_question" | "team_answer" | "team_message" | "owner_card" | "owner_answer"
    // | "decision" | "decision_closed" | "team_notice" (with [detail]).
    @SerialName("question_id") val questionId: String? = null,
    @SerialName("decision_id") val decisionId: String? = null,
    val options: List<String> = emptyList(),
    /** "injected": heard while working; "inbox": read from its inbox. */
    val delivered: String? = null,
    /** It reached the owner as a card. */
    @SerialName("to_owner") val toOwner: Boolean = false,
    val files: List<String> = emptyList(),
    /** On a decision: the question it answers. */
    val question: String? = null,
    /** On "team_notice": "timeout" | "owner_timeout" | "owner_dismissed" | "board_closed". */
    val detail: String? = null,
    /** ORQ-VISTA-2: the run (message of the owner) it belongs to. */
    val run: Int = 0,
)

/** CAP-8: the orchestrator's home, as task ids (newest first for the closed ones) and its scheduled tasks. */
@Serializable
data class LiveHome(
    val running: List<String> = emptyList(),
    val planned: List<String> = emptyList(),
    val closed: List<String> = emptyList(),
    val scheduled: List<LiveScheduled> = emptyList(),
    /** 73: the plan waiting for «Go ahead»; none of its tasks has run. */
    val plan: OrchestrationPlan? = null,
)

@Serializable
data class LiveScheduled(
    val id: String? = null,
    val prompt: String? = null,
    val kind: String? = null,
    @SerialName("next_run") val nextRun: String? = null,
    val enabled: Boolean? = null,
    @SerialName("last_run") val lastRun: String? = null,
    @SerialName("last_status") val lastStatus: String? = null,
)

/** 71: points of an engine's counting window used meanwhile. Always approximate: readings come in steps. */
@Serializable
data class QuotaSpent(
    val engine: String = "",
    val group: String? = null,
    val window: String? = null,
    val percent: Int = 0,
)

/** 71: tokens and quota of one part of an orchestration (the principal or an executor). */
@Serializable
data class CostPart(
    val id: String? = null,
    val engine: String? = null,
    val tasks: Int = 0,
    val tokens: Long = 0,
    @SerialName("input_tokens") val inputTokens: Long = 0,
    @SerialName("output_tokens") val outputTokens: Long = 0,
    val quota: List<QuotaSpent> = emptyList(),
)

@Serializable
data class TaskCost(
    val tokens: Long = 0,
    @SerialName("input_tokens") val inputTokens: Long = 0,
    @SerialName("output_tokens") val outputTokens: Long = 0,
    val quota: List<QuotaSpent> = emptyList(),
    @SerialName("stopped_by_budget") val stoppedByBudget: Boolean = false,
)

/** 71: the caps of the budget by quota (0 = off) and the windows that reached the orchestration's cap. */
@Serializable
data class QuotaBudget(
    @SerialName("task_cap_percent") val taskCapPercent: Int = 0,
    @SerialName("orchestration_cap_percent") val orchestrationCapPercent: Int = 0,
    val reached: List<QuotaSpent> = emptyList(),
)

/** 71: the whole cost of an orchestration (`cost` of `GET /orchestrations/{id}/live`). */
@Serializable
data class OrchestrationCost(
    val tokens: Long = 0,
    @SerialName("input_tokens") val inputTokens: Long = 0,
    @SerialName("output_tokens") val outputTokens: Long = 0,
    @SerialName("other_tokens") val otherTokens: Long = 0,
    /** CAP-13: the principal's consultations for the team, counted apart. */
    @SerialName("team_tokens") val teamTokens: Long = 0,
    val principal: CostPart = CostPart(),
    val executors: List<CostPart> = emptyList(),
    val quota: List<QuotaSpent> = emptyList(),
    val budget: QuotaBudget = QuotaBudget(),
)

/** 71: the cost a row of «Activity» carries (the whole orchestration's, on its rows). */
@Serializable
data class ActivityCost(
    val tokens: Long = 0,
    @SerialName("principal_tokens") val principalTokens: Long = 0,
    val executors: List<CostPart> = emptyList(),
    val quota: List<QuotaSpent> = emptyList(),
    /** The tasks the orchestration delegated and the engines that took part (the principal's first). */
    @SerialName("task_count") val taskCount: Int = 0,
    val engines: List<String> = emptyList(),
)
