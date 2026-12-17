package dev.sergiomoral.loro.ui

import androidx.lifecycle.viewModelScope
import dev.sergiomoral.loro.data.AptitudeSuggestions
import dev.sergiomoral.loro.data.CapabilitySuggestion
import dev.sergiomoral.loro.data.OrchestratorProfile
import dev.sergiomoral.loro.ui.i18n.tr
import dev.sergiomoral.loro.util.catchingNonCancellation
import kotlinx.coroutines.CancellationException
import kotlinx.coroutines.flow.update
import kotlinx.coroutines.launch

/**
 * The orchestrator's settings (REV-075): profiles and their versions, aptitude and capability suggestions, the
 * user's rating, the owner's notices and the «waiting for your review» counter. Owned by [MainViewModel].
 */
/** The header's orchestrator button opens the Worktree of the orchestration on screen; with none yet, the settings. */
internal fun orchestratorButtonOpensWorktree(orchestrating: Boolean, conversationId: String?): Boolean =
    orchestrating && !conversationId.isNullOrBlank()

internal class OrchestratorConfigController(private val vm: MainViewModel) {
    private val state get() = vm._uiState
    private val api get() = vm.api
    private val scope get() = vm.viewModelScope

    /** The suggestions already seen, so only a new one is announced; null before the first check. */
    private var knownSuggestions: Set<String>? = null

    /** Update the "waiting for your review" counter without reloading everything else. */
    fun refreshPendingProposals() {
        val s = state.value.settings
        scope.launch {
            val pending = catchingNonCancellation { api.fetchStatus(vm.activeBaseUrl(s), s.apiToken) }.getOrNull()?.pendingProposals ?: return@launch
            state.update { st -> st.copy(serverStatus = st.serverStatus?.copy(pendingProposals = pending)) }
        }
    }

    /** The composer's model button opens this in orchestrator mode; also the header button. */
    fun openOrchestratorConfig() {
        state.update { it.copy(orchestrator = OrchestratorUiState(loading = true)) }
        scope.launch {
            val s = state.value.settings
            try {
                val settings = api.orchestratorSettings(vm.activeBaseUrl(s), s.apiToken)
                state.update { it.copy(orchestrator = it.orchestrator?.copy(settings = settings, loading = false)) }
                loadAdvice()
                settings.availableEngines.forEach { engine ->
                    scope.launch {
                        catchingNonCancellation { api.orchestratorModels(vm.activeBaseUrl(s), s.apiToken, engine).models }.onSuccess { models ->
                            state.update { current ->
                                current.copy(orchestrator = current.orchestrator?.let { o -> o.copy(modelCatalog = o.modelCatalog + (engine to models)) })
                            }
                        }
                    }
                }
            } catch (e: CancellationException) { throw e }
            catch (e: Exception) { state.update { it.copy(orchestrator = it.orchestrator?.copy(loading = false, error = vm.orchestratorError(e, tr("Could not open the settings.")))) } }
        }
    }

    /** Set when the settings were opened from the Worktree: closing them brings it back. */
    private var returnToWorktree = false

    /** «Set up» in the Worktree: the settings open, and closing them returns to the Worktree. */
    fun openFromWorktree() {
        returnToWorktree = true
        openOrchestratorConfig()
    }

    private fun backToWorktreeIfAsked() {
        if (!returnToWorktree) return
        returnToWorktree = false
        if (orchestratorButtonOpensWorktree(vm.isOrchestrating(), state.value.activeConversationId)) vm.orchestrationLive.open()
    }

    fun closeOrchestratorConfig() {
        state.update { it.copy(orchestrator = null) }
        refreshPendingProposals()
        backToWorktreeIfAsked()
    }

    private suspend fun loadAdvice(): AptitudeSuggestions? {
        val s = state.value.settings
        return catchingNonCancellation { api.aptitudeSuggestions(vm.activeBaseUrl(s), s.apiToken) }.getOrNull()?.also { advice ->
            state.update { st -> st.copy(orchestrator = st.orchestrator?.copy(advice = advice)) }
        }
    }

    /** Apply a suggested aptitude: saved in the server profile and reflected in the open settings. */
    fun applyAptitude(executorId: String, area: String, value: Int) {
        val s = state.value.settings
        scope.launch {
            catchingNonCancellation { api.applyAptitude(vm.activeBaseUrl(s), s.apiToken, executorId, area, value) }
                .onSuccess {
                    val settings = catchingNonCancellation { api.orchestratorSettings(vm.activeBaseUrl(s), s.apiToken) }.getOrNull()
                    state.update { st -> st.copy(orchestrator = st.orchestrator?.copy(settings = settings ?: st.orchestrator.settings),
                        orchestratorProfile = settings?.profile ?: st.orchestratorProfile) }
                    loadAdvice()
                }
                .onFailure { e -> state.update { st -> st.copy(orchestrator = st.orchestrator?.copy(error = vm.orchestratorError(e, tr("Could not apply.")))) } }
        }
    }

    fun dismissAptitude(executorId: String, area: String) {
        val s = state.value.settings
        scope.launch {
            catchingNonCancellation { api.dismissAptitude(vm.activeBaseUrl(s), s.apiToken, executorId, area) }
            loadAdvice()
        }
    }

