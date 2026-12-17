package dev.sergiomoral.loro.ui.components

import dev.sergiomoral.loro.ui.i18n.tr
import androidx.compose.animation.core.LinearEasing
import androidx.compose.animation.core.animateFloat
import androidx.compose.animation.core.infiniteRepeatable
import androidx.compose.animation.core.rememberInfiniteTransition
import androidx.compose.animation.core.tween
import androidx.compose.foundation.Canvas
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.statusBarsPadding
import androidx.compose.runtime.Composable
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.setValue
import androidx.compose.ui.Modifier
import androidx.compose.ui.geometry.CornerRadius
import androidx.compose.ui.geometry.Offset
import androidx.compose.ui.geometry.Size
import androidx.compose.ui.graphics.Brush
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.semantics.contentDescription
import androidx.compose.ui.semantics.semantics
import androidx.compose.ui.unit.dp
import dev.sergiomoral.loro.ui.theme.GeminiBlue
import dev.sergiomoral.loro.ui.theme.GeminiViolet
import kotlinx.coroutines.delay

/** Waits shorter than this are not worth an animation (it would only flicker). */
private const val SHOW_AFTER_MS = 250L

/** The app's loading animation: a thin moving bar under the status bar while something is loading. */
@Composable
fun LoroLoadingBar(loading: Boolean, modifier: Modifier = Modifier) {
    var visible by remember { mutableStateOf(false) }
    LaunchedEffect(loading) {
        if (loading) delay(SHOW_AFTER_MS)
        visible = loading
    }
    if (!visible) return
    val transition = rememberInfiniteTransition(label = "loro_loading")
    val progress by transition.animateFloat(
        initialValue = 0f, targetValue = 1f,
        animationSpec = infiniteRepeatable(tween(1100, easing = LinearEasing)), label = "loro_loading_slide",
    )
    val blue = GeminiBlue
    val violet = GeminiViolet
    Canvas(modifier.statusBarsPadding().fillMaxWidth().height(3.dp).semantics { contentDescription = tr("Loading") }) {
        val width = size.width * 0.35f
        val start = -width + progress * (size.width + width)
        drawRoundRect(
            brush = Brush.horizontalGradient(listOf(Color.Transparent, blue, violet, Color.Transparent), start, start + width),
            topLeft = Offset(start, 0f), size = Size(width, size.height), cornerRadius = CornerRadius(size.height),
        )
    }
}
