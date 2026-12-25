package dev.sergiomoral.loro.ui

import android.content.Context
import kotlinx.coroutines.flow.update

internal fun welcomeTourSeen(context: Context): Boolean =
    context.getSharedPreferences(UI_PREFS, Context.MODE_PRIVATE).getBoolean(WELCOME_SEEN_KEY, false)

/**
 * When the saved settings are read for the first time: whether the tour opens (null on the later reads, and on a
 * rotation: the decision is taken once). It goes in the same update as `settingsLoaded`, so nothing else flashes first.
 */
internal fun MainViewModel.firstWelcomeDecision(nodes: List<dev.sergiomoral.loro.data.ServerNode>): Boolean? {
    if (welcomeDecided) return null
    welcomeDecided = true
    return shouldShowWelcomeTour(nodes, welcomeTourSeen(getApplication()), launchedForPairing)
}

/** The button in Settings → Overview: the same tour again, without touching what says it was seen. */
internal fun MainViewModel.openWelcomeTour() {
    _uiState.update { it.copy(welcomeTourOpen = true) }
}

/** Finished or skipped: from now on it does not open by itself. */
internal fun MainViewModel.finishWelcomeTour() {
    val context: Context = getApplication()
    if (!welcomeTourSeen(context)) {
        context.getSharedPreferences(UI_PREFS, Context.MODE_PRIVATE).edit().putBoolean(WELCOME_SEEN_KEY, true).apply()
    }
    _uiState.update { it.copy(welcomeTourOpen = false) }
}
