package dev.sergiomoral.loro.data

import kotlinx.serialization.SerialName
import kotlinx.serialization.Serializable

/** Proof book of an answer: each check the agent claimed, beside the command of the same turn that proves it (or why
 *  it does not), and the warnings when tests were changed to make them pass. Texts come translated from the server. */
@Serializable
data class ProofBook(
    val claims: List<ProofClaim> = emptyList(),
    val warnings: List<ProofWarning> = emptyList(),
)

@Serializable
data class ProofClaim(
    /** tests | build | lint */
    val kind: String = "",
    /** The sentence of the answer that claims it. */
    val text: String = "",
    /** verified | failed | masked | partial | stale | unverified */
    val state: String = "",
    val command: String = "",
    @SerialName("exit_code") val exitCode: Int? = null,
    val label: String = "",
)

@Serializable
data class ProofWarning(
    /** fixed_in_tests | tests_edited */
    val kind: String = "",
    val files: List<String> = emptyList(),
    val label: String = "",
)
