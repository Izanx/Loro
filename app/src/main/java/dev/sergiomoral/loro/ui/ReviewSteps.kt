package dev.sergiomoral.loro.ui

import dev.sergiomoral.loro.data.AgentStep

/** The final review's own steps fold into ONE step of this kind: «Final review · <engine>», with the real steps inside. */
internal const val REVIEW_KIND = "review"

private const val REVIEW_PREFIX = "review-"

/** The reviewer's events carry `review: true` and an executor id that starts with «review-». */
internal fun isReviewEvent(review: Boolean, executorId: String): Boolean = review || executorId.startsWith(REVIEW_PREFIX)

private fun normalizedName(text: String): String = text.trim().lowercase().replace(Regex("[\\s-]+"), "_")

/** An engine's step that is only the generic «agent response» label: no text, no tool, nothing to show. */
internal fun isGenericAgentResponse(
    toolName: String, state: String, label: String, detail: String, output: String, command: String, paths: List<String>,
): Boolean =
    listOf(toolName, state, label).any { normalizedName(it) == "agent_response" } &&
        detail.isBlank() && output.isBlank() && command.isBlank() && paths.isEmpty()

/** Adds [inner] (one real step, with its `key`) to the folded review step [key]; creates that step on the first one. */
internal fun foldReviewStep(steps: List<AgentStep>, key: String, title: String, inner: AgentStep): List<AgentStep> {
    val at = steps.indexOfFirst { it.kind == REVIEW_KIND && it.key == key }
    if (at < 0) {
        val group = AgentStep(index = steps.size, title = title, kind = REVIEW_KIND, toolName = "review", key = key,
            isDone = false, children = listOf(inner))
        return steps + group
    }
    val group = steps[at]
    val inside = group.children.indexOfFirst { it.key == inner.key }
    val children = if (inside >= 0) group.children.toMutableList().also { it[inside] = inner } else group.children + inner
    return steps.toMutableList().also { it[at] = group.copy(children = children) }
}

/** The review ended (verdict, failure or end of the turn): its spinner stops. */
internal fun finishReviewSteps(steps: List<AgentStep>): List<AgentStep> =
    if (steps.none { it.kind == REVIEW_KIND && !it.isDone }) steps
    else steps.map { if (it.kind == REVIEW_KIND) it.copy(isDone = true) else it }
