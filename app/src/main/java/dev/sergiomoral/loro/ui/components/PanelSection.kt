package dev.sergiomoral.loro.ui.components

import androidx.compose.foundation.background
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.IntrinsicSize
import androidx.compose.foundation.layout.fillMaxHeight
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.width
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.RowScope
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.material3.Icon
import androidx.compose.material3.MaterialTheme
import androidx.compose.runtime.Composable
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.graphics.vector.ImageVector
import androidx.compose.ui.semantics.heading
import androidx.compose.ui.semantics.semantics
import androidx.compose.ui.text.style.TextOverflow
import androidx.compose.ui.unit.dp
import dev.sergiomoral.loro.ui.i18n.Text
import dev.sergiomoral.loro.ui.theme.GeminiBlue
import dev.sergiomoral.loro.ui.theme.GeminiError
import dev.sergiomoral.loro.ui.theme.GeminiText
import dev.sergiomoral.loro.ui.theme.GeminiTextMuted
import dev.sergiomoral.loro.ui.theme.GeminiWarning

// Design rule of the tools panel (same as the web, dialog.js `ui.sectionHead` / `ui.button`): a section opens with its
// title on the left and its main action on the right, on one line, and the explanation goes under them; every action
// button carries an icon before its word. An explanation is not data: it never wears a card, only muted text with an
// accent rule on the left (web: `.lo-explain`).

/** A section's head: icon and title on the left, its main action on the right. */
@Composable
fun PanelSectionHead(icon: ImageVector, title: String, action: (@Composable RowScope.() -> Unit)? = null) {
    Row(Modifier.fillMaxWidth(), verticalAlignment = Alignment.CenterVertically, horizontalArrangement = Arrangement.spacedBy(8.dp)) {
        Icon(icon, null, Modifier.size(20.dp), tint = GeminiBlue)
        Text(
            title, Modifier.weight(1f).semantics { heading() }, style = MaterialTheme.typography.titleSmall, color = GeminiText,
            maxLines = 1, overflow = TextOverflow.Ellipsis,
        )
        action?.invoke(this)
    }
}

/** An action button with its icon: the panel's buttons are always drawn with this. */
@Composable
fun LoroActionButton(
    icon: ImageVector,
    label: String,
    onClick: () -> Unit,
    style: LoroButtonStyle = LoroButtonStyle.Tonal,
    enabled: Boolean = true,
) {
    LoroTextButton(onClick = onClick, style = style, enabled = enabled, autoIcon = false) {
        Icon(icon, null, Modifier.size(18.dp))
        androidx.compose.foundation.layout.Spacer(Modifier.size(6.dp))
        Text(label)
    }
}

/** A section's explanation: muted text with an accent rule on the left, never a card (cards are for data). */
@Composable
fun PanelExplanation(text: String) {
    Row(Modifier.fillMaxWidth().height(IntrinsicSize.Min), horizontalArrangement = Arrangement.spacedBy(10.dp)) {
        Box(Modifier.width(3.dp).fillMaxHeight().background(GeminiBlue.copy(alpha = 0.5f)))
        Text(text, Modifier.weight(1f), style = MaterialTheme.typography.bodySmall, color = GeminiTextMuted)
    }
}

/** A note by its tone, as the web's `ui.note(tone)`: only a warning or an error stands out in a tinted box. */
@Composable
fun PanelNote(text: String, accent: Color = GeminiBlue) {
    if (accent != GeminiWarning && accent != GeminiError) return PanelExplanation(text)
    Text(
        text,
        Modifier.fillMaxWidth().background(accent.copy(alpha = 0.12f), RoundedCornerShape(12.dp)).padding(horizontal = 12.dp, vertical = 8.dp),
        style = MaterialTheme.typography.bodySmall,
        color = GeminiText,
    )
}
