package dev.sergiomoral.loro.data

import kotlinx.serialization.SerialName
import kotlinx.serialization.Serializable

/** One thing waiting for the user (UI-01 «Te esperan»). */
@Serializable
data class InboxItem(
    val kind: String = "",
    val title: String = "",
    val detail: String = "",
    @SerialName("conversation_id") val conversationId: String? = null,
    @SerialName("run_id") val runId: String? = null,
    val engine: String? = null,
    /** For an undelivered background report («undelivered»): the report to deliver now. */
    @SerialName("report_id") val reportId: String? = null,
    /** For «proposals»: where they are reviewed, "knowledge" or "orchestrator" (C-54); for the engine check, "automation". */
    val target: String? = null,
    /** CAP-13, for «team_question»: the team's question only the owner can answer, and its options. */
    @SerialName("question_id") val questionId: String? = null,
    val question: String? = null,
    val options: List<String> = emptyList(),
    /** For «background»: one short row per executor task working now (never its prompt). */
    val team: List<TeamRow> = emptyList(),
    /** For a team adjustment (target «adjustment»): what applying it does, so it is decided from here. */
    val action: InboxAction? = null,
    /** A post that reads its report aloud: the text to read, once, when «Waiting for you» is opened. */
    val speech: String = "",
)

/** A proposed team adjustment decided from «Activity»: an aptitude change (`aptitude`) or a capability marked «Yes» (`capability`). */
@Serializable
data class InboxAction(
    val type: String = "",
    @SerialName("executor_id") val executorId: String = "",
    val area: String = "",
    val value: Int = 0,
    val project: String = "",
    val capability: String = "",
    /** The team that was active when it was proposed: applying it to another team is refused. */
    @SerialName("profile_id") val profileId: String = "",
)

/** Something an agent left for the owner to decide (C-54): its kind, its name and its id where it is reviewed. */
@Serializable
data class OwnerNotice(
    val kind: String = "",
    val title: String = "",
    val id: String = "",
    /** `quota` (C-59): the engine that ran out, its model and, only when known, when it resets (ISO 8601). */
    val engine: String = "",
    val model: String = "",
    @SerialName("reset_at") val resetAt: String = "",
    @SerialName("conversation_id") val conversationId: String = "",
    @SerialName("orchestration_id") val orchestrationId: String = "",
    val workdir: String = "",
)

/** How a recent turn ended (C-59): a background monitor tells «out of quota» from «finished». */
@Serializable
data class EndedRun(
    @SerialName("conversation_id") val conversationId: String? = null,
    val engine: String = "",
    val outcome: String = "",
    @SerialName("error_kind") val errorKind: String = "",
    @SerialName("ended_at") val endedAt: String = "",
    @SerialName("quota_engine") val quotaEngine: String = "",
    @SerialName("quota_engine_name") val quotaEngineName: String = "",
    @SerialName("reset_at") val resetAt: String = "",
)

/** One thing that happened (a turn the server ran, or a security alert), for «Actividad». */
@Serializable
data class ActivityEntry(
    val id: String = "",
    val kind: String = "",
    val source: String = "",
    val label: String = "",
    val state: String = "",
    @SerialName("state_label") val stateLabel: String = "",
    val title: String = "",
    val project: String = "",
    val engine: String = "",
    @SerialName("had_effects") val hadEffects: Boolean = false,
    val at: String = "",
    @SerialName("ended_at") val endedAt: String? = null,
    @SerialName("open_engine") val openEngine: String? = null,
    @SerialName("open_conversation") val openConversation: String? = null,
    /** 64: a background orchestration still working: its executors, as child rows. */
    val team: List<TeamRow> = emptyList(),
    /** 71: on the rows of an orchestration, what the whole orchestration cost. */
    val cost: ActivityCost? = null,
)

@Serializable
data class ActivityResponse(
    val items: List<ActivityEntry> = emptyList(),
    /** Ask again with `before` = this for older ones; null when there are no more. */
    val next: String? = null,
)

@Serializable
data class InboxResponse(
    val items: List<InboxItem> = emptyList(),
    /** One sentence of what is waiting, to be read aloud. */
    val spoken: String = "",
)

/** "running", "waiting", "changes", "failed" or "done" (finished and not yet seen). */
@Serializable
data class ActivityItem(
    @SerialName("conversation_id") val conversationId: String? = null,
    val engine: String = "",
    val state: String = "",
)
