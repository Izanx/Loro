package dev.sergiomoral.loro.data

import kotlinx.serialization.SerialName
import kotlinx.serialization.Serializable

/** CAP-23: a file an agent produced in a project (plan, report…), as the server's gallery lists it. */
@Serializable
data class ProjectArtifact(
    val id: String = "",
    val name: String = "",
    val path: String = "",
    /** The conversation that wrote it; empty when unknown. */
    @SerialName("conversation_id") val conversationId: String = "",
    val engine: String = "",
    /** Epoch seconds. */
    @SerialName("updated_at") val updatedAt: Long = 0,
    val size: Long = 0,
    /** False when the file was deleted from the disk after it was listed. */
    val exists: Boolean = true,
)

@Serializable
data class ProjectArtifactsResponse(
    val ok: Boolean = true,
    val workdir: String = "",
    val artifacts: List<ProjectArtifact> = emptyList(),
)
