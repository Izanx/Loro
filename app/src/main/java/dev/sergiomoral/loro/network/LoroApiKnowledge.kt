package dev.sergiomoral.loro.network

import dev.sergiomoral.loro.data.KnowledgeImported
import dev.sergiomoral.loro.data.KnowledgeOverview
import dev.sergiomoral.loro.data.MemoryCreateResult
import dev.sergiomoral.loro.data.MemoryEntry
import dev.sergiomoral.loro.data.SkillInfo
import dev.sergiomoral.loro.data.UploadedImage
import dev.sergiomoral.loro.ui.i18n.tr
import java.io.IOException
import java.net.URLEncoder
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.withContext
import kotlinx.serialization.json.JsonArray
import kotlinx.serialization.json.JsonObject
import kotlinx.serialization.json.JsonPrimitive
import kotlinx.serialization.json.buildJsonObject
import okio.source

// Collective memory, skills and the MCP finder: the knowledge calls of LoroApiClient, kept apart so that file stops growing.

suspend fun LoroApiClient.knowledge(baseUrl: String, token: String, project: String?): KnowledgeOverview =
    json.decodeFromString(getJson(baseUrl, token,
        "/knowledge" + (project?.takeIf { it.isNotBlank() }?.let { "?project=${URLEncoder.encode(it, "UTF-8")}" } ?: "")))

private fun memoryBody(text: String?, scope: String?, project: String?, category: String?, force: Boolean? = null) =
    buildJsonObject {
        text?.let { put("text", JsonPrimitive(it)) }
        scope?.let { put("scope", JsonPrimitive(it)) }
        if (scope == "project") project?.let { put("project", JsonPrimitive(it)) }
        category?.let { put("category", JsonPrimitive(it)) }
        force?.let { put("force", JsonPrimitive(it)) }
    }.toString()

suspend fun LoroApiClient.createMemory(
    baseUrl: String, token: String, text: String, scope: String, project: String?, category: String, force: Boolean = false,
): MemoryCreateResult = json.decodeFromString(
    postJson(baseUrl, token, "/knowledge/memories", memoryBody(text, scope, project, category, force)))

suspend fun LoroApiClient.updateMemory(
    baseUrl: String, token: String, id: String, text: String?, scope: String? = null, project: String? = null, category: String? = null,
): MemoryEntry = json.decodeFromString(
    postJson(baseUrl, token, "/knowledge/memories/${URLEncoder.encode(id, "UTF-8")}", memoryBody(text, scope, project, category), method = "PATCH"))

suspend fun LoroApiClient.approveMemory(
    baseUrl: String, token: String, id: String, text: String? = null, scope: String? = null, project: String? = null,
    category: String? = null, keepBoth: Boolean = false,
): MemoryEntry {
    val body = json.parseToJsonElement(memoryBody(text, scope, project, category)).let { el ->
        buildJsonObject {
            (el as JsonObject).forEach { (k, v) -> put(k, v) }
            if (keepBoth) put("keep_both", JsonPrimitive(true))
        }
    }.toString()
    return json.decodeFromString(postJson(baseUrl, token, "/knowledge/memories/${URLEncoder.encode(id, "UTF-8")}/approve", body))
}

private fun skillBody(
    name: String, description: String, content: String, scope: String, project: String?,
    memoryIds: List<String> = emptyList(), keepMemories: Boolean = false,
) = buildJsonObject {
        put("name", JsonPrimitive(name))
        put("description", JsonPrimitive(description))
        put("content", JsonPrimitive(content))
        put("scope", JsonPrimitive(scope))
        if (scope == "project") project?.let { put("project", JsonPrimitive(it)) }
        if (memoryIds.isNotEmpty()) put("source_memory_ids", JsonArray(memoryIds.map { JsonPrimitive(it) }))
        if (keepMemories) put("keep_memories", JsonPrimitive(true))
    }.toString()

/** The history up to a message, uploaded as a file the new conversation starts from. */
suspend fun LoroApiClient.branchContext(baseUrl: String, token: String, messages: List<Pair<String, String>>): UploadedImage =
    withContext(Dispatchers.IO) {
        val body = buildJsonObject {
            put("messages", JsonArray(messages.map { (role, text) ->
                buildJsonObject {
                    put("role", JsonPrimitive(role))
                    put("text", JsonPrimitive(text))
                }
            }))
        }
        json.decodeFromString(postJson(baseUrl, token, "/conversations/branch", body.toString()))
    }

