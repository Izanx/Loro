package dev.sergiomoral.loro.ui

import androidx.compose.material3.PlainTooltip
import dev.sergiomoral.loro.ui.components.NamedIconButton
import dev.sergiomoral.loro.ui.i18n.tr
import dev.sergiomoral.loro.util.ThumbnailCache
import dev.sergiomoral.loro.util.sampleSizeFor
import dev.sergiomoral.loro.ui.components.ZoomableImage
import dev.sergiomoral.loro.ui.components.LoroButtonStyle
import androidx.compose.material3.CircularProgressIndicator
import dev.sergiomoral.loro.ui.theme.LoroMono
import dev.sergiomoral.loro.ui.components.LoroTextButton
import android.content.Context
import android.content.Intent
import android.graphics.BitmapFactory
import android.net.Uri
import android.webkit.MimeTypeMap
import android.widget.Toast
import androidx.core.content.FileProvider
import androidx.compose.foundation.BorderStroke
import androidx.compose.foundation.Image
import androidx.compose.foundation.clickable
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.shape.CircleShape
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.rounded.BrokenImage
import androidx.compose.ui.unit.sp
import androidx.compose.material.icons.rounded.Close
import androidx.compose.material.icons.rounded.Description
import dev.sergiomoral.loro.ui.components.FullScreenLayer
import androidx.compose.material3.ExperimentalMaterial3Api
import androidx.compose.material3.Icon
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.Surface
import dev.sergiomoral.loro.ui.i18n.Text
import androidx.compose.runtime.Composable
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.clip
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.graphics.ImageBitmap
import androidx.compose.ui.graphics.asImageBitmap
import androidx.compose.ui.graphics.vector.ImageVector
import androidx.compose.ui.layout.ContentScale
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.semantics.Role
import androidx.compose.ui.semantics.contentDescription
import androidx.compose.ui.text.style.TextAlign
import androidx.compose.ui.text.style.TextOverflow
import androidx.compose.ui.unit.Dp
import androidx.compose.ui.unit.dp
import dev.sergiomoral.loro.util.catchingNonCancellation
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.withContext
import dev.sergiomoral.loro.ui.theme.GeminiBlue
import dev.sergiomoral.loro.ui.theme.ViewerInk
import dev.sergiomoral.loro.ui.theme.ViewerInkMuted
import dev.sergiomoral.loro.ui.theme.GeminiWarning
import dev.sergiomoral.loro.ui.theme.GeminiOutlineVariant
import dev.sergiomoral.loro.ui.theme.GeminiSurfaceContainer
import dev.sergiomoral.loro.ui.theme.GeminiText
import dev.sergiomoral.loro.ui.theme.GeminiTextMuted

// Attachments and images of a message, the interrupted-run card, the action bubble, the queue button and the message menu.
// Moved out of MainScreen.kt (tarea 19).

@Composable
internal fun UriThumbnail(
    uri: Uri,
    size: Dp,
    modifier: Modifier = Modifier
) {
    val context = LocalContext.current
    var bitmap by remember(uri) { mutableStateOf<ImageBitmap?>(null) }

    LaunchedEffect(uri) {
        bitmap = withContext(Dispatchers.IO) {
            runCatching {
                val opts = BitmapFactory.Options().apply { inSampleSize = 4 }
                context.contentResolver.openInputStream(uri)?.use { stream ->
                    BitmapFactory.decodeStream(stream, null, opts)?.asImageBitmap()
                }
            }.getOrNull()
        }
    }

    val bmp = bitmap
    if (bmp != null) {
        Image(
            bitmap = bmp,
            contentDescription = tr("Attached image"),
            contentScale = ContentScale.Crop,
            modifier = modifier.size(size)
        )
    } else {
        Surface(
            color = GeminiSurfaceContainer,
            modifier = modifier.size(size)
        ) {
            Box(contentAlignment = Alignment.Center) {
                Icon(
                    Icons.Rounded.Description,
                    contentDescription = null,
                    tint = GeminiTextMuted,
                    modifier = Modifier.size(20.dp)
                )
            }
        }
    }
}

/** Thumbnails of images that live on the server, kept while the app runs. */
private val RemoteThumbnails = ThumbnailCache<ImageBitmap>(limit = 80)

