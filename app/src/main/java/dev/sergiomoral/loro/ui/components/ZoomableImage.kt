package dev.sergiomoral.loro.ui.components

import androidx.compose.foundation.Image
import androidx.compose.foundation.gestures.detectTapGestures
import androidx.compose.foundation.gestures.detectTransformGestures
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.padding
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.rounded.FitScreen
import androidx.compose.material.icons.rounded.ZoomIn
import androidx.compose.material.icons.rounded.ZoomOut
import androidx.compose.material3.Icon
import androidx.compose.ui.Alignment
import dev.sergiomoral.loro.ui.theme.ViewerInk
import androidx.compose.ui.layout.onSizeChanged
import androidx.compose.ui.unit.IntSize
import androidx.compose.ui.unit.dp
import dev.sergiomoral.loro.ui.i18n.tr
import androidx.compose.runtime.Composable
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableFloatStateOf
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.setValue
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.clipToBounds
import androidx.compose.ui.geometry.Offset
import androidx.compose.ui.graphics.ImageBitmap
import androidx.compose.ui.graphics.graphicsLayer
import androidx.compose.ui.input.pointer.pointerInput
import androidx.compose.ui.layout.ContentScale

private const val MAX_ZOOM = 6f
private const val TAP_ZOOM = 2.5f
private const val ZOOM_STEP = 1.6f

/** How far an image zoomed by `scale` can be moved without leaving an empty border. */
internal fun clampPan(x: Float, y: Float, scale: Float, width: Int, height: Int): Pair<Float, Float> {
    val maxX = width * (scale - 1f) / 2f
    val maxY = height * (scale - 1f) / 2f
    // Adding zero turns «-0.0», which a limit of zero produces, back into zero.
    return x.coerceIn(-maxX, maxX) + 0f to y.coerceIn(-maxY, maxY) + 0f
}

/** An image fitted to the screen: pinch to zoom, drag to move, double tap to zoom in and out, or use the buttons. */
@Composable
fun ZoomableImage(bitmap: ImageBitmap, description: String, modifier: Modifier = Modifier) {
    var scale by remember(bitmap) { mutableFloatStateOf(1f) }
    var offset by remember(bitmap) { mutableStateOf(Offset.Zero) }
    var box by remember(bitmap) { mutableStateOf(IntSize.Zero) }

    // Every gesture has a button: zoom around the centre, one step at a time.
    fun zoomBy(factor: Float) {
        val next = (scale * factor).coerceIn(1f, MAX_ZOOM)
        val (x, y) = clampPan(offset.x * next / scale, offset.y * next / scale, next, box.width, box.height)
        scale = next
        offset = Offset(x, y)
    }

    Box(modifier.fillMaxSize().onSizeChanged { box = it }) {
    Image(
        bitmap = bitmap,
        contentDescription = tr(description),
        contentScale = ContentScale.Fit,
        modifier = Modifier
            .fillMaxSize()
            .clipToBounds()
            .pointerInput(bitmap) {
                detectTransformGestures { centroid, pan, zoom, _ ->
                    val next = (scale * zoom).coerceIn(1f, MAX_ZOOM)
                    // The point between the fingers stays under them while the image grows.
                    val from = centroid - Offset(size.width / 2f, size.height / 2f)
                    val moved = (offset - from) * (next / scale) + from + pan
                    val (x, y) = clampPan(moved.x, moved.y, next, size.width, size.height)
                    scale = next
                    offset = Offset(x, y)
                }
            }
            .pointerInput(bitmap) {
                detectTapGestures(onDoubleTap = { tap ->
                    if (scale > 1f) {
                        scale = 1f
                        offset = Offset.Zero
                    } else {
                        val from = tap - Offset(size.width / 2f, size.height / 2f)
                        val (x, y) = clampPan(
                            from.x * (1 - TAP_ZOOM), from.y * (1 - TAP_ZOOM), TAP_ZOOM, size.width, size.height,
                        )
                        scale = TAP_ZOOM
                        offset = Offset(x, y)
                    }
                })
            }
            .graphicsLayer {
                scaleX = scale
                scaleY = scale
                translationX = offset.x
                translationY = offset.y
            },
    )
    Row(
        modifier = Modifier.align(Alignment.BottomEnd).padding(12.dp),
        horizontalArrangement = Arrangement.spacedBy(4.dp),
    ) {
        NamedIconButton(name = tr("Zoom out"), onClick = { zoomBy(1f / ZOOM_STEP) }, enabled = scale > 1f) {
            Icon(Icons.Rounded.ZoomOut, contentDescription = tr("Zoom out"), tint = ViewerInk)
        }
        NamedIconButton(name = tr("Zoom in"), onClick = { zoomBy(ZOOM_STEP) }, enabled = scale < MAX_ZOOM) {
            Icon(Icons.Rounded.ZoomIn, contentDescription = tr("Zoom in"), tint = ViewerInk)
        }
        NamedIconButton(name = tr("Fit to screen"), onClick = { scale = 1f; offset = Offset.Zero }, enabled = scale > 1f) {
            Icon(Icons.Rounded.FitScreen, contentDescription = tr("Fit to screen"), tint = ViewerInk)
        }
    }
    }
}
