package dev.sergiomoral.loro.data

import kotlinx.serialization.SerialName
import kotlinx.serialization.Serializable

/** The task contract as a turn left it: each approved criterion with what its command gave. Texts come translated. */
@Serializable
data class TaskContract(
    /** active | met | failed | cancelled */
    val status: String = "",
    val round: Int = 0,
    @SerialName("max_rounds") val maxRounds: Int = 0,
    val passed: Int = 0,
    val total: Int = 0,
    val heading: String = "",
    val line: String = "",
    val results: List<ContractCheck> = emptyList(),
)

@Serializable
data class ContractCheck(
    val text: String = "",
    val command: String = "",
    val ok: Boolean = false,
    val code: Int = 0,
    /** The end of the output, only for a command that failed. */
    val output: String = "",
)

/** One criterion while the owner edits it: what has to be true and the command that proves it. */
@Serializable
data class ContractCriterion(val text: String = "", val command: String = "")

/** What `/contracts/draft` proposes: from the conversation's engine («model») or the project's checks («project»). */
@Serializable
data class ContractDraft(val criteria: List<ContractCriterion> = emptyList(), val source: String = "")
