package dev.sergiomoral.loro.data

import kotlinx.serialization.SerialName
import kotlinx.serialization.Serializable

@Serializable
data class ProjectItem(
    val label: String,
    val path: String,
    /** Epoch seconds of the last time the project was worked on; 0 when unknown. */
    @SerialName("last_used") val lastUsed: Long = 0,
)

@Serializable
data class ProjectsResponse(
    @SerialName("active_workdir") val activeWorkdir: String = "",
    val projects: List<ProjectItem> = emptyList()
)

/** Branch, changed files and lines added and removed in a project's folder. */
@Serializable
data class ProjectChanges(
    val branch: String = "",
    val files: Int = 0,
    val additions: Int = 0,
    val deletions: Int = 0,
) {
    val isEmpty: Boolean get() = files == 0 && additions == 0 && deletions == 0
}

@Serializable
data class FsFilesResponse(
    val files: List<String> = emptyList()
)

@Serializable
data class DockerContainer(
    val name: String = "",
    val image: String = "",
    val status: String = "",
    val ports: String = ""
)

@Serializable
data class FsDirItem(
    val name: String = "",
    val path: String = "",
    @SerialName("is_git") val isGit: Boolean = false
)

@Serializable
data class FsBrowseResponse(
    @SerialName("current_path") val currentPath: String = "",
    @SerialName("parent_path") val parentPath: String? = null,
    val dirs: List<FsDirItem> = emptyList()
)

@Serializable
data class ProjectSharing(val path: String = "", val name: String = "", val shared: Boolean = false)

@Serializable
data class DiffFileItem(
    val path: String = "",
    @SerialName("display_path") val displayPath: String = "",
    val status: String = "M",
    val approved: Boolean = false,
    @SerialName("can_reject") val canReject: Boolean = true,
    val source: String = "git",
    val untracked: Boolean = false,
    /** Lines the file adds and removes in the diff; null when the diff does not cover it. */
    val additions: Int? = null,
    val deletions: Int? = null,
)

@Serializable
data class DiffResponse(
    @SerialName("is_git") val isGit: Boolean = false,
    val workdir: String = "",
    val files: List<DiffFileItem> = emptyList(),
    val diff: String = "",
    @SerialName("session_files") val sessionFiles: List<DiffFileItem> = emptyList(),
    @SerialName("session_diff") val sessionDiff: String = "",
    @SerialName("diff_source") val diffSource: String = "git",
    /** A turn of the conversation is working: its changes so far are the last turn. */
    @SerialName("turn_running") val turnRunning: Boolean = false,
)

@Serializable
data class WorkspaceEntry(
    val name: String,
    val path: String,
    val directory: Boolean,
    val size: Long? = null,
    /** «new» or «modified» in Git; a folder is marked when something inside it is. */
    val git: String = "",
)

@Serializable
data class WorkspaceDiskState(val revision: String = "", val missing: Boolean = false)

/** A hit of the project search: `line` is 0 when only the file name matched. */
@Serializable
data class ProjectMatch(val path: String, val line: Int = 0, val text: String = "")

@Serializable
data class ProjectSearch(val matches: List<ProjectMatch> = emptyList(), val truncated: Boolean = false)

@Serializable
data class CreatedFolder(val path: String)

@Serializable
data class WorkspaceListing(
    val path: String,
    val entries: List<WorkspaceEntry> = emptyList(),
    @SerialName("next_offset") val nextOffset: Int? = null
)

@Serializable
data class WorkspaceText(val content: String, val revision: String)

@Serializable
data class WorkspaceRevision(val revision: String)

@Serializable
data class PreviewPorts(val ports: List<Int> = emptyList())

@Serializable
data class PortPreview(val path: String)

/** CAP-16: one CI check of a pull request; [state] is "passed", "failed" or "pending". */
@Serializable
data class PullRequestCheck(val name: String = "", val state: String = "pending", val url: String = "")

@Serializable
data class PullRequestInfo(
    val number: Int = 0,
    val title: String = "",
    val state: String = "",
    val url: String = "",
    val branch: String = "",
    val base: String = "",
    val mergeable: String = "",
    val draft: Boolean = false,
    val checks: List<PullRequestCheck> = emptyList(),
    @SerialName("checks_state") val checksState: String = "none",
) {
    /** ADR-32: only when GitHub says it merges cleanly and the checks passed (or there are none); «unknown» and «pending» wait. */
    val canMerge: Boolean get() = state == "open" && !draft && mergeable == "mergeable" && checksState in setOf("passed", "none")
}

/** What `/git/pr` says: whether `gh` is there, and the open pull request of the branch (null when there is none). */
@Serializable
data class PullRequestStatus(
    val available: Boolean = false,
    val pr: PullRequestInfo? = null,
    val message: String = "",
)

/** 52: a turn that changed the project, as a point it can go back to. */
@Serializable
data class CheckpointFile(val status: String = "", val path: String = "")

@Serializable
data class Checkpoint(
    val index: Int = 0,
    /** Epoch seconds; 0 for a turn saved before the time was kept. */
    val at: Long = 0,
    val files: List<CheckpointFile> = emptyList(),
    val count: Int = 0,
)

@Serializable
data class CheckpointList(
    val checkpoints: List<Checkpoint> = emptyList(),
    @SerialName("turn_running") val turnRunning: Boolean = false,
)

@Serializable
data class CheckpointRestored(val restored: Int = 0)
