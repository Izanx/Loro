package dev.sergiomoral.loro.ui

import androidx.lifecycle.viewModelScope
import dev.sergiomoral.loro.ui.i18n.tr
import dev.sergiomoral.loro.util.catchingNonCancellation
import kotlinx.coroutines.delay
import kotlinx.coroutines.flow.update
import kotlinx.coroutines.launch

internal fun MainViewModel.loadAutomation() {
    val settings = _uiState.value.settings
    val baseUrl = activeBaseUrl(settings)
    if (settings.apiToken.isBlank() || baseUrl.isBlank() || isHttpsBlocked(settings)) return
    viewModelScope.launch {
        catchingNonCancellation { api.getAutomation(baseUrl, settings.apiToken) }
            .onSuccess { setting -> _uiState.update { it.copy(automation = setting) } }
    }
}

/** Only the switch that changed goes to the server (a partial patch); it answers with the whole section. */
internal fun MainViewModel.setCaseBank(enabled: Boolean) {
    val settings = _uiState.value.settings
    val baseUrl = activeBaseUrl(settings)
    val before = _uiState.value.automation ?: return
    _uiState.update { it.copy(automation = before.copy(caseBank = enabled)) }
    viewModelScope.launch {
        catchingNonCancellation { api.setCaseBank(baseUrl, settings.apiToken, enabled) }
            .onSuccess { setting -> _uiState.update { it.copy(automation = setting ?: before.copy(caseBank = enabled)) } }
            .onFailure { error ->
                _uiState.update {
                    it.copy(automation = before, bannerMessage = error.localizedMessage ?: tr("Could not change the task record"))
                }
            }
    }
}

/** The second switch of the card: only `stale_memories` goes to the server. */
internal fun MainViewModel.setStaleMemories(enabled: Boolean) {
    val settings = _uiState.value.settings
    val baseUrl = activeBaseUrl(settings)
    val before = _uiState.value.automation ?: return
    _uiState.update { it.copy(automation = before.copy(staleMemories = enabled)) }
    viewModelScope.launch {
        catchingNonCancellation { api.setStaleMemories(baseUrl, settings.apiToken, enabled) }
            .onSuccess { setting -> _uiState.update { it.copy(automation = setting ?: before.copy(staleMemories = enabled)) } }
            .onFailure { error ->
                _uiState.update {
                    it.copy(automation = before, bannerMessage = error.localizedMessage ?: tr("Could not change the memory notices"))
                }
            }
    }
}

/** «Save where long tasks stand»: only that switch goes to the server. */
internal fun MainViewModel.setTaskState(enabled: Boolean) = changeAutomation(
    { it.copy(taskState = enabled) }, { baseUrl, token -> api.setTaskState(baseUrl, token, enabled) }, tr("Could not change the saved task state"))

/** «Review big changes afterwards»: only that switch goes to the server. */
internal fun MainViewModel.setDayAfter(enabled: Boolean) = changeAutomation(
    { it.copy(dayAfter = enabled) }, { baseUrl, token -> api.setDayAfter(baseUrl, token, enabled) },
    tr("Could not change the review of big changes"))

/** «Propose rules from my corrections»: only that switch goes to the server. */
internal fun MainViewModel.setLearnCorrections(enabled: Boolean) = changeAutomation(
    { it.copy(learnCorrections = enabled) }, { baseUrl, token -> api.setLearnCorrections(baseUrl, token, enabled) },
    tr("Could not change the rules from your corrections"))

/** «Check every night that Loro understands the engines»: only that switch goes to the server. */
internal fun MainViewModel.setEngineCanary(enabled: Boolean) = changeAutomation(
    { it.copy(engineCanary = enabled) }, { baseUrl, token -> api.setEngineCanary(baseUrl, token, enabled) },
    tr("Could not change the nightly engine check"))

/** Reads the last check; while one runs, again every few seconds until it ends (at most ten minutes). */
internal fun MainViewModel.loadEngineCanary() {
    val settings = _uiState.value.settings
    val baseUrl = activeBaseUrl(settings)
    if (settings.apiToken.isBlank() || baseUrl.isBlank() || isHttpsBlocked(settings)) return
    canaryPoll?.cancel()
    canaryPoll = viewModelScope.launch {
        repeat(CANARY_POLLS) {
            val status = catchingNonCancellation { api.getEngineCanary(baseUrl, settings.apiToken) }.getOrNull() ?: return@launch
            _uiState.update { it.copy(engineCanary = status) }
            if (!status.running) return@launch
            delay(CANARY_POLL_MS)
        }
    }
}

/** «Check now»: the server runs it in the background; the card follows it. */
internal fun MainViewModel.runEngineCanary() {
    val settings = _uiState.value.settings
    val baseUrl = activeBaseUrl(settings)
    if (settings.apiToken.isBlank() || baseUrl.isBlank() || isHttpsBlocked(settings)) return
    viewModelScope.launch {
        catchingNonCancellation { api.runEngineCanary(baseUrl, settings.apiToken) }
            .onSuccess {
                _uiState.update { it.copy(bannerMessage = tr("Checking the engines. It takes a few minutes.")) }
                loadEngineCanary()
            }
            .onFailure { error ->
                _uiState.update { it.copy(bannerMessage = error.localizedMessage ?: tr("Could not start the engine check")) }
            }
    }
}

private const val CANARY_POLLS = 120
private const val CANARY_POLL_MS = 5_000L

