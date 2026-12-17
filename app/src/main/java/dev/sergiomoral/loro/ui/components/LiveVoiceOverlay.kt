package dev.sergiomoral.loro.ui.components

import dev.sergiomoral.loro.ui.i18n.tr
import androidx.compose.ui.draw.clip
import dev.sergiomoral.loro.ui.theme.LoroBrandIcon
import dev.sergiomoral.loro.ui.theme.LoroMono
import androidx.compose.animation.core.FastOutSlowInEasing
import androidx.compose.animation.core.LinearEasing
import androidx.compose.animation.core.RepeatMode
import androidx.compose.animation.core.animateFloat
import androidx.compose.animation.core.animateFloatAsState
import androidx.compose.animation.core.infiniteRepeatable
import androidx.compose.animation.core.keyframes
import androidx.compose.animation.core.rememberInfiniteTransition
import androidx.compose.animation.core.tween
import androidx.compose.foundation.BorderStroke
import androidx.compose.foundation.Canvas
import androidx.compose.foundation.background
import androidx.compose.foundation.border
import androidx.compose.foundation.clickable
import androidx.compose.ui.semantics.Role
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.heightIn
import androidx.compose.foundation.layout.navigationBarsPadding
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.layout.statusBarsPadding
import androidx.compose.foundation.layout.width
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.shape.CircleShape
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.foundation.verticalScroll
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.automirrored.rounded.VolumeOff
import androidx.compose.material.icons.automirrored.rounded.VolumeUp
import androidx.compose.material.icons.automirrored.rounded.OpenInNew
import androidx.compose.material.icons.rounded.AutoAwesome
import androidx.compose.material.icons.rounded.CameraAlt
import androidx.compose.material.icons.rounded.Close
import androidx.compose.material.icons.rounded.Description
import androidx.compose.material.icons.rounded.Download
import dev.sergiomoral.loro.data.DownloadableFile
import androidx.compose.material.icons.rounded.Mic
import androidx.compose.material.icons.rounded.Pause
import androidx.compose.material.icons.rounded.Add
import androidx.compose.material.icons.rounded.Remove
import dev.sergiomoral.loro.ui.ParrotState
import androidx.compose.material3.FilledIconButton
import androidx.compose.material3.HorizontalDivider
import androidx.compose.material3.Icon
import androidx.compose.material3.IconButtonDefaults
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.Surface
import dev.sergiomoral.loro.ui.i18n.Text
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.Composable
import androidx.compose.runtime.DisposableEffect
import androidx.compose.runtime.getValue
import androidx.compose.runtime.setValue
import androidx.compose.ui.platform.LocalView
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.scale
import androidx.compose.ui.geometry.Offset
import androidx.compose.ui.graphics.Brush
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.graphics.Path
import androidx.compose.ui.graphics.StrokeCap
import androidx.compose.ui.graphics.StrokeJoin
import androidx.compose.ui.graphics.drawscope.Stroke
import androidx.compose.ui.graphics.graphicsLayer
import androidx.compose.ui.text.font.FontFamily
import dev.sergiomoral.loro.ui.theme.LiveOrbIdleColors
import dev.sergiomoral.loro.ui.theme.LoroNameFont
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.text.withStyle
import androidx.compose.ui.text.buildAnnotatedString
import androidx.compose.ui.text.SpanStyle
import androidx.compose.ui.text.style.TextOverflow
import androidx.compose.ui.unit.dp
import dev.sergiomoral.loro.ui.theme.GeminiBg
import dev.sergiomoral.loro.ui.theme.GeminiBlue
import dev.sergiomoral.loro.ui.theme.GeminiError
import dev.sergiomoral.loro.ui.theme.GeminiErrorContainer
import dev.sergiomoral.loro.ui.theme.GeminiOnErrorContainer
import dev.sergiomoral.loro.ui.theme.GeminiOnPrimary
import dev.sergiomoral.loro.ui.theme.GeminiOutlineVariant
import dev.sergiomoral.loro.ui.theme.GeminiSuccess
import dev.sergiomoral.loro.ui.theme.GeminiSurfaceContainer
import dev.sergiomoral.loro.ui.theme.GeminiSurfaceLow
import dev.sergiomoral.loro.ui.theme.GeminiTeal
import dev.sergiomoral.loro.ui.theme.GeminiText
import dev.sergiomoral.loro.ui.theme.GeminiTextMuted
import dev.sergiomoral.loro.ui.theme.GeminiViolet
import kotlin.math.sin

