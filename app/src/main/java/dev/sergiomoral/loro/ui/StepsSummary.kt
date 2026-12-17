package dev.sergiomoral.loro.ui

import dev.sergiomoral.loro.data.AgentStep

/** UX-2: what the steps of a turn did, in the order the pill shows it. */
internal enum class StepsSummary { READ, EDIT, RUN, SEARCH, FAILED }

private val READ_TOOLS = setOf("view_file", "read_file", "read")
private val EDIT_TOOLS = setOf(
    "edit_file", "replace_file_content", "multi_replace_file_content", "apply_patch", "write_file", "write_to_file", "write",
)
private val RUN_TOOLS = setOf("run_command", "exec", "bash", "shell", "PowerShell")
private val SEARCH_TOOLS = setOf(
    "grep_search", "grep", "codebase_search", "find_files", "find_by_name", "glob", "list_dir", "list",
    "search_web", "websearch", "web_search", "read_url", "read_url_content", "webfetch",
)

internal fun stepGroup(toolName: String): StepsSummary? = when (toolName) {
    in READ_TOOLS -> StepsSummary.READ
    in EDIT_TOOLS -> StepsSummary.EDIT
    in RUN_TOOLS -> StepsSummary.RUN
    in SEARCH_TOOLS -> StepsSummary.SEARCH
    else -> null
}

private fun AgentStep.failed(): Boolean =
    (exitCode != null && exitCode != 0) || phase.equals("FAILED", ignoreCase = true)

/** How many steps of each group a turn had, failures last; groups with none are left out. */
internal fun stepBreakdown(steps: List<AgentStep>): List<Pair<StepsSummary, Int>> {
    val work = steps.filter { it.kind == "tool" }
    val counts = listOf(StepsSummary.READ, StepsSummary.EDIT, StepsSummary.RUN, StepsSummary.SEARCH)
        .map { group -> group to work.count { stepGroup(it.toolName) == group } }
    return (counts + (StepsSummary.FAILED to work.count { it.failed() })).filter { it.second > 0 }
}
