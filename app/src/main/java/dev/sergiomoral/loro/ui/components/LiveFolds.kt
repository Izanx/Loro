package dev.sergiomoral.loro.ui.components

import android.content.Context
import androidx.compose.foundation.clickable
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.heightIn
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.shape.CircleShape
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.rounded.ChevronRight
import androidx.compose.material.icons.rounded.ExpandMore
import androidx.compose.material.icons.rounded.UnfoldLess
import androidx.compose.material.icons.rounded.UnfoldMore
import androidx.compose.material3.Icon
import androidx.compose.material3.MaterialTheme
import androidx.compose.runtime.Composable
import androidx.compose.runtime.Stable
import androidx.compose.runtime.mutableStateMapOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.staticCompositionLocalOf
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.clip
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.semantics.Role
import androidx.compose.ui.semantics.collapse
import androidx.compose.ui.semantics.expand
import androidx.compose.ui.semantics.semantics
import androidx.compose.ui.semantics.stateDescription
import androidx.compose.ui.text.style.TextOverflow
import androidx.compose.ui.unit.dp
import dev.sergiomoral.loro.ui.LIVE_RECENT
import dev.sergiomoral.loro.ui.i18n.tr
import dev.sergiomoral.loro.ui.liveFoldDefault
import dev.sergiomoral.loro.ui.liveRecent
import dev.sergiomoral.loro.ui.theme.GeminiBlue
import dev.sergiomoral.loro.ui.theme.GeminiText
import dev.sergiomoral.loro.ui.theme.GeminiTextMuted
import androidx.compose.material3.Text as RawText

/*
 * The «Worktree» view's long sections fold (the web's orchestrator-live.js does the same): a header with its arrow
 * and how many, «Show all (N)» for long lists, and the owner's choice remembered in SortPrefs (the lists' small
 * remembered switches). The choice lives outside the data, so a live refresh (C-61) never resets it.
 */

/** The folds of the view: what the owner chose (remembered) or each section's default. */
@Stable
internal class LiveFolds(private val context: Context?) {
    /** This session's choices; reading them makes Compose redraw what depends on them. */
    private val chosen = mutableStateMapOf<String, Boolean>()

    fun isOpen(key: String, count: Int = 0): Boolean {
        chosen[key]?.let { return it }
        val default = liveFoldDefault(key, count)
        return context?.let { SortPrefs.loadFlag(it, "live_fold_$key", default) } ?: default
    }

    fun toggle(key: String, count: Int = 0) {
        val open = !isOpen(key, count)
        chosen[key] = open
        context?.let { SortPrefs.saveFlag(it, "live_fold_$key", open) }
    }

    /** «Show all (N)» is on for a long list. */
    fun showsAll(key: String): Boolean = isOpen("$key:all")

    fun toggleAll(key: String) = toggle("$key:all")
}

@Composable
internal fun rememberLiveFolds(): LiveFolds {
    val context = LocalContext.current.applicationContext
    return remember(context) { LiveFolds(context) }
}

/** The view's folds; outside the view (previews, tests) they are not remembered. */
internal val LocalLiveFolds = staticCompositionLocalOf { LiveFolds(null) }

/**
 * A section header that folds what is under it: «Closed · 29» and its arrow (right when folded, down when open).
 * TalkBack hears its state and can unfold or fold it with its actions.
 */
@Composable
internal fun LiveFoldHeader(
    title: String,
    count: Int?,
    open: Boolean,
    onToggle: () -> Unit,
    modifier: Modifier = Modifier,
    /** A card's or a group's section: smaller words. */
    small: Boolean = false,
    /** More words after the count (already translated), e.g. «2 pending review». */
    note: String = "",
) {
    val text = listOfNotNull(title, count?.toString(), note.ifBlank { null }).joinToString(" · ")
    val state = tr(if (open) "Unfolded" else "Folded")
    Row(
        modifier.fillMaxWidth().heightIn(min = 40.dp).clip(RoundedCornerShape(10.dp))
            .clickable(role = Role.Button, onClickLabel = tr(if (open) "Fold" else "Unfold"), onClick = onToggle)
            .semantics {
                stateDescription = state
                if (open) collapse { onToggle(); true } else expand { onToggle(); true }
            }
            .padding(vertical = 6.dp),
        verticalAlignment = Alignment.CenterVertically,
        horizontalArrangement = Arrangement.spacedBy(4.dp),
    ) {
        Icon(if (open) Icons.Rounded.ExpandMore else Icons.Rounded.ChevronRight, contentDescription = null,
            tint = GeminiTextMuted, modifier = Modifier.size(20.dp))
        RawText(text, Modifier.weight(1f), style = if (small) MaterialTheme.typography.labelLarge else MaterialTheme.typography.titleSmall,
            color = GeminiText, maxLines = 1, overflow = TextOverflow.Ellipsis)
    }
}

/** «Show all (N)» under a long list's header, or «Show fewer» once it shows everything; nothing for a short one. */
@Composable
internal fun LiveShowAll(total: Int, all: Boolean, tasks: Boolean = false, onToggle: () -> Unit) {
    if (total <= LIVE_RECENT) return
    val words = when {
        all -> tr("Show fewer")
        tasks -> tr("Show all tasks ($total)")
        else -> tr("Show all ($total)")
    }
    Row(
        Modifier.clip(CircleShape).clickable(role = Role.Button, onClick = onToggle).heightIn(min = 36.dp)
            .padding(horizontal = 8.dp),
        verticalAlignment = Alignment.CenterVertically, horizontalArrangement = Arrangement.spacedBy(4.dp),
    ) {
        Icon(if (all) Icons.Rounded.UnfoldLess else Icons.Rounded.UnfoldMore, contentDescription = null, tint = GeminiBlue,
            modifier = Modifier.size(16.dp))
        RawText(words, style = MaterialTheme.typography.labelMedium, color = GeminiBlue)
    }
}

/** A long list in a card or a group: its 5 newest with «Show all (N)», or all of it. */
@Composable
internal fun <T> LiveLimited(
    key: String,
    items: List<T>,
    newestFirst: Boolean = false,
    tasks: Boolean = false,
    content: @Composable (List<T>) -> Unit,
) {
    val folds = LocalLiveFolds.current
    val all = folds.showsAll(key)
    LiveShowAll(items.size, all, tasks) { folds.toggleAll(key) }
    content(liveRecent(items, all, newestFirst))
}
