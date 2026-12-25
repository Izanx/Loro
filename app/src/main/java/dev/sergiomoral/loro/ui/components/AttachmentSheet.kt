package dev.sergiomoral.loro.ui.components

import dev.sergiomoral.loro.ui.i18n.tr
import androidx.compose.ui.semantics.Role
import androidx.compose.ui.draw.clip
import dev.sergiomoral.loro.ui.theme.LoroMono
import androidx.compose.foundation.BorderStroke
import androidx.compose.foundation.background
import androidx.compose.foundation.clickable
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.navigationBarsPadding
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.layout.width
import androidx.compose.foundation.shape.CircleShape
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.rounded.Bookmarks
import androidx.compose.material.icons.rounded.TaskAlt
import androidx.compose.material.icons.rounded.Close
import androidx.compose.material.icons.rounded.Code
import androidx.compose.material.icons.rounded.FolderOpen
import androidx.compose.material.icons.rounded.PhotoCamera
import androidx.compose.material.icons.rounded.PhotoLibrary
import androidx.compose.material3.ExperimentalMaterial3Api
import androidx.compose.material3.Icon
import androidx.compose.material3.IconButton
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.ModalBottomSheet
import androidx.compose.material3.Surface
import dev.sergiomoral.loro.ui.i18n.Text
import androidx.compose.material3.rememberModalBottomSheetState
import androidx.compose.runtime.Composable
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.graphics.vector.ImageVector
import androidx.compose.ui.text.font.FontFamily
import androidx.compose.ui.text.style.TextOverflow
import androidx.compose.ui.unit.dp
import dev.sergiomoral.loro.ui.theme.GeminiOutline
import dev.sergiomoral.loro.ui.theme.GeminiOnPrimaryContainer
import dev.sergiomoral.loro.ui.theme.GeminiOnSecondaryContainer
import dev.sergiomoral.loro.ui.theme.GeminiOnTertiaryContainer
import dev.sergiomoral.loro.ui.theme.GeminiOutlineVariant
import dev.sergiomoral.loro.ui.theme.GeminiPrimaryContainer
import dev.sergiomoral.loro.ui.theme.GeminiSecondaryContainer
import dev.sergiomoral.loro.ui.theme.GeminiSurfaceContainer
import dev.sergiomoral.loro.ui.theme.GeminiSurfaceLow
import dev.sergiomoral.loro.ui.theme.GeminiTertiaryContainer
import dev.sergiomoral.loro.ui.theme.GeminiText
import dev.sergiomoral.loro.ui.theme.GeminiTextMuted
import dev.sergiomoral.loro.ui.theme.GeminiViolet

@OptIn(ExperimentalMaterial3Api::class)
@Composable
fun AttachmentSheet(
    activeWorkdir: String,
    onDismiss: () -> Unit,
    onTakeCamera: () -> Unit,
    onPickGallery: () -> Unit,
    onPickDocument: () -> Unit,
    onOpenPrompts: () -> Unit = {},
    onOpenContract: () -> Unit = {},
) {
    val sheetState = rememberModalBottomSheetState(skipPartiallyExpanded = true)

    ModalBottomSheet(
        onDismissRequest = onDismiss,
        sheetState = sheetState,
        containerColor = GeminiSurfaceLow,
        dragHandle = null
    ) {
        Column(
            modifier = Modifier
                .fillMaxWidth()
                .navigationBarsPadding()
                .padding(horizontal = 16.dp, vertical = 14.dp),
            verticalArrangement = Arrangement.spacedBy(16.dp)
        ) {
            Box(
                modifier = Modifier
                    .width(40.dp)
                    .height(4.dp)
                    .background(GeminiOutline, CircleShape)
                    .align(Alignment.CenterHorizontally)
            )

            Row(
                modifier = Modifier.fillMaxWidth(),
                verticalAlignment = Alignment.CenterVertically,
                horizontalArrangement = Arrangement.SpaceBetween
            ) {
                Text(
                    text = "Attach to context",
                    style = MaterialTheme.typography.titleLarge,
                    color = GeminiText
                )
                NamedIconButton(
                    name = tr("Close"),
                    onClick = onDismiss,
                    modifier = Modifier
                        .size(32.dp)
                        .background(GeminiSurfaceContainer, CircleShape)
                ) {
                    Icon(
                        Icons.Rounded.Close,
                        contentDescription = tr("Close"),
                        tint = GeminiTextMuted,
                        modifier = Modifier.size(18.dp)
                    )
                }
            }

            AttachmentGrid(onDismiss, onTakeCamera, onPickGallery, onPickDocument, onOpenPrompts, onOpenContract)

            // Active workspace note
            Surface(
                shape = RoundedCornerShape(16.dp),
                color = GeminiSurfaceContainer,
                border = BorderStroke(1.dp, GeminiOutlineVariant),
                modifier = Modifier.fillMaxWidth()
            ) {
                Row(
                    modifier = Modifier.padding(14.dp),
                    verticalAlignment = Alignment.CenterVertically
                ) {
                    Icon(
                        Icons.Rounded.FolderOpen,
                        contentDescription = null,
                        tint = GeminiViolet,
                        modifier = Modifier.size(20.dp)
                    )
                    Spacer(modifier = Modifier.width(12.dp))
                    Column(modifier = Modifier.weight(1f)) {
                        Text(
                            text = "Active workspace",
                            style = MaterialTheme.typography.titleSmall,
                            color = GeminiText
                        )
                        Text(
                            text = activeWorkdir,
                            style = MaterialTheme.typography.labelSmall,
                            fontFamily = LoroMono,
                            color = GeminiTextMuted,
                            maxLines = 1,
                            overflow = TextOverflow.Ellipsis
                        )
                    }
                }
            }

            Spacer(modifier = Modifier.height(6.dp))
        }
    }
}

