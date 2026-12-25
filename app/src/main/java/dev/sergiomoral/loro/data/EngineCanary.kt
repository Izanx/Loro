package dev.sergiomoral.loro.data

import kotlinx.serialization.json.Json
import kotlinx.serialization.json.JsonObject
import kotlinx.serialization.json.JsonPrimitive
import kotlinx.serialization.json.booleanOrNull
import kotlinx.serialization.json.contentOrNull

/** The last result of the compatibility check for one engine: "ok", "changed", "broken", or "" with why it was not checked. */
data class CanaryEngine(val id: String, val name: String, val version: String, val verdict: String, val refused: String)

/** `/engine-canary`: whether a check is running now, and the last result of each engine. */
data class CanaryStatus(val running: Boolean, val engines: List<CanaryEngine>)

/** `null` when the answer is not an object (an older server answers 404 before this is called). */
internal fun parseCanaryStatus(body: String): CanaryStatus? {
    val root = Json.parseToJsonElement(body) as? JsonObject ?: return null
    val engines = (root["engines"] as? JsonObject).orEmpty().mapNotNull { (id, value) ->
        val engine = value as? JsonObject ?: return@mapNotNull null
        fun text(key: String) = (engine[key] as? JsonPrimitive)?.contentOrNull.orEmpty()
        CanaryEngine(id, text("name").ifBlank { id }, text("version"), text("verdict"), text("refused"))
    }
    return CanaryStatus((root["running"] as? JsonPrimitive)?.booleanOrNull == true, engines)
}
