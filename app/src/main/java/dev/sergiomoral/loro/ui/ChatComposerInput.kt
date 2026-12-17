package dev.sergiomoral.loro.ui

import androidx.compose.animation.AnimatedVisibility
import dev.sergiomoral.loro.ui.i18n.tr
import androidx.compose.ui.semantics.semantics
import androidx.compose.ui.semantics.contentDescription
import androidx.compose.ui.semantics.Role
import androidx.compose.animation.core.LinearEasing
import androidx.compose.animation.core.RepeatMode
import androidx.compose.animation.core.animateFloat
import androidx.compose.animation.core.animateFloatAsState
import androidx.compose.animation.core.infiniteRepeatable
import androidx.compose.animation.core.rememberInfiniteTransition
import androidx.compose.animation.core.tween
import androidx.compose.animation.expandHorizontally
import androidx.compose.animation.fadeIn
import androidx.compose.animation.fadeOut
import androidx.compose.animation.scaleIn
import androidx.compose.animation.scaleOut
import androidx.compose.animation.shrinkHorizontally
import androidx.compose.foundation.Canvas
import androidx.compose.foundation.clickable
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.shape.CircleShape
import androidx.compose.foundation.text.BasicTextField
import androidx.compose.material3.MaterialTheme
import androidx.compose.runtime.Composable
import androidx.compose.runtime.State
import androidx.compose.runtime.getValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.clip
import androidx.compose.ui.focus.FocusRequester
import androidx.compose.ui.focus.focusRequester
import androidx.compose.ui.graphics.Brush
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.graphics.Path
import androidx.compose.ui.graphics.SolidColor
import androidx.compose.ui.text.style.TextAlign
import androidx.compose.ui.text.style.TextOverflow
import androidx.compose.ui.unit.dp
import dev.sergiomoral.loro.ui.i18n.Text
import dev.sergiomoral.loro.ui.theme.GeminiBlue
import dev.sergiomoral.loro.ui.theme.GeminiTeal
import dev.sergiomoral.loro.ui.theme.GeminiText
import dev.sergiomoral.loro.ui.theme.GeminiTextMuted
import dev.sergiomoral.loro.ui.theme.GeminiViolet
import dev.sergiomoral.loro.ui.theme.LoroMono
import kotlin.math.sin

@Composable
internal fun ChatComposerInput(
    inputText: String,
    dictationLook: Boolean,
    transcribing: Boolean,
    composerFocus: FocusRequester,
    onInputTextChange: (String) -> Unit,
    onSearchMention: (String) -> Unit,
    onClearMention: () -> Unit,
) {
    if (dictationLook) {
        Column(
            modifier = Modifier
                .fillMaxWidth()
                .padding(vertical = 4.dp),
            horizontalAlignment = Alignment.CenterHorizontally,
            verticalArrangement = Arrangement.spacedBy(4.dp)
        ) {
            // After the tap the Mac still takes a moment to write it down: say so.
            Text(
                text = if (transcribing) "Transcribing…" else "Listening…",
                style = MaterialTheme.typography.titleMedium,
                color = GeminiText,
                textAlign = TextAlign.Center
            )
            if (inputText.isNotEmpty()) {
                Text(
                    text = inputText,
                    style = MaterialTheme.typography.bodySmall,
                    color = GeminiTextMuted,
                    textAlign = TextAlign.Center,
                    maxLines = 2,
                    overflow = TextOverflow.Ellipsis
                )
            }
        }
    } else {
        val slashMenuOpen = inputText.startsWith("/") && !inputText.contains(" ") && !inputText.contains("\n")
        val showSlashTrigger = inputText.isEmpty() || slashMenuOpen
        Row(
            modifier = Modifier.fillMaxWidth(),
            verticalAlignment = Alignment.CenterVertically,
        ) {
            AnimatedVisibility(
                visible = showSlashTrigger,
                enter = fadeIn(tween(180)) + expandHorizontally(tween(220)) + scaleIn(tween(180), initialScale = 0.75f),
                exit = fadeOut(tween(150)) + shrinkHorizontally(tween(200)) + scaleOut(tween(150), targetScale = 0.75f),
            ) {
                Box(
                    contentAlignment = Alignment.Center,
                    modifier = Modifier
                        .padding(end = 6.dp)
                        .size(32.dp)
                        .clip(CircleShape)
                        .clickable(role = Role.Button) {
                            val next = if (slashMenuOpen) "" else "/"
                            onInputTextChange(next)
                        }
                ) {
                    Text(
                        text = "/",
                        fontFamily = LoroMono,
                        style = MaterialTheme.typography.titleMedium,
                        color = if (slashMenuOpen) GeminiBlue else GeminiTextMuted
                    )
                }
            }
            Box(modifier = Modifier.weight(1f)) {
                if (inputText.isEmpty()) {
                    Text(
                        text = "Ask Loro…",
                        style = MaterialTheme.typography.bodyLarge,
                        color = GeminiTextMuted
                    )
                }
                BasicTextField(
                    value = inputText,
                    onValueChange = { txt ->
                        onInputTextChange(txt)
                        val atMatch = Regex("(?:^|\\s)@([^\\s@]*)$").find(txt)
                        if (atMatch != null) {
                            onSearchMention(atMatch.groupValues[1])
                        } else {
                            onClearMention()
                        }
                    },
                    textStyle = MaterialTheme.typography.bodyLarge.copy(color = GeminiText),
                    cursorBrush = SolidColor(GeminiBlue),
                    maxLines = 5,
                    modifier = Modifier.fillMaxWidth().focusRequester(composerFocus).semantics { contentDescription = tr("Ask Loro…") }  // ADU-06: the hint is a separate Text
                )
            }
        }
    }
}