@Composable
internal fun RemoteThumbnail(
    url: String,
    size: Dp,
    modifier: Modifier = Modifier,
    onClick: () -> Unit = {},
) {
    val context = LocalContext.current
    var bitmap by remember(url) { mutableStateOf(RemoteThumbnails.get(url)) }
    var unavailable by remember(url) { mutableStateOf(false) }
    val fetch = LocalAttachmentFetcher.current

    LaunchedEffect(url) {
        if (bitmap != null) return@LaunchedEffect  // already downloaded and decoded: scrolling back costs nothing
        unavailable = false
        val bytes = catchingNonCancellation { fetch(url) }.getOrNull()
        val decoded = withContext(Dispatchers.IO) {
            runCatching {
                bytes?.let {
                    // The size is read first: a 12-megapixel photo is not decoded whole to draw a small square (ADV-11).
                    val bounds = BitmapFactory.Options().apply { inJustDecodeBounds = true }
                    BitmapFactory.decodeByteArray(it, 0, it.size, bounds)
                    val opts = BitmapFactory.Options().apply { inSampleSize = sampleSizeFor(bounds.outWidth, bounds.outHeight) }
                    BitmapFactory.decodeByteArray(it, 0, it.size, opts)?.asImageBitmap()
                }
            }.getOrNull()
        }
        decoded?.let { RemoteThumbnails.put(url, it) }
        bitmap = decoded
        unavailable = decoded == null
    }

    val bmp = bitmap
    if (bmp != null) {
        Image(
            bitmap = bmp,
            contentDescription = tr("Attached image"),
            contentScale = ContentScale.Crop,
            modifier = modifier.size(size).clickable(role = Role.Button, onClick = onClick)
        )
    } else {
        Surface(
            color = GeminiSurfaceContainer,
            shape = RoundedCornerShape(14.dp),
            border = if (unavailable) BorderStroke(1.dp, GeminiOutlineVariant) else null,
            modifier = modifier.size(size).let {
                if (unavailable) {
                    it.clip(RoundedCornerShape(14.dp)).clickable(role = Role.Button) {
                        Toast.makeText(context, tr("This image is no longer on the server"), Toast.LENGTH_SHORT).show()
                    }
                } else it
            }
        ) {
            Box(contentAlignment = Alignment.Center, modifier = Modifier.padding(6.dp)) {
                if (unavailable) {
                    Column(
                        horizontalAlignment = Alignment.CenterHorizontally,
                        verticalArrangement = Arrangement.spacedBy(3.dp)
                    ) {
                        Icon(
                            Icons.Rounded.BrokenImage,
                            contentDescription = tr("Image unavailable"),
                            tint = GeminiTextMuted,
                            modifier = Modifier.size(20.dp)
                        )
                        Text(
                            text = "Unavailable",
                            style = MaterialTheme.typography.labelSmall.copy(fontSize = 9.sp, lineHeight = 11.sp),
                            color = GeminiTextMuted,
                            textAlign = TextAlign.Center,
                            maxLines = 2
                        )
                    }
                } else {
                    CircularProgressIndicator(
                        strokeWidth = 2.dp,
                        color = GeminiTextMuted,
                        modifier = Modifier.size(18.dp)
                    )
                }
            }
        }
    }
}

@Composable
internal fun FullScreenImageDialog(
    source: Any,
    title: String,
    onDismiss: () -> Unit
) {
    val context = LocalContext.current
    var bitmap by remember(source) { mutableStateOf<ImageBitmap?>(null) }
    var failed by remember(source) { mutableStateOf(false) }
    val fetch = LocalAttachmentFetcher.current

    LaunchedEffect(source) {
        val remote = if (source is String) catchingNonCancellation { fetch(source) }.getOrNull() else null
        bitmap = withContext(Dispatchers.IO) {
            runCatching {
                val bytes = when (source) {
                    is Uri -> context.contentResolver.openInputStream(source)?.use { it.readBytes() }
                    else -> remote
                } ?: return@runCatching null
                val options = BitmapFactory.Options().apply { inJustDecodeBounds = true }
                BitmapFactory.decodeByteArray(bytes, 0, bytes.size, options)
                options.inSampleSize = imageSampleSize(options.outWidth, options.outHeight)
                options.inJustDecodeBounds = false
                BitmapFactory.decodeByteArray(bytes, 0, bytes.size, options)?.asImageBitmap()
            }.getOrNull()
        }
        failed = bitmap == null
    }

    FullScreenLayer(Color.Black.copy(alpha = 0.94f), onDismiss) {
        Column(modifier = Modifier.fillMaxSize().padding(16.dp)) {
            Row(
                modifier = Modifier.fillMaxWidth(),
                horizontalArrangement = Arrangement.SpaceBetween,
                verticalAlignment = Alignment.CenterVertically
            ) {
                Text(
                    text = title,
                    style = MaterialTheme.typography.labelMedium,
                    fontFamily = LoroMono,
                    color = ViewerInkMuted,
                    maxLines = 1,
                    overflow = TextOverflow.Ellipsis,
                    modifier = Modifier.weight(1f)
                )
                NamedIconButton(name = tr("Close"), onClick = onDismiss) {
                    Icon(Icons.Rounded.Close, contentDescription = tr("Close"), tint = ViewerInk)
                }
            }
            Box(
                modifier = Modifier.weight(1f).fillMaxWidth(),
                contentAlignment = Alignment.Center
            ) {
                val bmp = bitmap
                if (bmp != null) {
                    ZoomableImage(bmp, title)
                } else if (failed) {
                    Text("This image cannot be shown.", color = ViewerInk)
                } else {
                    androidx.compose.material3.CircularProgressIndicator(color = GeminiBlue)
                }
            }
        }
    }
}

