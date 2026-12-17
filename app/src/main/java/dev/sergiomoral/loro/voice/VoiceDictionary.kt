package dev.sergiomoral.loro.voice

/**
 * Words the recognizer gets wrong and the written form they should become (IDEA-01).
 * Only whole words match: «box node» becomes «Loro», but «boxnodes» is left alone.
 * Built-in entries for now; a per-project editor is still to come.
 */
object VoiceDictionary {
    private val builtIn = mapOf(
        "box node" to "Loro",
        "vox nod" to "Loro",
        "voz node" to "Loro",
    )

    /** Built-in entries plus the owner's own; the owner's win on the same word. */
    fun apply(text: String, userEntries: Map<String, String> = emptyMap()): String {
        var out = text
        val entries = builtIn + userEntries
        // Longest phrases first, so «vox node» wins over a shorter entry inside it.
        for ((spoken, written) in entries.entries.sortedByDescending { it.key.length }) {
            val pattern = Regex("(?i)(?<![\\p{L}\\p{N}])" + Regex.escape(spoken) + "(?![\\p{L}\\p{N}])")
            out = pattern.replace(out) { written }
        }
        return out
    }
}
