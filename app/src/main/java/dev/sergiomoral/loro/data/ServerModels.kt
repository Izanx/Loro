package dev.sergiomoral.loro.data

import kotlinx.serialization.SerialName
import kotlinx.serialization.Serializable

@Serializable
data class ScheduledTask(
    val id: String,
    val prompt: String = "",
    val project: String = "",
    val engine: String = "",
    val model: String? = null,
    val effort: String? = null,
    val mode: String = "auto",
    val kind: String = "daily",
    val at: String = "",
    val time: String = "",
    val weekday: Int = 0,
    val every: Int = 1,
    @SerialName("same_conversation") val sameConversation: Boolean = false,
    @SerialName("only_if_changed") val onlyIfChanged: Boolean = false,
    val enabled: Boolean = true,
    @SerialName("next_run") val nextRun: String = "",
    @SerialName("last_run") val lastRun: String = "",
    @SerialName("last_status") val lastStatus: String = "",
)

@Serializable
data class ScheduledTasks(val tasks: List<ScheduledTask> = emptyList())

@Serializable
data class StorageRow(val id: String, val files: Int = 0, val bytes: Long = 0)

@Serializable
data class StorageUse(val categories: List<StorageRow> = emptyList())

@Serializable
data class News(val id: String = "", val items: List<String> = emptyList())

// --- Usage metrics (GET /metrics): counts only ---

@Serializable
data class MetricItem(
    val kind: String = "",
    val title: String = "",
    val total: Int = 0,
    @SerialName("by_engine") val byEngine: Map<String, Int> = emptyMap(),
    @SerialName("by_label") val byLabel: Map<String, Int> = emptyMap(),
)

@Serializable
data class TokenRow(
    val key: String = "",
    val turns: Int = 0,
    @SerialName("new_tokens") val newTokens: Long = 0,
    @SerialName("processed_tokens") val processedTokens: Long = 0,
)

@Serializable
data class TokenUsage(
    val turns: Int = 0,
    @SerialName("new_tokens") val newTokens: Long = 0,
    @SerialName("processed_tokens") val processedTokens: Long = 0,
    @SerialName("by_engine") val byEngine: List<TokenRow> = emptyList(),
    @SerialName("by_model") val byModel: List<TokenRow> = emptyList(),
    @SerialName("by_day") val byDay: List<TokenRow> = emptyList(),
)

@Serializable
data class MetricsResponse(
    val days: Int = 30,
    val metrics: List<MetricItem> = emptyList(),
    val tokens: TokenUsage = TokenUsage(),
)

// --- MCP tools configuration (GET/PUT /mcp/config) ---

@Serializable
data class McpTool(val name: String = "", val title: String = "", val enabled: Boolean = true)

@Serializable
data class McpAction(val action: String = "", val command: String = "", val effective: String = "", val source: String = "")

@Serializable
data class McpProject(val root: String = "", val actions: List<McpAction> = emptyList())

@Serializable
data class McpConfig(
    val tools: List<McpTool> = emptyList(),
    @SerialName("action_timeout") val actionTimeout: Int = 240,
    val project: McpProject = McpProject(),
)

// --- Updates (GET /updates) ---

@Serializable
data class ServerVersion(
    val version: String = "",
    val latest: String = "",
    val platform: String = "",
    @SerialName("update_available") val updateAvailable: Boolean = false,
)

@Serializable
data class AppVersion(val latest: String = "")

@Serializable
data class HelpStep(val text: String = "", val command: String = "")

@Serializable
data class EngineVersion(
    val help: List<HelpStep> = emptyList(),
    val id: String = "",
    val name: String = "",
    val installed: String = "",
    val latest: String = "",
    val available: Boolean = false,
    @SerialName("update_available") val updateAvailable: Boolean = false,
    /** The update reaches a major version Loro has not tested: it stays blocked. */
    val blocked: Boolean = false,
)

@Serializable
data class SpeechUpdate(
    val id: String = "",
    val name: String = "",
    val installed: Boolean = false,
    val size: Long = 0,
    val downloading: Boolean = false,
    val received: Long = 0,
    val error: String = "",
    /** An older version is on disk: downloading is an update. */
    val outdated: Boolean = false,
    /** Name of a newer version already published, which Loro has not adopted yet. */
    val newer: String = "",
)

@Serializable
data class UpdatesInfo(
    val server: ServerVersion = ServerVersion(),
    val app: AppVersion = AppVersion(),
    val repository: String = "",
    @SerialName("repository_error") val repositoryError: String = "",
    @SerialName("repository_help") val repositoryHelp: List<HelpStep> = emptyList(),
    val engines: List<EngineVersion> = emptyList(),
    @SerialName("speech_available") val speechAvailable: Boolean = false,
    val speech: List<SpeechUpdate> = emptyList(),
)

@Serializable
data class EngineUpdateResult(val ok: Boolean = false, val output: String = "", val engine: EngineVersion = EngineVersion())

@Serializable
data class ServerLogCategories(
    val http: Boolean = true,
    val agents: Boolean = true,
    val orchestrator: Boolean = true,
    val client: Boolean = true,
)

@Serializable
data class ServerLogSettings(
    val level: String = "INFO",
    val categories: ServerLogCategories = ServerLogCategories(),
    @SerialName("privacy_mask") val privacyMask: Boolean = true,
    @SerialName("max_file_mb") val maxFileMb: Int = 2,
    @SerialName("backup_count") val backupCount: Int = 3,
    @SerialName("retention_days") val retentionDays: Int = 14,
)

@Serializable
data class ServerLogStats(
    @SerialName("total_bytes") val totalBytes: Long = 0L,
    @SerialName("file_count") val fileCount: Int = 0,
    @SerialName("ring_count") val ringCount: Int = 0,
)

@Serializable
data class ServerLogsResponse(
    val ok: Boolean = true,
    /** False for paired devices: they read the logs, only the owner changes or empties them. */
    @SerialName("can_manage") val canManage: Boolean = true,
    val lines: List<String> = emptyList(),
    val settings: ServerLogSettings = ServerLogSettings(),
    val stats: ServerLogStats = ServerLogStats(),
)

/** Numeric comparison of "x.y.z" versions; suffixes such as "-foss" are ignored. */
fun isNewerVersion(latest: String, installed: String): Boolean {
    val parts = { v: String -> v.substringBefore('-').split('.').mapNotNull { it.toIntOrNull() } }
    val new = parts(latest)
    val old = parts(installed)
    if (new.isEmpty() || old.isEmpty()) return false
    for (i in 0 until maxOf(new.size, old.size)) {
        val diff = new.getOrElse(i) { 0 }.compareTo(old.getOrElse(i) { 0 })
        if (diff != 0) return diff > 0
    }
    return false
}

@Serializable
data class Transcription(val text: String = "")

@Serializable
data class SpeechModel(
    val installed: Boolean = false,
    /** Bytes to download. */
    val size: Long = 0,
    val downloading: Boolean = false,
    val received: Long = 0,
    val error: String = "",
)

@Serializable
data class SpeechStatus(val available: Boolean = false, val models: Map<String, SpeechModel> = emptyMap())
