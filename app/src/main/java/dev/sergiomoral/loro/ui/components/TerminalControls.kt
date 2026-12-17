package dev.sergiomoral.loro.ui.components

import androidx.compose.foundation.BorderStroke
import androidx.compose.ui.semantics.Role
import androidx.compose.foundation.clickable
import androidx.compose.foundation.horizontalScroll
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.width
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.automirrored.rounded.WrapText
import androidx.compose.material.icons.rounded.AttachFile
import androidx.compose.material.icons.rounded.CleaningServices
import androidx.compose.material.icons.rounded.Fullscreen
import androidx.compose.material.icons.rounded.FullscreenExit
import androidx.compose.material.icons.rounded.History
import androidx.compose.material.icons.rounded.KeyboardArrowDown
import androidx.compose.material.icons.rounded.KeyboardArrowUp
import androidx.compose.material.icons.rounded.Palette
import androidx.compose.material.icons.rounded.RestartAlt
import androidx.compose.material.icons.rounded.Search
import androidx.compose.material.icons.rounded.VerticalAlignBottom
import androidx.compose.material3.Icon
import androidx.compose.material3.IconButton
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.Surface
import androidx.compose.runtime.Composable
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.clip
import androidx.compose.ui.graphics.vector.ImageVector
import androidx.compose.ui.unit.dp
import dev.sergiomoral.loro.ui.i18n.tr
import dev.sergiomoral.loro.ui.theme.GeminiBlue
import dev.sergiomoral.loro.ui.theme.GeminiOnPrimaryContainer
import dev.sergiomoral.loro.ui.theme.GeminiOutlineVariant
import dev.sergiomoral.loro.ui.theme.GeminiPrimaryContainer
import dev.sergiomoral.loro.ui.theme.GeminiSurfaceContainer
import dev.sergiomoral.loro.ui.theme.GeminiText
import dev.sergiomoral.loro.ui.theme.GeminiTextMuted
import dev.sergiomoral.loro.ui.theme.LoroMono

internal enum class TerminalTool(val label: String, val icon: ImageVector) {
    Search("Search the output", Icons.Rounded.Search),
    Wrap("Wrap long lines", Icons.AutoMirrored.Rounded.WrapText),
    Highlight("Highlight errors and warnings", Icons.Rounded.Palette),
    End("Go to the end", Icons.Rounded.VerticalAlignBottom),
    History("Recent commands", Icons.Rounded.History),
    Attach("Insert a file or screenshot", Icons.Rounded.AttachFile),
    Clear("Clear the screen", Icons.Rounded.CleaningServices),
    Restart("Restart this terminal", Icons.Rounded.RestartAlt),
    FullScreen("Full screen", Icons.Rounded.Fullscreen),
}

@Composable
internal fun TerminalToolbar(active: Set<TerminalTool>, onTool: (TerminalTool) -> Unit) {
    Row(Modifier.fillMaxWidth().horizontalScroll(rememberScrollState())) {
        TerminalTool.entries.forEach { tool ->
            val on = tool in active
            NamedIconButton(name = tr(tool.label), onClick = { onTool(tool) }, modifier = Modifier.size(40.dp)) {
                Icon(
                    if (tool == TerminalTool.FullScreen && on) Icons.Rounded.FullscreenExit else tool.icon,
                    contentDescription = tr(tool.label),
                    tint = if (on) GeminiBlue else GeminiTextMuted,
                    modifier = Modifier.size(20.dp),
                )
            }
        }
    }
}

@Composable
internal fun TerminalSearchBar(query: String, match: Int, total: Int, onQuery: (String) -> Unit, onStep: (Int) -> Unit) {
    Row(verticalAlignment = Alignment.CenterVertically) {
        LoroTextField(query, onQuery, Modifier.weight(1f), singleLine = true,
            placeholder = { dev.sergiomoral.loro.ui.i18n.Text("Search…") })
        androidx.compose.material3.Text(
            if (total > 0) " ${match + 1} / $total" else " 0",
            style = MaterialTheme.typography.labelMedium, color = GeminiTextMuted,
        )
        NamedIconButton(name = tr("Previous match"), onClick = { onStep(-1) }) {
            Icon(Icons.Rounded.KeyboardArrowUp, contentDescription = tr("Previous match"), tint = GeminiText)
        }
        NamedIconButton(name = tr("Next match"), onClick = { onStep(1) }) {
            Icon(Icons.Rounded.KeyboardArrowDown, contentDescription = tr("Next match"), tint = GeminiText)
        }
    }
}

internal const val CTRL_KEY = "ctrl"
internal const val PASTE_KEY = "paste"

private val KEY_ROWS = listOf(
    listOf("Esc" to "\u001b", "Tab" to "\t", "Ctrl" to CTRL_KEY, "Ctrl+C" to "\u0003", "Ctrl+D" to "\u0004",
        "↑" to "\u001b[A", "Paste" to PASTE_KEY),
    listOf("Ctrl+Z" to "\u001a", "Ctrl+L" to "\u000c", "Home" to "\u001b[H", "End" to "\u001b[F",
        "←" to "\u001b[D", "↓" to "\u001b[B", "→" to "\u001b[C"),
)

/** Two fixed rows (one scrolling row when the screen is wide and short, so the output keeps its room); «Ctrl» stays pressed for the next letter typed. */
@Composable
internal fun TerminalKeys(ctrl: Boolean, onKey: (String) -> Unit) {
    val landscape = androidx.compose.ui.platform.LocalConfiguration.current.orientation ==
        android.content.res.Configuration.ORIENTATION_LANDSCAPE
    val rows = if (landscape) listOf(KEY_ROWS.flatten()) else KEY_ROWS
    Column(verticalArrangement = Arrangement.spacedBy(4.dp)) {
        rows.forEach { row ->
            Row(
                Modifier.then(if (landscape) Modifier.horizontalScroll(rememberScrollState()) else Modifier),
                horizontalArrangement = Arrangement.spacedBy(4.dp),
            ) {
                row.forEach { (label, code) ->
                    val pressed = code == CTRL_KEY && ctrl
                    Surface(
                        shape = RoundedCornerShape(10.dp),
                        color = if (pressed) GeminiPrimaryContainer else GeminiSurfaceContainer,
                        border = BorderStroke(1.dp, GeminiOutlineVariant),
                        modifier = (if (landscape) Modifier.width(64.dp) else Modifier.weight(1f)).height(34.dp).clip(RoundedCornerShape(10.dp))
                            .clickable(role = Role.Button) { onKey(code) },
                    ) {
                        Box(contentAlignment = Alignment.Center) {
                            androidx.compose.material3.Text(
                                if (code == PASTE_KEY) tr("Paste") else label,
                                style = MaterialTheme.typography.labelSmall,
                                fontFamily = LoroMono,
                                color = if (pressed) GeminiOnPrimaryContainer else GeminiText,
                                maxLines = 1,
                            )
                        }
                    }
                }
            }
        }
    }
}
