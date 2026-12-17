package dev.sergiomoral.loro.ui.components

import dev.sergiomoral.loro.ui.rememberPersistentFloat
import dev.sergiomoral.loro.ui.loroClipboard

import dev.sergiomoral.loro.ui.theme.LoroMono
import androidx.compose.foundation.background
import androidx.compose.foundation.gestures.awaitEachGesture
import androidx.compose.foundation.gestures.awaitFirstDown
import androidx.compose.foundation.gestures.calculateZoom
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.layout.width
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.foundation.text.selection.SelectionContainer
import androidx.compose.foundation.verticalScroll
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.automirrored.rounded.OpenInNew
import androidx.compose.material.icons.rounded.Close
import androidx.compose.material.icons.rounded.Code
import androidx.compose.material.icons.rounded.ContentCopy
import androidx.compose.material.icons.rounded.ZoomIn
import androidx.compose.material.icons.rounded.ZoomOut
import androidx.compose.material3.ExperimentalMaterial3Api
import androidx.compose.material3.HorizontalDivider
import androidx.compose.material3.Icon
import androidx.compose.material3.IconButton
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.Scaffold
import androidx.compose.material3.Surface
import androidx.compose.material3.TopAppBar
import androidx.compose.material3.TopAppBarDefaults
import androidx.compose.runtime.Composable
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableFloatStateOf
import androidx.compose.runtime.saveable.rememberSaveable
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.input.pointer.pointerInput
import androidx.compose.ui.input.pointer.positionChanged
import androidx.compose.ui.text.AnnotatedString
import androidx.compose.ui.text.TextLayoutResult
import androidx.compose.ui.text.style.TextOverflow
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import dev.sergiomoral.loro.ui.theme.GeminiBg
import dev.sergiomoral.loro.ui.theme.GeminiBlue
import dev.sergiomoral.loro.ui.theme.GeminiOutlineVariant
import dev.sergiomoral.loro.ui.theme.GeminiSurfaceContainer
import dev.sergiomoral.loro.ui.theme.GeminiSurfaceLow
import dev.sergiomoral.loro.ui.theme.GeminiText
import dev.sergiomoral.loro.ui.theme.GeminiTextMuted
import java.io.File
import dev.sergiomoral.loro.ui.i18n.Text
import dev.sergiomoral.loro.ui.i18n.tr

private val TEXT_PREVIEW_EXTENSIONS = setOf(
    "txt", "md", "markdown", "log", "json", "yaml", "yml", "xml",
    "py", "kt", "kts", "java", "js", "ts", "tsx", "jsx", "sh", "bash",
    "zsh", "csv", "toml", "ini", "conf", "cfg", "properties", "gradle",
    "html", "css", "sql", "diff", "patch"
)

internal const val CODE_ZOOM_MIN_SP = 9f
internal const val CODE_ZOOM_MAX_SP = 24f
internal const val CODE_ZOOM_STEP_SP = 1.5f

internal fun clampCodeFontSp(sizeSp: Float): Float =
    sizeSp.coerceIn(CODE_ZOOM_MIN_SP, CODE_ZOOM_MAX_SP)

internal fun stepCodeFontSp(currentSp: Float, deltaSp: Float): Float =
    clampCodeFontSp(currentSp + deltaSp)

internal fun scaleCodeFontSp(currentSp: Float, zoomFactor: Float): Float =
    if (zoomFactor.isFinite() && zoomFactor > 0f) clampCodeFontSp(currentSp * zoomFactor) else currentSp

/**
 * Handles two-finger pinch zoom without consuming single-finger drags, so parent verticalScroll
 * keeps scrolling normally when the user swipes with one finger.
 */
internal fun Modifier.pinchZoomWithoutStealingScroll(
    key: Any = Unit,
    onZoom: (Float) -> Unit
): Modifier = pointerInput(key) {
    awaitEachGesture {
        awaitFirstDown(requireUnconsumed = false)
        do {
            val event = awaitPointerEvent()
            val pressedCount = event.changes.count { it.pressed }
            if (pressedCount >= 2) {
                val zoom = event.calculateZoom()
                if (zoom != 1f && zoom.isFinite()) {
                    onZoom(zoom)
                }
                event.changes.forEach { change ->
                    if (change.positionChanged()) change.consume()
                }
            }
        } while (event.changes.any { it.pressed })
    }
}

