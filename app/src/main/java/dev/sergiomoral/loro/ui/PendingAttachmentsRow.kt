package dev.sergiomoral.loro.ui

import android.net.Uri
import androidx.compose.ui.semantics.Role
import androidx.compose.animation.AnimatedVisibility
import androidx.compose.foundation.BorderStroke
import androidx.compose.foundation.Image
import androidx.compose.foundation.clickable
import androidx.compose.foundation.horizontalScroll
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.layout.widthIn
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.shape.CircleShape
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.rounded.Close
import androidx.compose.material.icons.rounded.Description
import androidx.compose.material.icons.rounded.Edit
import androidx.compose.material3.Icon
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.Surface
import androidx.compose.runtime.Composable
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.clip
import androidx.compose.ui.semantics.contentDescription
import androidx.compose.ui.text.style.TextOverflow
import androidx.compose.ui.unit.dp
import dev.sergiomoral.loro.data.PendingAttachment
import dev.sergiomoral.loro.ui.i18n.Text
import dev.sergiomoral.loro.ui.i18n.tr
import dev.sergiomoral.loro.ui.theme.GeminiBlue
import dev.sergiomoral.loro.ui.theme.GeminiOutlineVariant
import dev.sergiomoral.loro.ui.theme.GeminiSurfaceContainer
import dev.sergiomoral.loro.ui.theme.GeminiSurfaceHighest
import dev.sergiomoral.loro.ui.theme.GeminiText
import dev.sergiomoral.loro.ui.theme.GeminiTextMuted

/** Thumbnails and chips of the files attached to the message being written. */
@Composable
internal fun PendingAttachmentsRow(attachments: List<PendingAttachment>, viewModel: MainViewModel, ui: MainScreenUi) {
    AnimatedVisibility(visible = attachments.isNotEmpty()) {
        Row(
            modifier = Modifier
                .fillMaxWidth()
                .horizontalScroll(rememberScrollState()),
            horizontalArrangement = Arrangement.spacedBy(10.dp),
            verticalAlignment = Alignment.CenterVertically
        ) {
            attachments.forEach { att ->
                if (att.isImage) {
                    Box(modifier = Modifier.size(62.dp)) {
                        UriThumbnail(
                            uri = att.localUri,
                            size = 62.dp,
                            modifier = Modifier
                                .clip(RoundedCornerShape(14.dp))
                                .clickable(role = Role.Button) { ui.previewImageSourceState.value = att.localUri to att.filename }
                        )
                        Surface(
                            shape = CircleShape,
                            color = GeminiSurfaceHighest,
                            border = BorderStroke(1.dp, GeminiOutlineVariant),
                            modifier = Modifier
                                .align(Alignment.BottomEnd)
                                .padding(3.dp)
                                .size(24.dp)
                                .clip(CircleShape)
                                .clickable(role = Role.Button) { ui.editingImageState.value = att.localUri }
                        ) {
                            Box(contentAlignment = Alignment.Center) {
                                Icon(
                                    Icons.Rounded.Edit,
                                    contentDescription = tr("Edit image"),
                                    tint = GeminiText,
                                    modifier = Modifier.size(13.dp)
                                )
                            }
                        }
                        Surface(
                            shape = CircleShape,
                            color = GeminiSurfaceHighest,
                            border = BorderStroke(1.dp, GeminiOutlineVariant),
                            modifier = Modifier
                                .align(Alignment.TopEnd)
                                .padding(3.dp)
                                .size(20.dp)
                                .clip(CircleShape)
                                .clickable(role = Role.Button) { viewModel.removeAttachment(att.localUri) }
                        ) {
                            Box(contentAlignment = Alignment.Center) {
                                Icon(
                                    Icons.Rounded.Close,
                                    contentDescription = tr("Remove"),
                                    tint = GeminiText,
                                    modifier = Modifier.size(12.dp)
                                )
                            }
                        }
                    }
                } else {
                    Surface(
                        shape = RoundedCornerShape(12.dp),
                        color = GeminiSurfaceContainer,
                        border = BorderStroke(1.dp, GeminiOutlineVariant)
                    ) {
                        Row(
                            modifier = Modifier.padding(start = 10.dp, end = 6.dp, top = 8.dp, bottom = 8.dp),
                            verticalAlignment = Alignment.CenterVertically,
                            horizontalArrangement = Arrangement.spacedBy(6.dp)
                        ) {
                            Icon(
                                Icons.Rounded.Description,
                                contentDescription = null,
                                tint = GeminiBlue,
                                modifier = Modifier.size(16.dp)
                            )
                            androidx.compose.material3.Text(
                                text = att.filename,
                                style = MaterialTheme.typography.labelMedium,
                                color = GeminiText,
                                maxLines = 1,
                                overflow = TextOverflow.Ellipsis,
                                modifier = Modifier.widthIn(max = 130.dp)
                            )
                            Icon(
                                Icons.Rounded.Close,
                                contentDescription = tr("Remove"),
                                tint = GeminiTextMuted,
                                modifier = Modifier
                                    .size(16.dp)
                                    .clickable(role = Role.Button) { viewModel.removeAttachment(att.localUri) }
                            )
                        }
                    }
                }
            }
        }
    }
}
