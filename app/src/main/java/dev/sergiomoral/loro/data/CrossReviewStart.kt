package dev.sergiomoral.loro.data

import kotlinx.serialization.json.Json
import kotlinx.serialization.json.booleanOrNull
import kotlinx.serialization.json.contentOrNull
import kotlinx.serialization.json.jsonObject
import kotlinx.serialization.json.jsonPrimitive

/** The answer of POST /conversations/{id}/cross-review: the reviewer's maker and whether it is the author's own. */
data class CrossReviewStart(val maker: String = "", val sameMaker: Boolean = false)

/** A server older than block 14 only says `same_engine`: read as «only one could review». */
internal fun parseCrossReviewStart(body: String): CrossReviewStart {
    val root = runCatching { Json.parseToJsonElement(body).jsonObject }.getOrNull() ?: return CrossReviewStart()
    val same = root["same_maker"]?.jsonPrimitive?.booleanOrNull ?: root["same_engine"]?.jsonPrimitive?.booleanOrNull ?: false
    return CrossReviewStart(root["maker"]?.jsonPrimitive?.contentOrNull.orEmpty(), same)
}

/** The banner the owner sees once the cross review started (English: the caller translates it). */
internal fun crossReviewBanner(start: CrossReviewStart): Pair<String, String> = when {
    start.sameMaker ->
        "Only one maker available: the same one will review with a fresh conversation. You will find the result in Activity." to ""
    start.maker.isNotBlank() ->
        "An engine of another maker ({}) is trying to break it. You will find the result in Activity." to start.maker
    else -> "Another engine is trying to break it. You will find the result in Activity." to ""
}
