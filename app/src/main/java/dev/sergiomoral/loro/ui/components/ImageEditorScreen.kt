package dev.sergiomoral.loro.ui.components

import android.graphics.Bitmap
import androidx.compose.ui.semantics.Role
import android.graphics.BitmapFactory
import android.net.Uri
import androidx.compose.foundation.Canvas
import androidx.compose.foundation.background
import androidx.compose.foundation.clickable
import androidx.compose.foundation.gestures.detectDragGestures
import androidx.compose.foundation.gestures.detectTapGestures
import androidx.compose.foundation.horizontalScroll
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.aspectRatio
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.shape.CircleShape
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.automirrored.rounded.Redo
import androidx.compose.material.icons.automirrored.rounded.Undo
import androidx.compose.material.icons.rounded.CropSquare
import androidx.compose.material.icons.rounded.Crop
import androidx.compose.material.icons.rounded.Edit
import androidx.compose.material.icons.rounded.NorthEast
import androidx.compose.material.icons.rounded.Title
import androidx.compose.material.icons.rounded.VisibilityOff
import androidx.compose.material3.Icon
import androidx.compose.material3.IconButton
import androidx.compose.runtime.Composable
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateListOf
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.rememberCoroutineScope
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.clip
import androidx.compose.ui.geometry.Offset
import androidx.compose.ui.geometry.Size
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.graphics.drawscope.drawIntoCanvas
import androidx.compose.ui.graphics.nativeCanvas
import androidx.compose.ui.graphics.toArgb
import androidx.compose.ui.input.pointer.pointerInput
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.unit.dp
import dev.sergiomoral.loro.ui.i18n.Text
import dev.sergiomoral.loro.ui.i18n.tr
import dev.sergiomoral.loro.ui.imageSampleSize
import java.io.File
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.launch
import kotlinx.coroutines.withContext

private val COLORS = listOf(0xFFEF4444, 0xFFFACC15, 0xFF22C55E, 0xFF3B82F6, 0xFFFFFFFF, 0xFF000000).map { Color(it) }

private val MarkTool.icon
    get() = when (this) {
        MarkTool.Crop -> Icons.Rounded.Crop
        MarkTool.Pen -> Icons.Rounded.Edit
        MarkTool.Arrow -> Icons.Rounded.NorthEast
        MarkTool.Box -> Icons.Rounded.CropSquare
        MarkTool.Text -> Icons.Rounded.Title
        MarkTool.Hide -> Icons.Rounded.VisibilityOff
    }

internal fun loadBitmap(context: android.content.Context, uri: Uri): Bitmap? {
    val bytes = context.contentResolver.openInputStream(uri)?.use { it.readBytes() } ?: return null
    val options = BitmapFactory.Options().apply { inJustDecodeBounds = true }
    BitmapFactory.decodeByteArray(bytes, 0, bytes.size, options)
    options.inSampleSize = imageSampleSize(options.outWidth, options.outHeight)
    options.inJustDecodeBounds = false
    return BitmapFactory.decodeByteArray(bytes, 0, bytes.size, options)
}

