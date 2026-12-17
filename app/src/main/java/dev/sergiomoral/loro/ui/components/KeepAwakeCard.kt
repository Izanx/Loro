package dev.sergiomoral.loro.ui.components

import androidx.compose.runtime.Composable
import androidx.compose.runtime.LaunchedEffect
import dev.sergiomoral.loro.data.KeepAwakeSetting
import dev.sergiomoral.loro.data.ServerNode

@Composable
internal fun KeepAwakeCard(
    node: ServerNode,
    connected: Boolean,
    setting: KeepAwakeSetting?,
    load: () -> Unit,
    onChange: (Boolean) -> Unit,
) {
    LaunchedEffect(node, connected) { if (connected) load() }
    // An older server has no such setting: nothing to show.
    if (setting == null || !connected) return
    SettingsCard {
        SwitchRow(
            title = "Keep this computer awake",
            subtitle = "Stops it from sleeping when idle so you can reach Loro at any time. The screens may still turn off, and a laptop uses more battery",
            checked = setting.enabled && setting.available,
            onCheckedChange = { if (setting.available) onChange(it) },
        )
        if (!setting.available) SettingsNote("This computer has no way to do it (on Linux it needs systemd-inhibit).")
    }
}
