package dev.sergiomoral.loro.ui.components

import dev.sergiomoral.loro.ui.i18n.tr
import dev.sergiomoral.loro.ui.theme.LoroMono
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.shape.CircleShape
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.rounded.KeyboardArrowDown
import androidx.compose.material.icons.rounded.KeyboardArrowUp
import androidx.compose.material3.Icon
import androidx.compose.runtime.rememberCoroutineScope
import androidx.compose.material3.minimumInteractiveComponentSize
import androidx.compose.ui.semantics.Role
import androidx.compose.ui.graphics.vector.ImageVector
import androidx.compose.ui.text.SpanStyle
import androidx.compose.ui.text.buildAnnotatedString
import kotlinx.coroutines.launch
import androidx.compose.foundation.background
import androidx.compose.foundation.horizontalScroll
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.width
import androidx.compose.foundation.lazy.LazyColumn
import androidx.compose.foundation.lazy.itemsIndexed
import androidx.compose.foundation.lazy.rememberLazyListState
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.material3.MaterialTheme
import androidx.compose.runtime.Composable
import androidx.compose.foundation.layout.Column
import dev.sergiomoral.loro.ui.theme.GeminiBlue
import androidx.compose.foundation.clickable
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateListOf
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.clip
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.text.font.FontFamily
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.text.style.TextAlign
import androidx.compose.ui.text.style.TextOverflow
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import dev.sergiomoral.loro.ui.theme.GeminiError
import dev.sergiomoral.loro.ui.theme.GeminiSuccess
import dev.sergiomoral.loro.ui.theme.GeminiSurfaceContainer
import dev.sergiomoral.loro.ui.theme.GeminiTeal
import dev.sergiomoral.loro.ui.theme.GeminiText
import dev.sergiomoral.loro.ui.theme.GeminiTextMuted
import dev.sergiomoral.loro.ui.i18n.Text

/** One rendered row of a unified diff. */
private sealed interface DiffRow {
    data class File(val path: String, val added: Int, val removed: Int) : DiffRow
    data class Hunk(val header: String) : DiffRow
    data class Line(val kind: Char, val text: String, val oldNo: Int?, val newNo: Int?) : DiffRow
}

private val HUNK = Regex("""^@@ -(\d+)(?:,\d+)? \+(\d+)(?:,\d+)? @@(.*)$""")

/**
 * The path a `---`/`+++` header names, without the a/ or b/ prefix. Git quotes names with accents, quotes or control
 * characters (`"b/canci\\303\\263n.txt"`): the quotes go and the octal escapes become the real characters (ADF-03).
 */
internal fun gitPath(raw: String): String {
    val text = raw.substringBefore('\t').trim()
    val unquoted = if (text.length >= 2 && text.startsWith('"') && text.endsWith('"')) unescapeGit(text.substring(1, text.length - 1)) else text
    return if (unquoted.startsWith("a/") || unquoted.startsWith("b/")) unquoted.substring(2) else unquoted
}

/** The file a `diff --git a/x b/x` line is about, quoted or not. */
private fun diffHeaderPath(line: String): String {
    val quoted = line.indexOf(" \"b/")
    return if (quoted >= 0) gitPath(line.substring(quoted + 1)) else line.substringAfter(" b/", line.removePrefix("diff --git "))
}

private fun unescapeGit(body: String): String {
    val bytes = java.io.ByteArrayOutputStream()
    var i = 0
    while (i < body.length) {
        val c = body[i]
        if (c != '\\' || i + 1 >= body.length) { bytes.write(c.toString().toByteArray(Charsets.UTF_8)); i++; continue }
        val next = body[i + 1]
        if (i + 4 <= body.length && body.substring(i + 1, i + 4).all { it in '0'..'7' }) {
            bytes.write(body.substring(i + 1, i + 4).toInt(8) and 0xFF); i += 4
        } else {
            bytes.write(when (next) { 'n' -> '\n'.code; 't' -> '\t'.code; 'r' -> '\r'.code; 'a' -> 7; 'b' -> 8; 'f' -> 12; 'v' -> 11; else -> next.code })
            i += 2
        }
    }
    return bytes.toString(Charsets.UTF_8.name())
}