/** «Adversarial cross review»: only that switch goes to the server. */
internal fun MainViewModel.setCrossReview(enabled: Boolean) = changeAutomation(
    { it.copy(crossReview = enabled) }, { baseUrl, token -> api.setCrossReview(baseUrl, token, enabled) },
    tr("Could not change the cross review"))

/** The engine of that review; empty is «Automatic». */
internal fun MainViewModel.setDayAfterEngine(engine: String) = changeAutomation(
    { it.copy(dayAfterEngine = engine) }, { baseUrl, token -> api.setDayAfterEngine(baseUrl, token, engine) },
    tr("Could not change the review of big changes"))

/** The model of that review; empty is «Cheapest». */
internal fun MainViewModel.setDayAfterModel(model: String) = changeAutomation(
    { it.copy(dayAfterModel = model) }, { baseUrl, token -> api.setDayAfterModel(baseUrl, token, model.trim()) },
    tr("Could not change the review of big changes"))

/** The helper engine; empty is «No engine». A new engine starts with its cheapest model. */
internal fun MainViewModel.setHelperEngine(engine: String) = changeAutomation(
    { it.copy(helperEngine = engine, helperModel = "") }, { baseUrl, token -> api.setHelperEngine(baseUrl, token, engine) },
    tr("Could not change the helper engine"))

/** The helper's model; empty is «Cheapest». */
internal fun MainViewModel.setHelperModel(model: String) = changeAutomation(
    { it.copy(helperModel = model) }, { baseUrl, token -> api.setHelperModel(baseUrl, token, model.trim()) },
    tr("Could not change the helper engine"))

/** «Watch for loops»: only that switch goes to the server. */
internal fun MainViewModel.setLoopWatch(enabled: Boolean) = changeAutomation(
    { it.copy(loopWatch = enabled) }, { baseUrl, token -> api.setLoopWatch(baseUrl, token, enabled) }, tr("Could not change the loop watch"))

/** «Failures before telling you» (2 to 10): only that number goes to the server. */
internal fun MainViewModel.setLoopAttempts(attempts: Int) = changeAutomation(
    { it.copy(loopAttempts = attempts) }, { baseUrl, token -> api.setLoopAttempts(baseUrl, token, attempts) },
    tr("Could not change the failures before telling you"))

/** One whole number of the section (what is a large change, the quota kept for the owner, the night hours). */
internal fun MainViewModel.setAutomationNumber(name: String, value: Int) = changeAutomation(
    { it.withNumber(name, value) }, { baseUrl, token -> api.setAutomationNumber(baseUrl, token, name, value) },
    tr("Could not change this setting"))

/** The same setting with that number changed (a name the app does not know leaves it as it was). */
internal fun dev.sergiomoral.loro.data.AutomationSetting.withNumber(name: String, value: Int) = when (name) {
    dev.sergiomoral.loro.data.AutomationNumbers.BIG_FILES -> copy(bigChangeFiles = value)
    dev.sergiomoral.loro.data.AutomationNumbers.BIG_LINES -> copy(bigChangeLines = value)
    dev.sergiomoral.loro.data.AutomationNumbers.QUOTA_FLOOR -> copy(quotaFloor = value)
    dev.sergiomoral.loro.data.AutomationNumbers.NIGHT_FROM -> copy(nightFrom = value)
    dev.sergiomoral.loro.data.AutomationNumbers.NIGHT_TO -> copy(nightTo = value)
    else -> this
}

/** What the screen shows at once, and the call that makes it true; on a failure it goes back and says why. */
private fun MainViewModel.changeAutomation(
    shown: (dev.sergiomoral.loro.data.AutomationSetting) -> dev.sergiomoral.loro.data.AutomationSetting,
    send: suspend (String, String) -> dev.sergiomoral.loro.data.AutomationSetting?,
    failure: String,
) {
    val settings = _uiState.value.settings
    val baseUrl = activeBaseUrl(settings)
    val before = _uiState.value.automation ?: return
    _uiState.update { it.copy(automation = shown(before)) }
    viewModelScope.launch {
        catchingNonCancellation { send(baseUrl, settings.apiToken) }
            .onSuccess { setting -> _uiState.update { it.copy(automation = setting ?: shown(before)) } }
            .onFailure { error -> _uiState.update { it.copy(automation = before, bannerMessage = error.localizedMessage ?: failure) } }
    }
}

/** The count of tasks kept for the project on screen; without a project there is nothing to count. */
internal fun MainViewModel.loadCaseCount(project: String) {
    val settings = _uiState.value.settings
    val baseUrl = activeBaseUrl(settings)
    val unreachable = settings.apiToken.isBlank() || baseUrl.isBlank() || isHttpsBlocked(settings)
    if (project.isBlank() || unreachable) {
        _uiState.update { it.copy(caseCount = null) }
        return
    }
    viewModelScope.launch {
        catchingNonCancellation { api.getCaseCount(baseUrl, settings.apiToken, project) }
            .onSuccess { count -> _uiState.update { it.copy(caseCount = count) } }
            .onFailure { error ->
                _uiState.update { it.copy(bannerMessage = error.localizedMessage ?: tr("Could not read the task record")) }
            }
    }
}

internal fun MainViewModel.deleteCases(project: String) {
    val settings = _uiState.value.settings
    val baseUrl = activeBaseUrl(settings)
    if (project.isBlank()) return
    viewModelScope.launch {
        catchingNonCancellation { api.deleteCases(baseUrl, settings.apiToken, project) }
            .onSuccess { _uiState.update { it.copy(caseCount = 0) } }
            .onFailure { error ->
                _uiState.update { it.copy(bannerMessage = error.localizedMessage ?: tr("Could not delete the task record")) }
            }
    }
}
