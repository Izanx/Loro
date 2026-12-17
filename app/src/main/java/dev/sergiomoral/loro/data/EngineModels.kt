package dev.sergiomoral.loro.data

import kotlinx.serialization.SerialName
import kotlinx.serialization.Serializable
import kotlinx.serialization.Transient

@Serializable
data class ModelItem(
    val id: String,
    val name: String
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
