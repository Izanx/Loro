package dev.sergiomoral.loro.ui.components

import kotlinx.serialization.json.Json
import kotlinx.serialization.json.JsonArray
import kotlinx.serialization.json.JsonElement
import kotlinx.serialization.json.JsonNull
import kotlinx.serialization.json.JsonObject
import kotlinx.serialization.json.JsonPrimitive
import kotlinx.serialization.json.doubleOrNull

// CAP-22: rich blocks of an agent's answer (```loro-chart and ```loro-actions with a JSON body).
// Same rules as the web (rich-blocks.js). Pure: nothing here draws, runs or opens anything.

private const val MAX_LABELS = 12
private const val MAX_SERIES = 4
private const val MAX_POINTS = 200
private const val MAX_TEXT = 60
private const val MAX_ACTIONS = 6
private const val MAX_ACTION_LABEL = 40
private const val MAX_PROMPT = 2000
private const val MAX_PATH = 300

/** Local commands that need no model turn; anything else is dropped. */
private val RICH_COMMANDS = setOf("/estado", "/tests", "/lint", "/run", "/diffs")

private val SCHEME_PREFIX = Regex("^[a-zA-Z][a-zA-Z0-9+.-]*:")

private val richJson = Json { isLenient = false }

enum class ChartKind { Bar, Line, Pie }

class ChartSeries(val name: String, val values: List<Double>)

class ChartSpec(val kind: ChartKind, val title: String, val labels: List<String>, val series: List<ChartSeries>)

enum class RichActionKind { Command, OpenFile, Prompt }

class RichAction(val label: String, val kind: RichActionKind, val value: String)

/** What a rich block turned out to be; [Invalid] means «show it as plain code». */
sealed class RichBlock {
    class Chart(val spec: ChartSpec) : RichBlock()
    class Actions(val actions: List<RichAction>) : RichBlock()
    data object Invalid : RichBlock()
}

fun isRichBlockLanguage(language: String): Boolean =
    language.equals("loro-chart", ignoreCase = true) || language.equals("loro-actions", ignoreCase = true)

/** Parses a block of one of our languages; any other language gives null. Never throws. */
fun parseRichBlock(language: String, code: String): RichBlock? {
    val lang = language.lowercase()
    if (lang != "loro-chart" && lang != "loro-actions") return null
    return try {
        val data = richJson.parseToJsonElement(code) as? JsonObject
        when {
            data == null -> RichBlock.Invalid
            lang == "loro-chart" -> validateChart(data)?.let { RichBlock.Chart(it) } ?: RichBlock.Invalid
            else -> validateActions(data)?.let { RichBlock.Actions(it) } ?: RichBlock.Invalid
        }
    } catch (_: Exception) {
        RichBlock.Invalid
    }
}

private fun clip(value: String, max: Int): String {
    val text = value.replace(Regex("\\s+"), " ").trim()
    return if (text.length > max) text.take(max - 1) + "…" else text
}

private fun JsonElement.asNumber(): Double? =
    (this as? JsonPrimitive)?.takeIf { !it.isString && it !is JsonNull }?.doubleOrNull?.takeIf { it.isFinite() }

private fun JsonElement.asLabel(): String? {
    val p = this as? JsonPrimitive ?: return null
    if (p is JsonNull) return null
    if (p.isString) return p.content
    return p.doubleOrNull?.let { formatChartNumber(it) }
}

