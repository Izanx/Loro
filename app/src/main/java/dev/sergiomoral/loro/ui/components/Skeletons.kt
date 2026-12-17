package dev.sergiomoral.loro.ui.components

import androidx.compose.animation.core.RepeatMode
import androidx.compose.animation.core.animateFloat
import androidx.compose.animation.core.infiniteRepeatable
import androidx.compose.animation.core.rememberInfiniteTransition
import androidx.compose.animation.core.tween
import androidx.compose.foundation.background
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.runtime.Composable
import androidx.compose.runtime.getValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.alpha
import androidx.compose.ui.semantics.contentDescription
import androidx.compose.ui.semantics.semantics
import androidx.compose.ui.unit.dp
import dev.sergiomoral.loro.ui.i18n.tr
import dev.sergiomoral.loro.ui.theme.GeminiSurfaceHigh

/** One grey bar that pulses while content loads. */
@Composable
private fun SkeletonBar(widthFraction: Float, heightDp: Int, modifier: Modifier = Modifier, alphaValue: Float) {
    Column(modifier.fillMaxWidth(), horizontalAlignment = Alignment.Start) {
        Column(
            Modifier
                .fillMaxWidth(widthFraction)
                .height(heightDp.dp)
                .alpha(alphaValue)
                .background(GeminiSurfaceHigh, RoundedCornerShape((heightDp / 2).coerceAtMost(16).dp))
        ) {}
    }
}

/** The rows of a list of the drawer (conversations, projects) while it loads, so «no conversations» is not shown by mistake. */
@Composable
fun ListSkeleton(rows: Int, modifier: Modifier = Modifier) {
    val pulse by rememberInfiniteTransition(label = "list_skeleton").animateFloat(
        initialValue = 0.55f,
        targetValue = 1f,
        animationSpec = infiniteRepeatable(tween(700), RepeatMode.Reverse),
        label = "list_skeleton_alpha",
    )
    val description = tr("Loading conversations…")
    Column(
        modifier.fillMaxWidth().padding(horizontal = 12.dp, vertical = 6.dp).semantics { contentDescription = description },
        verticalArrangement = Arrangement.spacedBy(10.dp),
    ) {
        val widths = listOf(0.7f, 0.55f, 0.8f, 0.6f, 0.45f)
        repeat(rows) { SkeletonBar(widths[it % widths.size], 28, alphaValue = pulse) }
    }
}

/** What the chat shows while a conversation loads: the shape of a few messages, so nothing jumps when they arrive. */
@Composable
fun ChatSkeleton(modifier: Modifier = Modifier) {
    val pulse by rememberInfiniteTransition(label = "skeleton").animateFloat(
        initialValue = 0.55f,
        targetValue = 1f,
        animationSpec = infiniteRepeatable(tween(700), RepeatMode.Reverse),
        label = "skeleton_alpha",
    )
    val description = tr("Loading the conversation…")
    Column(
        modifier
            .fillMaxSize()
            .padding(horizontal = 16.dp, vertical = 20.dp)
            .semantics { contentDescription = tr(description) },
        verticalArrangement = Arrangement.spacedBy(22.dp),
    ) {
        Column(Modifier.fillMaxWidth(), horizontalAlignment = Alignment.End) {
            Column(Modifier.fillMaxWidth(0.45f).height(40.dp).alpha(pulse).background(GeminiSurfaceHigh, RoundedCornerShape(20.dp))) {}
        }
        Column(verticalArrangement = Arrangement.spacedBy(8.dp)) {
            SkeletonBar(0.92f, 12, alphaValue = pulse)
            SkeletonBar(0.84f, 12, alphaValue = pulse)
            SkeletonBar(0.55f, 12, alphaValue = pulse)
        }
        Column(Modifier.fillMaxWidth(), horizontalAlignment = Alignment.End) {
            Column(Modifier.fillMaxWidth(0.35f).height(40.dp).alpha(pulse).background(GeminiSurfaceHigh, RoundedCornerShape(20.dp))) {}
        }
        Column(verticalArrangement = Arrangement.spacedBy(8.dp)) {
            SkeletonBar(0.78f, 12, alphaValue = pulse)
            SkeletonBar(0.9f, 12, alphaValue = pulse)
        }
    }
}
