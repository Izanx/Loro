package dev.sergiomoral.loro.data

import kotlinx.serialization.SerialName
import kotlinx.serialization.Serializable

// --- Relays between engines (docs/design/tareas-relevo-memoria.md §3) ---

@Serializable
data class HandoffPreview(
    val packet: String = "",
    val goal: String = "",
    @SerialName("task_id") val taskId: String? = null,
    @SerialName("redacted_count") val redactedCount: Int = 0,
    @SerialName("requires_review") val requiresReview: Boolean = true,
    val warnings: List<String> = emptyList(),
)

@Serializable
data class RelayState(
    @SerialName("request_id") val requestId: String,
    @SerialName("task_id") val taskId: String? = null,
    val state: String,
    @SerialName("target_engine") val targetEngine: String = "",
    @SerialName("target_conversation_id") val targetConversationId: String? = null,
)

@Serializable
data class TaskInfo(val id: String, val title: String = "", val goal: String = "")

@Serializable
data class TaskConversation(
    val engine: String,
    @SerialName("conversation_id") val conversationId: String,
    val role: String = "",
)

@Serializable
data class TaskLinks(val task: TaskInfo, val conversations: List<TaskConversation> = emptyList())

// --- Collective memory and skills (docs/design/tareas-relevo-memoria.md §4) ---

@Serializable
data class MemoryEntry(
    val id: String,
    val scope: String = "general",
    val project: String? = null,
    val category: String = "otro",
    val title: String = "",
    val text: String = "",
    val status: String = "active",
    val origin: String = "user",
    @SerialName("replaces_id") val replacesId: String? = null,
    val version: Int = 1,
    @SerialName("updated_at") val updatedAt: String = "",
    /** Project files the memory names, relative to the project (empty with a server that does not send them). */
    val paths: List<String> = emptyList(),
    /** The files it names changed after it was written: it may be outdated (only an active project memory). */
    val stale: Boolean = false,
    @SerialName("stale_paths") val stalePaths: List<String> = emptyList(),
    /** A rule Loro proposed from the owner's corrections (origin "learned"): the reasons it came from. */
    @SerialName("learned_from") val learnedFrom: List<LearnedReason> = emptyList(),
)

/** One of the owner's reasons a learned rule was proposed from, with when it was written (ISO). */
@Serializable
data class LearnedReason(val reason: String = "", val at: String = "")

@Serializable
data class SkillInfo(
    val id: String,
    val name: String = "",
    val description: String = "",
    val path: String = "",
    val scope: String = "general",
    val enabled: Boolean = true,
    val content: String? = null,
)

@Serializable
data class KnowledgeOverview(
    val project: String = "",
    val memories: List<MemoryEntry> = emptyList(),
    val proposals: List<MemoryEntry> = emptyList(),
    val skills: List<SkillInfo> = emptyList(),
    @SerialName("skill_sources") val skillSources: List<String> = emptyList(),
    @SerialName("skill_proposals") val skillProposals: List<SkillProposal> = emptyList(),
    /** How much of the shared memory budget the memories take, and which ones agents would not receive (C-45). */
    @SerialName("memory_budget") val memoryBudget: MemoryBudget? = null,
)

/** Characters the memories take against the shared budget. `left` are the memories an agent would not receive. */
@Serializable
data class MemoryBudget(
    val budget: Int = 0,
    val total: Int = 0,
    val used: Int = 0,
    val fits: Int = 0,
    val left: List<MemoryBudgetLeft> = emptyList(),
)

@Serializable
data class MemoryBudgetLeft(
    val id: String = "",
    val title: String = "",
    val scope: String = "general",
    val chars: Int = 0,
)

@Serializable
data class SkillProposal(
    val id: String,
    val name: String = "",
    val description: String = "",
    val content: String = "",
    val scope: String = "project",
    val project: String? = null,
    val origin: String = "user",
    val path: String? = null,
    @SerialName("created_at") val createdAt: String = "",
    /** Updates the skill with this name instead of creating one. */
    val overwrite: Int = 0,
    /** Memories it gathers, comma separated: creating it retires them. */
    @SerialName("retire_ids") val retireIds: String = "",
)

@Serializable
data class KnowledgeImported(val memories: Int = 0, val skills: Int = 0, val skipped: Int = 0)

