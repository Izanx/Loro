package dev.sergiomoral.loro.ui

import androidx.compose.runtime.Composable
import dev.sergiomoral.loro.ui.components.OrchestratorBar

/** The orchestrator strip over the composer: team, context of the principal, and versions. */
@Composable
internal fun OrchestratorBarSection(state: MainUiState, viewModel: MainViewModel) {
    OrchestratorBar(
        status = state.orchestratorStatus,
        engines = state.engines,
        busy = state.isStreaming,
        onReview = { viewModel.orchestrator.askTeamReview(it) },
        principal = PrincipalContext(
            gauge = state.principalGauge, hint = state.principalHint,
            canCompact = state.orchestratorProfile?.principal?.engine in setOf("claude", "agy", "codex", "opencode"),
            confirm = state.principalConfirm,
        ),
        onShorten = { kind, confirm -> viewModel.orchestrator.shortenPrincipal(kind, confirm) },
        onDismissHint = { viewModel.orchestrator.dismissPrincipalHint() },
        onCancelConfirm = { viewModel.orchestrator.cancelPrincipalConfirm() },
        batches = state.orchestratorBatches,
        team = state.orchestratorTeam,
        onStopTask = { id, reason -> viewModel.orchestrationLive.stopTask(id, reason) },
        onOpenTask = { id -> viewModel.orchestrationLive.openTask(id) },
        onAnswerPermission = { id, approved, sending, done ->
            viewModel.answerExecutorPermission(id, approved, sending, done)
        },
        onVersions = { viewModel.orchestrationVersions.preview() },
        versionsPreview = state.versionsPreview,
        onVersionsConfirm = { count, check -> viewModel.orchestrator.askVersions(count, check) },
        onVersionsDismiss = { viewModel.orchestrationVersions.dismiss() },
    )
}
