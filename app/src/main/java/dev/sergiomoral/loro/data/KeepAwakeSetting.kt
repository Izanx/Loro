package dev.sergiomoral.loro.data

import kotlinx.serialization.json.Json
import kotlinx.serialization.json.booleanOrNull
import kotlinx.serialization.json.jsonObject
import kotlinx.serialization.json.jsonPrimitive

/** The server setting that keeps the computer from idle sleep (screens may still turn off). */
data class KeepAwakeSetting(
    val enabled: Boolean,
    /** False when this computer has no way to do it (Linux without systemd-inhibit). */
    val available: Boolean,
    /** Whether the server is holding it right now. */
    val active: Boolean,
)

/** `null` when the server is older than the setting. */
internal fun parseKeepAwake(body: String): KeepAwakeSetting? {
    val obj = Json.parseToJsonElement(body).jsonObject
    val enabled = obj["keep_awake"]?.jsonPrimitive?.booleanOrNull ?: return null
    return KeepAwakeSetting(
        enabled = enabled,
        available = obj["keep_awake_available"]?.jsonPrimitive?.booleanOrNull != false,
        active = obj["keep_awake_active"]?.jsonPrimitive?.booleanOrNull == true,
    )
}