@Composable
internal fun ChatDictationWave(rmsDb: State<Float>, transcribing: Boolean, modifier: Modifier) {
    val waveTransition = rememberInfiniteTransition(label = "dictation_bg")
    val phase by waveTransition.animateFloat(
        initialValue = 0f,
        targetValue = (2.0 * Math.PI).toFloat(),
        animationSpec = infiniteRepeatable(
            animation = tween(durationMillis = 3200, easing = LinearEasing),
            repeatMode = RepeatMode.Restart
        ),
        label = "wave_phase"
    )
    val energy by animateFloatAsState(
        targetValue = (rmsDb.value / 10f).coerceIn(0.12f, 1f),
        animationSpec = tween(durationMillis = 120),
        label = "wave_energy"
    )
    val dim = if (transcribing) 0.5f else 0f
    val cBlue = darker(GeminiBlue, dim)
    val cViolet = darker(GeminiViolet, dim)
    val cTeal = darker(GeminiTeal, dim)
    Canvas(modifier = modifier) {
        val w = size.width
        val h = size.height
        fun drawWave(ampFactor: Float, freq: Float, phaseShift: Float, baseRatio: Float, colors: List<Color>, alpha: Float) {
            val p = Path()
            val amp = h * ampFactor * (0.45f + 0.55f * energy)
            val baseY = h * baseRatio
            p.moveTo(0f, h)
            var x = 0f
            val step = (w / 40f).coerceAtLeast(8f)
            while (x <= w + step) {
                val y = baseY + sin((x / w) * freq * Math.PI + phase + phaseShift).toFloat() * amp
                p.lineTo(x, y)
                x += step
            }
            p.lineTo(w, h)
            p.close()
            drawPath(
                p,
                brush = Brush.horizontalGradient(colors.map { it.copy(alpha = alpha) })
            )
        }
        drawWave(0.16f, 2.2f, 0f, 0.56f, listOf(cBlue, cViolet, cTeal), 0.16f + 0.12f * energy)
        drawWave(0.14f, 2.8f, 2.1f, 0.66f, listOf(cViolet, cTeal, cBlue), 0.14f + 0.10f * energy)
        drawWave(0.11f, 3.4f, 4.2f, 0.76f, listOf(cTeal, cBlue, cViolet), 0.12f + 0.08f * energy)
    }
}
