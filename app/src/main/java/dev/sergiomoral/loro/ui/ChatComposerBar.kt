package dev.sergiomoral.loro.ui

import dev.sergiomoral.loro.util.ModelNames
import androidx.compose.animation.AnimatedContent
import androidx.compose.animation.fadeIn
import androidx.compose.animation.fadeOut
import androidx.compose.animation.togetherWith
import androidx.compose.foundation.BorderStroke
import androidx.compose.foundation.background
import androidx.compose.foundation.clickable
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.RowScope
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.shape.CircleShape
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.automirrored.rounded.Send
import androidx.compose.material.icons.rounded.Add
import androidx.compose.material.icons.rounded.Description
import androidx.compose.material.icons.rounded.Mic
import androidx.compose.material.icons.rounded.Stop
import androidx.compose.material3.FilledIconButton
import androidx.compose.material3.Icon
import androidx.compose.material3.IconButtonDefaults
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.Surface
import androidx.compose.runtime.Composable
import androidx.compose.runtime.State
import androidx.compose.runtime.collectAsState
import androidx.compose.runtime.getValue
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.clip
import androidx.compose.ui.focus.FocusRequester
import androidx.compose.ui.graphics.Brush
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.semantics.Role
import androidx.compose.ui.semantics.contentDescription
import androidx.compose.ui.semantics.semantics
import androidx.compose.ui.semantics.stateDescription
import androidx.compose.ui.text.style.TextOverflow
import androidx.compose.ui.unit.dp
import dev.sergiomoral.loro.data.ContextGauge
import dev.sergiomoral.loro.data.EngineItem
import dev.sergiomoral.loro.data.OrchestratorProfile
import dev.sergiomoral.loro.ui.components.quotaColor
import dev.sergiomoral.loro.ui.i18n.Text
import dev.sergiomoral.loro.ui.i18n.tr
import dev.sergiomoral.loro.ui.theme.GeminiBlue
import dev.sergiomoral.loro.ui.theme.GeminiError
import dev.sergiomoral.loro.ui.theme.GeminiOnPrimary
import dev.sergiomoral.loro.ui.theme.GeminiOutlineVariant
import dev.sergiomoral.loro.ui.theme.GeminiSurfaceContainer
import dev.sergiomoral.loro.ui.theme.GeminiSurfaceHigh
import dev.sergiomoral.loro.ui.theme.GeminiTeal
import dev.sergiomoral.loro.ui.theme.GeminiText
import dev.sergiomoral.loro.ui.theme.GeminiTextMuted
import dev.sergiomoral.loro.ui.theme.GeminiViolet
import dev.sergiomoral.loro.ui.theme.GeminiWarning
import dev.sergiomoral.loro.ui.theme.LoroLiveParrotIcon

