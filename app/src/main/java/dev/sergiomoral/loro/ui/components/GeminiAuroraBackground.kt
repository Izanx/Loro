package dev.sergiomoral.loro.ui.components

import androidx.compose.animation.core.LinearEasing
import androidx.compose.animation.core.RepeatMode
import androidx.compose.animation.core.animateFloat
import androidx.compose.animation.core.animateFloatAsState
import androidx.compose.animation.core.infiniteRepeatable
import androidx.compose.animation.core.rememberInfiniteTransition
import androidx.compose.animation.core.tween
import androidx.compose.foundation.Canvas
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.runtime.Composable
import androidx.compose.runtime.getValue
import androidx.compose.ui.Modifier
import androidx.compose.ui.geometry.Offset
import androidx.compose.ui.graphics.Brush
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.graphics.Path
import androidx.compose.ui.graphics.drawscope.Fill
import dev.sergiomoral.loro.ui.theme.GeminiBlue
import dev.sergiomoral.loro.ui.theme.GeminiTeal
import dev.sergiomoral.loro.ui.theme.GeminiViolet
import kotlin.math.PI
import kotlin.math.cos
import kotlin.math.sin

/**
 * Soft, fluid Gemini-inspired aurora & color wave background.
 * Drifts smoothly with sinusoidal radial glows and subtle bottom-to-top ribbon waves.
 */
@Composable
fun GeminiAuroraBackground(
    modifier: Modifier = Modifier,
    intensity: Float = 1.0f,
    audioEnergy: Float = 0f
) {
    val infinite = rememberInfiniteTransition(label = "gemini_aurora")

    val phase1 by infinite.animateFloat(
        initialValue = 0f,
        targetValue = (2f * PI).toFloat(),
        animationSpec = infiniteRepeatable(
            animation = tween(durationMillis = 14000, easing = LinearEasing),
            repeatMode = RepeatMode.Restart
        ),
        label = "phase1"
    )
    val phase2 by infinite.animateFloat(
        initialValue = 0f,
        targetValue = (2f * PI).toFloat(),
        animationSpec = infiniteRepeatable(
            animation = tween(durationMillis = 19000, easing = LinearEasing),
            repeatMode = RepeatMode.Restart
        ),
        label = "phase2"
    )
    val phase3 by infinite.animateFloat(
        initialValue = 0f,
        targetValue = (2f * PI).toFloat(),
        animationSpec = infiniteRepeatable(
            animation = tween(durationMillis = 11000, easing = LinearEasing),
            repeatMode = RepeatMode.Restart
        ),
        label = "phase3"
    )

    val smoothEnergy by animateFloatAsState(
        targetValue = audioEnergy.coerceIn(0f, 1f),
        animationSpec = tween(160),
        label = "audio_energy"
    )

    val blueColor = GeminiBlue
    val violetColor = GeminiViolet
    val tealColor = GeminiTeal

    Canvas(modifier = modifier.fillMaxSize()) {
        val w = size.width
        val h = size.height
        val boost = intensity + smoothEnergy * 0.45f

        // 1. Top-left drifting Blue aurora orb
        val c1 = Offset(
            x = w * (0.24f + 0.14f * cos(phase1)),
            y = h * (0.22f + 0.08f * sin(phase2))
        )
        drawCircle(
            brush = Brush.radialGradient(
                colors = listOf(
                    blueColor.copy(alpha = (0.14f * boost).coerceAtMost(0.35f)),
                    blueColor.copy(alpha = 0.04f * boost),
                    Color.Transparent
                ),
                center = c1,
                radius = w * 0.85f
            ),
            radius = w * 0.85f,
            center = c1
        )

        // 2. Center-right drifting Violet aurora orb
        val c2 = Offset(
            x = w * (0.76f + 0.12f * sin(phase2)),
            y = h * (0.42f + 0.10f * cos(phase1))
        )
        drawCircle(
            brush = Brush.radialGradient(
                colors = listOf(
                    violetColor.copy(alpha = (0.12f * boost).coerceAtMost(0.32f)),
                    violetColor.copy(alpha = 0.03f * boost),
                    Color.Transparent
                ),
                center = c2,
                radius = w * 0.80f
            ),
            radius = w * 0.80f,
            center = c2
        )

        // 3. Bottom Teal-Blue ambient wave glow
        val c3 = Offset(
            x = w * (0.48f + 0.18f * cos(phase3)),
            y = h * (0.82f + 0.06f * sin(phase1))
        )
        drawCircle(
            brush = Brush.radialGradient(
                colors = listOf(
                    tealColor.copy(alpha = (0.11f * boost).coerceAtMost(0.30f)),
                    blueColor.copy(alpha = 0.03f * boost),
                    Color.Transparent
                ),
                center = c3,
                radius = w * 0.90f
            ),
            radius = w * 0.90f,
            center = c3
        )

        // 4. Subtle flowing sine ribbon near the bottom
        val waveBaseY = h * 0.78f
        val waveAmp = h * (0.032f + smoothEnergy * 0.025f)
        val wavePath = Path().apply {
            moveTo(0f, h)
            lineTo(0f, waveBaseY)
            val steps = 28
            for (i in 0..steps) {
                val frac = i.toFloat() / steps
                val x = w * frac
                val y = waveBaseY +
                    sin(frac * 2f * PI.toFloat() + phase1) * waveAmp +
                    cos(frac * 3f * PI.toFloat() - phase3) * (waveAmp * 0.45f)
                lineTo(x, y)
            }
            lineTo(w, h)
            close()
        }
        drawPath(
            path = wavePath,
            brush = Brush.verticalGradient(
                colors = listOf(
                    blueColor.copy(alpha = (0.055f * boost).coerceAtMost(0.16f)),
                    violetColor.copy(alpha = (0.035f * boost).coerceAtMost(0.12f)),
                    Color.Transparent
                ),
                startY = waveBaseY - waveAmp,
                endY = h
            ),
            style = Fill
        )
    }
}
