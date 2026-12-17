package dev.sergiomoral.loro.ui

import java.io.File
import org.junit.Assert.assertEquals
import org.junit.Test

/** A screen that uses Material's `Text` shows Loro's texts in English whatever the chosen language. */
class TranslatedTextImportTest {
    @Test
    fun screensUseTheTranslatingText() {
        val sources = File("src/main/java/dev/sergiomoral/loro").walk().filter { it.extension == "kt" }.toList()
        val untranslated = sources.filter { file ->
            val code = file.readText()
            // MarkdownText only shows what the agent wrote.
            file.name != "MarkdownText.kt" && (
                "\nimport androidx.compose.material3.Text\n" in code ||
                    ("\nimport androidx.compose.material3.*\n" in code && "\nimport dev.sergiomoral.loro.ui.i18n.Text\n" !in code)
                )
        }
        assertEquals(emptyList<String>(), untranslated.map { it.name })
    }
}