/** The chart, with clipped texts, or null when a limit or a value is not met (the whole block is rejected). */
internal fun validateChart(data: JsonObject): ChartSpec? {
    val kind = when ((data["type"] as? JsonPrimitive)?.takeIf { it.isString }?.content) {
        "bar" -> ChartKind.Bar
        "line" -> ChartKind.Line
        "pie" -> ChartKind.Pie
        else -> return null
    }
    val labelsRaw = data["labels"] as? JsonArray ?: return null
    val seriesRaw = data["series"] as? JsonArray ?: return null
    if (labelsRaw.isEmpty() || labelsRaw.size > MAX_LABELS) return null
    if (seriesRaw.isEmpty() || seriesRaw.size > MAX_SERIES) return null
    if (labelsRaw.size * seriesRaw.size > MAX_POINTS) return null
    val labels = labelsRaw.map { clip(it.asLabel() ?: return null, MAX_TEXT) }
    val series = seriesRaw.map { item ->
        val obj = item as? JsonObject ?: return null
        val valuesRaw = obj["values"] as? JsonArray ?: return null
        if (valuesRaw.size != labels.size) return null
        val values = valuesRaw.map { it.asNumber() ?: return null }
        val name = (obj["name"] as? JsonPrimitive)?.takeIf { it !is JsonNull }?.content.orEmpty()
        ChartSeries(clip(name, MAX_TEXT), values)
    }
    if (kind == ChartKind.Pie) {
        val values = series.first().values
        if (values.any { it < 0 } || values.sum() <= 0.0) return null
    }
    val title = (data["title"] as? JsonPrimitive)?.takeIf { it.isString }?.content.orEmpty()
    return ChartSpec(kind, clip(title, MAX_TEXT), labels, if (kind == ChartKind.Pie) series.take(1) else series)
}

/** A project-relative path: no absolute path, no `..`, no home, no drive or scheme, no control characters. */
internal fun safeRelativePath(value: String): String? {
    val path = value.trim()
    if (path.isEmpty() || path.length > MAX_PATH) return null
    if (path.any { it.code < 0x20 || it == '\\' }) return null
    if (path.startsWith("/") || path.startsWith("~") || SCHEME_PREFIX.containsMatchIn(path)) return null
    if (path.split('/').any { it == ".." }) return null
    return path
}

/** The buttons of the closed list of actions; invalid ones are dropped. Null when none is left. */
internal fun validateActions(data: JsonObject): List<RichAction>? {
    val items = data["actions"] as? JsonArray ?: return null
    val actions = items.asSequence().mapNotNull { (it as? JsonObject)?.let(::toAction) }.take(MAX_ACTIONS).toList()
    return actions.ifEmpty { null }
}

private fun toAction(obj: JsonObject): RichAction? {
    val label = obj.string("label")?.let { clip(it, MAX_ACTION_LABEL) }
    val value = obj.string("value")
    if (label.isNullOrEmpty() || value == null) return null
    return when (obj.string("do")) {
        "command" -> value.trim().takeIf { it in RICH_COMMANDS }?.let { RichAction(label, RichActionKind.Command, it) }
        "open_file" -> safeRelativePath(value)?.let { RichAction(label, RichActionKind.OpenFile, it) }
        "prompt" -> value.trim().takeIf { it.isNotEmpty() && it.length <= MAX_PROMPT }?.let { RichAction(label, RichActionKind.Prompt, it) }
        else -> null
    }
}

private fun JsonObject.string(key: String): String? = (this[key] as? JsonPrimitive)?.takeIf { it.isString }?.content

/** 4 significant digits, no trailing zeros: 1200.0 -> «1200», 0.12345 -> «0.1235». */
fun formatChartNumber(value: Double): String {
    if (value == Math.rint(value) && kotlin.math.abs(value) < 1e15) return value.toLong().toString()
    return java.math.BigDecimal(value).round(java.math.MathContext(4)).stripTrailingZeros().toPlainString()
}

/** The text read by accessibility services in place of the drawing. */
fun chartSummary(spec: ChartSpec, kindName: String, unnamed: (Int) -> String): String {
    val parts = spec.series.mapIndexed { i, s ->
        val name = s.name.ifEmpty { unnamed(i + 1) }
        "$name: " + spec.labels.indices.joinToString(", ") { r -> "${spec.labels[r]} ${formatChartNumber(s.values[r])}" }
    }
    return kindName + (if (spec.title.isNotEmpty()) " - ${spec.title}" else "") + ". " + parts.joinToString(". ")
}
