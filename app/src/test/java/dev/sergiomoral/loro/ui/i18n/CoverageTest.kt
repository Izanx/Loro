package dev.sergiomoral.loro.ui.i18n

import java.io.File
import org.junit.Assert.assertEquals
import org.junit.Test

/** Every fixed text written in a `Text("…")` has its Spanish, so a new one is not forgotten. */
class CoverageTest {
    // Names, commands and units: the same in both languages.
    private val same = setOf(
        "Loro", "Git", "Terminal", "Diffs", "Push", "Commit", "Commit + Push", "Chat", "Aa", "Normal", "Español",
        "English", "Play", "Tests", "Python", "Node", "Android", "Prompts", "Plan", "Auto", "Edits", "Mac", "Linux",
        "Windows", "General", "No", "Esc", "Tab", "Home", "Claude", "Codex", "OpenCode", "Orchestrator", "Principal", "QR",
        "Loro Live", "git", "mermaid",
    )

    @Test
    fun fixedScreenTextsAreTranslated() {
        val sources = File("src/main/java").walkTopDown().filter { it.extension == "kt" }
        val literal = Regex("""(?:(?<![\w.])Text\(\s*|\btext\s*=\s*)"([^"\\$]*[A-Za-z]{2}[^"\\$]*)"\s*[,)\n]""")
        val missing = sources.flatMap { file -> literal.findAll(file.readText()).map { it.groupValues[1] } }
            .filter { it !in SPANISH && it !in same && !it.startsWith("http") }
            .toSortedSet()
        assertEquals(emptySet<String>(), missing)
    }

    /** A Spanish text written in the code shows in Spanish to everyone: screens write English and translate it. */
    @Test
    fun screensWriteNoSpanishLiterals() {
        val spanish = Regex(""""[^"\n]*[áéíóúñ¿¡][^"\n]*"""")
        val found = File("src/main/java/dev/sergiomoral/loro/ui").walkTopDown().filter { it.extension == "kt" }
            .flatMap { file ->
                file.readLines().filterNot { it.trimStart().startsWith("//") || it.trimStart().startsWith("*") || it.trimStart().startsWith("/**") }
                    .flatMap { line -> spanish.findAll(line).map { it.value } }
            }
            .filter { it != "\"Español\"" }
            .toSortedSet()
        assertEquals(emptySet<String>(), found)
    }
}
