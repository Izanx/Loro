package dev.sergiomoral.loro.voice

import dev.sergiomoral.loro.ui.i18n.AppLanguage
import dev.sergiomoral.loro.ui.i18n.tr

/** Opening of a memory or skill proposal: agents put these blocks at the end, and they are not for the ear. */
const val PROPOSAL_OPEN = "[[LORO:"

/** compat: the same opening in answers saved before the app was renamed Loro. */
private const val LEGACY_PROPOSAL_OPEN = "[[VOXNODE:" // compat

/** Name inside the marks: `LORO` or, in older answers, `VOXNODE` (compat). */
private const val MARK = "(?:LORO|VOXNODE)" // compat: VOXNODE is the mark before the rename

/** Where the first of Loro's own blocks starts in [text], or -1. */
fun proposalStart(text: String): Int =
    listOf(text.indexOf(PROPOSAL_OPEN), text.indexOf(LEGACY_PROPOSAL_OPEN)).filter { it >= 0 }.minOrNull() ?: -1

/** Loro's own blocks at the end of an answer (name, memory, skill), also while it is still being written. */
private val INTERNAL_BLOCK = Regex("(?m)^[ \\t]*\\[\\[$MARK:[^\\n]*\\]\\][\\s\\S]*?(^[ \\t]*\\[\\[/$MARK\\]\\][ \\t]*$\\n?|\\z)")

/** An answer as it is shown: without Loro's internal blocks. */
fun withoutInternalBlocks(text: String): String =
    if (proposalStart(text) >= 0) text.replace(INTERNAL_BLOCK, "").trimEnd() else text

private val SEND_FILE_MARKER = Regex("\\[\\[SEND_FILE:[^\\]\\n]*(\\]\\])?")
private val PROPOSAL_BLOCK = Regex("\\[\\[$MARK:[\\s\\S]*?(\\[\\[/$MARK\\]\\]|$)")
private val CLOSING_MARK = Regex("\\[\\[/$MARK\\]\\]")
private val CODE_BLOCK = Regex("```([a-zA-Z0-9_-]*)\\n?([\\s\\S]*?)```")
private val MARKDOWN_LINK = Regex("\\[([^\\]\\n]+)\\]\\([^)\\s]+\\)")

/** What the voice should say for a piece of an agent's answer. */
fun speakableText(text: String): String {
    var s = text.replace(PROPOSAL_BLOCK, " ").replace(SEND_FILE_MARKER, " ").replace(CLOSING_MARK, " ")
    s = s.replace(CODE_BLOCK) { match ->
        val lang = match.groupValues[1].trim()
        val body = match.groupValues[2]
        val lineCount = body.lines().count { it.isNotBlank() }
        when {
            lang.equals("diff", ignoreCase = true) || body.contains("\n@@ ") || body.startsWith("diff --git") ->
                tr(" change block of $lineCount lines on screen. ")
            lang.isNotBlank() -> tr(" $lang code block of $lineCount lines on screen. ")
            else -> tr(" code block of $lineCount lines on screen. ")
        }
    }
    s = s.replace(MARKDOWN_LINK, "$1") // a link is read by its name, not by its address
    s = s.replace(Regex("`([^`]+)`"), "$1")
    s = s.replace(Regex("https?://\\S+"), " enlace en pantalla ")
    s = s.replace(Regex("(?:/[\\w.\\-]+){3,}"), " ruta en pantalla ")
    s = removeEmphasis(s)
    s = s.replace(Regex("[#~>|]"), " ")
    s = s.replace(Regex("^\\s*[-+]\\s+", RegexOption.MULTILINE), "")
    return s.replace(Regex("\\s+"), " ").trim()
}

private val BOLD_STARS = Regex("(?<![\\w*])\\*\\*([^*\\n]+?)\\*\\*(?![\\w*])")
private val ITALIC_STARS = Regex("(?<![\\w*])\\*([^*\\s][^*\\n]*?)\\*(?![\\w*])")
private val UNDERSCORE_EMPHASIS = Regex("(?<![\\w_])_([^_\\s][^_\\n]*?)_(?![\\w_])")

/**
 * Markdown emphasis is dropped, but not what only looks like it: `2 * 3`, globs such as `*.kt`,
 * and identifiers such as `snake_case` are read as written (VOZ-06).
 */
internal fun removeEmphasis(text: String): String =
    text.replace(BOLD_STARS, "$1").replace(ITALIC_STARS, "$1").replace(UNDERSCORE_EMPHASIS, "$1")

/** A tool label as part of a spoken sentence: "Leyendo" → "estoy leyendo". */
fun spokenAction(label: String): String {
    val clean = label.removePrefix("Loro:").removePrefix("Vox" + "Node:").trim().trimEnd('.', '…') // compat: old label prefix
    val first = clean.substringBefore(' ').lowercase()
    if (AppLanguage.english) {
        return (if (first.endsWith("ing")) "I am " else "using ") + clean.replaceFirstChar { it.lowercase() }
    }
    return if (first.endsWith("ando") || first.endsWith("iendo") || first.endsWith("yendo")) {
        "estoy " + clean.replaceFirstChar { it.lowercase() }
    } else {
        "uso " + clean.replaceFirstChar { it.lowercase() }
    }
}