@Composable
private fun AttachmentOptionCard(
    label: String,
    icon: ImageVector,
    badgeBg: Color,
    badgeTint: Color,
    onClick: () -> Unit,
    modifier: Modifier = Modifier
) {
    Surface(
        shape = RoundedCornerShape(20.dp),
        color = GeminiSurfaceContainer,
        border = BorderStroke(1.dp, GeminiOutlineVariant),
        modifier = modifier.clip(RoundedCornerShape(20.dp)).clickable(role = Role.Button) { onClick() }
    ) {
        Column(
            modifier = Modifier.padding(vertical = 16.dp, horizontal = 6.dp),
            horizontalAlignment = Alignment.CenterHorizontally,
            verticalArrangement = Arrangement.spacedBy(8.dp)
        ) {
            Box(
                contentAlignment = Alignment.Center,
                modifier = Modifier
                    .size(44.dp)
                    .background(badgeBg, CircleShape)
            ) {
                Icon(icon, contentDescription = null, tint = badgeTint, modifier = Modifier.size(22.dp))
            }
            Text(
                text = label,
                style = MaterialTheme.typography.labelSmall,
                color = GeminiText,
                maxLines = 1,
                overflow = TextOverflow.Ellipsis
            )
        }
    }
}

/** The options of the sheet, two per row: camera, gallery, file, prompts and «With a contract». */
@Composable
private fun AttachmentGrid(
    onDismiss: () -> Unit,
    onTakeCamera: () -> Unit,
    onPickGallery: () -> Unit,
    onPickDocument: () -> Unit,
    onOpenPrompts: () -> Unit,
    onOpenContract: () -> Unit,
) {
            // 2x2 Gemini Attachment Grid
            Column(
                modifier = Modifier.fillMaxWidth(),
                verticalArrangement = Arrangement.spacedBy(10.dp)
            ) {
                Row(
                    modifier = Modifier.fillMaxWidth(),
                    horizontalArrangement = Arrangement.spacedBy(10.dp)
                ) {
                    AttachmentOptionCard(
                        label = "Camera",
                        icon = Icons.Rounded.PhotoCamera,
                        badgeBg = GeminiPrimaryContainer,
                        badgeTint = GeminiOnPrimaryContainer,
                        onClick = {
                            onDismiss()
                            onTakeCamera()
                        },
                        modifier = Modifier.weight(1f)
                    )
                    AttachmentOptionCard(
                        label = "Gallery",
                        icon = Icons.Rounded.PhotoLibrary,
                        badgeBg = GeminiSecondaryContainer,
                        badgeTint = GeminiOnSecondaryContainer,
                        onClick = {
                            onDismiss()
                            onPickGallery()
                        },
                        modifier = Modifier.weight(1f)
                    )
                }
                Row(
                    modifier = Modifier.fillMaxWidth(),
                    horizontalArrangement = Arrangement.spacedBy(10.dp)
                ) {
                    AttachmentOptionCard(
                        label = "File / Code",
                        icon = Icons.Rounded.Code,
                        badgeBg = GeminiTertiaryContainer,
                        badgeTint = GeminiOnTertiaryContainer,
                        onClick = {
                            onDismiss()
                            onPickDocument()
                        },
                        modifier = Modifier.weight(1f)
                    )
                    AttachmentOptionCard(
                        label = "Prompts",
                        icon = Icons.Rounded.Bookmarks,
                        badgeBg = GeminiPrimaryContainer,
                        badgeTint = GeminiOnPrimaryContainer,
                        onClick = {
                            onDismiss()
                            onOpenPrompts()
                        },
                        modifier = Modifier.weight(1f)
                    )
                }
                Row(modifier = Modifier.fillMaxWidth(), horizontalArrangement = Arrangement.spacedBy(10.dp)) {
                    // The text in the composer is the request: Loro proposes what has to be true before it starts.
                    AttachmentOptionCard(
                        label = "With a contract",
                        icon = Icons.Rounded.TaskAlt,
                        badgeBg = GeminiSecondaryContainer,
                        badgeTint = GeminiOnSecondaryContainer,
                        onClick = {
                            onDismiss()
                            onOpenContract()
                        },
                        modifier = Modifier.weight(1f)
                    )
                    androidx.compose.foundation.layout.Spacer(Modifier.weight(1f))
                }
            }
}
