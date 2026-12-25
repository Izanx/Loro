package dev.sergiomoral.loro.network

import dev.sergiomoral.loro.ui.i18n.tr

/**
 * What this app can use when the server has it (CAL-05). A server that lacks one still works; the app just
 * does without it and says so, instead of failing in a way nobody can explain.
 */
object ServerFeatures {
    private val names = mapOf(
        "client_message_id" to tr("sends that are not repeated on reconnect"),
        "pending_kind" to tr("exact permission and question notices"),
        "voice_mode" to tr("short answers in Live"),
        "notify_webhook" to tr("notices outside the app"),
    )

    /** Human names of the features this app uses that the server does not report. */
    fun missing(serverFeatures: List<String>): List<String> =
        names.filterKeys { it !in serverFeatures }.values.toList()

    /** One sentence for the user, or null when the server has everything. */
    fun notice(serverFeatures: List<String>): String? {
        val lacking = missing(serverFeatures)
        return if (lacking.isEmpty()) null
        else tr("Your server is older than this app: it lacks ${lacking.joinToString(", ")}. Update it to get that.")
    }
}