/** Memories and skills of a project, as the text of a file. */
suspend fun LoroApiClient.exportKnowledge(baseUrl: String, token: String, project: String?): String = withContext(Dispatchers.IO) {
    val query = project?.let { "?project=" + URLEncoder.encode(it, "UTF-8") }.orEmpty()
    getJson(baseUrl, token, "/knowledge/export$query")
}

suspend fun LoroApiClient.importKnowledge(baseUrl: String, token: String, file: String, project: String?): KnowledgeImported {
    val data = json.parseToJsonElement(file) as? JsonObject
    if (data == null || !isKnowledgeExport(data)) throw IOException(tr("That is not a Loro knowledge file."))
    val body = buildJsonObject {
        project?.let { put("project", JsonPrimitive(it)) }
        put("memories", data["memories"] ?: JsonArray(emptyList()))
        put("skills", data["skills"] ?: JsonArray(emptyList()))
    }
    return json.decodeFromString(postJson(baseUrl, token, "/knowledge/import", body.toString()))
}

suspend fun LoroApiClient.proposeSkill(
    baseUrl: String, token: String, name: String, description: String, content: String, scope: String, project: String?,
    memoryIds: List<String>,
): dev.sergiomoral.loro.data.SkillProposal = json.decodeFromString(
    postJson(baseUrl, token, "/knowledge/skill-proposals", skillBody(name, description, content, scope, project, memoryIds)))

/** Writes the reviewed SKILL.md (never overwrites an existing skill). */
suspend fun LoroApiClient.approveSkill(
    baseUrl: String, token: String, id: String, name: String, description: String, content: String, scope: String, project: String?,
    keepMemories: Boolean,
): dev.sergiomoral.loro.data.SkillProposal = json.decodeFromString(
    postJson(baseUrl, token, "/knowledge/skill-proposals/${URLEncoder.encode(id, "UTF-8")}/approve",
        skillBody(name, description, content, scope, project, keepMemories = keepMemories)))

/** C-99: search skills made by others, in several public sources at once. */
suspend fun LoroApiClient.discoverSkills(baseUrl: String, token: String, query: String): dev.sergiomoral.loro.data.SkillSearchResult =
    json.decodeFromString(getJson(baseUrl, token, "/knowledge/discover?q=" + URLEncoder.encode(query, "UTF-8")))

/** C-100: MCP servers of the official registry; read only. */
suspend fun LoroApiClient.discoverMcp(baseUrl: String, token: String, query: String): dev.sergiomoral.loro.data.McpSearchResult =
    json.decodeFromString(getJson(baseUrl, token, "/knowledge/mcp/discover?q=" + URLEncoder.encode(query, "UTF-8")))

suspend fun LoroApiClient.discoverMcpDetail(baseUrl: String, token: String, ref: String): dev.sergiomoral.loro.data.McpDetail =
    json.decodeFromString(postJson(baseUrl, token, "/knowledge/mcp/detail", buildJsonObject { put("ref", JsonPrimitive(ref)) }.toString()))

/** C-100: servers of others installed in Loro, switched on or off per project. */
suspend fun LoroApiClient.mcpInstalled(baseUrl: String, token: String): List<dev.sergiomoral.loro.data.McpInstalled> =
    json.decodeFromString<dev.sergiomoral.loro.data.McpInstalledList>(getJson(baseUrl, token, "/knowledge/mcp/installed")).items

suspend fun LoroApiClient.mcpInstall(
    baseUrl: String, token: String, ref: String, packageIndex: Int, remoteIndex: Int?, values: Map<String, String>,
) {
    postJson(baseUrl, token, "/knowledge/mcp/install", buildJsonObject {
        put("ref", JsonPrimitive(ref))
        put("package", JsonPrimitive(packageIndex))
        if (remoteIndex != null) put("remote", JsonPrimitive(remoteIndex))
        put("values", buildJsonObject { values.forEach { (k, v) -> put(k, JsonPrimitive(v)) } })
        put("confirmed", JsonPrimitive(true))
    }.toString())
}

