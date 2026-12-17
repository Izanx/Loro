package dev.sergiomoral.loro.ui.components

import androidx.compose.foundation.layout.BoxWithConstraints
import androidx.compose.foundation.layout.Row
import dev.sergiomoral.loro.ui.i18n.Text
import androidx.compose.runtime.Composable
import androidx.compose.runtime.remember
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.text.TextMeasurer
import androidx.compose.ui.text.TextStyle
import androidx.compose.ui.text.rememberTextMeasurer
import androidx.compose.ui.text.style.TextOverflow

/** A file path, alone: no spaces and at least one slash. */
internal fun looksLikePath(text: String): Boolean {
    val value = text.trim()
    return value.isNotEmpty() && ' ' !in value && '\n' !in value && '/' in value
}

/** The text that fits in `maxWidth` keeping its end: «…/folder/file.kt». The file name goes first to be kept. */
internal fun fitFromStart(text: String, maxWidth: Int, measurer: TextMeasurer, style: TextStyle): String {
    fun width(value: String) = measurer.measure(value, style, maxLines = 1, softWrap = false).size.width
    if (width(text) <= maxWidth) return text
    var low = 1
    var high = text.length
    while (low < high) {
        val middle = (low + high + 1) / 2
        if (width("…" + text.takeLast(middle)) <= maxWidth) low = middle else high = middle - 1
    }
    return "…" + text.takeLast(low)
}

/** One line that, when it does not fit, loses its beginning instead of its end: the file name stays whole. */
@Composable
fun StartEllipsisText(text: String, style: TextStyle, color: Color, modifier: Modifier = Modifier) {
    val measurer = rememberTextMeasurer()
    BoxWithConstraints(modifier) {
        val maxWidth = constraints.maxWidth
        val shown = remember(text, maxWidth, style) { fitFromStart(text, maxWidth, measurer, style) }
        Text(shown, style = style, color = color, maxLines = 1, softWrap = false, overflow = TextOverflow.Clip)
    }
}

/** A status like «Editing /a/b/file.kt»: the words keep their end-ellipsis, the path loses its beginning. */
@Composable
fun StatusText(text: String, style: TextStyle, color: Color, modifier: Modifier = Modifier) {
    val split = text.lastIndexOf(' ')
    val path = if (split >= 0) text.substring(split + 1) else ""
    if (split < 0 || !looksLikePath(path)) {
        Text(text, style = style, color = color, maxLines = 1, overflow = TextOverflow.Ellipsis, modifier = modifier)
        return
    }
    Row(modifier, verticalAlignment = Alignment.CenterVertically) {
        Text(text.substring(0, split + 1), style = style, color = color, maxLines = 1, softWrap = false)
        StartEllipsisText(path, style, color, Modifier.weight(1f, fill = false))
    }
}
