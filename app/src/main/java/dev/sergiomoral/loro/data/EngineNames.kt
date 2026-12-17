package dev.sergiomoral.loro.data

/** Short engine names, in one place. Engines added to the server by a connector take the name it sends. */
object EngineNames {
    private val builtIn = mapOf(
        "agy" to "Antigravity",
        "codex" to "Codex",
        "claude" to "Claude",
        "opencode" to "OpenCode",
        "orchestrator" to "Orchestrator",
    )

    @Volatile
    private var added: Map<String, String> = emptyMap()

    fun learn(engines: List<EngineItem>) {
        added = added + engines.filter { it.id !in builtIn }.associate { it.id to it.name }
    }

    fun of(id: String): String = builtIn[id] ?: added[id] ?: id
}
