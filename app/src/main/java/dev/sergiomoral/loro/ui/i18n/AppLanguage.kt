package dev.sergiomoral.loro.ui.i18n

import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.setValue
import java.util.Locale

/**
 * Spanish and English for Loro's own texts. The code is written in English and Spanish, the default, comes
 * from the list. Reading it inside a composable redraws the screen when the language changes.
 */
object AppLanguage {
    private var preference by mutableStateOf("es")

    /** "es", "en" or "system". */
    fun choose(value: String) {
        preference = value
    }

    val code: String
        get() = when (preference) {
            "en" -> "en"
            "system" -> if (Locale.getDefault().language == "es") "es" else "en"
            else -> "es"
        }

    val english: Boolean get() = code == "en"

    val locale: Locale get() = if (english) Locale.US else Locale("es", "ES")
}

/** Loro's own text (written in English) in the chosen language. Unknown texts are returned as they are. */
fun tr(text: String): String {
    if (AppLanguage.english) return text
    SPANISH[text]?.let { return it }
    // ADU-08: what is not a key (every file name, branch or message of the user) tried hundreds of patterns on each recomposition.
    synchronized(PATTERN_CACHE) { PATTERN_CACHE[text]?.let { return it } }
    val translated = SPANISH_PATTERNS.firstNotNullOfOrNull { (from, to) ->
        if (from.matches(text)) from.replace(text, to) else null
    } ?: text
    if (text.length <= 400) synchronized(PATTERN_CACHE) { PATTERN_CACHE[text] = translated }
    return translated
}

private val PATTERN_CACHE = object : LinkedHashMap<String, String>(256, 0.75f, true) {
    override fun removeEldestEntry(eldest: MutableMap.MutableEntry<String, String>?): Boolean = size > 2000
}