@Serializable
data class MemoryCreateResult(
    val created: Boolean = false,
    val entry: MemoryEntry? = null,
    val similar: List<MemoryEntry> = emptyList(),
)

// --- Skills made by others (C-99) ---

/** A result of the skill search. Only [source], [ref], [rawUrl], the name and the description go back to the server. */
@Serializable
data class SkillCandidate(
    val source: String,
    val ref: String,
    val name: String = "",
    val description: String = "",
    val author: String = "",
    val url: String = "",
    @SerialName("raw_url") val rawUrl: String = "",
    val verified: Boolean = false,
    val agents: List<String> = emptyList(),
    val rating: Double? = null,
    @SerialName("rating_count") val ratingCount: Int = 0,
    val stars: Int? = null,
    val license: String? = null,
    val updated: String? = null,
)

@Serializable
data class SkillSearchResult(val items: List<SkillCandidate> = emptyList(), val failed: List<String> = emptyList())

/** What the server read from the text of a SKILL.md; it never runs anything. */
@Serializable
data class SkillAnalysis(
    val shell: Boolean = false,
    val deletes: Boolean = false,
    @SerialName("reads_secrets") val readsSecrets: Boolean = false,
    val injection: List<String> = emptyList(),
    val hosts: List<String> = emptyList(),
    @SerialName("allowed_tools") val allowedTools: String = "",
    val scripts: Boolean = false,
    val lines: Int = 0,
    val bytes: Int = 0,
)

/** Health of the repository a skill lives in, read from GitHub. [warnings] holds keys: archived, no_license, fork, stale. */
@Serializable
data class SkillFacts(
    val stars: Long? = null,
    val forks: Long? = null,
    @SerialName("open_issues") val openIssues: Long? = null,
    val license: String? = null,
    val created: String = "",
    val updated: String = "",
    val archived: Boolean = false,
    val fork: Boolean = false,
    @SerialName("owner_type") val ownerType: String = "",
    val warnings: List<String>? = null,
)

@Serializable
data class SkillDetail(val content: String = "", val analysis: SkillAnalysis = SkillAnalysis(), val facts: SkillFacts = SkillFacts())

/** C-100: a server of the official MCP registry, as the search lists it. Read only. */
@Serializable
data class McpItem(
    val ref: String = "",
    val name: String = "",
    val title: String = "",
    val description: String = "",
    val version: String = "",
    val url: String = "",
    val repo: String = "",
    val kinds: List<String> = emptyList(),
)

@Serializable
data class McpSearchResult(val items: List<McpItem> = emptyList(), val failed: List<String> = emptyList())

@Serializable
data class McpEnv(val name: String = "", val description: String = "", val required: Boolean = false, val secret: Boolean = false)

@Serializable
data class McpPackage(
    val type: String = "",
    val identifier: String = "",
    val version: String = "",
    val command: String = "",
    val transport: String = "",
    val env: List<McpEnv> = emptyList(),
)

@Serializable
data class McpRemote(val type: String = "", val url: String = "", val headers: List<String> = emptyList())

/** What an entry of the registry would do on the computer, read from the entry itself; nothing is run. */
@Serializable
data class McpAnalysis(
    @SerialName("runs_code") val runsCode: Boolean = false,
    val remote: Boolean = false,
    @SerialName("asks_secrets") val asksSecrets: Boolean = false,
    val packages: List<McpPackage> = emptyList(),
    val remotes: List<McpRemote> = emptyList(),
    val repository: Boolean = false,
)

@Serializable
data class McpDetail(
    val item: McpItem = McpItem(),
    val analysis: McpAnalysis = McpAnalysis(),
    val facts: SkillFacts = SkillFacts(),
    @SerialName("repository_url") val repositoryUrl: String = "",
)


/** C-100: a server of others installed in Loro. The keys come with a flag for «filled in»; their values never leave the computer. */
@Serializable
data class McpKeyState(val name: String = "", val set: Boolean = false, val required: Boolean = false)

@Serializable
data class McpInstalled(
    val id: String = "",
    val name: String = "",
    val title: String = "",
    val version: String = "",
    val kind: String = "stdio",
    val command: String = "",
    val url: String = "",
    val keys: List<McpKeyState> = emptyList(),
    val all: Boolean = false,
    val projects: List<String> = emptyList(),
)

@Serializable
data class McpInstalledList(val items: List<McpInstalled> = emptyList())
