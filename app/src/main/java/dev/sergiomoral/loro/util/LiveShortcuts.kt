package dev.sergiomoral.loro.util

import android.content.ComponentName
import android.content.Context
import android.content.Intent
import androidx.core.content.pm.ShortcutInfoCompat
import androidx.core.content.pm.ShortcutManagerCompat
import androidx.core.graphics.drawable.IconCompat
import dev.sergiomoral.loro.R
import dev.sergiomoral.loro.ui.i18n.tr

/**
 * The doors into Live from outside the app: the Quick Settings tile and the launcher shortcut.
 * Both go through an alias that no other app can start, so nobody else can open the microphone.
 */
object LiveShortcuts {
    private const val ALIAS = "dev.sergiomoral.loro.StartLive"

    fun intent(context: Context): Intent = Intent(Intent.ACTION_VIEW)
        .setComponent(ComponentName(context.packageName, ALIAS))
        .addFlags(Intent.FLAG_ACTIVITY_NEW_TASK or Intent.FLAG_ACTIVITY_SINGLE_TOP or Intent.FLAG_ACTIVITY_CLEAR_TOP)

    fun asksForLive(intent: Intent?): Boolean = intent?.component?.className == ALIAS

    fun publish(context: Context) {
        val shortcut = ShortcutInfoCompat.Builder(context, "live")
            .setShortLabel(tr("Talk"))
            .setLongLabel(tr("Talk to Loro"))
            .setIcon(IconCompat.createWithResource(context, R.mipmap.ic_launcher))
            .setIntent(intent(context))
            .build()
        runCatching { ShortcutManagerCompat.pushDynamicShortcut(context, shortcut) }
    }
}