/** Turn `git diff` text into file headers, hunk headers and numbered lines. */
private fun parseDiff(diff: String): List<DiffRow> {
    val rows = mutableListOf<DiffRow>()
    var fileIndex = -1
    var oldNo = 0
    var newNo = 0
    var pendingOld: String? = null
    fun startFile(path: String) {
        rows.add(DiffRow.File(path, 0, 0))
        fileIndex = rows.lastIndex
    }
    fun count(added: Boolean) {
        val file = rows.getOrNull(fileIndex) as? DiffRow.File ?: return
        rows[fileIndex] = if (added) file.copy(added = file.added + 1) else file.copy(removed = file.removed + 1)
    }
    for (line in diff.lines()) {
        when {
            line.startsWith("diff --git ") -> { pendingOld = null; startFile(diffHeaderPath(line)) }
            line.startsWith("--- ") -> pendingOld = gitPath(line.removePrefix("--- "))
            line.startsWith("+++ ") -> {
                val path = gitPath(line.removePrefix("+++ ")).takeUnless { it == "/dev/null" } ?: pendingOld.orEmpty()
                if (fileIndex < 0 || (rows[fileIndex] as DiffRow.File).let { it.added + it.removed > 0 }) startFile(path)
                else rows[fileIndex] = (rows[fileIndex] as DiffRow.File).copy(path = path)
            }
            line.startsWith("index ") || line.startsWith("new file mode") || line.startsWith("deleted file mode") ||
                line.startsWith("similarity index") || line.startsWith("rename ") -> Unit
            line.startsWith("@@") -> {
                val match = HUNK.find(line)
                oldNo = match?.groupValues?.get(1)?.toIntOrNull() ?: 0
                newNo = match?.groupValues?.get(2)?.toIntOrNull() ?: 0
                if (fileIndex < 0) startFile("")
                rows.add(DiffRow.Hunk(match?.groupValues?.get(3)?.trim().orEmpty()))
            }
            line.startsWith("+") -> { rows.add(DiffRow.Line('+', line.drop(1), null, newNo++)); count(true) }
            line.startsWith("-") -> { rows.add(DiffRow.Line('-', line.drop(1), oldNo++, null)); count(false) }
            line.startsWith("\\") -> rows.add(DiffRow.Line('\\', line, null, null))
            fileIndex >= 0 && (line.startsWith(" ") || line.isEmpty()) ->
                rows.add(DiffRow.Line(' ', line.drop(1), oldNo++, newNo++))
            else -> rows.add(DiffRow.Line('\\', line, null, null))
        }
    }
    return rows
}

/** Each block of the diff as text, from its «@@» line: what the server needs to find it again. */
internal fun hunkTexts(diff: String): List<String> {
    val blocks = mutableListOf<StringBuilder>()
    var inBlock = false
    for (line in diff.removeSuffix("\n").split('\n')) {
        if (line.startsWith("@@")) {
            blocks.add(StringBuilder(line))
            inBlock = true
        } else if (line.startsWith("diff --git ")) inBlock = false
        else if (inBlock) blocks.last().append('\n').append(line)
    }
    return blocks.map { it.toString() }
}

/**
 * Where a removed line and the one that replaces it differ (COD-03), or null when they share nothing and
 * highlighting would only repeat the colour of the whole line.
 */
internal fun changedRanges(old: String, new: String): Pair<IntRange, IntRange>? {
    val shortest = minOf(old.length, new.length)
    var prefix = 0
    while (prefix < shortest && old[prefix] == new[prefix]) prefix++
    var suffix = 0
    while (suffix < shortest - prefix && old[old.length - 1 - suffix] == new[new.length - 1 - suffix]) suffix++
    if ((old.substring(0, prefix) + old.substring(old.length - suffix)).isBlank()) return null
    return (prefix until old.length - suffix) to (prefix until new.length - suffix)
}

