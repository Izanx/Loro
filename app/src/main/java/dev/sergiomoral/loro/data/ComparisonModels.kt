package dev.sergiomoral.loro.data

import kotlinx.serialization.SerialName
import kotlinx.serialization.Serializable

/** `/models/comparisons` (block 11): the reports, newest first, whether one is running and the night switch. */
@Serializable
data class Comparisons(
    val reports: List<ComparisonReport> = emptyList(),
    val running: ComparisonProgress? = null,
    val calibrated: Boolean = false,
    val enabled: Boolean = false,
    @SerialName("max_cases") val maxCases: Int = 6,
    val repetitions: Int = 2,
)

@Serializable
data class ComparisonProgress(val id: String = "", val done: Int = 0, val total: Int = 0)

@Serializable
data class ComparisonReport(
    val id: String = "",
    val project: String = "",
    val origin: String = "owner",
    val started: String = "",
    val repetitions: Int = 2,
    val sides: List<ComparisonSide> = emptyList(),
    val cases: List<ComparisonCase> = emptyList(),
    @SerialName("left_out") val leftOut: Int = 0,
    @SerialName("not_reproducible") val notReproducible: Int = 0,
    val verdict: ComparisonVerdict = ComparisonVerdict(),
    val proposal: ComparisonProposal? = null,
    val headline: String = "",
)

@Serializable
data class ComparisonSide(val key: String = "", val engine: String = "", val model: String = "", val label: String = "")

@Serializable
data class ComparisonCase(val request: String = "", val checks: List<String> = emptyList())

@Serializable
data class ComparisonVerdict(
    val figures: Map<String, ComparisonFigures> = emptyMap(),
    val stable: Boolean = true,
    val conclusion: String = "",
    val winner: String = "",
)

@Serializable
data class ComparisonFigures(
    val runs: Int = 0,
    val passed: Int = 0,
    @SerialName("minutes_each") val minutesEach: Double = 0.0,
    @SerialName("tokens_each") val tokensEach: Long = 0,
)

@Serializable
data class ComparisonProposal(
    val model: String = "",
    val engine: String = "",
    val posts: List<ComparisonPost> = emptyList(),
    val state: String = "open",
)

@Serializable
data class ComparisonPost(val id: String = "", val name: String = "")

/** What a report concludes, in the owner's words (the keys of the dictionary). */
internal fun conclusionText(conclusion: String): String = when (conclusion) {
    "calibration" -> "Calibration"
    "orientative" -> "Only orientative"
    "nothing" -> "Nothing to compare"
    "wins" -> "One model won"
    "tie" -> "Tie"
    "stopped" -> "Comparison stopped"
    else -> "Comparison running"
}