/** The composer card: the text box, «+», the model and mode pill, dictation and send/stop/live. */
@Composable
internal fun ChatComposerBar(
    inputText: String,
    hasAttachments: Boolean,
    isStreaming: Boolean,
    dictationLook: Boolean,
    transcribing: Boolean,
    rmsDbState: State<Float>,
    composerFocus: FocusRequester,
    orchestrating: Boolean,
    engines: List<EngineItem>,
    orchestratorProfile: OrchestratorProfile?,
    activeModelDisplay: String,
    activeMode: String,
    quotaRemaining: Int?,
    quotaDescription: String?,
    viewModel: MainViewModel,
    ui: MainScreenUi,
    onEnsureAudioPermission: (onGranted: () -> Unit) -> Unit,
    onLaunchSystemSpeech: () -> Unit,
) {
    Surface(
        shape = RoundedCornerShape(28.dp),
        color = GeminiSurfaceContainer.copy(alpha = 0.96f),
        border = if (dictationLook) {
            val dim = if (transcribing) 0.5f else 0f
            BorderStroke(
                1.2.dp,
                Brush.linearGradient(
                    listOf(
                        darker(GeminiBlue, dim).copy(alpha = 0.85f),
                        darker(GeminiViolet, dim).copy(alpha = 0.85f),
                        darker(GeminiTeal, dim).copy(alpha = 0.85f)
                    )
                )
            )
        } else {
            BorderStroke(
                1.dp,
                if (isStreaming) GeminiBlue.copy(alpha = 0.65f) else GeminiOutlineVariant
            )
        },
        modifier = Modifier.fillMaxWidth()
    ) {
        Box(modifier = Modifier.fillMaxWidth()) {
            if (dictationLook) {
                ChatDictationWave(rmsDbState, transcribing, Modifier.matchParentSize())
            }
            val shortScreen = androidx.compose.ui.platform.LocalConfiguration.current.screenHeightDp < 500
            Column(
                modifier = Modifier.padding(horizontal = 16.dp, vertical = if (shortScreen) 4.dp else 12.dp),
                verticalArrangement = Arrangement.spacedBy(if (shortScreen) 2.dp else 10.dp)
            ) {
                ChatComposerInput(
                    inputText = inputText,
                    dictationLook = dictationLook,
                    transcribing = transcribing,
                    composerFocus = composerFocus,
                    onInputTextChange = { viewModel.onInputTextChange(it) },
                    onSearchMention = { viewModel.files.searchMentionFiles(it) },
                    onClearMention = { viewModel.files.clearMentionFiles() },
                )
                Row(
                    modifier = Modifier.fillMaxWidth(),
                    verticalAlignment = Alignment.CenterVertically,
                    horizontalArrangement = Arrangement.spacedBy(8.dp)
                ) {
                    Row(
                        modifier = Modifier.weight(1f),
                        verticalAlignment = Alignment.CenterVertically,
                        horizontalArrangement = Arrangement.spacedBy(8.dp)
                    ) {
                        Surface(
                            shape = CircleShape,
                            color = GeminiSurfaceHigh,
                            modifier = Modifier
                                .size(36.dp)
                                .clip(CircleShape)
                                .clickable(role = Role.Button) { ui.showAttachmentSheetState.value = true }
                        ) {
                            Box(contentAlignment = Alignment.Center) {
                                Icon(
                                    Icons.Rounded.Add,
                                    contentDescription = tr("Attach"),
                                    tint = GeminiText,
                                    modifier = Modifier.size(20.dp)
                                )
                            }
                        }


                        ModelModePill(
                            orchestrating = orchestrating,
                            engines = engines,
                            orchestratorProfile = orchestratorProfile,
                            activeModelDisplay = activeModelDisplay,
                            activeMode = activeMode,
                            quotaRemaining = quotaRemaining,
                            quotaDescription = quotaDescription,
                            viewModel = viewModel,
                            ui = ui,
                        )
                    }

                    ComposerVoiceButtons(
                        ui = ui,
                        dictationLook = dictationLook,
                        hasContent = inputText.isNotBlank() || hasAttachments,
                        isStreaming = isStreaming,
                        viewModel = viewModel,
                        onEnsureAudioPermission = onEnsureAudioPermission,
                        onLaunchSystemSpeech = onLaunchSystemSpeech,
                    )
                }
            }
        }
    }
}

@Composable
internal fun RowScope.ModelModePill(
    orchestrating: Boolean,
    engines: List<EngineItem>,
    orchestratorProfile: OrchestratorProfile?,
    activeModelDisplay: String,
    activeMode: String,
    quotaRemaining: Int?,
    quotaDescription: String?,
    viewModel: MainViewModel,
    ui: MainScreenUi,
) {
    var showQuotas by androidx.compose.runtime.remember { androidx.compose.runtime.mutableStateOf(false) }
    if (showQuotas && orchestratorProfile != null) {
        val quotas = viewModel.uiState.collectAsState().value.orchestratorQuotas
        dev.sergiomoral.loro.ui.components.OrchestratorQuotasSheet(
            entries = dev.sergiomoral.loro.ui.components.quotaBarEntries(orchestratorProfile, quotas),
            onConfigure = { showQuotas = false; viewModel.orchestratorConfig.openOrchestratorConfig() },
            onDismiss = { showQuotas = false },
        )
    } else if (showQuotas) {
        showQuotas = false
        viewModel.orchestratorConfig.openOrchestratorConfig()
    }
    Surface(
        shape = CircleShape,
        color = GeminiSurfaceHigh,
        border = if (quotaRemaining == null) BorderStroke(1.dp, GeminiOutlineVariant) else null,
        modifier = Modifier
            .weight(1f)
            .then(
                if (quotaRemaining != null) {
                    Modifier.quotaOutline(quotaRemaining, quotaColor(quotaRemaining), GeminiOutlineVariant, 999.dp)
                } else Modifier
            )
            .semantics { quotaDescription?.let { stateDescription = it } }
            .clip(CircleShape)
            .clickable(onClickLabel = tr(if (orchestrating) "Quota" else "Choose model and mode"), role = Role.Button) {
                if (orchestrating) {
                    showQuotas = true
                } else {
                    viewModel.refreshContext()
                    ui.showModelAgentSheetState.value = true
                }
            }
    ) {
        Row(
            modifier = Modifier.fillMaxWidth().padding(horizontal = 11.dp, vertical = 7.dp),
            verticalAlignment = Alignment.CenterVertically,
            horizontalArrangement = Arrangement.spacedBy(5.dp)
        ) {
            val engineName = { id: String -> engines.firstOrNull { it.id == id }?.name ?: id }
            // In orchestrator mode the button shows the principal's engine and model (C-68) and opens
            // the quota of the whole team.
            val shortModel = if (orchestrating) {
                orchestratorProfile?.principal?.let { principal ->
                    engineName(principal.engine) + if (principal.model.isBlank()) "" else " ${ModelNames.current(principal.model)}"
                } ?: "Set up orchestrator"
            } else activeModelDisplay
            val modeLabel = when (activeMode) {
                "plan" -> "Plan"
                "accept-edits" -> "Edits"
                else -> "Auto"
            }
            Text(
                text = shortModel,
                style = MaterialTheme.typography.labelMedium,
                color = GeminiText,
                maxLines = 1,
                overflow = TextOverflow.Ellipsis,
                modifier = Modifier.weight(1f, fill = false)
                    .then(if (orchestrating) Modifier.semantics { contentDescription = tr("Orchestrator") + ": " + tr(shortModel) } else Modifier)
            )
            // C-68: in the orchestrator only the principal's engine and model, so they are not cut.
            if (!orchestrating) {
                Text(
                    text = "• ${tr(modeLabel)}",
                    style = MaterialTheme.typography.labelMedium,
                    color = GeminiTextMuted,
                    maxLines = 1
                )
            }
        }
    }
}

