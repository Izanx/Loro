package dev.sergiomoral.loro.data

import kotlinx.serialization.json.Json
import kotlinx.serialization.json.JsonArray
import kotlinx.serialization.json.contentOrNull
import kotlinx.serialization.json.intOrNull
import kotlinx.serialization.json.jsonObject
import kotlinx.serialization.json.jsonPrimitive

/** Two server preferences that the web already had: which files a turn creates go to the gallery, and how often the databases are copied. */
data class ServerPrefs(
    /** The kinds of file kept in the gallery (`md`, `html`, `txt`, `csv`, `json`, `svg`, `pdf`); empty: none. */
    val artifactKinds: List<String>,
    /** Hours between encrypted copies of the databases; 0: none. */
    val backupEveryHours: Int,
)

/** The kinds the server knows, in the usual order, and the intervals the copies may have (hours). */
internal object ServerPrefsChoices {
    val KINDS = listOf("md", "html", "txt", "csv", "json", "svg", "pdf")
    val BACKUP_HOURS = listOf(0, 24, 168)
}

/** `null` when the server is older than these settings (its `/config` has no `artifact_kinds`). */
internal fun parseServerPrefs(body: String): ServerPrefs? {
    val config = Json.parseToJsonElement(body).jsonObject
    val kinds = (config["artifact_kinds"] as? JsonArray) ?: return null
    return ServerPrefs(
        artifactKinds = kinds.mapNotNull { it.jsonPrimitive.contentOrNull }.filter { it in ServerPrefsChoices.KINDS },
        backupEveryHours = config["backup_every_hours"]?.jsonPrimitive?.intOrNull ?: 24,
    )
}
