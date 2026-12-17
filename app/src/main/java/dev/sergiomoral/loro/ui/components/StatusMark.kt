package dev.sergiomoral.loro.ui.components

import androidx.compose.animation.core.RepeatMode
import androidx.compose.animation.core.animateFloat
import androidx.compose.animation.core.infiniteRepeatable
import androidx.compose.animation.core.rememberInfiniteTransition
import androidx.compose.animation.core.tween
import androidx.compose.foundation.Canvas
import androidx.compose.foundation.layout.size
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.rounded.CheckCircle
import androidx.compose.material.icons.rounded.Difference
import androidx.compose.material.icons.rounded.Error
import androidx.compose.material.icons.rounded.PanTool
import androidx.compose.material3.Icon
import androidx.compose.runtime.Composable
import androidx.compose.runtime.getValue
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.alpha
import androidx.compose.ui.geometry.CornerRadius
import androidx.compose.ui.geometry.Offset
import androidx.compose.ui.geometry.Size
import androidx.compose.ui.semantics.contentDescription
import androidx.compose.ui.semantics.semantics
import androidx.compose.ui.unit.dp
import dev.sergiomoral.loro.data.ActivityItem
import dev.sergiomoral.loro.ui.i18n.tr
import dev.sergiomoral.loro.ui.theme.GeminiBlue
import dev.sergiomoral.loro.ui.theme.GeminiError
import dev.sergiomoral.loro.ui.theme.GeminiWarning

/** From the state that needs the user most to the one that needs them least. */
private val STATES = listOf("waiting", "running", "changes", "failed", "done")

/** What an engine shows: the most pressing state among its conversations. */
fun engineState(activity: List<ActivityItem>, engine: String): String {
    val states = activity.filter { it.engine == engine }.map { it.state }.toSet()
    return STATES.firstOrNull { it in states }.orEmpty()
}

/** Working (spinning), waiting for you (blinking), changes to approve, ended with a problem, or finished. */
@Composable
fun StatusMark(state: String, modifier: Modifier = Modifier) {
    val sized = modifier.size(13.dp)
    when (state) {
        "running" -> {
            val label = tr("Working")
            SquaresLoader(sized.semantics { contentDescription = label })
        }
        "waiting" -> {
            val blink by rememberInfiniteTransition(label = "waiting").animateFloat(
                initialValue = 1f, targetValue = 0.3f,
                animationSpec = infiniteRepeatable(tween(700), RepeatMode.Reverse), label = "waiting",
            )
            Icon(Icons.Rounded.PanTool, tr("Waiting for you"), sized.alpha(blink), tint = GeminiWarning)
        }
        "changes" -> Icon(Icons.Rounded.Difference, tr("Changes waiting for your approval"), sized, tint = GeminiWarning)
        "failed" -> Icon(Icons.Rounded.Error, tr("Ended with a problem"), sized, tint = GeminiError)
        "done" -> Icon(Icons.Rounded.CheckCircle, tr("Finished"), sized, tint = GeminiBlue)
    }
}

/** Four little squares that light up in turn: the "working" mark, in place of a spinning circle. */
@Composable
fun SquaresLoader(modifier: Modifier = Modifier, color: androidx.compose.ui.graphics.Color = GeminiBlue) {
    val phase by rememberInfiniteTransition(label = "squares").animateFloat(
        initialValue = 0f, targetValue = 4f,
        animationSpec = infiniteRepeatable(tween(1200, easing = androidx.compose.animation.core.LinearEasing)), label = "squares",
    )
    Canvas(modifier) {
        val gap = size.minDimension * 0.12f
        val side = (size.minDimension - gap) / 2f
        // Clockwise order: top left, top right, bottom right, bottom left.
        val cells = listOf(Offset(0f, 0f), Offset(side + gap, 0f), Offset(side + gap, side + gap), Offset(0f, side + gap))
        cells.forEachIndexed { index, origin ->
            val on = (phase.toInt() % 4) == index
            drawRoundRect(color, origin, Size(side, side), CornerRadius(side * 0.18f), alpha = if (on) 1f else 0.25f)
        }
    }
}
