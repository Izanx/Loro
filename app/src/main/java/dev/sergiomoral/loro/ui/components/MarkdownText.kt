@file:Suppress("MatchingDeclarationName") // MdBlock is internal only so the tests can read the blocks; the file is the composable

package dev.sergiomoral.loro.ui.components

import androidx.compose.foundation.layout.width
import dev.sergiomoral.loro.ui.loroClipboard
import dev.sergiomoral.loro.ui.theme.LoroMono
import androidx.compose.foundation.BorderStroke
import androidx.compose.foundation.background
import androidx.compose.foundation.horizontalScroll
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.IntrinsicSize
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.fillMaxHeight
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.layout.widthIn
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.foundation.text.selection.SelectionContainer
import androidx.compose.foundation.gestures.awaitEachGesture
import androidx.compose.foundation.gestures.awaitFirstDown
import androidx.compose.foundation.gestures.waitForUpOrCancellation
import androidx.compose.ui.input.pointer.pointerInput
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.rounded.Check
import androidx.compose.material.icons.rounded.ContentCopy
import androidx.compose.material3.HorizontalDivider
import androidx.compose.material3.Icon
import androidx.compose.material3.IconButton
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.Surface
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.text.AnnotatedString
import androidx.compose.ui.text.LinkAnnotation
import androidx.compose.ui.text.SpanStyle
import androidx.compose.ui.text.TextLinkStyles
import androidx.compose.ui.text.buildAnnotatedString
import androidx.compose.ui.text.font.FontFamily
import androidx.compose.ui.text.font.FontStyle
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.text.style.TextDecoration
import androidx.compose.ui.text.withLink
import androidx.compose.ui.text.withStyle
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import dev.sergiomoral.loro.ui.theme.GeminiBlue
import dev.sergiomoral.loro.ui.theme.GeminiOutlineVariant
import dev.sergiomoral.loro.ui.theme.GeminiSuccess
import dev.sergiomoral.loro.ui.theme.GeminiSurfaceContainer
import dev.sergiomoral.loro.ui.theme.GeminiSurfaceHigh
import dev.sergiomoral.loro.ui.theme.GeminiText
import dev.sergiomoral.loro.ui.theme.GeminiTextMuted
import kotlinx.coroutines.delay
import dev.sergiomoral.loro.ui.i18n.tr

internal sealed class MdBlock {
    data class TextBlock(val content: String) : MdBlock()
    data class CodeBlock(val language: String, val code: String) : MdBlock()
    data class TableBlock(val headers: List<String>, val rows: List<List<String>>) : MdBlock()
}

private val TABLE_SEP_REGEX = Regex("^\\s*\\|?\\s*:?-{2,}:?\\s*(\\|\\s*:?-{2,}:?\\s*)+\\|?\\s*$")

private fun parseTableRow(line: String): List<String> =
    line.trim().removePrefix("|").removeSuffix("|").split("|").map { it.trim() }

private fun splitTextAndTables(raw: String, out: MutableList<MdBlock>) {
    val lines = raw.lines()
    val buf = mutableListOf<String>()
    var i = 0
    while (i < lines.size) {
        val cur = lines[i]
        val next = lines.getOrNull(i + 1)
        if (cur.contains("|") && next != null && TABLE_SEP_REGEX.matches(next)) {
            if (buf.isNotEmpty()) {
                val txt = buf.joinToString("\n").trim()
                if (txt.isNotEmpty()) out.add(MdBlock.TextBlock(txt))
                buf.clear()
            }
            val headers = parseTableRow(cur)
            val rows = mutableListOf<List<String>>()
            i += 2
            while (i < lines.size && lines[i].contains("|") && lines[i].isNotBlank()) {
                rows.add(parseTableRow(lines[i]))
                i++
            }
            out.add(MdBlock.TableBlock(headers, rows))
            continue
        }
        buf.add(cur)
        i++
    }
    if (buf.isNotEmpty()) {
        val txt = buf.joinToString("\n").trim()
        if (txt.isNotEmpty()) out.add(MdBlock.TextBlock(txt))
    }
}

