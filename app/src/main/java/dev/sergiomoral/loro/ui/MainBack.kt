package dev.sergiomoral.loro.ui

/** What the back gesture closes when no sheet, dialog or full-screen layer of its own is on top. */
internal enum class MainBackTarget { Settings, Live, Drawer, InChatSearch, ExitConfirm }

/**
 * The chat screen's own layers, topmost first as they are drawn: settings over Live (which can be opened
 * from the quick tile or a shortcut while settings is open), Live over the drawer, all of them over the chat
 * and its search. Only with nothing of that open does back offer to leave the app (C-15).
 */
internal fun mainBackTarget(
    settingsOpen: Boolean,
    liveMode: Boolean,
    drawerOpen: Boolean,
    inChatSearch: Boolean,
): MainBackTarget = when {
    settingsOpen -> MainBackTarget.Settings
    liveMode -> MainBackTarget.Live
    drawerOpen -> MainBackTarget.Drawer
    inChatSearch -> MainBackTarget.InChatSearch
    else -> MainBackTarget.ExitConfirm
}
