package dev.sergiomoral.loro.ui.components

import androidx.compose.animation.core.Animatable
import androidx.compose.foundation.gestures.detectHorizontalDragGestures
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableIntStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.rememberCoroutineScope
import androidx.compose.runtime.setValue
import androidx.compose.ui.Modifier
import androidx.compose.ui.composed
import androidx.compose.ui.draw.alpha
import androidx.compose.ui.graphics.graphicsLayer
import androidx.compose.ui.input.pointer.pointerInput
import androidx.compose.ui.layout.onSizeChanged
import kotlinx.coroutines.launch
import kotlin.math.abs

/** A notice the user can drag sideways to send it away: past a third of its width it leaves, else it springs back. */
fun Modifier.swipeAway(onDismiss: () -> Unit): Modifier = composed {
    val offset = remember { Animatable(0f) }
    val scope = rememberCoroutineScope()
    var width by remember { mutableIntStateOf(1) }
    this
        .onSizeChanged { width = it.width.coerceAtLeast(1) }
        .pointerInput(Unit) {
            detectHorizontalDragGestures(
                onDragEnd = {
                    scope.launch {
                        if (abs(offset.value) > width / 3f) {
                            offset.animateTo(if (offset.value > 0) width.toFloat() else -width.toFloat())
                            onDismiss()
                        } else {
                            offset.animateTo(0f)
                        }
                    }
                },
                onDragCancel = { scope.launch { offset.animateTo(0f) } },
            ) { change, dx ->
                change.consume()
                scope.launch { offset.snapTo(offset.value + dx) }
            }
        }
        .graphicsLayer { translationX = offset.value }
        .alpha(1f - (abs(offset.value) / width).coerceIn(0f, 1f) * 0.8f)
}