/** Where a tapped file name in inline code goes; null leaves it as plain code. */
val LocalFileOpener = androidx.compose.runtime.staticCompositionLocalOf<((String) -> Unit)?> { null }

/** `src/app.py` or `chat.html:120`: a path with a common extension and, optionally, a line number. */
private val FILE_REFERENCE = Regex(
    "[\\w.@-]+(?:/[\\w.@-]+)*\\.(?:py|js|mjs|ts|tsx|jsx|kt|java|html|css|json|ya?ml|toml|md|txt|sh|sql|xml|gradle|kts|" +
        "swift|go|rs|rb|php|c|h|cpp|hpp|cs|lua|ini|cfg|conf|lock|properties|svg)(?::\\d+)?"
)

internal fun splitMarkdownBlocks(raw: String): List<MdBlock> {
    val blocks = mutableListOf<MdBlock>()
    val fenceRegex = Regex("```([a-zA-Z0-9_+-]*)\\n?([\\s\\S]*?)```")
    var lastEnd = 0
    for (match in fenceRegex.findAll(raw)) {
        if (match.range.first > lastEnd) {
            val textPart = raw.substring(lastEnd, match.range.first).trim()
            if (textPart.isNotEmpty()) splitTextAndTables(textPart, blocks)
        }
        val lang = match.groupValues[1].ifBlank { "code" }
        val code = match.groupValues[2].trimEnd('\n')
        blocks.add(MdBlock.CodeBlock(lang, code))
        lastEnd = match.range.last + 1
    }
    if (lastEnd < raw.length) {
        val tail = raw.substring(lastEnd).trim()
        if (tail.isNotEmpty()) splitTextAndTables(tail, blocks)
    }
    if (blocks.isEmpty() && raw.isNotBlank()) {
        splitTextAndTables(raw, blocks)
    }
    return blocks
}

@Composable
fun MarkdownText(
    markdown: String,
    modifier: Modifier = Modifier,
    /** C-67: the small text of the «Worktree» view (its messages and reports) instead of the chat's. */
    compact: Boolean = false,
) {
    val blocks = remember(markdown) { splitMarkdownBlocks(markdown) }
    Column(
        modifier = modifier,
        verticalArrangement = Arrangement.spacedBy(8.dp)
    ) {
        blocks.forEach { block ->
            when (block) {
                is MdBlock.TextBlock -> {
                    SelectionContainer(Modifier.foldKeyboardOnTap()) {
                        FormattedParagraphs(block.content, compact)
                    }
                }
                is MdBlock.CodeBlock -> {
                    if (block.language.equals("mermaid", ignoreCase = true)) {
                        MermaidDiagramCard(code = block.code)
                    } else if (isRichBlockLanguage(block.language)) {
                        RichBlockView(block.language, block.code) { CodeBlockCard(language = block.language, code = block.code) }
                    } else {
                        CodeBlockCard(language = block.language, code = block.code)
                    }
                }
                is MdBlock.TableBlock -> {
                    MarkdownTableCard(headers = block.headers, rows = block.rows)
                }
            }
        }
    }
}

/** Width of each column: what its longest cell needs, shrunk together so the table fits the card (the cells then wrap). */
private fun tableColumnWidths(natural: List<Float>, available: Float, minimum: Float): List<Float> {
    val total = natural.sum()
    if (total <= available || total <= 0f) return natural
    val scale = available / total
    return natural.map { maxOf(it * scale, minimum) }
}

