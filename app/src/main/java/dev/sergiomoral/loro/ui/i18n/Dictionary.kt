package dev.sergiomoral.loro.ui.i18n

private val FILE_LINES: List<Pair<String, String>> by lazy {
    val text = AppLanguage::class.java.getResourceAsStream("/loro_es.txt")?.bufferedReader()?.readText().orEmpty()
    text.lineSequence().filter { "=>" in it && !it.startsWith("#") }
        .map { it.substringBefore("=>").unescaped() to it.substringAfter("=>").unescaped() }
        .toList()
}

/** English to Spanish, read once from `loro_es.txt`. */
internal val SPANISH: Map<String, String> by lazy { FILE_LINES.filterNot { it.first.startsWith("~") }.toMap() }

/** Texts with values inside: lines starting with `~`, where each `{}` is a value kept in the same order. */
internal val SPANISH_PATTERNS: List<Pair<Regex, String>> by lazy {
    // The most specific pattern first: «{} MB» must not win over «Not downloaded · {} MB».
    FILE_LINES.filter { it.first.startsWith("~") }.sortedByDescending { it.first.removePrefix("~").replace("{}", "").length }.map { (from, to) ->
        val pattern = from.removePrefix("~").split("{}").joinToString("([\\s\\S]*?)") { Regex.escape(it) }
        val parts = to.split("{}").map { Regex.escapeReplacement(it) }
        val replacement = parts.drop(1).foldIndexed(parts.first()) { index, done, next -> done + "$" + (index + 1) + next }
        Regex(pattern) to replacement
    }
}

private fun String.unescaped() = replace("\\n", "\n")
