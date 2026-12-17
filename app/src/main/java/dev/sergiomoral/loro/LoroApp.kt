package dev.sergiomoral.loro

import android.app.Application
import android.content.Context

/**
 * Reads the preference files the first screen needs on a background thread, as the process starts. Android keeps a
 * preference file in memory after its first read, so the reads the UI does later on the main thread no longer wait for
 * the disk (a slow phone could otherwise freeze the first frame).
 */
class LoroApp : Application() {
    override fun onCreate() {
        super.onCreate()
        Thread {
            WARM_PREFERENCES.forEach { name -> getSharedPreferences(name, Context.MODE_PRIVATE).all }
        }.apply { name = "loro-prefs-warmup"; isDaemon = true }.start()
    }

    private companion object {
        val WARM_PREFERENCES = listOf(
            "loro_ui", "loro_drafts", "loro_my_chat", "loro_conversation_views", "loro_sort", "loro_relay", "loro_queue", "loro_orchestrator",
        )
    }
}