/** SHA-256 of a file in hex; the user compares it with the one the agent reported (ADR-20). */
internal fun fileSha256(file: java.io.File): String {
    val digest = java.security.MessageDigest.getInstance("SHA-256")
    file.inputStream().use { input ->
        val buffer = ByteArray(64 * 1024)
        while (true) {
            val read = input.read(buffer)
            if (read < 0) break
            digest.update(buffer, 0, read)
        }
    }
    return digest.digest().joinToString("") { "%02x".format(it) }
}

private fun activityOf(context: Context): android.app.Activity? {
    var current: Context? = context
    while (current is android.content.ContextWrapper) {
        if (current is android.app.Activity) return current
        current = current.baseContext
    }
    return null
}

internal fun openDownloadedFile(context: Context, file: java.io.File, forceChooser: Boolean = true) {
    // An APK installs code: never open one without the user seeing its name and fingerprint first.
    if (file.extension.equals("apk", ignoreCase = true)) {
        val activity = activityOf(context)
        if (activity == null) {
            Toast.makeText(context, tr("Open the app to install this APK."), Toast.LENGTH_LONG).show()
            return
        }
        val sha = runCatching { fileSha256(file) }.getOrDefault("?")
        android.app.AlertDialog.Builder(activity)
            .setTitle(tr("Install this app?"))
            .setMessage("${file.name}\n\nSHA-256:\n$sha\n\n" + tr("Only continue if you asked the agent for this file."))
            .setPositiveButton(tr("Continue")) { _, _ -> openFileNow(context, file, forceChooser) }
            .setNegativeButton(tr("Cancel"), null)
            .show()
        return
    }
    openFileNow(context, file, forceChooser)
}

private fun openFileNow(context: Context, file: java.io.File, forceChooser: Boolean) {
    runCatching {
        val uri = FileProvider.getUriForFile(context, "${context.packageName}.fileprovider", file)
        val ext = file.extension.lowercase()
        val textExts = setOf("kt", "kts", "java", "py", "js", "ts", "tsx", "jsx", "md", "markdown", "json", "yaml", "yml", "toml", "sh", "bash", "zsh", "xml", "html", "css", "sql", "log", "txt", "csv", "gradle", "properties", "env", "conf")
        val mime = when {
            ext == "apk" -> "application/vnd.android.package-archive"
            else -> MimeTypeMap.getSingleton().getMimeTypeFromExtension(ext)
                ?: if (ext in textExts) "text/plain" else "*/*"
        }
        val intent = Intent(Intent.ACTION_VIEW).apply {
            setDataAndType(uri, mime)
            addFlags(Intent.FLAG_GRANT_READ_URI_PERMISSION or Intent.FLAG_ACTIVITY_NEW_TASK)
        }
        val launchIntent = if (forceChooser && ext != "apk") {
            Intent.createChooser(intent, "Open ${file.name} with…").apply {
                addFlags(Intent.FLAG_ACTIVITY_NEW_TASK)
            }
        } else {
            intent
        }
        context.startActivity(launchIntent)
    }.onFailure { exc ->
        Toast.makeText(
            context,
            exc.localizedMessage ?: tr("No app can open this file"),
            Toast.LENGTH_LONG
        ).show()
    }
}

/** Round, outlined icon button used for every action under a message. */
/** A turn cut off by a server restart: show what is known; never replay it automatically. */
@Composable
internal fun InterruptedRunCard(
    run: dev.sergiomoral.loro.data.InterruptedRun,
    onContinue: () -> Unit,
    onRelay: () -> Unit,
    onDismiss: () -> Unit,
) {
    Surface(
        shape = RoundedCornerShape(18.dp),
        color = GeminiSurfaceContainer,
        border = BorderStroke(1.dp, dev.sergiomoral.loro.ui.theme.GeminiWarning.copy(alpha = 0.5f)),
        modifier = Modifier.fillMaxWidth().padding(bottom = 10.dp),
    ) {
        Column(Modifier.padding(14.dp), verticalArrangement = Arrangement.spacedBy(6.dp)) {
            Text(
                (if (run.conversationId != null) "This turn" else "A turn that was starting a new conversation") +
                    " was interrupted by a server restart." +
                    (if (run.hadEffects != 0) " It ran commands or edited files: check the state before going on." else ""),
                style = MaterialTheme.typography.bodyMedium, color = GeminiText,
            )
            Text(
                "You asked: “${run.prompt}”", style = MaterialTheme.typography.bodySmall, color = GeminiTextMuted,
                maxLines = 3, overflow = androidx.compose.ui.text.style.TextOverflow.Ellipsis,
            )
            savedNextLine(run.savedNext)?.let { line ->
                Text(line, style = MaterialTheme.typography.bodySmall, color = GeminiTextMuted)
            }
            Row(horizontalArrangement = Arrangement.spacedBy(6.dp)) {
                LoroTextButton(onClick = onContinue, style = LoroButtonStyle.Primary) { Text("Continue") }
                LoroTextButton(onClick = onRelay) { Text("With another agent") }
                LoroTextButton(onClick = onDismiss) { Text("Discard") }
            }
        }
    }
}