enum class LivePhase {
    IDLE, LISTENING, TRANSCRIBING, THINKING, SPEAKING
}

@Composable
fun LiveVoiceOverlay(
    phase: LivePhase,
    rmsDb: Float,
    activeModelLabel: String,
    liveTranscript: String,
    liveResponseSnippet: String,
    attachments: List<DownloadableFile> = emptyList(),
    handsFree: Boolean,
    keepScreenOn: Boolean = true,
    isConnected: Boolean = true,
    sendSeconds: Int = 0,
    pauseSeconds: Float = 4f,
    onPauseChange: (Float) -> Unit = {},
    sendTone: Boolean = true,
    onSendToneChange: (Boolean) -> Unit = {},
    onCancelSend: () -> Unit = {},
    onEditSend: () -> Unit = {},
    onToggleMic: () -> Unit,
    onStopAll: () -> Unit,
    onTakePhoto: () -> Unit = {},
    onOpenFile: (DownloadableFile) -> Unit = {},
    onDownloadFile: (DownloadableFile) -> Unit = {},
    onClose: () -> Unit
) {
    val view = LocalView.current
    DisposableEffect(view, keepScreenOn) {
        val prev = view.keepScreenOn
        view.keepScreenOn = keepScreenOn
        onDispose { view.keepScreenOn = prev }
    }
    val infinite = rememberInfiniteTransition(label = "live_orb_anim")
    val pulse by infinite.animateFloat(
        initialValue = 0.94f,
        targetValue = 1.07f,
        animationSpec = infiniteRepeatable(
            animation = tween(1200, easing = FastOutSlowInEasing),
            repeatMode = RepeatMode.Reverse
        ),
        label = "pulse"
    )

    val energy = when (phase) {
        LivePhase.LISTENING -> (rmsDb / 10f).coerceIn(0.15f, 1f)
        LivePhase.SPEAKING -> 0.7f
        LivePhase.THINKING, LivePhase.TRANSCRIBING -> 0.45f
        LivePhase.IDLE -> 0.05f
    }

    val rmsScale by animateFloatAsState(
        targetValue = 1f + energy * 0.16f,
        animationSpec = tween(120),
        label = "rms_scale"
    )

    val orbColors = when (phase) {
        LivePhase.LISTENING -> listOf(GeminiTeal, GeminiBlue, GeminiViolet)
        LivePhase.THINKING, LivePhase.TRANSCRIBING -> listOf(GeminiViolet, GeminiBlue, GeminiTeal)
        LivePhase.SPEAKING -> listOf(GeminiBlue, GeminiTeal, GeminiViolet)
        LivePhase.IDLE -> LiveOrbIdleColors
    }

    val phaseTitle = when (phase) {
        LivePhase.LISTENING -> "Listening…"
        LivePhase.TRANSCRIBING -> "Transcribing…"
        LivePhase.THINKING -> "Thinking…"
        LivePhase.SPEAKING -> "Speaking…"
        LivePhase.IDLE -> "Paused"
    }

    val phaseSub = when {
        phase == LivePhase.IDLE -> "Tap the microphone to continue"
        phase == LivePhase.SPEAKING || phase == LivePhase.THINKING || phase == LivePhase.TRANSCRIBING -> "Speak or tap the orb to interrupt"
        handsFree -> "Continuous hands-free on"
        else -> "Manual mode"
    }

    Surface(
        color = GeminiBg,
        modifier = Modifier.fillMaxSize()
    ) {
        Box(modifier = Modifier.fillMaxSize()) {
            GeminiAuroraBackground(
                intensity = 1.6f,
                audioEnergy = energy
            )

            Column(
                modifier = Modifier
                    .fillMaxSize()
                    .statusBarsPadding()
                    .navigationBarsPadding()
                    .padding(horizontal = 16.dp, vertical = 18.dp),
                horizontalAlignment = Alignment.CenterHorizontally,
                verticalArrangement = Arrangement.SpaceBetween
            ) {
                // Top Live Status Header
                Row(
                    modifier = Modifier.fillMaxWidth(),
                    horizontalArrangement = Arrangement.SpaceBetween,
                    verticalAlignment = Alignment.CenterVertically
                ) {
                    val statusColor = if (isConnected) GeminiSuccess else GeminiError
                    Surface(
                        shape = CircleShape,
                        color = GeminiSurfaceLow.copy(alpha = 0.85f),
                        border = BorderStroke(1.dp, statusColor.copy(alpha = 0.5f))
                    ) {
                        Row(
                            modifier = Modifier.padding(horizontal = 12.dp, vertical = 6.dp),
                            verticalAlignment = Alignment.CenterVertically,
                            horizontalArrangement = Arrangement.spacedBy(8.dp)
                        ) {
                            Box(
                                modifier = Modifier
                                    .size(8.dp)
                                    .background(statusColor, CircleShape)
                            )
                            Text(
                                // Only the product name goes in Geologica SemiBold (C-72b).
                                text = buildAnnotatedString {
                                    withStyle(SpanStyle(fontFamily = LoroNameFont, fontWeight = FontWeight.SemiBold)) { append("Loro") }
                                    append(" Live")
                                },
                                style = MaterialTheme.typography.labelMedium,
                                color = GeminiText
                            )
                        }
                    }

                    Surface(
                        shape = CircleShape,
                        color = GeminiSurfaceLow.copy(alpha = 0.85f),
                        border = BorderStroke(1.dp, GeminiOutlineVariant)
                    ) {
                        Text(
                            text = activeModelLabel,
                            style = MaterialTheme.typography.labelSmall,
                            fontFamily = LoroMono,
                            color = GeminiTextMuted,
                            maxLines = 1,
                            overflow = TextOverflow.Ellipsis,
                            modifier = Modifier.padding(horizontal = 12.dp, vertical = 6.dp)
                        )
                    }
                }

                // Center Glowing Orb + Waveform + State + Caption Card
                Column(
                    horizontalAlignment = Alignment.CenterHorizontally,
                    verticalArrangement = Arrangement.spacedBy(12.dp),
                    modifier = Modifier.fillMaxWidth().weight(1f).padding(top = 14.dp)
                ) {
                    Box(
                        contentAlignment = Alignment.Center,
                        modifier = Modifier
                            .size(192.dp)
                            .clickable(role = Role.Button) { onToggleMic() }
                    ) {
                        // Outer soft halo
                        Box(
                            modifier = Modifier
                                .size(192.dp)
                                .scale(pulse * rmsScale)
                                .background(
                                    brush = Brush.radialGradient(
                                        colors = listOf(
                                            GeminiBlue.copy(alpha = 0.28f),
                                            GeminiViolet.copy(alpha = 0.14f),
                                            Color.Transparent
                                        )
                                    ),
                                    shape = CircleShape
                                )
                        )
                        // Mid concentric ring
                        Box(
                            modifier = Modifier
                                .size(182.dp)
                                .scale(pulse)
                                .border(1.dp, GeminiBlue.copy(alpha = 0.35f), CircleShape)
                        )
                        // Core disc: dark so the colour parrot reads well; its ring takes the colours of the phase.
                        Box(
                            contentAlignment = Alignment.Center,
                            modifier = Modifier
                                .size(144.dp)
                                .scale(if (phase == LivePhase.IDLE) 1f else rmsScale)
                                .background(GeminiSurfaceLow.copy(alpha = 0.92f), CircleShape)
                                .border(BorderStroke(2.dp, Brush.linearGradient(orbColors)), CircleShape)
                        ) {
                            ColorParrot(
                                state = when (phase) {
                                    LivePhase.LISTENING -> ParrotState.LISTENING
                                    LivePhase.THINKING, LivePhase.TRANSCRIBING -> ParrotState.THINKING
                                    LivePhase.SPEAKING -> ParrotState.TALKING
                                    LivePhase.IDLE -> ParrotState.IDLE
                                },
                                animated = true,
                                modifier = Modifier.size(84.dp),
                            )
                        }
                    }

                    Column(horizontalAlignment = Alignment.CenterHorizontally, verticalArrangement = Arrangement.spacedBy(4.dp)) {
                        Text(
                            text = phaseTitle,
                            style = MaterialTheme.typography.headlineMedium,
                            color = GeminiText
                        )
                        Text(
                            text = phaseSub,
                            style = MaterialTheme.typography.bodySmall,
                            color = GeminiTextMuted
                        )
                    }

                    // Always reserved, so the parrot and the text do not move when the countdown comes and goes.
                    Box(modifier = Modifier.fillMaxWidth().height(48.dp), contentAlignment = Alignment.Center) {
                        if (sendSeconds > 0) {
                            Row(
                                horizontalArrangement = Arrangement.spacedBy(10.dp),
                                verticalAlignment = Alignment.CenterVertically
                            ) {
                                Text(
                                    text = "Sending in $sendSeconds s",
                                    style = MaterialTheme.typography.titleMedium,
                                    color = GeminiText
                                )
                                LoroTextButton(onClick = onCancelSend, style = LoroButtonStyle.Danger) { Text("Cancel") }
                                LoroTextButton(onClick = onEditSend) { Text("Edit") }
                            }
                        }
                    }

                    // Live Caption Card
                    if (liveTranscript.isNotBlank() || liveResponseSnippet.isNotBlank() || attachments.isNotEmpty()) {
                        Surface(
                            shape = RoundedCornerShape(24.dp),
                            color = GeminiSurfaceLow.copy(alpha = 0.90f),
                            border = BorderStroke(1.dp, GeminiOutlineVariant),
                            modifier = Modifier.fillMaxWidth().weight(1f, fill = false)
                        ) {
                            // Follow the newest text (and the attachments below it) as the answer grows.
                            val answerScroll = rememberScrollState()
                            LaunchedEffect(liveResponseSnippet, attachments.size, answerScroll.maxValue) {
                                answerScroll.scrollTo(answerScroll.maxValue)
                            }
                            Column(
                                modifier = Modifier
                                    .fillMaxWidth()
                                    .heightIn(max = 600.dp)
                                    .verticalScroll(answerScroll)
                                    .padding(16.dp),
                                verticalArrangement = Arrangement.spacedBy(10.dp)
                            ) {
                                if (liveTranscript.isNotBlank()) {
                                    Column(verticalArrangement = Arrangement.spacedBy(3.dp)) {
                                        Text(
                                            text = "User",
                                            style = MaterialTheme.typography.labelMedium,
                                            color = GeminiBlue
                                        )
                                        Text(
                                            text = "«$liveTranscript»",
                                            style = MaterialTheme.typography.bodyMedium,
                                            color = GeminiText
                                        )
                                    }
                                }
                                if (liveTranscript.isNotBlank() && (liveResponseSnippet.isNotBlank() || attachments.isNotEmpty())) {
                                    HorizontalDivider(color = GeminiOutlineVariant)
                                }
                                if (liveResponseSnippet.isNotBlank() || attachments.isNotEmpty()) {
                                    Column(verticalArrangement = Arrangement.spacedBy(6.dp)) {
                                        Row(
                                            verticalAlignment = Alignment.CenterVertically,
                                            horizontalArrangement = Arrangement.spacedBy(4.dp)
                                        ) {
                                            Icon(
                                                LoroBrandIcon,
                                                contentDescription = null,
                                                tint = GeminiViolet,
                                                modifier = Modifier.size(14.dp)
                                            )
                                            Text(
                                                text = "Loro",
                                                style = MaterialTheme.typography.labelMedium,
                                                fontFamily = LoroNameFont,
                                                fontWeight = FontWeight.SemiBold,
                                                color = GeminiViolet
                                            )
                                        }
                                        if (liveResponseSnippet.isNotBlank()) {
                                            Text(
                                                text = liveResponseSnippet,
                                                style = MaterialTheme.typography.bodyMedium,
                                                color = GeminiTextMuted
                                            )
                                        }
                                        attachments.forEach { file ->
                                            Surface(
                                                shape = RoundedCornerShape(12.dp),
                                                color = GeminiSurfaceContainer,
                                                border = BorderStroke(1.dp, GeminiOutlineVariant),
                                                modifier = Modifier
                                                    .fillMaxWidth()
                                                    .clip(RoundedCornerShape(12.dp))
                                                    .clickable(role = Role.Button) { onOpenFile(file) }
                                            ) {
                                                Row(
                                                    modifier = Modifier.padding(start = 12.dp, end = 6.dp, top = 6.dp, bottom = 6.dp),
                                                    verticalAlignment = Alignment.CenterVertically,
                                                    horizontalArrangement = Arrangement.spacedBy(8.dp)
                                                ) {
                                                    Icon(
                                                        Icons.Rounded.Description,
                                                        contentDescription = null,
                                                        tint = GeminiBlue,
                                                        modifier = Modifier.size(18.dp)
                                                    )
                                                    Column(modifier = Modifier.weight(1f)) {
                                                        androidx.compose.material3.Text(
                                                            text = file.displayName,
                                                            style = MaterialTheme.typography.labelLarge,
                                                            color = GeminiText,
                                                            maxLines = 1,
                                                            overflow = TextOverflow.Ellipsis
                                                        )
                                                        if (file.size > 0L) {
                                                            val sizeLabel = if (file.size >= 1024L * 1024L) {
                                                                String.format(java.util.Locale.getDefault(), "%.1f MB", file.size / (1024f * 1024f))
                                                            } else {
                                                                "${(file.size / 1024L).coerceAtLeast(1)} KB"
                                                            }
                                                            Text(
                                                                text = sizeLabel,
                                                                style = MaterialTheme.typography.labelSmall,
                                                                color = GeminiTextMuted
                                                            )
                                                        }
                                                    }
                                                    Icon(
                                                        Icons.AutoMirrored.Rounded.OpenInNew,
                                                        contentDescription = tr("Open or install ${file.displayName}"),
                                                        tint = GeminiTextMuted,
                                                        modifier = Modifier
                                                            .size(32.dp)
                                                            .clickable(role = Role.Button) { onOpenFile(file) }
                                                            .padding(6.dp)
                                                    )
                                                    Icon(
                                                        Icons.Rounded.Download,
                                                        contentDescription = tr("Save ${file.displayName}"),
                                                        tint = GeminiBlue,
                                                        modifier = Modifier
                                                            .size(32.dp)
                                                            .clickable(role = Role.Button) { onDownloadFile(file) }
                                                            .padding(6.dp)
                                                    )
                                                }
                                            }
                                        }
                                    }
                                }
                            }
                        }
                    }
                }

                // Fixed just above the icon row, so nothing above it makes it jump.
                PauseStepper(
                    seconds = pauseSeconds, onChange = onPauseChange,
                    sendTone = sendTone, onSendToneChange = onSendToneChange
                )
                Spacer(modifier = Modifier.height(10.dp))

                // Bottom Controls
                Row(
                    modifier = Modifier
                        .fillMaxWidth()
                        .padding(bottom = 8.dp),
                    horizontalArrangement = Arrangement.SpaceEvenly,
                    verticalAlignment = Alignment.CenterVertically
                ) {
                    FilledIconButton(
                        onClick = onTakePhoto,
                        modifier = Modifier
                            .size(56.dp)
                            .border(1.dp, GeminiOutlineVariant, CircleShape),
                        colors = IconButtonDefaults.filledIconButtonColors(
                            containerColor = GeminiSurfaceContainer,
                            contentColor = GeminiText
                        )
                    ) {
                        Icon(Icons.Rounded.CameraAlt, contentDescription = tr("Camera"))
                    }

                    FilledIconButton(
                        onClick = onStopAll,
                        modifier = Modifier
                            .size(56.dp)
                            .border(1.dp, GeminiOutlineVariant, CircleShape),
                        colors = IconButtonDefaults.filledIconButtonColors(
                            containerColor = GeminiSurfaceContainer,
                            contentColor = GeminiText
                        )
                    ) {
                        Icon(Icons.Rounded.Pause, contentDescription = tr("Pause"))
                    }

                    FilledIconButton(
                        onClick = {
                            if (phase == LivePhase.SPEAKING) onStopAll()
                            onToggleMic()
                        },
                        modifier = Modifier.size(76.dp),
                        colors = IconButtonDefaults.filledIconButtonColors(
                            containerColor = if (phase == LivePhase.LISTENING) GeminiBlue else GeminiSurfaceContainer,
                            contentColor = if (phase == LivePhase.LISTENING) GeminiOnPrimary else GeminiText
                        )
                    ) {
                        Icon(Icons.Rounded.Mic, contentDescription = tr("Microphone"), modifier = Modifier.size(34.dp))
                    }

                    FilledIconButton(
                        onClick = onClose,
                        modifier = Modifier.size(56.dp),
                        colors = IconButtonDefaults.filledIconButtonColors(
                            containerColor = GeminiErrorContainer,
                            contentColor = GeminiOnErrorContainer
                        )
                    ) {
                        Icon(Icons.Rounded.Close, contentDescription = tr("Close Live"))
                    }
                }
            }
        }
    }
}