@Composable
private fun MarkdownTableCard(headers: List<String>, rows: List<List<String>>) {
    val measurer = androidx.compose.ui.text.rememberTextMeasurer()
    val density = androidx.compose.ui.platform.LocalDensity.current
    val headerStyle = MaterialTheme.typography.labelMedium.copy(fontWeight = FontWeight.SemiBold)
    val bodyStyle = MaterialTheme.typography.bodySmall
    Surface(
        shape = RoundedCornerShape(12.dp),
        color = GeminiSurfaceContainer,
        border = BorderStroke(1.dp, GeminiOutlineVariant),
        modifier = Modifier.fillMaxWidth()
    ) {
        androidx.compose.foundation.layout.BoxWithConstraints {
            val gap = 12.dp
            val inner = maxWidth - 20.dp - gap * (headers.size - 1).coerceAtLeast(0)
            // The same width for a column in every row, so the cells line up (each row used to size its own cells).
            val headerCells = headers.map { buildInlineAnnotated(it) }
            val bodyCells = rows.map { row -> headers.indices.map { buildInlineAnnotated(row.getOrNull(it).orEmpty()) } }
            val widths = remember(headers, rows, inner, density) {
                with(density) {
                    val natural = headers.indices.map { col ->
                        val cells = listOf(headerCells[col] to headerStyle) + bodyCells.map { it[col] to bodyStyle }
                        cells.maxOf { (text, style) -> measurer.measure(text, style, softWrap = false).size.width }
                            .toFloat().coerceIn(72.dp.toPx(), 260.dp.toPx())
                    }
                    tableColumnWidths(natural, inner.toPx(), 56.dp.toPx()).map { it.toDp() }
                }
            }
            Column(modifier = Modifier.horizontalScroll(rememberScrollState()).widthIn(min = maxWidth).width(IntrinsicSize.Max)) {
                Row(
                    modifier = Modifier
                        .fillMaxWidth()
                        .background(GeminiSurfaceHigh)
                        .padding(horizontal = 10.dp, vertical = 8.dp),
                    horizontalArrangement = Arrangement.spacedBy(gap)
                ) {
                    headers.forEachIndexed { col, cell ->
                        Text(
                            text = buildInlineAnnotated(cell),
                            style = headerStyle,
                            color = GeminiText,
                            modifier = Modifier.width(widths[col])
                        )
                    }
                }
                HorizontalDivider(color = GeminiOutlineVariant)
                rows.forEachIndexed { idx, row ->
                    Row(
                        modifier = Modifier
                            .fillMaxWidth()
                            .background(if (idx % 2 == 1) GeminiSurfaceHigh.copy(alpha = 0.35f) else Color.Transparent)
                            .padding(horizontal = 10.dp, vertical = 7.dp),
                        horizontalArrangement = Arrangement.spacedBy(gap)
                    ) {
                        headers.indices.forEach { col ->
                            Text(
                                text = buildInlineAnnotated(row.getOrNull(col).orEmpty()),
                                style = bodyStyle,
                                color = GeminiText,
                                modifier = Modifier.width(widths[col])
                            )
                        }
                    }
                    if (idx < rows.lastIndex) {
                        HorizontalDivider(color = GeminiOutlineVariant.copy(alpha = 0.45f))
                    }
                }
            }
        }
    }
}

