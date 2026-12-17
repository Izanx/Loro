package dev.sergiomoral.loro.ui.components

import androidx.compose.ui.graphics.Color
import androidx.compose.ui.text.AnnotatedString
import androidx.compose.ui.text.LinkAnnotation
import androidx.compose.ui.text.SpanStyle
import androidx.compose.ui.text.TextLinkStyles
import androidx.compose.ui.text.style.TextDecoration

/** Background, text and the 16 colours programs use. */
internal data class TerminalTheme(val background: Color, val foreground: Color, val ansi: List<Color>)

private val DARK_ANSI = longArrayOf(
    0xff666d7c, 0xfffb7185, 0xff86efac, 0xfffacc15, 0xff93c5fd, 0xfff0abfc, 0xff67e8f9, 0xffcbd5e1,
    0xff8b93a5, 0xfffda4af, 0xffbbf7d0, 0xfffde68a, 0xffbfdbfe, 0xfff5d0fe, 0xffa5f3fc, 0xfff8fafc,
).map { Color(it) }
private val LIGHT_ANSI = longArrayOf(
    0xff1f2328, 0xffb3261e, 0xff146c2e, 0xff8c5000, 0xff0b57d0, 0xff8e24aa, 0xff006686, 0xff5f6368,
    0xff474b52, 0xffc5221f, 0xff188038, 0xffa15c00, 0xff1967d2, 0xff9c27b0, 0xff007b83, 0xff3c4043,
).map { Color(it) }

internal fun terminalTheme(background: Color, foreground: Color, light: Boolean) =
    TerminalTheme(background, foreground, if (light) LIGHT_ANSI else DARK_ANSI)

/** A page (`url`) or a «file:line» found in the output. */
internal data class TerminalLink(val start: Int, val end: Int, val url: Boolean, val target: String)

private val URL_LINK = Regex("""https?://[^\s<>"'`]+""")
private val PYTHON_LINK = Regex("""File "([^"\n]+)", line (\d+)""")
private val FILE_LINK = Regex("""(?:file://)?(?:\.?/)?(?:[\w@.+~-]+/)*[\w@+-][\w@.+-]*\.[A-Za-z][A-Za-z0-9]{0,7}:\d+(?::\d+)?""")

internal fun terminalLinks(text: String): List<TerminalLink> {
    val found = mutableListOf<TerminalLink>()
    fun add(link: TerminalLink) {
        if (found.none { link.start < it.end && link.end > it.start }) found.add(link)
    }
    URL_LINK.findAll(text).forEach { match ->
        val url = match.value.trimEnd(')', ',', '.', ';', ':', '!', '?', ']', '}')
        add(TerminalLink(match.range.first, match.range.first + url.length, true, url))
    }
    PYTHON_LINK.findAll(text).forEach {
        add(TerminalLink(it.range.first, it.range.last + 1, false, "${it.groupValues[1]}:${it.groupValues[2]}"))
    }
    FILE_LINK.findAll(text).forEach {
        val target = it.value.removePrefix("file://").replace(Regex("""(:\d+):\d+$"""), "$1")
        add(TerminalLink(it.range.first, it.range.last + 1, false, target))
    }
    return found.sortedBy { it.start }
}

internal enum class LineLevel { Error, Warning, Success }

private val NOTHING_WRONG = Regex("""\b(?:0|no) (?:errors?|warnings?|fail\w*)\b""", RegexOption.IGNORE_CASE)
private val ERROR_LINE = Regex("""\b(?:error|errors|failed|failure|fatal|exception|traceback)\b|^e: |✗|✘""", RegexOption.IGNORE_CASE)
private val WARNING_LINE = Regex("""\b(?:warn|warning|warnings|deprecated)\b|^w: """, RegexOption.IGNORE_CASE)
private val SUCCESS_LINE = Regex("""\b(?:passed|success|successful|succeeded)\b|BUILD SUCCESSFUL|^OK\b|✓|✔""")

internal fun lineLevel(line: String): LineLevel? = when {
    NOTHING_WRONG.containsMatchIn(line) -> null
    ERROR_LINE.containsMatchIn(line) -> LineLevel.Error
    WARNING_LINE.containsMatchIn(line) -> LineLevel.Warning
    SUCCESS_LINE.containsMatchIn(line) -> LineLevel.Success
    else -> null
}

/** Where `query` appears, ignoring case. */
internal fun findInOutput(text: String, query: String): List<Int> {
    if (query.isEmpty()) return emptyList()
    return generateSequence(text.indexOf(query, 0, true).takeIf { it >= 0 }) { at ->
        text.indexOf(query, at + query.length, true).takeIf { it >= 0 }
    }.toList()
}

/** Ctrl+letter as the byte a terminal expects. */
internal fun controlChar(letter: Char): String? =
    letter.uppercaseChar().takeIf { it in 'A'..'Z' }?.let { (it.code - 64).toChar().toString() }

/** The character just typed into a field that held `before`. */
internal fun typedChar(before: String, after: String): Char? {
    if (after.length != before.length + 1) return null
    val at = before.indices.firstOrNull { before[it] != after[it] } ?: before.length
    return after[at]
}

/**
 * The history with `command` first. Left out: what starts with a space (the shell convention) and what
 * looks like it carries a secret.
 */
internal fun commandHistory(history: List<String>, command: String): List<String> {
    if (command.isBlank() || command.startsWith(" ") || SECRET_IN_COMMAND.containsMatchIn(command)) return history
    return (listOf(command) + history.filter { it != command }).take(50)
}

/** ADF-08: `TOKEN=…`, `Authorization: Bearer …`, `user:password@host`, `-p<password>` and common key names with `_`/`-`. */
private val SECRET_IN_COMMAND = Regex(
    """(pass(word|wd)?|token|secret|api[_-]?key|access[_-]?key|private[_-]?key|credential)[\w-]*\s*[=:]""" +
        """|authorization\s*:|bearer\s+\S|://[^/\s:@]+:[^/\s@]+@|\s-p\S|--(password|token|secret)\b""",
    RegexOption.IGNORE_CASE,
)

internal data class TerminalDecoration(
    val highlight: Boolean,
    val query: String,
    val match: Int,
)

/** The rendered output with line highlighting, tappable links and the search matches. */
internal fun decorateTerminal(
    rendered: AnnotatedString,
    coloured: List<Boolean>,
    theme: TerminalTheme,
    decoration: TerminalDecoration,
    onLink: (TerminalLink) -> Unit,
): AnnotatedString = AnnotatedString.Builder(rendered).apply {
    val text = rendered.text
    if (decoration.highlight) {
        var at = 0
        text.split('\n').forEachIndexed { index, line ->
            val level = if (coloured.getOrElse(index) { false }) null else lineLevel(line)
            if (level != null) {
                val color = theme.ansi[if (level == LineLevel.Error) 1 else if (level == LineLevel.Warning) 3 else 2]
                addStyle(SpanStyle(color = color), at, at + line.length)
            }
            at += line.length + 1
        }
    }
    terminalLinks(text).forEach { link ->
        val styles = TextLinkStyles(SpanStyle(textDecoration = TextDecoration.Underline))
        addLink(LinkAnnotation.Clickable(link.target, styles) { onLink(link) }, link.start, link.end)
    }
    findInOutput(text, decoration.query).forEachIndexed { index, start ->
        val alpha = if (index == decoration.match) 0.75f else 0.3f
        addStyle(SpanStyle(background = theme.ansi[3].copy(alpha = alpha)), start, start + decoration.query.length)
    }
}.toAnnotatedString()