/** Changed part of each line, by row, for blocks that remove and add the same number of lines. */
private fun changedParts(rows: List<DiffRow>): Map<Int, IntRange> {
    fun kind(index: Int) = (rows.getOrNull(index) as? DiffRow.Line)?.kind
    val parts = mutableMapOf<Int, IntRange>()
    var start = 0
    while (start < rows.size) {
        var added = start
        while (kind(added) == '-') added++
        var end = added
        while (kind(end) == '+') end++
        if (added > start && added - start == end - added) {
            for (offset in 0 until added - start) {
                val old = (rows[start + offset] as DiffRow.Line).text
                val new = (rows[added + offset] as DiffRow.Line).text
                changedRanges(old, new)?.let { (before, after) ->
                    parts[start + offset] = before
                    parts[added + offset] = after
                }
            }
        }
        start = maxOf(end, start + 1)
    }
    return parts
}

/** Readable unified diff: one card header per file, hunk separators and old/new line numbers. */
/** A comment on one line of the new file (COD-01). */
internal data class ReviewComment(val file: String, val line: Int, val text: String, val snippet: String)

/** The file a row belongs to: the last file header above it. */
private fun fileAt(rows: List<DiffRow>, index: Int): String =
    (rows.subList(0, index + 1).lastOrNull { it is DiffRow.File } as? DiffRow.File)?.path.orEmpty()

/** The comments as one message for the agent: file, line, the line's text and the remark. */
internal fun reviewMessage(comments: List<ReviewComment>): String =
    tr("Review of the changes. Address these comments:\n") +
        comments.joinToString("\n") { c ->
            // Line numbers go stale as soon as the file changes: the line's text says which one it was.
            val snippet = c.snippet.trim().take(120)
            if (snippet.isEmpty()) "- ${c.file}:${c.line}: ${c.text}" else "- ${c.file}:${c.line} ($snippet): ${c.text}"
        }

/**
 * `onSendReview` turns the diff into review: tap a line of the new file to comment on it. The comments wait
 * here and go to the agent together, as one message (COD-01).
 */
