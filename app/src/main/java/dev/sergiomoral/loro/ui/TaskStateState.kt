package dev.sergiomoral.loro.ui

import androidx.compose.runtime.Composable
import androidx.compose.runtime.CompositionLocalProvider
import dev.sergiomoral.loro.data.TaskState
import dev.sergiomoral.loro.util.catchingNonCancellation
import kotlinx.coroutines.flow.update

/** The saved state of the open conversation (`null`: there is none any more); only reads, the agent is the one who writes it. */
internal suspend fun MainViewModel.loadTaskState(): Result<TaskState?> {
    val settings = _uiState.value.settings
    val conversation = _uiState.value.activeConversationId ?: return Result.success(null)
    val engine = _uiState.value.activeEngine
    return catchingNonCancellation { api.taskState(activeBaseUrl(settings), settings.apiToken, engine, conversation) }
}

/** «Forget this state»: the agent will not get it back, and no message shows the chip any more. */
internal suspend fun MainViewModel.forgetTaskState(): Result<Unit> {
    val settings = _uiState.value.settings
    val conversation = _uiState.value.activeConversationId ?: return Result.success(Unit)
    val engine = _uiState.value.activeEngine
    return catchingNonCancellation { api.forgetTaskState(activeBaseUrl(settings), settings.apiToken, engine, conversation) }
        .onSuccess { _uiState.update { it.copy(messages = clearResumedState(it.messages)) } }
}

/** What the rows ask of the view model without a new parameter (CompositionLocal): the tour, the memory to confirm, the answer to
 *  the loop card and the saved state of the task. */
@Composable
internal fun ViewModelProviders(viewModel: MainViewModel, content: @Composable () -> Unit) {
    CompositionLocalProvider(
        LocalWelcomeTourOpener provides { viewModel.openWelcomeTour() },
        LocalMemoryConfirm provides { id -> viewModel.knowledge.confirmMemory(id) },
        LocalLoopAnswer provides { action, text -> viewModel.answerLoop(action, text) },
        LocalTaskStateLoad provides { viewModel.loadTaskState() },
        LocalTaskStateForget provides { viewModel.forgetTaskState() },
        LocalAskWhy provides { viewModel.uiState.value.automation?.learnCorrections == true },
        content = content,
    )
}