@Composable
private fun FormattedParagraphs(text: String, compact: Boolean = false) {
    val lines = text.lines()
    val body = if (compact) MaterialTheme.typography.bodySmall else MaterialTheme.typography.bodyLarge
    val heading = if (compact) MaterialTheme.typography.titleSmall else MaterialTheme.typography.titleMedium
    Column(verticalArrangement = Arrangement.spacedBy(if (compact) 2.dp else 4.dp)) {
        lines.forEach { line ->
            val trimmed = line.trimStart()
            when {
                // AND84-05: `####` to `######` read as a heading, as on the web.
                Regex("^#{4,6} ").containsMatchIn(trimmed) -> {
                    Text(
                        text = buildInlineAnnotated(trimmed.replace(Regex("^#{4,6} "), "")),
                        style = heading,
                        fontWeight = FontWeight.Medium,
                        color = GeminiText
                    )
                }
                trimmed.startsWith("### ") -> {
                    Text(
                        text = buildInlineAnnotated(trimmed.removePrefix("### ")),
                        style = heading,
                        fontWeight = FontWeight.SemiBold,
                        color = GeminiText
                    )
                }
                trimmed.startsWith("## ") -> {
                    Text(
                        text = buildInlineAnnotated(trimmed.removePrefix("## ")),
                        style = heading,
                        fontWeight = FontWeight.Bold,
                        color = GeminiText
                    )
                }
                trimmed.startsWith("# ") -> {
                    Text(
                        text = buildInlineAnnotated(trimmed.removePrefix("# ")),
                        style = if (compact) heading else MaterialTheme.typography.titleLarge,
                        color = GeminiText
                    )
                }
                // AND84-05: a quote has its bar and a muted text.
                trimmed.startsWith("> ") || trimmed == ">" -> {
                    Row(modifier = Modifier.height(IntrinsicSize.Min), horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                        androidx.compose.foundation.layout.Box(
                            Modifier.width(3.dp).fillMaxHeight().background(GeminiOutlineVariant)
                        )
                        Text(
                            text = buildInlineAnnotated(trimmed.removePrefix(">").trimStart()),
                            style = body,
                            color = GeminiTextMuted
                        )
                    }
                }
                trimmed.startsWith("- ") || trimmed.startsWith("* ") -> {
                    // AND84-05: every two spaces (or a tab) before the marker is one more level of indentation.
                    val level = line.takeWhile { it == ' ' || it == '\t' }.fold(0) { width, c -> width + if (c == '\t') 2 else 1 } / 2
                    Row(modifier = Modifier.padding(start = (level * 16).dp), horizontalArrangement = Arrangement.spacedBy(6.dp)) {
                        Text("•", color = GeminiBlue, style = body)
                        Text(
                            text = buildInlineAnnotated(trimmed.drop(2)),
                            style = body,
                            color = GeminiText
                        )
                    }
                }
                trimmed.isEmpty() -> {
                    Spacer(modifier = Modifier.height(2.dp))
                }
                else -> {
                    Text(
                        text = buildInlineAnnotated(line),
                        style = body,
                        color = GeminiText
                    )
                }
            }
        }
    }
}

@Composable
private fun buildInlineAnnotated(text: String): AnnotatedString {
    val inlineCodeBg = GeminiSurfaceContainer
    val inlineCodeFg = GeminiBlue
    val monoFont = LoroMono
    return buildAnnotatedString {
        appendInlineMarkdown(text, inlineCodeBg, inlineCodeFg, monoFont, LocalFileOpener.current)
    }
}

/**
 * When the label of a link looks like an address of another site, « (real.host)» to add after it, so
 * `[https://bank.example](https://evil.example)` does not hide where it goes (ADU-18); otherwise "".
 */
internal fun misleadingLinkNote(label: String, url: String): String {
    val shown = label.trim().removePrefix("https://").removePrefix("http://").removePrefix("www.")
    if (!Regex("^[\\w-]+(\\.[\\w-]+)+(/\\S*)?$").matches(shown)) return ""
    val real = runCatching { java.net.URI(url).host }.getOrNull()?.removePrefix("www.")?.lowercase() ?: return ""
    val claimed = shown.substringBefore('/').lowercase()
    return if (real == claimed || real.endsWith(".$claimed")) "" else " ($real)"
}

/** `file:///a/b%20c.kt#L10` -> `/a/b c.kt`: no scheme, no fragment, percent-escapes decoded (a stray «%» is kept). */
internal fun filePathOfLink(url: String): String {
    val raw = url.replaceFirst(Regex("^file://", RegexOption.IGNORE_CASE), "").substringBefore('#')
    return try { java.net.URLDecoder.decode(raw.replace("+", "%2B"), "UTF-8") } catch (_: IllegalArgumentException) { raw }
}

