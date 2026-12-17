package dev.sergiomoral.loro.ui

import android.content.Context
import androidx.compose.runtime.Composable
import androidx.compose.runtime.MutableState
import androidx.compose.runtime.Stable
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.staticCompositionLocalOf
import androidx.compose.ui.platform.LocalContext

/*
 * The owner's rule: whatever can be folded, unfolded or resized remembers what was left, across a live refresh and
 * across closing and reopening the app. The choices live in the app's preferences (the same file and «flag_» prefix
 * as SortPrefs and the Worktree folds), never in the data, so a new message from the socket cannot reset them.
 *
 * Only what the owner chose is stored: until then each control follows its own default.
 * - Global controls (the queue, the plan bar, the font size…) use a fixed key.
 * - Controls of one item (a message, a step, an event) use an item key, and only the newest [ITEM_CAP] items are
 *   kept, so the preferences never grow without end (the web keeps the newest 80 per conversation).
 */

/** How many item choices are kept; past it the oldest one is forgotten. */
internal const val ITEM_CAP = 300

/** Where the choices are kept: the app's preferences, or memory in tests and previews. */
internal interface RememberedStore {
    fun flag(key: String): Boolean?
    fun putFlag(key: String, value: Boolean)
    fun removeFlag(key: String)
    fun number(key: String): Float?
    fun putNumber(key: String, value: Float)
    fun order(): List<String>
    fun putOrder(keys: List<String>)
}

/** The same preferences file as SortPrefs («loro_sort») and the same «flag_» prefix. */
internal class PrefsRememberedStore(context: Context) : RememberedStore {
    private val prefs = context.getSharedPreferences("loro_sort", Context.MODE_PRIVATE)

    override fun flag(key: String): Boolean? = "flag_$key".let { if (prefs.contains(it)) prefs.getBoolean(it, false) else null }
    override fun putFlag(key: String, value: Boolean) = prefs.edit().putBoolean("flag_$key", value).apply()
    override fun removeFlag(key: String) = prefs.edit().remove("flag_$key").apply()
    override fun number(key: String): Float? = "number_$key".let { if (prefs.contains(it)) prefs.getFloat(it, 0f) else null }
    override fun putNumber(key: String, value: Float) = prefs.edit().putFloat("number_$key", value).apply()
    override fun order(): List<String> = prefs.getString(ORDER, null)?.split('\n')?.filter { it.isNotEmpty() }.orEmpty()
    override fun putOrder(keys: List<String>) = prefs.edit().putString(ORDER, keys.joinToString("\n")).apply()

    private companion object {
        const val ORDER = "remembered_items"
    }
}

/** Kept in memory only: previews, tests, and the app before it has a context. */
internal class MemoryRememberedStore : RememberedStore {
    val flags = mutableMapOf<String, Boolean>()
    private val numbers = mutableMapOf<String, Float>()
    private var keys = emptyList<String>()

    override fun flag(key: String) = flags[key]
    override fun putFlag(key: String, value: Boolean) { flags[key] = value }
    override fun removeFlag(key: String) { flags.remove(key) }
    override fun number(key: String) = numbers[key]
    override fun putNumber(key: String, value: Float) { numbers[key] = value }
    override fun order() = keys
    override fun putOrder(keys: List<String>) { this.keys = keys }
}

/** The order of the item choices after [key] is chosen: newest last, at most [cap]; and those that fall out. */
internal fun touchRecent(order: List<String>, key: String, cap: Int = ITEM_CAP): Pair<List<String>, List<String>> {
    val next = order.filter { it != key } + key
    val dropped = next.size - cap
    return if (dropped > 0) next.drop(dropped) to next.take(dropped) else next to emptyList()
}

/** The remembered choices over a store: global ones and the capped item ones. */
internal class RememberedChoices(private val store: RememberedStore, private val cap: Int = ITEM_CAP) {
    fun flag(key: String): Boolean? = store.flag(key)
    fun setFlag(key: String, value: Boolean) = store.putFlag(key, value)
    fun number(key: String): Float? = store.number(key)
    fun setNumber(key: String, value: Float) = store.putNumber(key, value)

    fun itemFlag(key: String): Boolean? = store.flag(itemKey(key))

    /** Stores an item choice as the newest one, forgetting the oldest past the cap. */
    fun setItemFlag(key: String, value: Boolean) {
        store.putFlag(itemKey(key), value)
        val (order, dropped) = touchRecent(store.order(), key, cap)
        dropped.forEach { store.removeFlag(itemKey(it)) }
        store.putOrder(order)
    }

    private fun itemKey(key: String) = "item:$key"
}

/** A short print of a message that survives reloads (their ids are new on each load), as the web's activityViewId. */
internal fun messageFingerprint(role: String, text: String): String {
    val trimmed = text.trim()
    var hash = 0
    for (c in trimmed) hash = hash * 31 + c.code
    return "$role:${trimmed.length}:$hash"
}

