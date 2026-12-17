package dev.sergiomoral.loro.ui.components

import android.content.Context
import androidx.compose.foundation.layout.size
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.rounded.Check
import androidx.compose.material.icons.rounded.CheckBoxOutlineBlank
import androidx.compose.material.icons.rounded.CheckBox
import androidx.compose.material.icons.rounded.History
import androidx.compose.material.icons.rounded.Schedule
import androidx.compose.material.icons.rounded.SortByAlpha
import androidx.compose.material.icons.rounded.SwapVert
import androidx.compose.material3.Icon
import androidx.compose.runtime.Composable
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.setValue
import androidx.compose.ui.Modifier
import androidx.compose.ui.graphics.vector.ImageVector
import androidx.compose.ui.unit.dp
import dev.sergiomoral.loro.ui.i18n.AppLanguage
import dev.sergiomoral.loro.ui.i18n.tr
import dev.sergiomoral.loro.ui.theme.GeminiTextMuted
import java.text.Collator

/** How a list of conversations or projects is ordered. */
enum class SortMode(val label: String, val icon: ImageVector) {
    RECENT("Most recently used first", Icons.Rounded.Schedule),
    OLDEST("Least recently used first", Icons.Rounded.History),
    NAME_ASC("Name, A to Z", Icons.Rounded.SortByAlpha),
    NAME_DESC("Name, Z to A", Icons.Rounded.SortByAlpha),
}

private const val MINUTE = 60L
private const val HOUR = 60 * MINUTE
private const val DAY = 24 * HOUR
private const val WEEK_DAYS = 7
private const val MONTH_DAYS = 30
private const val MAX_MONTHS = 12

/** Last use in at most four characters: 0m, 31m, 4h, 5d, 1s (weeks), 2me (months, «mo» in English), up to 12me. */
fun lastUseLabel(lastUsed: Long, nowSeconds: Long = System.currentTimeMillis() / 1000): String {
    if (lastUsed <= 0) return ""
    val seconds = (nowSeconds - lastUsed).coerceAtLeast(0)
    val days = seconds / DAY
    return when {
        seconds < HOUR -> "${seconds / MINUTE}m"
        seconds < DAY -> "${seconds / HOUR}h"
        days < WEEK_DAYS -> "${days}d"
        days < MONTH_DAYS -> "${days / WEEK_DAYS}${if (AppLanguage.english) "w" else "s"}"
        else -> "${minOf(MAX_MONTHS.toLong(), days / MONTH_DAYS)}${if (AppLanguage.english) "mo" else "me"}"
    }
}

/** A new list in the chosen order; the ones for which [pinned] is true stay first, and those without a date go last. */
fun <T> sortedBy(items: List<T>, mode: SortMode, name: (T) -> String, time: (T) -> Long, pinned: (T) -> Boolean = { false }): List<T> {
    val collator = Collator.getInstance(AppLanguage.locale).apply { strength = Collator.PRIMARY }
    val byOrder = Comparator<T> { a, b ->
        when (mode) {
            SortMode.NAME_ASC -> collator.compare(name(a), name(b))
            SortMode.NAME_DESC -> collator.compare(name(b), name(a))
            else -> {
                val (ta, tb) = time(a) to time(b)
                when {
                    ta == 0L && tb == 0L -> 0
                    ta == 0L -> 1
                    tb == 0L -> -1
                    mode == SortMode.OLDEST -> ta.compareTo(tb)
                    else -> tb.compareTo(ta)
                }
            }
        }
    }
    return items.sortedWith(compareByDescending<T> { pinned(it) }.then(byOrder)) // sortedWith is stable
}

/** The remembered order of a list («projects», «conversations»). */
object SortPrefs {
    fun loadSet(context: Context, key: String): Set<String> =
        context.getSharedPreferences(FILE, Context.MODE_PRIVATE).getStringSet("set_$key", emptySet()) ?: emptySet()

    fun saveSet(context: Context, key: String, value: Set<String>) {
        context.getSharedPreferences(FILE, Context.MODE_PRIVATE).edit().putStringSet("set_$key", value).apply()
    }

    private const val FILE = "loro_sort"

    fun load(context: Context, list: String): SortMode {
        val saved = context.getSharedPreferences(FILE, Context.MODE_PRIVATE).getString(list, null)
        return SortMode.entries.firstOrNull { it.name == saved } ?: SortMode.RECENT
    }

    /** Small remembered switches of the lists, such as a folded section. */
    fun loadFlag(context: Context, key: String, default: Boolean): Boolean =
        context.getSharedPreferences(FILE, Context.MODE_PRIVATE).getBoolean("flag_$key", default)

    fun saveFlag(context: Context, key: String, value: Boolean) {
        context.getSharedPreferences(FILE, Context.MODE_PRIVATE).edit().putBoolean("flag_$key", value).apply()
    }

    fun save(context: Context, list: String, mode: SortMode) {
        context.getSharedPreferences(FILE, Context.MODE_PRIVATE).edit().putString(list, mode.name).apply()
    }
}

/** The button that opens the choice of order. */
@Composable
fun SortButton(
    current: SortMode,
    onSelect: (SortMode) -> Unit,
    modifier: Modifier = Modifier,
    /** When not null the menu also offers to group the list by project; the value is the current choice. */
    groupByProject: Boolean? = null,
    onToggleGroup: () -> Unit = {},
) {
    var open by remember { mutableStateOf(false) }
    androidx.compose.foundation.layout.Box(modifier) {
        NamedIconButton(name = tr("Sort by"), onClick = { open = true }, modifier = Modifier.size(28.dp)) {
            Icon(Icons.Rounded.SwapVert, contentDescription = tr("Sort by"), tint = GeminiTextMuted, modifier = Modifier.size(18.dp))
        }
        LoroDropdownMenu(expanded = open, onDismissRequest = { open = false }) {
            for (mode in SortMode.entries) {
                LoroMenuItem(
                    text = mode.label,
                    icon = if (mode == current) Icons.Rounded.Check else mode.icon,
                    accent = mode == current,
                    onClick = { open = false; onSelect(mode) },
                )
            }
            if (groupByProject != null) {
                LoroMenuItem(
                    text = "Group by project",
                    icon = if (groupByProject) Icons.Rounded.CheckBox else Icons.Rounded.CheckBoxOutlineBlank,
                    accent = groupByProject,
                    onClick = { open = false; onToggleGroup() },
                )
            }
        }
    }
}
