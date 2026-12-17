package dev.sergiomoral.loro.data

import kotlinx.serialization.SerialName
import kotlinx.serialization.Serializable

@Serializable
data class GitGenerateCommitResponse(
    val ok: Boolean = false,
    val title: String = "",
    val description: String = ""
)

@Serializable
data class GitActionResponse(
    val ok: Boolean = false,
    val hash: String = "",
    val pushed: Boolean = false,
    @SerialName("push_error") val pushError: String = "",
    val output: String = ""
)

@Serializable
data class GitWorkspaceFile(
    val path: String,
    /** Two-letter `git status --porcelain` code, trimmed (e.g. "M", "A", "D", "??", "R"). */
    val status: String = "",
    val staged: Boolean = false,
    val unstaged: Boolean = false,
    val untracked: Boolean = false
)

@Serializable
data class GitHistoryItem(
    val id: String,
    val author: String,
    val subject: String,
    @SerialName("created_at") val createdAt: String
)

@Serializable
data class GitWorkspaceStatus(
    val branch: String = "",
    val branches: List<String> = emptyList(),
    val files: List<GitWorkspaceFile> = emptyList(),
    val history: List<GitHistoryItem> = emptyList(),
    /** Commits to push and to pull; null when the branch has no remote one. */
    val ahead: Int? = null,
    val behind: Int? = null,
    val stashes: List<GitStash> = emptyList(),
    val worktrees: List<GitWorktree> = emptyList(),
)

@Serializable
data class GitStash(val ref: String, val id: String, val message: String = "")

@Serializable
data class GitWorktree(
    val path: String,
    val branch: String = "",
    val main: Boolean = false,
    val current: Boolean = false,
    /** A copy Loro keeps for a conversation: it has its own card to apply or discard it. */
    val managed: Boolean = false,
)

@Serializable
data class GitCommitFiles(val paths: List<String> = emptyList())

/** A label on a commit of the history (REPO-2): the current branch, a branch, a remote branch or a tag. */
@Serializable
data class GitRef(val name: String, val kind: String = "branch")

/** One row of the history with its lane graph: `up` and `down` hold [from lane, to lane, colour]. */
@Serializable
data class GitGraphCommit(
    val id: String,
    val short: String = "",
    val parents: List<String> = emptyList(),
    val author: String = "",
    val date: String = "",
    val subject: String = "",
    val refs: List<GitRef> = emptyList(),
    val lane: Int = 0,
    val color: Int = 0,
    val up: List<List<Int>> = emptyList(),
    val down: List<List<Int>> = emptyList(),
)

@Serializable
data class GitGraphHistory(val commits: List<GitGraphCommit> = emptyList(), val width: Int = 1, val more: Boolean = false)

@Serializable
data class GitCommitFile(
    val status: String = "M",
    @SerialName("previous_path") val previousPath: String = "",
    val path: String = "",
    val additions: Int? = null,
    val deletions: Int? = null,
)

@Serializable
data class GitCommitDetail(
    val id: String = "",
    val short: String = "",
    val parents: List<String> = emptyList(),
    val author: String = "",
    val date: String = "",
    val committer: String = "",
    val refs: List<GitRef> = emptyList(),
    val subject: String = "",
    val body: String = "",
    val files: List<GitCommitFile> = emptyList(),
)

@Serializable
data class GitBranchInfo(
    val name: String,
    val upstream: String = "",
    val ahead: Int = 0,
    val behind: Int = 0,
    val gone: Boolean = false,
    val current: Boolean = false,
    val date: String = "",
    val commit: String = "",
    val subject: String = "",
    val author: String = "",
)

/** A branch of a remote with its last commit, and how the local branch of the same name compares. */
@Serializable
data class GitRemoteBranch(
    val name: String,
    val date: String = "",
    val commit: String = "",
    val subject: String = "",
    val author: String = "",
    val local: Boolean = false,
    val ahead: Int = 0,
    val behind: Int = 0,
)

@Serializable
data class GitRemoteInfo(
    val name: String,
    val branches: List<String> = emptyList(),
    val details: List<GitRemoteBranch> = emptyList(),
    val url: String = "",
)

@Serializable
data class GitTagInfo(val name: String, val commit: String = "")

/** Everything the «Repository» tab lists besides the history. */
@Serializable
data class GitRepositoryOverview(
    val branch: String = "",
    val detached: Boolean = false,
    val branches: List<GitBranchInfo> = emptyList(),
    val remotes: List<GitRemoteInfo> = emptyList(),
    val tags: List<GitTagInfo> = emptyList(),
    val changes: Int = 0,
    @SerialName("fetched_at") val fetchedAt: String = "",
    val stashes: List<GitStash> = emptyList(),
    val worktrees: List<GitWorktree> = emptyList(),
)

@Serializable
data class GitCommitDiff(val diff: String = "")