/** A link that is not a web address: a `file://` one (tappable when [onFile] is there, ADU-09) or just its label. */
private fun AnnotatedString.Builder.appendPlainOrFileLink(
    label: String, url: String, isFileLink: Boolean, inlineCodeBg: Color, inlineCodeFg: Color, monoFont: FontFamily, onFile: ((String) -> Unit)?,
) {
    val style = SpanStyle(
        color = inlineCodeFg,
        fontFamily = if (isFileLink) monoFont else null,
        background = if (isFileLink) inlineCodeBg else Color.Unspecified,
        fontWeight = FontWeight.Medium
    )
    if (isFileLink && onFile != null) {
        val path = filePathOfLink(url)
        withLink(
            LinkAnnotation.Clickable(tag = path, styles = TextLinkStyles(style = style.copy(textDecoration = TextDecoration.Underline))) { onFile(path) }
        ) { append(" $label ") }
    } else {
        withStyle(style) { append(if (isFileLink) " $label " else label) }
    }
}

private fun AnnotatedString.Builder.appendInlineMarkdown(
    text: String,
    inlineCodeBg: Color,
    inlineCodeFg: Color,
    monoFont: FontFamily,
    onFile: ((String) -> Unit)? = null
) {
    var i = 0
    while (i < text.length) {
        when {
            text.startsWith("[", i) -> {
                val closeBracket = text.indexOf("]", i + 1)
                val hasParen = closeBracket > i + 1 &&
                    closeBracket + 1 < text.length &&
                    text[closeBracket + 1] == '('
                val closeParen = if (hasParen) text.indexOf(")", closeBracket + 2) else -1
                if (hasParen && closeParen > closeBracket + 2) {
                    val label = text.substring(i + 1, closeBracket)
                    val url = text.substring(closeBracket + 2, closeParen)
                    val isFileLink = url.startsWith("file://", ignoreCase = true)
                    val isWebLink = url.startsWith("http://", ignoreCase = true) ||
                        url.startsWith("https://", ignoreCase = true)
                    if (isWebLink) {
                        withLink(
                            LinkAnnotation.Url(
                                url = url,
                                styles = TextLinkStyles(
                                    style = SpanStyle(
                                        color = inlineCodeFg,
                                        textDecoration = TextDecoration.Underline,
                                        fontWeight = FontWeight.Medium
                                    )
                                )
                            )
                        ) {
                            appendInlineMarkdown(label + misleadingLinkNote(label, url), inlineCodeBg, inlineCodeFg, monoFont, onFile)
                        }
                    } else {
                        appendPlainOrFileLink(label, url, isFileLink, inlineCodeBg, inlineCodeFg, monoFont, onFile)
                    }
                    i = closeParen + 1
                } else {
                    append(text[i])
                    i++
                }
            }
            text.startsWith("**", i) -> {
                val end = text.indexOf("**", i + 2)
                if (end > i + 2) {
                    withStyle(SpanStyle(fontWeight = FontWeight.Bold)) {
                        appendInlineMarkdown(text.substring(i + 2, end), inlineCodeBg, inlineCodeFg, monoFont, onFile)
                    }
                    i = end + 2
                } else {
                    append(text[i])
                    i++
                }
            }
            text.startsWith("`", i) -> {
                val end = text.indexOf("`", i + 1)
                if (end > i + 1) {
                    val code = text.substring(i + 1, end)
                    val style = SpanStyle(
                        fontFamily = monoFont,
                        background = inlineCodeBg,
                        color = inlineCodeFg,
                        fontSize = 13.sp
                    )
                    if (onFile != null && FILE_REFERENCE.matches(code)) {
                        // A project file named in code opens in the file viewer when tapped.
                        withLink(
                            LinkAnnotation.Clickable(
                                tag = code,
                                styles = TextLinkStyles(style = style.copy(textDecoration = TextDecoration.Underline))
                            ) { onFile(code) }
                        ) { append(" $code ") }
                    } else {
                        withStyle(style) { append(" $code ") }
                    }
                    i = end + 1
                } else {
                    append(text[i])
                    i++
                }
            }
            text.startsWith("*", i) -> {
                val end = text.indexOf("*", i + 1)
                if (end > i + 1 && !text.startsWith("**", i)) {
                    withStyle(SpanStyle(fontStyle = FontStyle.Italic)) {
                        appendInlineMarkdown(text.substring(i + 1, end), inlineCodeBg, inlineCodeFg, monoFont, onFile)
                    }
                    i = end + 1
                } else {
                    append(text[i])
                    i++
                }
            }
            else -> {
                append(text[i])
                i++
            }
        }
    }
}