@Composable
fun UnifiedDiffView(
    diff: String,
    modifier: Modifier = Modifier,
    onSendReview: ((String) -> Unit)? = null,
    /** Actions offered on each block, as (id, label); `onHunk` gets the id and the block's text. */
    hunkActions: List<Pair<String, String>> = emptyList(),
    onHunk: (String, String) -> Unit = { _, _ -> },
    /** Long lines break instead of scrolling sideways (MOV-06). */
    wrap: Boolean = false,
) {
    val blocks = remember(diff) { hunkTexts(diff) }
    val rows = remember(diff) { parseDiff(diff) }
    val changed = remember(rows) { changedParts(rows) }
    val hunks = remember(rows) { rows.indices.filter { rows[it] is DiffRow.Hunk } }
    val scope = rememberCoroutineScope()
    val listState = rememberLazyListState()
    val horizontal = rememberScrollState()
    // Keyed by the files, not the text: the agent editing them must not throw away comments being written.
    val files = diff.lineSequence().filter { it.startsWith("+++ ") }.joinToString("\n")
    val comments = remember(files) { mutableStateListOf<ReviewComment>() }
    var commenting by remember(diff) { mutableStateOf<ReviewComment?>(null) }
    Box(modifier.fillMaxSize()) {
    LazyColumn(state = listState, modifier = Modifier.fillMaxSize()) {
        if (onSendReview != null && comments.isNotEmpty()) {
            item {
                Row(
                    modifier = Modifier
                        .fillMaxWidth()
                        .padding(bottom = 6.dp)
                        .clip(RoundedCornerShape(12.dp))
                        .background(GeminiSurfaceContainer)
                        .padding(horizontal = 12.dp, vertical = 6.dp),
                    verticalAlignment = Alignment.CenterVertically,
                    horizontalArrangement = androidx.compose.foundation.layout.Arrangement.spacedBy(4.dp),
                ) {
                    Text(
                        "Review comments: ${comments.size}",
                        modifier = Modifier.weight(1f).padding(end = 4.dp),
                        style = MaterialTheme.typography.labelMedium,
                        color = GeminiText,
                    )
                    LoroTextButton(onClick = { comments.clear() }) { Text("Clear") }
                    LoroTextButton(onClick = {
                        onSendReview(reviewMessage(comments))
                        comments.clear()
                    }) { Text("Add to message") }
                }
            }
        }
        itemsIndexed(rows) { index, row ->
            when (row) {
                is DiffRow.File -> Row(
                    modifier = Modifier
                        .fillMaxWidth()
                        .padding(top = if (index == 0) 0.dp else 14.dp, bottom = 4.dp)
                        .clip(RoundedCornerShape(12.dp))
                        .background(GeminiSurfaceContainer)
                        .padding(horizontal = 12.dp, vertical = 9.dp),
                    verticalAlignment = Alignment.CenterVertically,
                ) {
                    androidx.compose.material3.Text(
                        row.path.substringAfterLast('/').ifBlank { tr("File") },
                        style = MaterialTheme.typography.titleSmall,
                        fontWeight = FontWeight.SemiBold,
                        color = GeminiText,
                        maxLines = 1,
                        overflow = TextOverflow.Ellipsis,
                    )
                    Spacer(Modifier.width(8.dp))
                    androidx.compose.material3.Text(
                        row.path.substringBeforeLast('/', ""),
                        modifier = Modifier.weight(1f),
                        style = MaterialTheme.typography.labelSmall,
                        color = GeminiTextMuted,
                        maxLines = 1,
                        overflow = TextOverflow.Ellipsis,
                    )
                    Text("+${row.added}", color = GeminiSuccess, style = MaterialTheme.typography.labelMedium, fontFamily = LoroMono)
                    Spacer(Modifier.width(6.dp))
                    Text("−${row.removed}", color = GeminiError, style = MaterialTheme.typography.labelMedium, fontFamily = LoroMono)
                }
                is DiffRow.Hunk -> Row(
                    Modifier
                        .fillMaxWidth()
                        .padding(vertical = 4.dp)
                        .background(GeminiTeal.copy(alpha = 0.10f))
                        .padding(horizontal = 10.dp, vertical = 3.dp),
                    verticalAlignment = Alignment.CenterVertically,
                ) {
                    androidx.compose.material3.Text(
                        row.header.ifBlank { "⋯" },
                        modifier = Modifier.weight(1f),
                        color = GeminiTeal,
                        fontFamily = LoroMono,
                        fontSize = 11.sp,
                        maxLines = 1,
                        overflow = TextOverflow.Ellipsis,
                    )
                    val block = blocks.getOrNull(hunks.indexOf(index))
                    if (block != null) hunkActions.forEach { (id, label) ->
                        LoroTextButton(onClick = { onHunk(id, block) }) { Text(label) }
                    }
                }
                is DiffRow.Line -> {
                    val commentable = onSendReview != null && row.newNo != null && row.kind != '-' && row.kind != '\\'
                    val (background, foreground) = when (row.kind) {
                        '+' -> GeminiSuccess.copy(alpha = 0.13f) to GeminiText
                        '-' -> GeminiError.copy(alpha = 0.13f) to GeminiText
                        '\\' -> Color.Transparent to GeminiTextMuted
                        else -> Color.Transparent to GeminiText
                    }
                    Column {
                    Row(
                        Modifier
                            .fillMaxWidth()
                            .background(background)
                            .then(
                                if (commentable) Modifier.clickable(role = Role.Button) {
                                    commenting = ReviewComment(fileAt(rows, index), row.newNo!!, "", row.text)
                                } else Modifier
                            )
                    ) {
                        LineNumber(row.oldNo)
                        LineNumber(row.newNo)
                        androidx.compose.material3.Text(
                            text = buildAnnotatedString {
                                append(when (row.kind) { '+' -> "+ "; '-' -> "− "; else -> "  " })
                                append(row.text.ifEmpty { " " })
                                changed[index]?.takeUnless { it.isEmpty() }?.let { part ->
                                    val strong = (if (row.kind == '+') GeminiSuccess else GeminiError).copy(alpha = 0.32f)
                                    addStyle(SpanStyle(background = strong), part.first + 2, part.last + 3)
                                }
                            },
                            modifier = (if (wrap) Modifier.weight(1f) else Modifier.horizontalScroll(horizontal)).padding(end = 12.dp),
                            color = foreground,
                            fontFamily = LoroMono,
                            fontSize = 11.5.sp,
                            lineHeight = 16.sp,
                            softWrap = wrap,
                        )
                    }
                    // CAP-15: each comment shows right under its line, with a way to drop it.
                    ReviewNotes(comments, fileAt(rows, index), row.newNo)
                    }
                }
            }
        }
        item { Spacer(Modifier.height(if (hunks.size > 1) 56.dp else 24.dp)) }
    }
    if (hunks.size > 1) {
        // The review bar, when shown, is one more item above the rows.
        val offset = if (onSendReview != null && comments.isNotEmpty()) 1 else 0
        Row(Modifier.align(Alignment.BottomEnd).padding(8.dp)) {
            HunkButton(Icons.Rounded.KeyboardArrowUp, tr("Previous change")) {
                val target = hunks.lastOrNull { it + offset < listState.firstVisibleItemIndex } ?: hunks.first()
                scope.launch { listState.animateScrollToItem(target + offset) }
            }
            Spacer(Modifier.width(6.dp))
            HunkButton(Icons.Rounded.KeyboardArrowDown, tr("Next change")) {
                val target = hunks.firstOrNull { it + offset > listState.firstVisibleItemIndex } ?: hunks.last()
                scope.launch { listState.animateScrollToItem(target + offset) }
            }
        }
    }
    }
    commenting?.let { target ->
        CommentDialog(
            target = target,
            onSave = { text ->
                comments.add(target.copy(text = text))
                commenting = null
            },
            onDismiss = { commenting = null },
        )
    }
}