    /** C-55: mark «Yes» (or ignore) a capability that passed Loro's test; the open settings reload. */
    fun decideCapability(sug: CapabilitySuggestion, apply: Boolean) {
        val s = state.value.settings
        scope.launch {
            catchingNonCancellation { api.decideCapability(vm.activeBaseUrl(s), s.apiToken, sug, apply) }
                .onSuccess {
                    if (apply) {
                        val settings = catchingNonCancellation { api.orchestratorSettings(vm.activeBaseUrl(s), s.apiToken) }.getOrNull()
                        state.update { st -> st.copy(orchestrator = st.orchestrator?.copy(settings = settings ?: st.orchestrator.settings),
                            orchestratorProfile = settings?.profile ?: st.orchestratorProfile) }
                    }
                    loadAdvice()
                }
                .onFailure { e -> state.update { st -> st.copy(orchestrator = st.orchestrator?.copy(error = vm.orchestratorError(e, tr("Could not apply.")))) } }
        }
    }

    /** The user's thumbs on the final answer of the open orchestration (counts double). */
    fun rateOrchestration(positive: Boolean) {
        val id = state.value.activeConversationId ?: return
        val s = state.value.settings
        scope.launch {
            catchingNonCancellation { api.rateOrchestration(vm.activeBaseUrl(s), s.apiToken, id, positive) }
                .onSuccess { state.update { it.copy(bannerMessage = tr("Thanks: it will be used to tune the team")) } }
            checkNewSuggestions()
        }
    }

    /** After a finished turn: a short notice when a new adjustment suggestion appears. */
    suspend fun checkNewSuggestions() {
        val s = state.value.settings
        val data = catchingNonCancellation { api.aptitudeSuggestions(vm.activeBaseUrl(s), s.apiToken) }.getOrNull() ?: return
        val keys = data.suggestions.map { "${it.executorId}:${it.area}:${it.proposed}" }.toSet()
        val fresh = knownSuggestions?.let { keys - it }.orEmpty()
        knownSuggestions = keys
        fresh.firstOrNull()?.let { key ->
            state.update { it.copy(bannerMessage = "There is a suggestion to adjust ${key.substringBefore(':')} (Set up orchestrator)") }
        }
    }

    /** Run one profile-management call, then reload the settings so the screen shows the new state. */
    private fun orchestratorAction(failure: String, call: suspend (baseUrl: String, token: String) -> Unit) {
        scope.launch {
            val s = state.value.settings
            try {
                call(vm.activeBaseUrl(s), s.apiToken)
                val settings = api.orchestratorSettings(vm.activeBaseUrl(s), s.apiToken)
                state.update { st -> st.copy(
                    orchestrator = st.orchestrator?.copy(settings = settings, error = null),
                    orchestratorProfile = settings.profile ?: st.orchestratorProfile,
                    orchestratorQuotas = settings.participantQuotas ?: st.orchestratorQuotas,
                ) }
            } catch (e: CancellationException) { throw e }
            catch (e: Exception) { state.update { it.copy(orchestrator = it.orchestrator?.copy(error = vm.orchestratorError(e, failure))) } }
        }
    }

    fun createOrchestratorProfile(name: String, profile: OrchestratorProfile) =
        orchestratorAction(tr("Could not create the profile.")) { url, token -> api.createOrchestratorProfile(url, token, name, profile) }

    fun renameOrchestratorProfile(id: String, name: String) =
        orchestratorAction(tr("Could not rename the profile.")) { url, token -> api.renameOrchestratorProfile(url, token, id, name) }

    fun activateOrchestratorProfile(id: String) =
        orchestratorAction(tr("Could not switch profile.")) { url, token -> api.activateOrchestratorProfile(url, token, id) }

    fun deleteOrchestratorProfile(id: String) =
        orchestratorAction(tr("Could not delete the profile.")) { url, token -> api.deleteOrchestratorProfile(url, token, id) }

    fun restoreOrchestratorVersion(id: String) =
        orchestratorAction(tr("Could not restore the copy.")) { url, token -> api.restoreOrchestratorVersion(url, token, id) }

    fun ackOrchestratorExternalChange() =
        orchestratorAction(tr("Could not keep the current file.")) { url, token -> api.ackOrchestratorExternalChange(url, token) }

    fun acceptOrchestratorProposal(id: String) =
        orchestratorAction(tr("Could not save the proposal.")) { url, token -> api.acceptOrchestratorProposal(url, token, id) }

    fun dismissOrchestratorProposal(id: String) =
        orchestratorAction(tr("Could not discard the proposal.")) { url, token -> api.dismissOrchestratorProposal(url, token, id) }

    fun saveOrchestratorProfile(profile: OrchestratorProfile) {
        scope.launch {
            val s = state.value.settings
            try {
                val settings = api.saveOrchestratorProfile(vm.activeBaseUrl(s), s.apiToken, profile)
                state.update { it.copy(orchestrator = null, orchestratorProfile = settings.profile, bannerMessage = tr("Orchestrator set up")) }
                backToWorktreeIfAsked()
            } catch (e: CancellationException) { throw e }
            catch (e: Exception) { state.update { it.copy(orchestrator = it.orchestrator?.copy(error = vm.orchestratorError(e, tr("Could not save the profile.")))) } }
        }
    }

    /** C-54: the «Review» of a notice opens the orchestrator settings, where its proposals are decided. */
    fun reviewOwnerNotices() {
        state.update { it.copy(ownerNotices = emptyList()) }
        openOrchestratorConfig()
    }

    fun dismissOwnerNotices() = state.update { it.copy(ownerNotices = emptyList()) }
}
