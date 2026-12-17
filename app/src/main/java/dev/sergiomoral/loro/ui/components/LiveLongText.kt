package dev.sergiomoral.loro.ui.components

import dev.sergiomoral.loro.ui.foldIcon
import androidx.compose.foundation.clickable
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.heightIn
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.shape.CircleShape
import androidx.compose.material.icons.Icons
import androidx.compose.material3.Icon
import androidx.compose.material3.MaterialTheme
import androidx.compose.runtime.Composable
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.saveable.rememberSaveable
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.clip
import androidx.compose.ui.draw.clipToBounds
import androidx.compose.ui.draw.drawWithContent
import androidx.compose.ui.graphics.BlendMode
import androidx.compose.ui.graphics.Brush
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.graphics.CompositingStrategy
import androidx.compose.ui.graphics.graphicsLayer
import androidx.compose.ui.layout.Layout
import androidx.compose.ui.platform.LocalDensity
import androidx.compose.ui.semantics.Role
import androidx.compose.ui.unit.Constraints
import androidx.compose.ui.unit.dp
import dev.sergiomoral.loro.ui.i18n.tr
import dev.sergiomoral.loro.ui.theme.GeminiBlue
import androidx.compose.material3.Text as RawText

/*
 * C-67: what agents write in the «Worktree» view (team lines, reports, activity, questions and answers, notes,
 * the full instruction) is shown as Markdown, like the chat, and a long text is cut at a few lines with a fade
 * and «Show more», instead of being cut in the middle of a line.
 */

/** Past this height a text is cut. */
private val LIVE_TEXT_MAX = 150.dp

/**
 * A text an agent wrote, formatted. Taller than [LIVE_TEXT_MAX] it is cut with a fade and «Show more» opens it
 * whole; [clipped] says the server sent only its start, and opening it reads the rest (`LiveTaskTools.fullText`).
 * [key] keeps it open across the live refreshes.
 */
@Composable
internal fun LiveLongText(key: String, text: String, clipped: Boolean = false) {
    val tools = LocalLiveTaskTools.current
    var open by rememberSaveable(key) { mutableStateOf(false) }
    var cut by remember(key, text) { mutableStateOf(false) }
    LaunchedEffect(open, clipped, key) { if (open && clipped) tools.loadFullText(key) }
    val shown = (if (open && clipped) tools.fullText(key) else null) ?: text
    val maxPx = with(LocalDensity.current) { LIVE_TEXT_MAX.roundToPx() }
    Column(verticalArrangement = Arrangement.spacedBy(2.dp)) {
        Layout(
            content = { MarkdownText(shown, Modifier.fillMaxWidth(), compact = true) },
            modifier = Modifier.fillMaxWidth().clipToBounds().then(if (cut && !open) Modifier.liveFade() else Modifier),
        ) { measurables, constraints ->
            val placeable = measurables.first().measure(constraints.copy(minHeight = 0, maxHeight = Constraints.Infinity))
            val tall = placeable.height > maxPx
            if (tall != cut) cut = tall
            val height = if (open) placeable.height else minOf(placeable.height, maxPx)
            layout(placeable.width, height) { placeable.place(0, 0) }
        }
        if (open || cut || clipped) LiveShowMore(open) { open = !open }
    }
}

/** «Show more» / «Show less» under a long text. */
@Composable
private fun LiveShowMore(open: Boolean, onToggle: () -> Unit) {
    Row(
        Modifier.clip(CircleShape).clickable(role = Role.Button, onClick = onToggle).heightIn(min = 36.dp).padding(horizontal = 4.dp),
        verticalAlignment = Alignment.CenterVertically, horizontalArrangement = Arrangement.spacedBy(4.dp),
    ) {
        Icon(foldIcon(open), contentDescription = null, tint = GeminiBlue,
            modifier = Modifier.size(16.dp))
        RawText(if (open) tr("Show less") else tr("Show more"), style = MaterialTheme.typography.labelMedium, color = GeminiBlue)
    }
}

/** The bottom of a cut text fades out, so it does not look cut in the middle of a line. */
private fun Modifier.liveFade(): Modifier = graphicsLayer(compositingStrategy = CompositingStrategy.Offscreen)
    .drawWithContent {
        drawContent()
        drawRect(Brush.verticalGradient(0.6f to Color.Black, 1f to Color.Transparent), blendMode = BlendMode.DstIn)
    }