@Composable
internal fun MessageActionBubble(
    icon: androidx.compose.ui.graphics.vector.ImageVector,
    description: String,
    tint: Color = GeminiTextMuted,
    onClick: () -> Unit,
) {
    @OptIn(androidx.compose.material3.ExperimentalMaterial3Api::class)
    androidx.compose.material3.TooltipBox(
        positionProvider = androidx.compose.material3.TooltipDefaults.rememberPlainTooltipPositionProvider(),
        tooltip = { PlainTooltip { Text(tr(description)) } },
        state = androidx.compose.material3.rememberTooltipState(),
    ) {
        Box(
            contentAlignment = Alignment.Center,
            modifier = Modifier
                .size(32.dp)
                .clip(CircleShape)
                .clickable(onClickLabel = tr(description), role = Role.Button, onClick = onClick),
        ) {
            Icon(icon, contentDescription = tr(description), tint = tint, modifier = Modifier.size(18.dp))
        }
    }
}

/** One message waiting in the queue, wherever it is kept. */
internal data class WaitingMessage(
    val id: String, val prompt: String, val inThisChat: Boolean, val paused: Boolean, val why: String = "",
    val attachments: List<QueueAttachmentView> = emptyList(),
)

/**
 * An attachment of a waiting message: one already on the server (it has [url] and the server's [serverId]), one still on
 * this phone ([uri]), or one just added while editing (a [uri] and no [serverId]). [key] tells them apart.
 */
internal data class QueueAttachmentView(
    val key: String, val filename: String, val isImage: Boolean,
    val uri: android.net.Uri? = null, val url: String? = null, val serverId: String? = null,
)

/** UX-12: what a waiting message says about why it waits; empty for «about to go out» and unknown codes. */
internal fun queueWaitText(code: String, paused: Boolean): String = when {
    paused -> tr("Held back by you")
    code == "own_turn" -> ""  // obvious: it is queued behind the turn that is running
    code == "orchestration" -> tr("Waits for the orchestration to finish")
    code == "other_conversation" -> tr("Waits for another conversation working in this project")
    code == "maintenance" -> tr("Waits for a maintenance task to finish")
    code == "background_work" -> tr("Waits for background commands to finish")
    code == "behind" -> ""  // obvious: it is in a queue
    code == "held" -> tr("Held back until you go on")
    code == "stopped" -> tr("The queue is stopped: go on to send")
    code == "quota" -> tr("Out of quota: it goes on by itself when it renews")
    code == "restart" -> tr("Paused since the server restarted")
    else -> ""
}

/** A bare icon button of a waiting message. */
@Composable
internal fun QueueButton(
    icon: androidx.compose.ui.graphics.vector.ImageVector,
    name: String,
    tint: Color = GeminiTextMuted,
    onClick: () -> Unit,
) {
    NamedIconButton(name = tr(name), onClick = onClick, modifier = Modifier.size(36.dp)) {
        Icon(icon, contentDescription = tr(name), tint = tint, modifier = Modifier.size(17.dp))
    }
}

/** The server reports a turn late: while this app is receiving one, its conversation and engine already show as running. */
internal fun withLocalRun(state: MainUiState): List<dev.sergiomoral.loro.data.ActivityItem> {
    val reported = state.activity.any { it.engine == state.activeEngine && it.state == "running" }
    if (!state.isStreaming || state.activeEngine.isBlank() || reported) return state.activity
    return state.activity + dev.sergiomoral.loro.data.ActivityItem(state.activeConversationId, state.activeEngine, "running")
}

/** One line of the «more» menu of a message. */
internal class MessageMenuEntry(val text: String, val icon: androidx.compose.ui.graphics.vector.ImageVector, val onClick: () -> Unit)

/** The three dots at the end of a message's actions, with what did not fit. */
@Composable
internal fun MessageMoreMenu(vararg entries: MessageMenuEntry) = MessageMoreMenu(entries.toList())