suspend fun LoroApiClient.mcpEnable(
    baseUrl: String, token: String, id: String, on: Boolean, everywhere: Boolean, project: String?,
): List<dev.sergiomoral.loro.data.McpInstalled> = json.decodeFromString<dev.sergiomoral.loro.data.McpInstalledList>(
    postJson(baseUrl, token, "/knowledge/mcp/${URLEncoder.encode(id, "UTF-8")}/enable", buildJsonObject {
        put("on", JsonPrimitive(on))
        put("everywhere", JsonPrimitive(everywhere))
        if (project != null) put("project", JsonPrimitive(project))
    }.toString())).items

suspend fun LoroApiClient.mcpRemove(baseUrl: String, token: String, id: String): List<dev.sergiomoral.loro.data.McpInstalled> =
    json.decodeFromString<dev.sergiomoral.loro.data.McpInstalledList>(
        postJson(baseUrl, token, "/knowledge/mcp/${URLEncoder.encode(id, "UTF-8")}", "{}", method = "DELETE")).items

private fun candidateBody(c: dev.sergiomoral.loro.data.SkillCandidate) = buildJsonObject {
    put("source", JsonPrimitive(c.source))
    put("ref", JsonPrimitive(c.ref))
    put("name", JsonPrimitive(c.name))
    put("description", JsonPrimitive(c.description.take(2000)))
    put("raw_url", JsonPrimitive(c.rawUrl))
}

suspend fun LoroApiClient.discoverDetail(baseUrl: String, token: String, c: dev.sergiomoral.loro.data.SkillCandidate): dev.sergiomoral.loro.data.SkillDetail =
    json.decodeFromString(postJson(baseUrl, token, "/knowledge/discover/detail", candidateBody(c).toString()))

/** Leaves the found skill as a proposal; nothing is written until the owner approves it. */
suspend fun LoroApiClient.installDiscovered(
    baseUrl: String, token: String, c: dev.sergiomoral.loro.data.SkillCandidate, scope: String, project: String?,
): dev.sergiomoral.loro.data.SkillProposal {
    val body = buildJsonObject {
        candidateBody(c).forEach { (k, v) -> put(k, v) }
        put("scope", JsonPrimitive(scope))
        if (scope == "project") project?.let { put("project", JsonPrimitive(it)) }
    }
    return json.decodeFromString(postJson(baseUrl, token, "/knowledge/discover/install", body.toString()))
}

suspend fun LoroApiClient.discardSkillProposal(baseUrl: String, token: String, id: String) {
    postJson(baseUrl, token, "/knowledge/skill-proposals/${URLEncoder.encode(id, "UTF-8")}", "{}", method = "DELETE")
}

/** «Still valid»: the server stores when, and at which commit, the owner checked it. */
suspend fun LoroApiClient.confirmMemory(baseUrl: String, token: String, id: String): MemoryEntry =
    json.decodeFromString(postJson(baseUrl, token, "/knowledge/memories/${URLEncoder.encode(id, "UTF-8")}/confirm", "{}"))

suspend fun LoroApiClient.discardMemory(baseUrl: String, token: String, id: String) {
    postJson(baseUrl, token, "/knowledge/memories/${URLEncoder.encode(id, "UTF-8")}", "{}", method = "DELETE")
}

suspend fun LoroApiClient.readSkill(baseUrl: String, token: String, id: String, project: String?): SkillInfo =
    json.decodeFromString(getJson(baseUrl, token,
        "/knowledge/skills/${URLEncoder.encode(id, "UTF-8")}" +
            (project?.takeIf { it.isNotBlank() }?.let { "?project=${URLEncoder.encode(it, "UTF-8")}" } ?: "")))

suspend fun LoroApiClient.setSkillEnabled(baseUrl: String, token: String, id: String, enabled: Boolean) {
    postJson(baseUrl, token, "/knowledge/skills/${URLEncoder.encode(id, "UTF-8")}",
        buildJsonObject { put("enabled", JsonPrimitive(enabled)) }.toString(), method = "PUT")
}
