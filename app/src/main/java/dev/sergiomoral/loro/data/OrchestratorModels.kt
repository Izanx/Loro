package dev.sergiomoral.loro.data

import kotlinx.serialization.SerialName
import kotlinx.serialization.Serializable

@Serializable
data class OrchestratorParticipant(
    val engine: String = "",
    val model: String = "",
    val effort: String = "",
    /** "auto" (may edit and run) or "plan" (read-only). */
    val mode: String = "auto",
)

@Serializable
data class OrchestratorCapabilitySetting(
    val status: String = "unknown",
    val reason: String = "",
)

@Serializable
data class OrchestratorExecutor(
    val engine: String = "",
    val model: String = "",
    val effort: String = "",
    val mode: String = "auto",
    val id: String = "",
    val cost: String = "normal",
    val aptitudes: Map<String, Int> = emptyMap(),
    val tags: List<String> = emptyList(),
    val notes: String = "",
    val default: Boolean = false,
    @SerialName("min_remaining_percent") val minRemainingPercent: Int? = null,
    val capabilities: Map<String, OrchestratorCapabilitySetting> = emptyMap(),
    @SerialName("project_capabilities") val projectCapabilities: Map<String, Map<String, OrchestratorCapabilitySetting>> = emptyMap(),
    /** CAP-29: "simple", "all" or "complex" (starting skills and cost come from it); empty: set by hand. */
    val role: String = "",
)

/** What Loro adds to an agent's turn. Every field of a partial one is null until the user picks it. */
@Serializable
data class ContextPartial(
    val knowledge: String? = null,
    val tools: String? = null,
    val title: Boolean? = null,
    val proposals: Boolean? = null,
    val progress: Boolean? = null,
)

@Serializable
data class ContextChoice(
    val knowledge: String = "all",
    val tools: String = "all",
    val title: Boolean = true,
    val proposals: Boolean = true,
    val progress: Boolean = true,
)

@Serializable
data class ContextOptionsResponse(
    val defaults: ContextChoice = ContextChoice(),
    val own: ContextPartial = ContextPartial(),
    val effective: ContextChoice = ContextChoice(),
)

@Serializable
data class OrchestratorProfile(
    val principal: OrchestratorParticipant = OrchestratorParticipant(),
    val executor: OrchestratorParticipant? = null,
    @SerialName("max_rounds") val maxRounds: Int = 3,
    /** Independent delegations of one principal turn that may run at the same time (1–3). */
    @SerialName("max_parallel") val maxParallel: Int = 1,
    /** Delegations work apart while the principal stays free (ORQ-04). */
    val background: Boolean = false,
    /** A read-only reviewer reads the change before the final answer (ORQ-D). */
    @SerialName("final_review") val finalReview: Boolean = false,
    /** What each agent receives, trimmed for this profile; the team detail is the principal's view of its executors. */
    @SerialName("principal_context") val principalContext: ContextPartial = ContextPartial(),
    @SerialName("executor_context") val executorContext: ContextPartial = ContextPartial(),
    @SerialName("team_detail") val teamDetail: Boolean = true,
    @SerialName("min_executor_remaining_percent") val minExecutorRemainingPercent: Int = 0,
    @SerialName("min_principal_remaining_percent") val minPrincipalRemainingPercent: Int = 0,
    /** "offer" (ask the user) or "auto" (continue with the next fallback engine). */
    @SerialName("quota_policy") val quotaPolicy: String = "offer",
    @SerialName("fallback_engines") val fallbackEngines: List<String> = emptyList(),
    val executors: List<OrchestratorExecutor> = emptyList(),
    @SerialName("decision_mode") val decisionMode: String = "balanced",
    @SerialName("max_executor_mode") val maxExecutorMode: String = "auto",
    val name: String = "",
    /** C-48: a long principal conversation continues in a new one by itself once nothing works in the background. */
    @SerialName("compact_after_batch") val compactAfterBatch: Boolean = false,
    /** 71, budget by quota (0 = off): a task that used this much of its quota is stopped. */
    @SerialName("max_task_quota_percent") val maxTaskQuotaPercent: Int = 0,
    /** 71: once an orchestration used this much of an engine's quota, no new task goes to it. */
    @SerialName("max_orchestration_quota_percent") val maxOrchestrationQuotaPercent: Int = 0,
    /** 73: each new request first gets a read-only turn whose tasks become a plan the user approves. */
    @SerialName("plan_first") val planFirst: Boolean = false,
    /** CAP-29: «Keep quota for me»: "none", "some" or "plenty"; empty means the reserve numbers set by hand. */
    @SerialName("quota_reserve") val quotaReserve: String = "",
    /** CAP-29: backup engines are the installed ones with quota, cheapest first. Null: unknown (old server). */
    @SerialName("fallback_auto") val fallbackAuto: Boolean? = null,
    /** Off: the principal picks the executor and Loro neither filters by aptitude nor scores. */
    @SerialName("route_by_skill") val routeBySkill: Boolean = true,
    /** Off: no filter by capabilities and no test before the task (installing and publishing stay protected). */
    @SerialName("check_capabilities") val checkCapabilities: Boolean = true,
)

/** CAP-29: a profile to start from, built by the server with the installed engines. */
@Serializable
data class OrchestratorTemplate(
    val id: String = "",
    val name: String = "",
    val summary: String = "",
    val profile: OrchestratorProfile = OrchestratorProfile(),
)

