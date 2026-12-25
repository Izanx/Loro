package dev.sergiomoral.loro.data

import kotlinx.serialization.json.Json
import kotlinx.serialization.json.JsonArray
import kotlinx.serialization.json.JsonObject
import kotlinx.serialization.json.JsonPrimitive
import kotlinx.serialization.json.contentOrNull
import kotlinx.serialization.json.jsonObject

/** Where a long task stands, as the agent wrote it down (`GET /conversations/{id}/task-state`). Read only: only the agent writes it. */
data class TaskState(
    val goal: String = "",
    val done: List<String> = emptyList(),
    val failed: List<String> = emptyList(),
    val next: String = "",
)

/** The state of the answer; `null` when it is not an object with a goal. */
internal fun parseTaskState(body: String): TaskState? {
    val state = runCatching { Json.parseToJsonElement(body).jsonObject }.getOrNull() ?: return null
    val goal = state.text("goal")
    if (goal.isBlank()) return null
    return TaskState(goal, state.lines("done"), state.lines("failed"), state.text("next"))
}

private fun JsonObject.text(name: String): String = (this[name] as? JsonPrimitive)?.contentOrNull.orEmpty().trim()

private fun JsonObject.lines(name: String): List<String> =
    (this[name] as? JsonArray).orEmpty().mapNotNull { (it as? JsonPrimitive)?.takeIf { value -> value.isString }?.content?.trim()?.takeIf(String::isNotEmpty) }