@Composable
private fun HunkButton(icon: ImageVector, label: String, onClick: () -> Unit) {
    Box(
        Modifier.minimumInteractiveComponentSize().size(40.dp).clip(CircleShape).background(GeminiSurfaceContainer)
            .clickable(role = Role.Button, onClick = onClick),
        contentAlignment = Alignment.Center,
    ) {
        Icon(icon, contentDescription = tr(label), tint = GeminiText)
    }
}

@Composable
private fun LineNumber(number: Int?) {
    Text(
        text = number?.toString().orEmpty(),
        modifier = Modifier.width(34.dp).padding(end = 6.dp),
        color = GeminiTextMuted.copy(alpha = 0.7f),
        fontFamily = LoroMono,
        fontSize = 10.5.sp,
        lineHeight = 16.sp,
        textAlign = TextAlign.End,
    )
}

@Composable
private fun CommentDialog(target: ReviewComment, onSave: (String) -> Unit, onDismiss: () -> Unit) {
    var text by remember(target) { mutableStateOf("") }
    LoroAlertDialog(
        onDismissRequest = onDismiss,
        title = { Text("Comment on line ${target.line}") },
        text = {
            LoroTextField(
                value = text,
                onValueChange = { text = it },
                placeholder = { Text("What the agent should change or check") },
                modifier = Modifier.fillMaxWidth(),
            )
        },
        confirmButton = {
            LoroTextButton(onClick = { if (text.isNotBlank()) onSave(text.trim()) }) { Text("Save") }
        },
        dismissButton = { LoroTextButton(onClick = onDismiss) { Text("Cancel") } },
    )
}

/** A review comment under the line it is about. */
@Composable
private fun ReviewNote(text: String, onRemove: () -> Unit) {
    Row(
        Modifier
            .fillMaxWidth()
            .padding(start = 56.dp, top = 2.dp, bottom = 2.dp, end = 4.dp)
            .clip(RoundedCornerShape(10.dp))
            .background(GeminiBlue.copy(alpha = 0.14f))
            .padding(start = 10.dp),
        verticalAlignment = Alignment.CenterVertically,
    ) {
        androidx.compose.material3.Text(text, Modifier.weight(1f), style = MaterialTheme.typography.bodySmall, color = GeminiText)
        LoroTextButton(onClick = onRemove) { Text("Clear") }
    }
}

/** The comments on one line of the new file, each under it. */
@Composable
private fun ReviewNotes(comments: MutableList<ReviewComment>, file: String, line: Int?) {
    comments.filter { it.file == file && it.line == line }.forEach { note ->
        ReviewNote(note.text, onRemove = { comments.remove(note) })
    }
}
