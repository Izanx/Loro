package dev.sergiomoral.loro.data

import kotlinx.serialization.SerialName
import kotlinx.serialization.Serializable
import kotlinx.serialization.Transient

@Serializable
data class ModelItem(
    val id: String,
    val name: String,
    val local: Boolean = false,  // runs on the owner's computer (Ollama, LM Studio… through OpenCode): no quota
    val alias: String = "",  // the engine's short name for this model today («opus»), as older settings saved it
)

/** `/models/names`: the names every engine gave its models, by id. */
@Serializable
data class KnownModelNames(
    val names: Map<String, String> = emptyMap(),
    val aliases: Map<String, String> = emptyMap(),
)

@Serializable
data class ModelsResponse(
    @SerialName("active_model") val activeModel: String = "",
    val models: List<ModelItem> = emptyList()
)

@Serializable
data class RamInfo(
    @SerialName("total_mb") val totalMb: Int = 0,
    @SerialName("available_mb") val availableMb: Int = 0,
    @SerialName("used_percent") val usedPercent: Float = 0f
)

@Serializable
data class CpuInfo(
    val percent: Float = 0f,
    @SerialName("load_1m") val load1m: Float = 0f,
    @SerialName("load_5m") val load5m: Float = 0f,
    @SerialName("load_15m") val load15m: Float = 0f
)

@Serializable
data class SessionInfo(
    val engine: String = "agy",
    val model: String = "",
    val mode: String = "auto",
    val effort: String = "medium",
    @SerialName("safe_mode") val safeMode: Boolean = false,
    val workdir: String = "",
    @SerialName("conversation_id") val conversationId: String? = null,
    val turns: Int = 0,
    @SerialName("total_tokens") val totalTokens: Long = 0
)

@Serializable
data class EngineItem(
    val id: String,
    val name: String,
    val available: Boolean = false
)

@Serializable
data class EnginesResponse(
    @SerialName("active_engine") val activeEngine: String = "agy",
    val engines: List<EngineItem> = emptyList()
)

@Serializable
data class QuotaItem(
    val group: String,
    val window: String,
    @SerialName("remaining_percent") val remainingPercent: Int = 0,
    @SerialName("reset_at") val resetAt: String = "",
    /** Only model family this window limits (Claude's weekly "opus"); empty = the whole engine. */
    @SerialName("model_scope") val modelScope: String = ""
)

/** Quota windows of one engine, as returned by `/usage/all`. */
@Serializable
data class EngineUsage(
    val id: String = "",
    val name: String = "",
    val quotas: List<QuotaItem> = emptyList(),
    val error: String = ""
)

@Serializable
data class AllUsageResponse(val engines: List<EngineUsage> = emptyList())

@Serializable
data class UsageResponse(
    val quotas: List<QuotaItem> = emptyList(),
    /** The percent that counts for the model, decided by the server; null when no window counts. */
    @SerialName("available_percent") val availablePercent: Int? = null,
    /** The window that counts for the model (the one [availablePercent] comes from). */
    val limiting: QuotaItem? = null,
    /** False when the server predates `available_percent`: the reading then shows the lowest window. Set by the API client. */
    @Transient val countsOnServer: Boolean = true,
)

/** A device paired and not yet confirmed as the owner's: the app shows an alert until it is. */
@Serializable
data class NewDeviceInfo(
    val id: String = "",
    val name: String = "",
    val scope: String = "",
    val ip: String = "",
)

