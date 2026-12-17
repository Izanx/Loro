package dev.sergiomoral.loro.ui

import dev.sergiomoral.loro.ui.i18n.tr
import androidx.compose.ui.semantics.Role
import dev.sergiomoral.loro.ui.theme.LoroBrandIcon
import dev.sergiomoral.loro.ui.theme.LoroMono
import dev.sergiomoral.loro.ui.components.LoroTextButton
import androidx.compose.foundation.BorderStroke
import androidx.compose.foundation.clickable
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.horizontalScroll
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.layout.width
import androidx.compose.foundation.shape.CircleShape
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.rounded.CreateNewFolder
import androidx.compose.material.icons.rounded.Dns
import dev.sergiomoral.loro.ui.components.NotConnectingSheet
import dev.sergiomoral.loro.ui.components.ColorParrot
import androidx.compose.material.icons.rounded.Folder
import androidx.compose.material.icons.rounded.GraphicEq
import androidx.compose.material.icons.rounded.Terminal
import androidx.compose.material3.Icon
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.Surface
import dev.sergiomoral.loro.ui.i18n.Text
import androidx.compose.runtime.Composable
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.clip
import androidx.compose.ui.draw.drawWithCache
import androidx.compose.ui.geometry.CornerRadius
import androidx.compose.ui.geometry.RoundRect
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.graphics.Path
import androidx.compose.ui.graphics.PathMeasure
import androidx.compose.ui.graphics.StrokeCap
import androidx.compose.ui.graphics.drawscope.Stroke
import androidx.compose.ui.graphics.vector.ImageVector
import androidx.compose.ui.semantics.contentDescription
import androidx.compose.ui.text.style.TextAlign
import androidx.compose.ui.text.style.TextOverflow
import androidx.compose.ui.unit.Dp
import androidx.compose.ui.unit.dp
import dev.sergiomoral.loro.ui.theme.GeminiBlue
import dev.sergiomoral.loro.ui.theme.GeminiOutlineVariant
import dev.sergiomoral.loro.ui.theme.GeminiSurfaceContainer
import dev.sergiomoral.loro.ui.theme.GeminiSurfaceLow
import dev.sergiomoral.loro.ui.theme.GeminiViolet
import dev.sergiomoral.loro.ui.theme.GeminiTeal
import dev.sergiomoral.loro.ui.theme.GeminiText
import dev.sergiomoral.loro.ui.theme.GeminiTextMuted
import dev.sergiomoral.loro.ui.theme.GeminiViolet

// The empty conversation: welcome, quick actions, and the quota outline of the composer.
// Moved out of MainScreen.kt (tarea 19).

@Composable
internal fun ProjectToolbarButton(icon: ImageVector, label: String, onClick: () -> Unit) {
    Surface(
        onClick = onClick,
        shape = CircleShape,
        color = GeminiSurfaceLow,
        border = BorderStroke(1.dp, GeminiOutlineVariant),
        modifier = Modifier.padding(end = 6.dp).size(34.dp)
    ) {
        Box(contentAlignment = Alignment.Center) {
            Icon(icon, contentDescription = tr(label), tint = GeminiTextMuted, modifier = Modifier.size(18.dp))
        }
    }
}

internal fun Modifier.quotaOutline(remaining: Int, color: Color, track: Color, radius: Dp): Modifier =
    drawWithCache {
        val strokeWidth = 2.dp.toPx()
        val inset = strokeWidth / 2f
        val outline = Path().apply {
            addRoundRect(
                RoundRect(
                    left = inset,
                    top = inset,
                    right = size.width - inset,
                    bottom = size.height - inset,
                    // Clamp so a large radius draws a pill that fits the component's height.
                    cornerRadius = CornerRadius(minOf(radius.toPx(), size.height / 2f) - inset)
                ),
                Path.Direction.Clockwise
            )
        }
        val progress = if (remaining == 100) outline else Path().apply {
            val measure = PathMeasure().apply { setPath(outline, forceClosed = true) }
            measure.getSegment(0f, measure.length * remaining / 100f, this)
        }
        val stroke = Stroke(width = strokeWidth, cap = StrokeCap.Round)
        onDrawWithContent {
            drawContent()
            drawPath(outline, if (remaining == 0) color.copy(alpha = 0.45f) else track, style = stroke)
            if (remaining > 0) drawPath(progress, color, style = stroke)
        }
    }

