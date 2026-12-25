package dev.sergiomoral.loro.util

import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.setValue
import dev.sergiomoral.loro.data.KnownModelNames
import dev.sergiomoral.loro.data.ModelItem

/**
 * A model is shown with the name its engine gives it, never one made up by Loro. Pickers bring the list; cards,
 * histories and notices only hold an id, so the names seen are kept here (and by the server, `/models/names`).
 */
object ModelNames {
    private var known by mutableStateOf(KnownModelNames())

    fun learn(more: KnownModelNames) = synchronized(this) {
        val next = KnownModelNames(known.names + more.names, known.aliases + more.aliases)
        if (next != known) known = next
    }

    fun learn(models: List<ModelItem>) {
        val real = models.filter { it.id != "default" }
        learn(KnownModelNames(real.associate { it.id to it.name }, real.filter { it.alias.isNotEmpty() }.associate { it.alias to it.id }))
    }

    /** For the tests: the names are shared by the whole app. */
    internal fun forget() = synchronized(this) { known = KnownModelNames() }

    /** What already ran: the exact model of that id. */
    fun of(id: String): String = known.names[id] ?: id

    /** A setting still in force: an alias («opus») is the model its engine points it at today. */
    fun current(id: String): String = of(known.aliases[id] ?: id)

    /** The id in [models] that holds what was saved as [id], which may be an alias. */
    fun pinned(models: List<ModelItem>, id: String): String =
        models.firstOrNull { it.alias.isNotEmpty() && it.alias == id }?.id ?: id

    /**
     * The model a form goes on with once an engine's list arrives (null: it could not be loaded). The one the task was
     * saved with stays while its engine does, listed or not: a list may be the short one the server gives when the engine
     * does not answer. Another engine's model means nothing to this one.
     */
    fun kept(models: List<ModelItem>?, id: String, sameEngine: Boolean): String {
        val found = pinned(models.orEmpty(), id)
        return if (sameEngine || models.orEmpty().any { it.id == found }) found else ""
    }
}