@Serializable
data class StatusResponse(
    @SerialName("server_version") val serverVersion: String = "",
    /** Servers before level 2 do not say; they simply lack every feature listed in [ServerFeatures]. */
    @SerialName("api_level") val apiLevel: Int = 1,
    /** What this device may do: "full", "readonly" or "master"; empty on servers that do not say. */
    @SerialName("device_scope") val deviceScope: String = "",
    @SerialName("new_devices") val newDevices: List<NewDeviceInfo> = emptyList(),
    val features: List<String> = emptyList(),
    val ram: RamInfo = RamInfo(),
    val cpu: CpuInfo = CpuInfo(),
    val session: SessionInfo = SessionInfo(),
    val busy: Boolean = false,
    /** What keeps the project busy: "orchestration", "turn" or "" (C-32). */
    @SerialName("busy_kind") val busyKind: String = "",
    /** The language every client follows: "es", "en" or "auto". */
    val language: String = "",
    @SerialName("active_run") val activeRun: ActiveRunInfo? = null,
    /** Orchestrations whose delegations still work after the principal answered. */
    val background: List<String> = emptyList(),
    @SerialName("pending_proposals") val pendingProposals: PendingProposalsInfo = PendingProposalsInfo(),
    /** Rows of «Waiting for you» besides the knowledge proposals. */
    @SerialName("inbox_count") val inboxCount: Int = 0,
    val docker: List<DockerContainer> = emptyList(),
    /** C-59: how the last turns ended, newest first. */
    @SerialName("recent_runs") val recentRuns: List<EndedRun> = emptyList(),
    /** Every task working now (several conversations may work at once), for the ongoing notice. */
    val runs: List<RunSummaryInfo> = emptyList(),
)

/** One task working on the server. Fields after `pending_kind` come from 0.8.7 servers; older ones leave the defaults. */
@Serializable
data class RunSummaryInfo(
    @SerialName("conversation_id") val conversationId: String? = null,
    val engine: String = "",
    val workdir: String = "",
    @SerialName("pending_kind") val pendingKind: String = "none",
    @SerialName("pending_permission_id") val pendingPermissionId: String? = null,
    /** Older servers list only the tasks that hold a slot, all of them working. */
    val running: Boolean = true,
    @SerialName("started_at") val startedAt: String? = null,
    val model: String = "",
    /** The project the owner opened (the copy's folder may differ); empty with older servers. */
    val project: String = "",
    val step: RunStepSummary? = null,
    val working: Int = 0,
    @SerialName("working_engines") val workingEngines: List<String> = emptyList(),
)

/** The last thing a task did, in a few fields. */
@Serializable
data class RunStepSummary(
    val label: String = "",
    @SerialName("tool_name") val toolName: String = "",
    val command: String = "",
    val detail: String = "",
    val paths: List<String> = emptyList(),
)

@Serializable
data class SessionResponse(
    val session: SessionInfo
)

@Serializable
data class UsageInfo(
    @SerialName("input_tokens") val inputTokens: Long = 0,
    @SerialName("output_tokens") val outputTokens: Long = 0,
    @SerialName("total_tokens") val totalTokens: Long = 0,
    @SerialName("new_tokens") val newTokens: Long? = null,
    @SerialName("processed_tokens") val processedTokens: Long? = null,
    val subagents: Int = 0,
) {
    fun effectiveNewTokens(): Long = (newTokens ?: totalTokens).coerceAtLeast(0L)
    fun effectiveProcessedTokens(): Long = (processedTokens ?: effectiveNewTokens()).coerceAtLeast(effectiveNewTokens())
}

/** One agent of the ACP catalogue Loro carries (block 12). */
@Serializable
data class AcpAgent(
    val id: String,
    val name: String = "",
    val vendor: String = "",
    val site: String = "",
    val command: String = "",
    val installed: Boolean = false,
    val added: Boolean = false,
    val taken: Boolean = false
)

@Serializable
data class AcpCatalog(
    val agents: List<AcpAgent> = emptyList(),
    val snapshot: String = ""
)

/** A host the proxy refused to a held engine (block 13). */
@Serializable
data class BlockedHost(val host: String = "", val count: Int = 0, val who: String = "")

/** Settings › Security › «System limits» (block 13): who the system holds, the network and the allowed sites. */
@Serializable
data class SystemLimits(
    val available: Boolean = false,
    val reason: String = "",
    val platform: String = "",
    val mode: String = "team",
    val network: Boolean = false,
    @SerialName("network_available") val networkAvailable: Boolean = false,
    @SerialName("allowed_hosts") val allowedHosts: List<String> = emptyList(),
    @SerialName("default_hosts") val defaultHosts: List<String> = emptyList(),
    val blocked: List<BlockedHost> = emptyList()
)