/** Maps logical line numbers onto visual wrapped rows so gutter numbers stay aligned on soft wrap. */
internal fun buildWrappedLineNumbers(text: String, layout: TextLayoutResult?): String {
    val logicalLines = text.count { it == '\n' } + 1
    if (layout == null || layout.lineCount <= 0) {
        return (1..logicalLines).joinToString("\n")
    }
    val visualLabels = Array(layout.lineCount) { "" }
    var logical = 1
    var offset = 0
    val len = text.length
    while (true) {
        val clamped = offset.coerceAtMost(len)
        val visualLine = layout.getLineForOffset(clamped).coerceIn(0, visualLabels.lastIndex)
        if (visualLabels[visualLine].isEmpty()) {
            visualLabels[visualLine] = logical.toString()
        }
        val nextNewline = text.indexOf('\n', offset)
        if (nextNewline < 0) break
        offset = nextNewline + 1
        logical += 1
    }
    return visualLabels.joinToString("\n")
}

fun isTextPreviewableFile(file: File): Boolean =
    file.extension.lowercase() in TEXT_PREVIEW_EXTENSIONS && file.length() <= 300_000L  // ADU-10: one Text lays out all of it on the main thread

@OptIn(ExperimentalMaterial3Api::class)
@Composable
fun CodeFileViewerDialog(
    file: File,
    content: String,
    onDismiss: () -> Unit,
    onOpenExternal: () -> Unit
) {
    val clipboard = loroClipboard()
    val isMarkdown = file.extension.lowercase() in setOf("md", "markdown")
    var fontSizeSp by rememberPersistentFloat("code_viewer_font_sp", 12f)

    FullScreenLayer(GeminiBg, onDismiss) {
        Scaffold(
            containerColor = GeminiBg,
            topBar = {
                TopAppBar(
                    colors = TopAppBarDefaults.topAppBarColors(containerColor = GeminiSurfaceLow),
                    navigationIcon = {
                        NamedIconButton(name = tr("Close"), onClick = onDismiss) {
                            Icon(Icons.Rounded.Close, contentDescription = tr("Close"), tint = GeminiText)
                        }
                    },
                    title = {
                        Row(horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                            Icon(Icons.Rounded.Code, contentDescription = null, tint = GeminiBlue, modifier = Modifier.size(18.dp))
                            androidx.compose.material3.Text(
                                text = file.name,
                                style = MaterialTheme.typography.titleMedium,
                                color = GeminiText,
                                maxLines = 1,
                                overflow = TextOverflow.Ellipsis
                            )
                        }
                    },
                    actions = {
                        if (!isMarkdown) {
                            NamedIconButton(
                                name = tr("Smaller text"),
                                onClick = { fontSizeSp = stepCodeFontSp(fontSizeSp, -CODE_ZOOM_STEP_SP) },
                                enabled = fontSizeSp > CODE_ZOOM_MIN_SP
                            ) {
                                Icon(Icons.Rounded.ZoomOut, contentDescription = tr("Smaller text"), tint = GeminiTextMuted)
                            }
                            NamedIconButton(
                                name = tr("Bigger text"),
                                onClick = { fontSizeSp = stepCodeFontSp(fontSizeSp, CODE_ZOOM_STEP_SP) },
                                enabled = fontSizeSp < CODE_ZOOM_MAX_SP
                            ) {
                                Icon(Icons.Rounded.ZoomIn, contentDescription = tr("Bigger text"), tint = GeminiTextMuted)
                            }
                        }
                        NamedIconButton(name = tr("Copy"), onClick = { clipboard.setText(AnnotatedString(content)) }) {
                            Icon(Icons.Rounded.ContentCopy, contentDescription = tr("Copy"), tint = GeminiTextMuted)
                        }
                        NamedIconButton(name = tr("Open in…"), onClick = onOpenExternal) {
                            Icon(Icons.AutoMirrored.Rounded.OpenInNew, contentDescription = tr("Open in…"), tint = GeminiBlue)
                        }
                    }
                )
            }
        ) { innerPadding ->
            Column(
                modifier = Modifier
                    .fillMaxSize()
                    .padding(innerPadding)
                    .verticalScroll(rememberScrollState())
                    .padding(14.dp)
            ) {
                if (isMarkdown) {
                    MarkdownText(markdown = content)
                } else {
                    Surface(
                        shape = RoundedCornerShape(14.dp),
                        color = GeminiSurfaceContainer,
                        modifier = Modifier
                            .fillMaxWidth()
                            .pinchZoomWithoutStealingScroll(file.absolutePath) { zoom ->
                                fontSizeSp = scaleCodeFontSp(fontSizeSp, zoom)
                            }
                    ) {
                        SelectionContainer {
                            androidx.compose.material3.Text(
                                text = content,
                                fontFamily = LoroMono,
                                fontSize = fontSizeSp.sp,
                                lineHeight = (fontSizeSp * 1.45f).sp,
                                softWrap = true,
                                color = GeminiText,
                                modifier = Modifier
                                    .fillMaxWidth()
                                    .padding(12.dp)
                            )
                        }
                    }
                }
                HorizontalDivider(color = GeminiOutlineVariant.copy(alpha = 0.2f), modifier = Modifier.padding(top = 12.dp))
            }
        }
    }
}
