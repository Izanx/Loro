package dev.sergiomoral.loro.ui

import android.content.Context

/** Where each conversation was left (MOV-11): the position in the list, so coming back finds the same place. */
class ConversationViews(context: Context) {
    class View(val index: Int, val offset: Int, val atBottom: Boolean)

    private val prefs = context.getSharedPreferences("loro_conversation_views", Context.MODE_PRIVATE)

    fun load(node: String, engine: String, conversationId: String): View? {
        val raw = prefs.getString("$node:$engine:$conversationId", null)
            ?: prefs.getString("$engine:$conversationId", null) ?: return null
        val parts = raw.split(',')
        if (parts.size != 3) return null
        val index = parts[0].toIntOrNull() ?: return null
        val offset = parts[1].toIntOrNull() ?: return null
        return View(index, offset, parts[2] == "1").takeIf { index >= 0 && offset >= 0 && !it.atBottom }
    }

    fun save(node: String, engine: String, conversationId: String, index: Int, offset: Int, atBottom: Boolean) {
        val legacyKey = "$engine:$conversationId"
        val key = "$node:$legacyKey"
        val editor = prefs.edit().remove(legacyKey)
        if (atBottom) editor.remove(key) else editor.putString(key, "$index,$offset,0")
        // Old conversations are not kept forever: at most the 80 most recently saved places.
        val order = (prefs.getString("order", "") ?: "").split('\n').filter { it.isNotBlank() && it != key && it != legacyKey }.toMutableList()
        if (!atBottom) order.add(key)
        while (order.size > MAX_KEPT) editor.remove(order.removeAt(0))
        editor.putString("order", order.joinToString("\n")).apply()
    }

    private companion object {
        const val MAX_KEPT = 80
    }
}