/** Crop and draw on a picture of the draft; `onDone` gets the new file. */
@Composable
fun ImageEditorScreen(source: Uri, onDismiss: () -> Unit, onDone: (Uri) -> Unit) {
    val context = LocalContext.current
    val scope = rememberCoroutineScope()
    var bitmap by remember(source) { mutableStateOf<Bitmap?>(null) }
    var failed by remember(source) { mutableStateOf(false) }
    val marks = remember(source) { mutableStateListOf<Mark>() }
    var drawing by remember(source) { mutableStateOf<Mark?>(null) }
    var crop by remember(source) { mutableStateOf<Area?>(null) }
    // What was done, in order: undo walks it back and redo forward; a new action empties the redo list.
    val done = remember(source) { mutableStateListOf<EditStep>() }
    val undone = remember(source) { mutableStateListOf<EditStep>() }
    fun record(step: EditStep) { done.add(step); undone.clear() }
    var tool by remember { mutableStateOf(MarkTool.Pen) }
    var color by remember { mutableStateOf(COLORS.first()) }
    var writingAt by remember { mutableStateOf<Point?>(null) }
    var saving by remember { mutableStateOf(false) }

    LaunchedEffect(source) {
        bitmap = withContext(Dispatchers.IO) { runCatching { loadBitmap(context, source) }.getOrNull() }
        failed = bitmap == null
    }

    FullScreenLayer(Color.Black, onDismiss) {
        Column(Modifier.fillMaxSize().padding(8.dp), verticalArrangement = Arrangement.spacedBy(8.dp)) {
            val image = bitmap
            val size = image?.let { maxOf(3f, maxOf(it.width, it.height) / 300f) } ?: 3f
            Row(Modifier.fillMaxWidth(), Arrangement.SpaceBetween, Alignment.CenterVertically) {
                LoroTextButton(onClick = onDismiss) { Text("Cancel") }
                LoroTextButton(
                    style = LoroButtonStyle.Primary, enabled = image != null && !saving,
                    onClick = {
                        val picture = image ?: return@LoroTextButton
                        saving = true
                        scope.launch {
                            val file = withContext(Dispatchers.IO) {
                                val folder = File(context.cacheDir, "edited").apply { mkdirs() }
                                File(folder, "image-${System.currentTimeMillis()}.png").also { target ->
                                    target.outputStream().use {
                                        composeImage(picture, marks, crop, size).compress(Bitmap.CompressFormat.PNG, 100, it)
                                    }
                                }
                            }
                            onDone(Uri.fromFile(file))
                        }
                    },
                ) { Text("Done") }
            }
            Box(Modifier.weight(1f).fillMaxWidth(), contentAlignment = Alignment.Center) {
                if (image != null) {
                    // The canvas keeps the picture's proportions, so one factor maps screen to image pixels.
                    Canvas(
                        Modifier
                            .aspectRatio(image.width.toFloat() / image.height)
                            .pointerInput(image, tool, color) {
                                fun at(offset: Offset) = Point(
                                    offset.x * image.width / this.size.width,
                                    offset.y * image.height / this.size.height,
                                )
                                if (tool == MarkTool.Text) detectTapGestures { writingAt = at(it) }
                                else detectDragGestures(
                                    onDragStart = { drawing = Mark(tool, color.toArgb(), listOf(at(it))) },
                                    onDrag = { change, _ ->
                                        drawing = drawing?.let { it.copy(points = it.points + at(change.position)) }
                                    },
                                    onDragEnd = {
                                        drawing?.let { mark ->
                                            if (mark.tool == MarkTool.Crop) {
                                                val before = crop
                                                crop = areaOf(mark.points, image.width, image.height)
                                                if (crop != before) record(EditStep(null, before, crop))
                                            } else if (mark.points.size > 1) { marks.add(mark); record(EditStep(mark, null, null)) }
                                        }
                                        drawing = null
                                    },
                                )
                            }
                    ) {
                        val factor = this.size.width / image.width
                        drawIntoCanvas { canvas ->
                            val native = canvas.nativeCanvas
                            native.save()
                            native.scale(factor, factor)
                            native.drawBitmap(image, 0f, 0f, null)
                            drawMarks(native, marks + listOfNotNull(drawing), size)
                            native.restore()
                        }
                        val shown = drawing?.takeIf { it.tool == MarkTool.Crop }
                            ?.let { areaOf(it.points, image.width, image.height) } ?: crop
                        if (shown != null) {
                            val shade = Color.Black.copy(alpha = 0.55f)
                            val left = shown.left * factor
                            val top = shown.top * factor
                            val right = left + shown.width * factor
                            val bottom = top + shown.height * factor
                            drawRect(shade, size = Size(this.size.width, top))
                            drawRect(shade, Offset(0f, bottom), Size(this.size.width, this.size.height - bottom))
                            drawRect(shade, Offset(0f, top), Size(left, bottom - top))
                            drawRect(shade, Offset(right, top), Size(this.size.width - right, bottom - top))
                        }
                    }
                } else if (failed) {
                    Text("This image cannot be shown.", color = Color.White)
                }
            }
            Row(
                Modifier.fillMaxWidth().horizontalScroll(rememberScrollState()),
                verticalAlignment = Alignment.CenterVertically,
            ) {
                MarkTool.entries.forEach { item ->
                    NamedIconButton(name = tr(item.label), onClick = { tool = item }) {
                        Icon(item.icon, contentDescription = tr(item.label), tint = if (tool == item) COLORS[3] else Color.White)
                    }
                }
                NamedIconButton(name = tr("Undo"), onClick = {
                    done.removeLastOrNull()?.let { step ->
                        if (step.mark != null) marks.remove(step.mark) else crop = step.before
                        undone.add(step)
                    }
                }) {
                    Icon(Icons.AutoMirrored.Rounded.Undo, contentDescription = tr("Undo"), tint = if (done.isEmpty()) Color.Gray else Color.White)
                }
                NamedIconButton(name = tr("Redo"), onClick = {
                    undone.removeLastOrNull()?.let { step ->
                        if (step.mark != null) marks.add(step.mark) else crop = step.after
                        done.add(step)
                    }
                }) {
                    Icon(Icons.AutoMirrored.Rounded.Redo, contentDescription = tr("Redo"), tint = if (undone.isEmpty()) Color.Gray else Color.White)
                }
                COLORS.forEach { value ->
                    Box(
                        Modifier.padding(horizontal = 4.dp).size(if (color == value) 30.dp else 22.dp)
                            .clip(CircleShape).background(Color.Gray).padding(1.dp).clip(CircleShape)
                            .background(value).clickable(role = Role.Button) { color = value }
                    )
                }
            }
        }
    }

    writingAt?.let { point ->
        var text by remember(point) { mutableStateOf("") }
        LoroAlertDialog(
            onDismissRequest = { writingAt = null },
            title = { Text("Text") },
            text = { LoroTextField(text, { text = it }, singleLine = true, label = { Text("Text to write on the image") }) },
            dismissButton = { LoroTextButton(onClick = { writingAt = null }) { Text("Cancel") } },
            confirmButton = {
                LoroTextButton(style = LoroButtonStyle.Primary, onClick = {
                    if (text.isNotBlank()) Mark(MarkTool.Text, color.toArgb(), listOf(point), text).let { marks.add(it); record(EditStep(it, null, null)) }
                    writingAt = null
                }) { Text("Add") }
            },
        )
    }
}

/** One thing done in the editor: a mark added, or the crop changed from [before] to [after]. */
private class EditStep(val mark: Mark?, val before: Area?, val after: Area?)