/** The item key of one part of a message in a conversation, or null when there is nowhere stable to keep it. */
internal fun messageItemKey(conversation: String?, message: String?, part: String): String? =
    if (conversation.isNullOrBlank() || message.isNullOrBlank()) null else "$conversation/$message/$part"

/** The choices of the app; outside the app (previews, tests) they live in memory. */
internal val LocalRememberedChoices = staticCompositionLocalOf<RememberedChoices?> { null }

/** The open conversation («engine:id»), so a message's choices are kept per conversation; null for a new chat. */
/** What starts folded while the owner has not chosen yet (the Chat settings). */
internal data class StartFolded(val queue: Boolean = true, val otherQuotas: Boolean = true)

internal val LocalStartFolded = staticCompositionLocalOf { StartFolded() }

internal val LocalRememberedConversation = staticCompositionLocalOf<String?> { null }

/** The message being drawn (its fingerprint), or null while it streams and its text still changes. */
internal val LocalRememberedMessage = staticCompositionLocalOf<String?> { null }

@Composable
internal fun rememberedChoices(): RememberedChoices {
    LocalRememberedChoices.current?.let { return it }
    val context = LocalContext.current.applicationContext
    return remember(context) { RememberedChoices(PrefsRememberedStore(context)) }
}

/** A switch that writes through to the store; the owner's choice wins over [default] once made. */
@Stable
private class PersistentFlag(
    private var load: () -> Boolean?,
    private var save: ((Boolean) -> Unit)?,
    private var default: Boolean,
) : MutableState<Boolean> {
    private val chosen = mutableStateOf(load())

    override var value: Boolean
        get() = chosen.value ?: default
        set(v) {
            chosen.value = v
            save?.invoke(v)
        }

    override fun component1() = value
    override fun component2(): (Boolean) -> Unit = { value = it }

    /**
     * Points the switch at a new key. A choice made while there was no key (a message still streaming) is kept
     * under the first real key; otherwise the new key's choice is read.
     */
    fun rebind(newLoad: () -> Boolean?, newSave: ((Boolean) -> Unit)?, carry: Boolean) {
        val pending = chosen.value
        load = newLoad
        save = newSave
        if (carry && pending != null && newSave != null) newSave(pending) else chosen.value = newLoad()
    }

    fun follow(newDefault: Boolean) { default = newDefault }
}

/** A global fold or switch remembered under a fixed [key]. */
@Composable
internal fun rememberPersistentBoolean(key: String, default: Boolean): MutableState<Boolean> {
    val choices = rememberedChoices()
    val state = remember(choices, key) { PersistentFlag({ choices.flag(key) }, { choices.setFlag(key, it) }, default) }
    state.follow(default)
    return state
}

/**
 * A fold of one item remembered under [key] (null: only in memory for now), capped with the other items. When the
 * key arrives later (a streaming message that ends) the choice made meanwhile is kept under it.
 */
@Composable
internal fun rememberPersistentItemBoolean(key: String?, default: Boolean): MutableState<Boolean> {
    val choices = rememberedChoices()
    val load: () -> Boolean? = { key?.let(choices::itemFlag) }
    val save: ((Boolean) -> Unit)? = key?.let { k -> { v: Boolean -> choices.setItemFlag(k, v) } }
    val holder = remember(choices) { Bound(PersistentFlag(load, save, default), key) }
    if (holder.key != key) {
        holder.state.rebind(load, save, carry = holder.key == null)
        holder.key = key
    }
    holder.state.follow(default)
    return holder.state
}

private class Bound(val state: PersistentFlag, var key: String?)

/** A fold of one part of the message being drawn, kept per conversation and message. */
@Composable
internal fun rememberMessageBoolean(part: String, default: Boolean = false): MutableState<Boolean> =
    rememberPersistentItemBoolean(messageItemKey(LocalRememberedConversation.current, LocalRememberedMessage.current, part), default)

/** A remembered number, such as a font size, under a fixed [key]. */
@Composable
internal fun rememberPersistentFloat(key: String, default: Float): MutableState<Float> {
    val choices = rememberedChoices()
    return remember(choices, key) {
        val chosen = mutableStateOf(choices.number(key) ?: default)
        object : MutableState<Float> {
            override var value: Float
                get() = chosen.value
                set(v) {
                    chosen.value = v
                    choices.setNumber(key, v)
                }

            override fun component1() = value
            override fun component2(): (Float) -> Unit = { value = it }
        }
    }
}

/** The key of a message's remembered folds: its fingerprint, or null while it streams. */
internal fun dev.sergiomoral.loro.data.ChatMessage.rememberedKey(): String? =
    if (isStreaming) null else messageFingerprint(role.name, text)
