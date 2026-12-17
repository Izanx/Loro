package dev.sergiomoral.loro.ui.components

/** UX-14: one setting the search can lead to, and the page that holds it. */
internal class SettingsHit(val title: String, val section: SettingsSection)

private val SETTINGS_INDEX: List<SettingsHit> = listOf(
    SettingsHit("When Loro opens", SettingsSection.Chat),
    SettingsHit("Agent steps", SettingsSection.Chat),
    SettingsHit("Tools in the bar", SettingsSection.Chat),
    SettingsHit("Read-aloud in the bar", SettingsSection.Chat),
    SettingsHit("Token counter", SettingsSection.Chat),
    SettingsHit("Notices to compact the conversation", SettingsSection.Chat),
    SettingsHit("Review images before attaching", SettingsSection.Chat),
    SettingsHit("Quota on the model pill", SettingsSection.Chat),
    SettingsHit("Offline copy of the latest conversations", SettingsSection.Chat),
    SettingsHit("Delete local copy", SettingsSection.Chat),
    SettingsHit("Reset chat settings", SettingsSection.Chat),
    SettingsHit("Theme", SettingsSection.Appearance),
    SettingsHit("Preset styles", SettingsSection.Appearance),
    SettingsHit("Color palette", SettingsSection.Appearance),
    SettingsHit("Assistant icon", SettingsSection.Appearance),
    SettingsHit("Chat size", SettingsSection.Appearance),
    SettingsHit("Neural voice", SettingsSection.Voice),
    SettingsHit("System voice", SettingsSection.Voice),
    SettingsHit("Wait before sending in Live", SettingsSection.Voice),
    SettingsHit("Server logs", SettingsSection.Diagnostic),
    SettingsHit("Minimum level", SettingsSection.Diagnostic),
    SettingsHit("Hide tokens and prompts", SettingsSection.Diagnostic),
    SettingsHit("Phone diagnostics", SettingsSection.Diagnostic),
    SettingsHit("Copy diagnostics", SettingsSection.Diagnostic),
    SettingsHit("Quotas and resets", SettingsSection.Usage),
    SettingsHit("Alerts", SettingsSection.Notifications),
    SettingsHit("Engines", SettingsSection.Engines),
    SettingsHit("Connection", SettingsSection.Connection),
    SettingsHit("Require HTTPS", SettingsSection.Connection),
    SettingsHit("Safe mode", SettingsSection.Security),
    SettingsHit("Ask for fingerprint on risky actions", SettingsSection.Security),
    SettingsHit("Transactional sandbox per turn", SettingsSection.Work),
    SettingsHit("Leave changes of copies in a Git branch", SettingsSection.Work),
    SettingsHit("Share the project folder", SettingsSection.Work),
    SettingsHit("Updates", SettingsSection.Updates),
    SettingsHit("MCP tools", SettingsSection.Mcp),
    SettingsHit("Storage and diagnostics", SettingsSection.Storage),
)

/** The settings whose English or translated name, or page name, holds [query] (two letters at least). */
internal fun searchSettings(query: String, translate: (String) -> String): List<SettingsHit> {
    val wanted = query.trim().lowercase()
    if (wanted.length < 2) return emptyList()
    return SETTINGS_INDEX.filter { hit ->
        listOf(hit.title, translate(hit.title), hit.section.title, translate(hit.section.title))
            .any { it.lowercase().contains(wanted) }
    }
}
