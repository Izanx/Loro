package dev.sergiomoral.loro.data

import kotlinx.serialization.SerialName
import kotlinx.serialization.Serializable
import java.text.NumberFormat
import java.util.Locale

@Serializable
internal data class PerformanceSnapshot(
    val server: ProcessUsage,
    val engines: List<EngineProcess>,
    @SerialName("memory_warning_bytes") val memoryWarningBytes: Long,
) {
    val memoryWarning: Boolean get() = server.rssBytes > memoryWarningBytes
}

@Serializable
internal data class ProcessUsage(
    @SerialName("rss_bytes") val rssBytes: Long,
    @SerialName("cpu_percent") val cpuPercent: Double,
)

@Serializable
internal data class EngineProcess(
    val pid: Int,
    val engine: String,
    @SerialName("conversation_id") val conversationId: String? = null,
    @SerialName("started_at") val startedAt: Double,
    @SerialName("rss_bytes") val rssBytes: Long,
    @SerialName("cpu_percent") val cpuPercent: Double,
    @SerialName("uptime_seconds") val uptimeSeconds: Long,
    @SerialName("in_turn") val inTurn: Boolean? = null,
    @SerialName("can_restart") val canRestart: Boolean = false,
) {
    val restartAllowed: Boolean get() = canRestart && inTurn == false
}

internal fun formatPerformanceNumber(value: Double, locale: Locale): String =
    NumberFormat.getNumberInstance(locale).apply { maximumFractionDigits = 1 }.format(value)

internal fun formatPerformanceMemory(bytes: Long, locale: Locale): String {
    val mib = bytes / 1_048_576.0
    return if (mib >= 1024) "${formatPerformanceNumber(mib / 1024, locale)} GiB"
    else "${formatPerformanceNumber(mib, locale)} MiB"
}

internal fun formatPerformanceUptime(seconds: Long): String = when {
    seconds < 60 -> "$seconds s"
    seconds < 3600 -> "${seconds / 60} min"
    else -> "${seconds / 3600} h ${seconds / 60 % 60} min"
}
