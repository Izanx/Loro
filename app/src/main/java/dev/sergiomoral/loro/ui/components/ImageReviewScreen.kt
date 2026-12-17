package dev.sergiomoral.loro.ui.components

import android.graphics.Bitmap
import androidx.compose.ui.semantics.Role
import android.net.Uri
import androidx.compose.foundation.BorderStroke
import androidx.compose.foundation.Image
import androidx.compose.foundation.background
import androidx.compose.foundation.clickable
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.navigationBarsPadding
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.layout.statusBarsPadding
import androidx.compose.foundation.lazy.LazyRow
import androidx.compose.foundation.lazy.itemsIndexed
import androidx.compose.foundation.lazy.rememberLazyListState
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.rounded.Close
import androidx.compose.material.icons.rounded.Delete
import androidx.compose.material.icons.rounded.Edit
import androidx.compose.material3.Icon
import androidx.compose.runtime.Composable
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableIntStateOf
import androidx.compose.runtime.mutableStateListOf
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.clip
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.graphics.asImageBitmap
import androidx.compose.ui.layout.ContentScale
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.unit.dp
import dev.sergiomoral.loro.data.PendingAttachment
import dev.sergiomoral.loro.ui.i18n.Text
import dev.sergiomoral.loro.ui.i18n.tr
import dev.sergiomoral.loro.ui.theme.GeminiBlue
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.withContext

/**
 * What a gallery or camera pick shows before the pictures reach the message: the one selected large, a strip of
 * thumbnails to move between them, and the tools to draw on or crop it. «Attach» sends them all as they are.
 */
@Composable
fun ImageReviewScreen(
    images: List<PendingAttachment>,
    onDismiss: () -> Unit,
    onAttach: (List<PendingAttachment>) -> Unit,
) {
    val items = remember(images) { mutableStateListOf<PendingAttachment>().apply { addAll(images) } }
    var selected by remember(images) { mutableIntStateOf(0) }
    var editing by remember { mutableStateOf<Uri?>(null) }
    val strip = rememberLazyListState()
    val current = items.getOrNull(selected.coerceAtMost(items.lastIndex))

    LaunchedEffect(items.size) { if (items.isEmpty()) onDismiss() }
    LaunchedEffect(selected) { if (items.isNotEmpty()) strip.animateScrollToItem(selected.coerceAtMost(items.lastIndex)) }

    FullScreenLayer(Color.Black, onDismiss) {
        Column(Modifier.fillMaxSize().statusBarsPadding().navigationBarsPadding().padding(8.dp)) {
            Row(Modifier.fillMaxWidth(), Arrangement.SpaceBetween, Alignment.CenterVertically) {
                NamedIconButton(name = tr("Close"), onClick = onDismiss) {
                    Icon(Icons.Rounded.Close, contentDescription = tr("Close"), tint = Color.White)
                }
                Row(verticalAlignment = Alignment.CenterVertically) {
                    NamedIconButton(name = tr("Edit image"), onClick = { current?.let { editing = it.localUri } }) {
                        Icon(Icons.Rounded.Edit, contentDescription = tr("Edit image"), tint = Color.White)
                    }
                    NamedIconButton(
                        name = tr("Remove"),
                        onClick = {
                            if (items.isNotEmpty()) {
                                items.removeAt(selected.coerceAtMost(items.lastIndex))
                                selected = selected.coerceAtMost((items.size - 1).coerceAtLeast(0))
                            }
                        },
                    ) {
                        Icon(Icons.Rounded.Delete, contentDescription = tr("Remove"), tint = Color.White)
                    }
                }
            }
            Box(Modifier.weight(1f).fillMaxWidth(), contentAlignment = Alignment.Center) {
                if (current != null) FullPicture(current.localUri)
            }
            LazyRow(
                state = strip,
                modifier = Modifier.fillMaxWidth().padding(vertical = 10.dp),
                horizontalArrangement = Arrangement.spacedBy(8.dp),
            ) {
                itemsIndexed(items, key = { _, item -> item.localUri.toString() }) { index, item ->
                    val on = index == selected
                    Box(
                        Modifier.size(58.dp).clip(RoundedCornerShape(10.dp)).background(Color.DarkGray).clickable(role = Role.Button) { selected = index },
                    ) {
                        FullPicture(item.localUri, ContentScale.Crop, thumbnail = true)
                        if (on) {
                            androidx.compose.material3.Surface(
                                color = Color.Transparent,
                                border = BorderStroke(2.dp, GeminiBlue),
                                shape = RoundedCornerShape(10.dp),
                                modifier = Modifier.fillMaxSize(),
                            ) {}
                        }
                    }
                }
            }
            LoroTextButton(
                style = LoroButtonStyle.Primary,
                enabled = items.isNotEmpty(),
                onClick = { onAttach(items.toList()) },
                modifier = Modifier.fillMaxWidth(),
            ) { Text(if (items.size > 1) "${tr("Attach")} (${items.size})" else "Attach") }
        }
    }

    editing?.let { source ->
        ImageEditorScreen(source, onDismiss = { editing = null }) { edited ->
            val at = items.indexOfFirst { it.localUri == source }
            if (at >= 0) items[at] = PendingAttachment(edited, items[at].filename.substringBeforeLast('.') + ".png", true)
            editing = null
        }
    }
}

/** One picture of the review, loaded off the main thread. */
@Composable
private fun FullPicture(uri: Uri, scale: ContentScale = ContentScale.Fit, thumbnail: Boolean = false) {
    val context = LocalContext.current
    var bitmap by remember(uri) { mutableStateOf<Bitmap?>(null) }
    LaunchedEffect(uri) {
        bitmap = withContext(Dispatchers.IO) { runCatching { loadBitmap(context, uri) }.getOrNull() }
    }
    val picture = bitmap
    if (picture != null) {
        Image(
            bitmap = picture.asImageBitmap(),
            contentDescription = tr(if (thumbnail) "Thumbnail" else "Image to attach"),
            contentScale = scale,
            modifier = Modifier.fillMaxSize(),
        )
    }
}