@Composable
internal fun EmptyWelcomeState(
    activeProjectName: String,
    activeWorkdir: String,
    isConnected: Boolean,
    connectionError: String?,
    onOpenSettings: () -> Unit,
    onOpenDrawer: () -> Unit,
    onQuickPrompt: (String) -> Unit,
    onStartLive: () -> Unit,
    modifier: Modifier = Modifier
) {
    Column(
        modifier = modifier.padding(horizontal = 20.dp),
        verticalArrangement = Arrangement.Center,
        horizontalAlignment = Alignment.CenterHorizontally
    ) {
        if (!avatarHasBubble(LoroBrandIcon)) {
            // Still, it blinks and looks around (idle), larger than in the messages.
            ColorParrot(state = ParrotState.IDLE, animated = true, modifier = Modifier.size(56.dp))
        } else {
            Surface(
                shape = CircleShape,
                color = GeminiSurfaceContainer,
                border = BorderStroke(1.dp, GeminiOutlineVariant),
                modifier = Modifier.size(48.dp)
            ) {
                Box(contentAlignment = Alignment.Center) {
                    Icon(
                        LoroBrandIcon,
                        contentDescription = null,
                        tint = GeminiBlue,
                        modifier = Modifier.size(24.dp)
                    )
                }
            }
        }
        Spacer(modifier = Modifier.height(12.dp))
        Text(
            text = "Hello",
            style = MaterialTheme.typography.displaySmall,
            color = GeminiText,
            textAlign = TextAlign.Center
        )
        Spacer(modifier = Modifier.height(4.dp))
        Text(
            text = "What are we working on today?",
            style = MaterialTheme.typography.headlineMedium,
            color = GeminiTextMuted,
            textAlign = TextAlign.Center
        )
        Spacer(modifier = Modifier.height(18.dp))

        // Active Project Workspace Pill
        Surface(
            shape = CircleShape,
            color = GeminiSurfaceLow.copy(alpha = 0.90f),
            border = BorderStroke(1.dp, GeminiOutlineVariant),
            modifier = Modifier.clip(CircleShape).clickable(role = Role.Button) { onOpenDrawer() }
        ) {
            Row(
                modifier = Modifier.padding(horizontal = 14.dp, vertical = 7.dp),
                verticalAlignment = Alignment.CenterVertically,
                horizontalArrangement = Arrangement.spacedBy(8.dp)
            ) {
                Icon(
                    Icons.Rounded.Folder,
                    contentDescription = null,
                    tint = GeminiViolet,
                    modifier = Modifier.size(16.dp)
                )
                Text(
                    text = "$activeProjectName — $activeWorkdir",
                    style = MaterialTheme.typography.labelSmall,
                    fontFamily = LoroMono,
                    color = GeminiTextMuted,
                    maxLines = 1,
                    overflow = TextOverflow.Ellipsis
                )
            }
        }

        if (!isConnected && !connectionError.isNullOrBlank()) {
            var helpOpen by remember { mutableStateOf(false) }
            Spacer(modifier = Modifier.height(14.dp))
            Surface(
                shape = RoundedCornerShape(16.dp),
                color = MaterialTheme.colorScheme.errorContainer,
                modifier = Modifier
                    .fillMaxWidth()
                    .clip(RoundedCornerShape(16.dp))
                    .clickable(role = Role.Button) { onOpenSettings() }
            ) {
                Text(
                    text = "${readableError(connectionError)} — ${tr("Tap here to set up")}",
                    style = MaterialTheme.typography.bodySmall,
                    color = MaterialTheme.colorScheme.onErrorContainer,
                    textAlign = TextAlign.Center,
                    modifier = Modifier.padding(12.dp)
                )
            }
            LoroTextButton(onClick = { helpOpen = true }) { Text("Not connecting?") }
            if (helpOpen) {
                NotConnectingSheet(
                    error = readableError(connectionError),
                    onOpenSettings = { helpOpen = false; onOpenSettings() },
                    onDismiss = { helpOpen = false },
                )
            }
        }

        Spacer(modifier = Modifier.height(22.dp))

        // The four quick actions in one line that slides sideways: they never take two rows of the welcome screen.
        Row(
            modifier = Modifier.fillMaxWidth().horizontalScroll(rememberScrollState()),
            horizontalArrangement = Arrangement.spacedBy(8.dp),
        ) {
            QuickActionChip(
                label = "Server status",
                icon = Icons.Rounded.Dns,
                iconTint = GeminiBlue,
                onClick = { onQuickPrompt("Give me a quick summary of the server status and active processes.") },
            )
            QuickActionChip(
                label = "Check logs",
                icon = Icons.Rounded.Terminal,
                iconTint = GeminiViolet,
                onClick = { onQuickPrompt("Check the recent logs of the active project and tell me if there are errors.") },
            )
            QuickActionChip(
                label = "Change project",
                icon = Icons.Rounded.CreateNewFolder,
                iconTint = GeminiTeal,
                onClick = onOpenDrawer,
            )
            QuickActionChip(
                label = "Live mode",
                icon = Icons.Rounded.GraphicEq,
                iconTint = GeminiBlue,
                onClick = onStartLive,
            )
        }
    }
}

@Composable
internal fun QuickActionChip(
    label: String,
    icon: ImageVector,
    iconTint: Color,
    onClick: () -> Unit,
    modifier: Modifier = Modifier
) {
    Surface(
        shape = RoundedCornerShape(20.dp),
        color = GeminiSurfaceLow.copy(alpha = 0.90f),
        border = BorderStroke(1.dp, GeminiOutlineVariant),
        modifier = modifier.clip(RoundedCornerShape(20.dp)).clickable(role = Role.Button) { onClick() }
    ) {
        Row(
            modifier = Modifier.padding(horizontal = 12.dp, vertical = 12.dp),
            verticalAlignment = Alignment.CenterVertically,
            horizontalArrangement = Arrangement.spacedBy(8.dp)
        ) {
            Icon(icon, contentDescription = null, tint = iconTint, modifier = Modifier.size(18.dp))
            Text(
                text = label,
                style = MaterialTheme.typography.labelMedium,
                color = GeminiText,
                maxLines = 1,
                overflow = TextOverflow.Ellipsis
            )
        }
    }
}
