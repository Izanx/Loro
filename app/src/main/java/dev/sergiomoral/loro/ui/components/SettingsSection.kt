package dev.sergiomoral.loro.ui.components

import androidx.compose.material.icons.rounded.MonitorHeart
import androidx.compose.material.icons.rounded.Bolt
import androidx.compose.material.icons.rounded.Build
import androidx.compose.material.icons.rounded.Storage
import androidx.compose.material.icons.rounded.SystemUpdate
import androidx.compose.material.icons.rounded.DataUsage
import androidx.compose.material.icons.rounded.Notifications
import androidx.compose.material.icons.rounded.Palette
import androidx.compose.material.icons.rounded.Wifi
import androidx.compose.material.icons.rounded.RecordVoiceOver
import androidx.compose.material.icons.rounded.Forum
import androidx.compose.material.icons.rounded.SmartToy
import androidx.compose.material.icons.rounded.Dashboard
import androidx.compose.material.icons.rounded.FolderOpen
import androidx.compose.material.icons.rounded.Shield
import androidx.compose.material.icons.Icons

internal enum class SettingsSection(val title: String, val subtitle: String = "") {
    Home("Overview", "Loro at a glance"),
    Connection("Nodes and connection"),
    Security("Security", "Risky actions and safe mode"),
    Engines("Engines and models"),
    Work("Projects and work", "Copies, branches and sharing of the folders"),
    Chat("Chat and activity", "Startup, activity, shortcuts and quotas"),
    Voice("Voice and Live", "Dictation, reading and hands-free"),
    Appearance("Appearance"),
    Notifications("Notifications", "Background alerts and privacy"),
    Automation("Automation", "What Loro does by itself"),
    Usage("Usage limits", "Quotas and resets per engine"),
    Diagnostic("Diagnostics", "Version, server status and Docker"),
    Updates("Updates", "Loro and the server agents"),
    Mcp("MCP tools", "What agents use and how your project is tested"),
    Storage("Storage and diagnostics", "Conversations, projects and knowledge are never removed here");

    val tabLabel: String
        get() = when (this) {
            Home -> "Overview"
            Security -> "Security"
            Work -> "Projects"
            Engines -> "Engines"
            Chat -> "Chat"
            Voice -> "Voice"
            Connection -> "Connection"
            Appearance -> "Appearance"
            Notifications -> "Alerts"
            Automation -> "Automation"
            Usage -> "Limits"
            Diagnostic -> "Diagnostics"
            Updates -> "Updates"
            Mcp -> "MCP"
            Storage -> "Storage"
        }

    val icon: androidx.compose.ui.graphics.vector.ImageVector
        get() = when (this) {
            Home -> Icons.Rounded.Dashboard
            Security -> Icons.Rounded.Shield
            Work -> Icons.Rounded.FolderOpen
            Engines -> Icons.Rounded.SmartToy
            Chat -> Icons.Rounded.Forum
            Voice -> Icons.Rounded.RecordVoiceOver
            Connection -> Icons.Rounded.Wifi
            Appearance -> Icons.Rounded.Palette
            Notifications -> Icons.Rounded.Notifications
            Automation -> Icons.Rounded.Bolt
            Usage -> Icons.Rounded.DataUsage
            Diagnostic -> Icons.Rounded.MonitorHeart
            Updates -> Icons.Rounded.SystemUpdate
            Mcp -> Icons.Rounded.Build
            Storage -> Icons.Rounded.Storage
        }

    companion object {
        /** Order of the tabs, the same as the web setup page (the web has no «Alerts»: it notifies from the browser). */
        val tabs = listOf(Home, Connection, Security, Engines, Work, Chat, Voice, Appearance, Notifications, Automation, Usage, Diagnostic, Updates, Mcp, Storage)
    }
}
