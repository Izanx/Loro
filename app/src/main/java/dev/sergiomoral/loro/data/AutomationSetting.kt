package dev.sergiomoral.loro.data

import kotlinx.serialization.json.Json
import kotlinx.serialization.json.JsonArray
import kotlinx.serialization.json.JsonObject
import kotlinx.serialization.json.booleanOrNull
import kotlinx.serialization.json.contentOrNull
import kotlinx.serialization.json.intOrNull
import kotlinx.serialization.json.jsonObject
import kotlinx.serialization.json.jsonPrimitive

/** The «Automation» settings of the server: what Loro does by itself (for now, the record of finished tasks). */
data class AutomationSetting(
    /** Whether Loro keeps a record of every finished task (no AI, it stays on the computer). */
    val caseBank: Boolean,
    /** Whether memories whose files changed are flagged; null with a server that has the record but not this switch. */
    val staleMemories: Boolean? = null,
    /** Whether the loop detective is on, and after how many equal failures it tells (2 to 10); null with a server without them. */
    val loopWatch: Boolean? = null,
    val loopAttempts: Int? = null,
    /** Whether agents write down where a long task stands so it can go on after a cut; null with a server without it. */
    val taskState: Boolean? = null,
    /** Whether a cheaper agent reviews big changes afterwards; null with a server without it. */
    val dayAfter: Boolean? = null,
    /** The engine and model of that review; empty: chosen by Loro (another engine, its cheapest model). */
    val dayAfterEngine: String = "",
    val dayAfterModel: String = "",
    /** Reviews started today, and the engines a review may use, for the picker (id to name). */
    val dayAfterToday: Int = 0,
    val dayAfterEngines: List<Pair<String, String>> = emptyList(),
    /** Whether the orchestrator's final review is adversarial; null with a server without it. */
    val crossReview: Boolean? = null,
    /** The active orchestrator profile has «Final review» off: the switch says it is needed (Loro never turns it on). */
    val crossReviewNeedsFinalReview: Boolean = false,
    /** Whether a reason is asked when rejecting a change, and rules are proposed from them; null with a server without it. */
    val learnCorrections: Boolean? = null,
    /** Whether every engine is checked each night (does Loro still understand it?); null with a server without it. */
    val engineCanary: Boolean? = null,
    /** Who does Loro's small jobs: "" is none; null with a server without the helper engine (its card is hidden). */
    val helperEngine: String? = null,
    /** The helper's model; empty is the engine's cheapest. */
    val helperModel: String = "",
    /** What counts as a «large change» for the review afterwards: this many files or this many lines (either one). */
    val bigChangeFiles: Int? = null,
    val bigChangeLines: Int? = null,
    /** The percent of an engine's quota that automatic jobs never touch (0 to 50). */
    val quotaFloor: Int? = null,
    /** The night window in the computer's hours: «from» and «to» (0 to 23); it may cross midnight. */
    val nightFrom: Int? = null,
    val nightTo: Int? = null,
)

/** The whole numbers of the section and what each may be; the server refuses the rest. */
internal object AutomationNumbers {
    const val BIG_FILES = "big_change_files"
    const val BIG_LINES = "big_change_lines"
    const val QUOTA_FLOOR = "quota_floor"
    const val NIGHT_FROM = "night_from"
    const val NIGHT_TO = "night_to"
    val RANGES = mapOf(BIG_FILES to (1..100), BIG_LINES to (10..5000), QUOTA_FLOOR to (0..50), NIGHT_FROM to (0..23), NIGHT_TO to (0..23))
}

private fun JsonObject.number(name: String): Int? =
    get(name)?.jsonPrimitive?.intOrNull?.takeIf { value -> AutomationNumbers.RANGES.getValue(name).contains(value) }

/** `null` when the server is older than the setting (its `/config` has no `automation`). */
internal fun parseAutomation(body: String): AutomationSetting? {
    val automation = Json.parseToJsonElement(body).jsonObject["automation"] as? kotlinx.serialization.json.JsonObject
        ?: return null
    val caseBank = automation["case_bank"]?.jsonPrimitive?.booleanOrNull ?: return null
    val attempts = automation["loop_attempts"]?.jsonPrimitive?.intOrNull?.takeIf { it in 2..10 }
    val status = Json.parseToJsonElement(body).jsonObject["automation_status"] as? JsonObject
    val engines = (status?.get("day_after_engines") as? JsonArray).orEmpty().mapNotNull { item ->
        val engine = item as? JsonObject ?: return@mapNotNull null
        val id = engine["id"]?.jsonPrimitive?.contentOrNull?.takeIf { it.isNotBlank() } ?: return@mapNotNull null
        id to (engine["name"]?.jsonPrimitive?.contentOrNull ?: id)
    }
    return AutomationSetting(
        caseBank, automation["stale_memories"]?.jsonPrimitive?.booleanOrNull,
        automation["loop_watch"]?.jsonPrimitive?.booleanOrNull, attempts,
        automation["task_state"]?.jsonPrimitive?.booleanOrNull,
        dayAfter = automation["day_after"]?.jsonPrimitive?.booleanOrNull,
        dayAfterEngine = automation["day_after_engine"]?.jsonPrimitive?.contentOrNull.orEmpty(),
        dayAfterModel = automation["day_after_model"]?.jsonPrimitive?.contentOrNull.orEmpty(),
        dayAfterToday = status?.get("day_after_today")?.jsonPrimitive?.intOrNull ?: 0,
        dayAfterEngines = engines,
        crossReview = automation["cross_review"]?.jsonPrimitive?.booleanOrNull,
        crossReviewNeedsFinalReview = status?.get("cross_review_needs_final_review")?.jsonPrimitive?.booleanOrNull == true,
        learnCorrections = automation["learn_corrections"]?.jsonPrimitive?.booleanOrNull,
        engineCanary = automation["engine_canary"]?.jsonPrimitive?.booleanOrNull,
        helperEngine = automation["helper_engine"]?.jsonPrimitive?.contentOrNull,
        helperModel = automation["helper_model"]?.jsonPrimitive?.contentOrNull.orEmpty(),
        bigChangeFiles = automation.number(AutomationNumbers.BIG_FILES),
        bigChangeLines = automation.number(AutomationNumbers.BIG_LINES),
        quotaFloor = automation.number(AutomationNumbers.QUOTA_FLOOR),
        nightFrom = automation.number(AutomationNumbers.NIGHT_FROM),
        nightTo = automation.number(AutomationNumbers.NIGHT_TO),
    )
}

/** How many tasks the record keeps for a project (`/cases/summary`); `null` when the answer has no count. */
internal fun parseCaseCount(body: String): Int? =
    Json.parseToJsonElement(body).jsonObject["count"]?.jsonPrimitive?.intOrNull