@Composable
internal fun ComposerVoiceButtons(
    ui: MainScreenUi,
    dictationLook: Boolean,
    hasContent: Boolean,
    isStreaming: Boolean,
    viewModel: MainViewModel,
    onEnsureAudioPermission: (onGranted: () -> Unit) -> Unit,
    onLaunchSystemSpeech: () -> Unit,
) {
    val focusManager = androidx.compose.ui.platform.LocalFocusManager.current
    val keyboard = androidx.compose.ui.platform.LocalSoftwareKeyboardController.current
    Row(
        verticalAlignment = Alignment.CenterVertically,
        horizontalArrangement = Arrangement.spacedBy(8.dp)
    ) {
        val listeningNow = dictationLook
        Surface(
            shape = CircleShape,
            color = if (listeningNow) MaterialTheme.colorScheme.errorContainer else GeminiSurfaceHigh,
            border = BorderStroke(
                1.dp,
                if (listeningNow) GeminiError.copy(alpha = 0.6f) else GeminiOutlineVariant
            ),
            modifier = Modifier
                .size(38.dp)
                .clip(CircleShape)
                .clickable(role = Role.Button) {
                    onEnsureAudioPermission {
                        viewModel.toggleDictation(onSystemSpeechFallback = onLaunchSystemSpeech)
                    }
                }
        ) {
            Box(contentAlignment = Alignment.Center) {
                Icon(
                    Icons.Rounded.Mic,
                    contentDescription = tr("Dictate"),
                    tint = if (listeningNow) MaterialTheme.colorScheme.onErrorContainer else GeminiText,
                    modifier = Modifier.size(19.dp)
                )
            }
        }

        AnimatedContent(
            targetState = when {
                hasContent -> 1
                isStreaming -> 2
                else -> 0
            },
            transitionSpec = { fadeIn() togetherWith fadeOut() },
            label = "composer_action"
        ) { modeState ->
            when (modeState) {
                2 -> FilledIconButton(
                    onClick = { viewModel.cancelActiveChat() },
                    modifier = Modifier.size(40.dp),
                    colors = IconButtonDefaults.filledIconButtonColors(
                        containerColor = GeminiBlue,
                        contentColor = GeminiOnPrimary
                    )
                ) {
                    Icon(Icons.Rounded.Stop, contentDescription = tr("Stop"))
                }
                1 -> FilledIconButton(
                    onClick = {
                        ui.autoFollowState.value = true  // what the user sends is seen, wherever the reading was
                        viewModel.sendCurrentMessage()
                        focusManager.clearFocus()  // sent: the keyboard folds
                        keyboard?.hide()
                    },
                    modifier = Modifier.size(40.dp),
                    colors = IconButtonDefaults.filledIconButtonColors(
                        containerColor = GeminiBlue,
                        contentColor = GeminiOnPrimary
                    )
                ) {
                    Icon(Icons.AutoMirrored.Rounded.Send, contentDescription = tr("Send"))
                }
                else -> Surface(
                    onClick = {
                        onEnsureAudioPermission { viewModel.startLiveMode() }
                    },
                    shape = CircleShape,
                    border = BorderStroke(
                        1.dp,
                        Brush.linearGradient(
                            listOf(
                                GeminiBlue.copy(alpha = 0.75f),
                                GeminiViolet.copy(alpha = 0.75f)
                            )
                        )
                    ),
                    color = Color.Transparent,
                    modifier = Modifier.size(40.dp)
                ) {
                    Box(
                        modifier = Modifier
                            .fillMaxSize()
                            .background(
                                Brush.linearGradient(
                                    listOf(GeminiBlue, GeminiViolet)
                                )
                            ),
                        contentAlignment = Alignment.Center
                    ) {
                        Icon(
                            LoroLiveParrotIcon,
                            contentDescription = tr("Loro Live"),
                            tint = Color.White,
                            modifier = Modifier.size(22.dp)
                        )
                    }
                }
            }
        }
    }
}
