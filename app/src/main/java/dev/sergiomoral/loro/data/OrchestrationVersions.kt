package dev.sergiomoral.loro.data

import kotlinx.serialization.SerialName
import kotlinx.serialization.Serializable

/**
 * 67, «Several versions»: the same task made by 2 or 3 engines, each in its own copy. The reviewer only recommends
 * one ([recommended], 0 = none); the owner applies one or discards them all. [status]: "pending" (the copies wait),
 * "applied" ([chosen] went into the project) or "discarded".
 */
@Serializable
data class OrchestrationVersions(
    val id: String = "",
    val status: String = "",
    val goal: String = "",
    val verification: String = "",
    val recommended: Int = 0,
    val recommendation: String = "",
    val reviewer: VersionsReviewer = VersionsReviewer(),
    val chosen: Int = 0,
    val message: String = "",
    val items: List<OrchestrationVersion> = emptyList(),
) {
    val waiting: Boolean get() = status == "pending"
}

@Serializable
data class VersionsReviewer(
    val engine: String = "",
    @SerialName("executor_id") val executorId: String = "",
    val model: String = "",
)

@Serializable
data class OrchestrationVersion(
    val n: Int = 0,
    @SerialName("executor_id") val executorId: String = "",
    val engine: String = "",
    val model: String = "",
    val status: String = "",
    val failed: Boolean = false,
    val error: String = "",
    val files: List<String> = emptyList(),
    val stat: VersionStat = VersionStat(),
    /** One line per file: «path +added −removed». */
    val summary: String = "",
    /** The output of the check run in its copy ("" when none was asked for or it could not run). */
    val check: String = "",
    val usage: UsageInfo? = null,
    val report: String = "",
    val diff: String = "",
    @SerialName("diff_clipped") val diffClipped: Boolean = false,
    /** Where its changes were kept as a patch once the owner chose. */
    val patch: String = "",
)

@Serializable
data class VersionStat(val files: Int = 0, val added: Int = 0, val removed: Int = 0)

/** Who would make each version now and how much quota each engine has left, for the confirmation. */
@Serializable
data class VersionsPreview(
    val counts: List<Int> = listOf(2, 3),
    val default: Int = 2,
    val engines: Int = 0,
    val versions: List<VersionCandidate> = emptyList(),
    val reason: String = "",
)

@Serializable
data class VersionCandidate(
    @SerialName("executor_id") val executorId: String = "",
    val engine: String = "",
    val model: String = "",
    @SerialName("remaining_percent") val remainingPercent: Int? = null,
)

@Serializable
data class VersionsResolved(val ok: Boolean = false, val versions: OrchestrationVersions? = null)