/**
 * The pause before the microphone closes (1 to 8 s, steps of half a second), small and on the left, and on the
 * right the switch for the beep that says the text was sent.
 */
@Composable
private fun PauseStepper(
    seconds: Float,
    onChange: (Float) -> Unit,
    sendTone: Boolean,
    onSendToneChange: (Boolean) -> Unit,
) {
    val value = seconds.coerceIn(PAUSE_MIN, PAUSE_MAX)
    Row(
        modifier = Modifier.fillMaxWidth().padding(vertical = 4.dp),
        verticalAlignment = Alignment.CenterVertically,
        horizontalArrangement = Arrangement.spacedBy(6.dp)
    ) {
        StepperButton(Icons.Rounded.Remove, tr("Shorter pause"), enabled = value > PAUSE_MIN) {
            onChange((value - PAUSE_STEP).coerceAtLeast(PAUSE_MIN))
        }
        Text(
            String.format(java.util.Locale.US, "%.1f s", value),
            style = MaterialTheme.typography.labelMedium,
            color = GeminiBlue,
            modifier = Modifier.width(40.dp),
            textAlign = androidx.compose.ui.text.style.TextAlign.Center
        )
        StepperButton(Icons.Rounded.Add, tr("Longer pause"), enabled = value < PAUSE_MAX) {
            onChange((value + PAUSE_STEP).coerceAtMost(PAUSE_MAX))
        }
        Spacer(modifier = Modifier.weight(1f))
        StepperButton(
            if (sendTone) Icons.AutoMirrored.Rounded.VolumeUp else Icons.AutoMirrored.Rounded.VolumeOff,
            tr(if (sendTone) "Mute the sent beep" else "Play a beep when sent"),
            enabled = true,
        ) { onSendToneChange(!sendTone) }
    }
}

/** A 32 dp round button with a 48 dp touch area: the ring is drawn small, the touch area is the box around it. */
@Composable
private fun StepperButton(icon: androidx.compose.ui.graphics.vector.ImageVector, description: String, enabled: Boolean, onClick: () -> Unit) {
    Box(
        modifier = Modifier.size(48.dp).clip(CircleShape).clickable(enabled = enabled, role = Role.Button, onClick = onClick),
        contentAlignment = Alignment.Center,
    ) {
        Box(
            modifier = Modifier.size(32.dp).clip(CircleShape).background(GeminiSurfaceContainer).border(1.dp, GeminiOutlineVariant, CircleShape),
            contentAlignment = Alignment.Center,
        ) {
            Icon(icon, contentDescription = description, tint = if (enabled) GeminiText else GeminiText.copy(alpha = 0.38f), modifier = Modifier.size(16.dp))
        }
    }
}

private const val PAUSE_MIN = 1.0f
private const val PAUSE_MAX = 8.0f
private const val PAUSE_STEP = 0.5f