/** CAP-29: what the simple settings fill in by themselves, as the server decides it. */
@Serializable
data class OrchestratorSimpleSettings(
    val roles: List<String> = listOf("simple", "all", "complex"),
    @SerialName("role_aptitudes") val roleAptitudes: Map<String, Map<String, Int>> = emptyMap(),
    @SerialName("role_costs") val roleCosts: Map<String, String> = emptyMap(),
    @SerialName("quota_reserves") val quotaReserves: Map<String, Int> = emptyMap(),
    @SerialName("parallel_when_on") val parallelWhenOn: Int = 2,
    @SerialName("max_parallel") val maxParallel: Int = 3,
    /** Per mode ("auto", "plan"): what Loro deduces of a capability nobody set ("no" or "unknown"). */
    @SerialName("deduced_capabilities") val deducedCapabilities: Map<String, Map<String, String>> = emptyMap(),
    val templates: List<OrchestratorTemplate> = emptyList(),
)

@Serializable
data class OrchestratorNamedProfile(
    val id: String = "",
    val name: String = "",
    val profile: OrchestratorProfile = OrchestratorProfile(),
)

/** The profile file was edited outside Loro: what changed and when Loro last saved it. */
@Serializable
data class OrchestratorExternalChange(
    @SerialName("previous_timestamp") val previousTimestamp: String = "",
    val diff: String = "",
)

@Serializable
data class OrchestratorVersion(
    val id: String = "",
    val timestamp: String = "",
    val reason: String = "",
)

/** A profile an agent proposed through MCP; the user reviews it before it exists. */
@Serializable
data class OrchestratorProposal(
    val id: String = "",
    val name: String = "",
    val source: String = "",
    val summary: String = "",
)

@Serializable
data class OrchestratorModelPreset(
    val cost: String = "normal",
    val aptitudes: Map<String, Int> = emptyMap(),
    val capabilities: Map<String, OrchestratorCapabilitySetting> = emptyMap(),
    val notes: String = "",
    @SerialName("min_remaining_percent") val minRemainingPercent: Int? = null,
)

/** CAP-28: the quota window that counts for one participant's model, as the server reads it (cache only). */
@Serializable
data class ParticipantQuota(
    val engine: String = "",
    val model: String = "",
    /** Null when the engine reports nothing for this model. */
    val percent: Int? = null,
    val window: String? = null,
    val group: String? = null,
    @SerialName("reset_at") val resetAt: String? = null,
    val reserve: Int = 0,
    @SerialName("below_reserve") val belowReserve: Boolean = false,
    @SerialName("falls_to") val fallsTo: String? = null,
)

@Serializable
data class ParticipantQuotas(
    val principal: ParticipantQuota = ParticipantQuota(),
    val executors: Map<String, ParticipantQuota> = emptyMap(),
)

@Serializable
data class OrchestratorSettings(
    val profile: OrchestratorProfile? = null,
    @SerialName("participant_quotas") val participantQuotas: ParticipantQuotas? = null,
    @SerialName("active_profile_id") val activeProfileId: String? = null,  // null with no saved profiles
    val profiles: List<OrchestratorNamedProfile> = emptyList(),
    @SerialName("external_change") val externalChange: OrchestratorExternalChange? = null,
    val versions: List<OrchestratorVersion> = emptyList(),
    @SerialName("pending_proposals") val pendingProposals: List<OrchestratorProposal> = emptyList(),
    @SerialName("available_engines") val availableEngines: List<String> = emptyList(),
    val areas: List<String> = emptyList(),
    val capabilities: List<String> = emptyList(),
    val preflight: Map<String, OrchestratorPreflight> = emptyMap(),
    @SerialName("model_presets") val modelPresets: Map<String, OrchestratorModelPreset> = emptyMap(),
    val simple: OrchestratorSimpleSettings = OrchestratorSimpleSettings(),
    @SerialName("auto_fallbacks") val autoFallbacks: List<String> = emptyList(),
)

@Serializable
data class OrchestratorPreflight(
    val available: Boolean = false,
    @SerialName("recent_failure") val recentFailure: String? = null,
    @SerialName("remaining_percent") val remainingPercent: Int? = null,
)

// --- Aptitude suggestions (docs/design/tareas-relevo-memoria.md §16) ---

@Serializable
data class AptitudeOutcome(
    val rating: String = "",
    val source: String = "",
    val reason: String = "",
    val difficulty: String = "",
)

@Serializable
data class AptitudeSuggestion(
    @SerialName("executor_id") val executorId: String = "",
    val model: String = "",
    val area: String = "",
    val current: Int = 3,
    val proposed: Int = 3,
    val success: Double = 0.0,
    val rated: Int = 0,
    val recent: List<AptitudeOutcome> = emptyList(),
)

@Serializable
data class ExecutorPerformance(
    val rated: Int = 0,
    @SerialName("good_percent") val goodPercent: Int? = null,
    /** «8 good, 1 fair, 2 bad; last failures in ui», in the phone's language (task 70). */
    val summary: String = "",
)

/** C-55: a capability nobody confirmed passed Loro's minimal test; the owner marks it «Yes» or not. */
@Serializable
data class CapabilitySuggestion(
    @SerialName("executor_id") val executorId: String = "",
    val project: String = "",
    val capability: String = "",
    val label: String = "",
    val engine: String = "",
    val model: String = "",
)

@Serializable
data class AptitudeSuggestions(
    val suggestions: List<AptitudeSuggestion> = emptyList(),
    val performance: Map<String, ExecutorPerformance> = emptyMap(),
    val capabilities: List<CapabilitySuggestion> = emptyList(),
)