private val CodeBlockBackground get() = CodeHighlighter.background
private val CodeBlockText get() = CodeHighlighter.plainText

@Composable
private fun CodeBlockCard(language: String, code: String) {
    val clipboard = loroClipboard()
    var copied by remember { mutableStateOf(false) }

    LaunchedEffect(copied) {
        if (copied) {
            delay(1800)
            copied = false
        }
    }

    Surface(
        shape = RoundedCornerShape(14.dp),
        color = CodeBlockBackground,
        tonalElevation = 2.dp,
        modifier = Modifier.fillMaxWidth()
    ) {
        Column {
            Row(
                modifier = Modifier
                    .fillMaxWidth()
                    .background(GeminiSurfaceHigh)
                    .padding(horizontal = 12.dp, vertical = 4.dp),
                verticalAlignment = Alignment.CenterVertically,
                horizontalArrangement = Arrangement.SpaceBetween
            ) {
                Text(
                    text = language.lowercase(),
                    style = MaterialTheme.typography.labelMedium,
                    color = GeminiTextMuted,
                    fontFamily = LoroMono
                )
                NamedIconButton(
                    name = tr("Copy code"),
                    onClick = {
                        clipboard.setText(AnnotatedString(code))
                        copied = true
                    },
                    modifier = Modifier.size(48.dp)
                ) {
                    Icon(
                        imageVector = if (copied) Icons.Rounded.Check else Icons.Rounded.ContentCopy,
                        contentDescription = tr("Copy code"),
                        tint = if (copied) GeminiSuccess else GeminiTextMuted,
                        modifier = Modifier.size(16.dp)
                    )
                }
            }
            SelectionContainer {
                Text(
                    text = remember(code, language) { CodeHighlighter.annotated(code, language) },
                    fontFamily = LoroMono,
                    fontSize = 13.sp,
                    lineHeight = 19.sp,
                    color = CodeBlockText,  // not the theme's text: the block is always dark, a light theme's text vanishes on it
                    // Plain text blocks (no language, «text», «markdown») wrap; real code keeps its lines and scrolls sideways.
                    modifier = (if (language.isBlank() || language.lowercase() in WRAPPED_LANGUAGES) Modifier
                        else Modifier.horizontalScroll(rememberScrollState()))
                        .padding(12.dp)
                )
            }
        }
    }
}

private val WRAPPED_LANGUAGES = setOf("text", "txt", "plain", "plaintext", "markdown", "md")

/** Tapping the text of a message folds the keyboard; the selection still gets the touch, because this only watches it. */
@Composable
private fun Modifier.foldKeyboardOnTap(): Modifier {
    val focus = androidx.compose.ui.platform.LocalFocusManager.current
    val keyboard = androidx.compose.ui.platform.LocalSoftwareKeyboardController.current
    return pointerInput(Unit) {
        awaitEachGesture {
            awaitFirstDown(requireUnconsumed = false, pass = androidx.compose.ui.input.pointer.PointerEventPass.Initial)
            val up = waitForUpOrCancellation(androidx.compose.ui.input.pointer.PointerEventPass.Initial)
            if (up != null) {
                focus.clearFocus()
                keyboard?.hide()
            }
        }
    }
}
