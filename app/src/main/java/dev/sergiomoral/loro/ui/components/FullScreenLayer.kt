package dev.sergiomoral.loro.ui.components

import androidx.compose.ui.unit.dp
import androidx.compose.ui.semantics.clearAndSetSemantics
import androidx.compose.ui.graphics.graphicsLayer
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.animation.core.tween
import androidx.compose.animation.core.Animatable
import androidx.activity.compose.BackHandler
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.safeDrawingPadding
import androidx.compose.material3.Surface
import androidx.compose.runtime.Composable
import androidx.compose.runtime.CompositionLocalContext
import androidx.compose.runtime.CompositionLocalProvider
import androidx.compose.runtime.DisposableEffect
import androidx.compose.runtime.currentCompositionLocalContext
import androidx.compose.runtime.getValue
import androidx.compose.runtime.key
import androidx.compose.runtime.mutableStateListOf
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.setValue
import androidx.compose.runtime.staticCompositionLocalOf
import androidx.compose.ui.Modifier
import androidx.compose.ui.graphics.Color

private class Layer {
    var onDismiss by mutableStateOf<() -> Unit>({})
    var color by mutableStateOf(Color.Black)
    var locals by mutableStateOf<CompositionLocalContext?>(null)
    var content by mutableStateOf<@Composable () -> Unit>({})
}

private val LocalLayers = staticCompositionLocalOf<MutableList<Layer>> { error("FullScreenHost is missing") }

/**
 * Where full-screen viewers are drawn: over the whole activity instead of in a `Dialog`, whose window gets no
 * insets on Android 15 and draws under the navigation bar (UI-03).
 */
@Composable
fun FullScreenHost(content: @Composable () -> Unit) {
    val layers = remember { mutableStateListOf<Layer>() }
    CompositionLocalProvider(LocalLayers provides layers) {
        Box(Modifier.fillMaxSize()) {
            // ADU-06: while a full-screen layer is up, TalkBack must not wander into the chat behind it.
            Box(Modifier.fillMaxSize().then(if (layers.isNotEmpty()) Modifier.clearAndSetSemantics {} else Modifier)) { content() }
            layers.forEach { layer ->
                key(layer) {
                    // A short rise as it opens. Compose skips it when the system has animations off.
                    val shown = remember { Animatable(0f) }
                    LaunchedEffect(Unit) { shown.animateTo(1f, tween(180)) }
                    // The surface takes every touch, so nothing underneath reacts.
                    Surface(
                        Modifier.fillMaxSize().graphicsLayer {
                            alpha = shown.value
                            translationY = (1f - shown.value) * 24.dp.toPx()
                        },
                        color = layer.color,
                    ) {
                        BackHandler { layer.onDismiss() }
                        Box(Modifier.fillMaxSize().safeDrawingPadding()) {
                            val locals = layer.locals
                            if (locals != null) CompositionLocalProvider(locals) { layer.content() }
                        }
                    }
                }
            }
        }
    }
}

/** A full-screen viewer, from wherever it is called: it lasts while the call stays in the composition. */
@Composable
fun FullScreenLayer(color: Color, onDismiss: () -> Unit, content: @Composable () -> Unit) {
    val layers = LocalLayers.current
    val layer = remember { Layer() }
    layer.onDismiss = onDismiss
    layer.color = color
    layer.locals = currentCompositionLocalContext
    layer.content = content
    DisposableEffect(layer) {
        layers.add(layer)
        onDispose { layers.remove(layer) }
    }
}
