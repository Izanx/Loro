package dev.sergiomoral.loro.ui.components

import dev.sergiomoral.loro.ui.i18n.tr
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.rounded.Cloud
import androidx.compose.material.icons.rounded.Dns
import androidx.compose.material.icons.rounded.Home
import androidx.compose.material.icons.rounded.LaptopMac
import androidx.compose.material.icons.rounded.Terminal
import androidx.compose.material.icons.rounded.Work
import androidx.compose.material3.Icon
import androidx.compose.runtime.Composable
import androidx.compose.ui.Modifier
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.graphics.SolidColor
import androidx.compose.ui.graphics.vector.ImageVector
import androidx.compose.ui.graphics.vector.PathParser
import androidx.compose.ui.unit.dp

data class ServerIconOption(val id: String, val label: String)

val SERVER_ICON_OPTIONS = listOf(
    ServerIconOption("mac", "Mac"),
    ServerIconOption("linux", "Linux"),
    ServerIconOption("windows", "Windows"),
    ServerIconOption("server", "Server"),
    ServerIconOption("laptop", "Laptop"),
    ServerIconOption("cloud", "Cloud"),
    ServerIconOption("terminal", "Terminal"),
    ServerIconOption("home", "Home"),
    ServerIconOption("work", "Work"),
)

private fun vectorFromSvgPath(name: String, pathData: String): ImageVector =
    ImageVector.Builder(
        name = name,
        defaultWidth = 24.dp,
        defaultHeight = 24.dp,
        viewportWidth = 24f,
        viewportHeight = 24f,
    ).addPath(
        pathData = PathParser().parsePathString(pathData).toNodes(),
        fill = SolidColor(Color.White),
    ).build()

private val AppleVector: ImageVector by lazy {
    vectorFromSvgPath(
        "ServerMac",
        "M18.71 19.5c-.83 1.24-1.71 2.45-3.05 2.47-1.34.03-1.77-.79-3.29-.79-1.53 0-2 .77-3.27.82-1.31.05-2.3-1.32-3.14-2.53C4.25 17 2.94 12.45 4.7 9.39c.87-1.52 2.43-2.48 4.12-2.51 1.28-.02 2.5.87 3.29.87.78 0 2.26-1.07 3.81-.91.65.03 2.47.26 3.64 1.98-.09.06-2.17 1.28-2.15 3.81.03 3.02 2.65 4.03 2.68 4.04-.03.07-.42 1.44-1.38 2.83M13 3.5c.73-.83 1.94-1.46 2.94-1.5.13 1.17-.34 2.35-1.04 3.19-.69.85-1.83 1.51-2.95 1.42-.15-1.15.41-2.35 1.05-3.11z",
    )
}

private val LinuxVector: ImageVector by lazy {
    vectorFromSvgPath(
        "ServerLinux",
        "M12 2c-2.2 0-3.6 1.7-3.6 4.1 0 1.4.4 2.6-.5 3.9-1.2 1.8-2.4 3.7-2.4 6 0 1.8.8 3.1 2 3.8-.3.5-.5 1.2.4 1.5 1 .3 2.2-.2 2.6-.8.5.2 1 .3 1.5.3s1-.1 1.5-.3c.4.6 1.6 1.1 2.6.8.9-.3.7-1 .4-1.5 1.2-.7 2-2 2-3.8 0-2.3-1.2-4.2-2.4-6-.9-1.3-.5-2.5-.5-3.9C15.6 3.7 14.2 2 12 2zm-1.4 3.6c.4 0 .7.4.7.9s-.3.9-.7.9-.7-.4-.7-.9.3-.9.7-.9zm2.8 0c.4 0 .7.4.7.9s-.3.9-.7.9-.7-.4-.7-.9.3-.9.7-.9zm-1.4 2c.9 0 1.7.5 1.7 1 0 .4-.8.9-1.7.9s-1.7-.5-1.7-.9c0-.5.8-1 1.7-1z",
    )
}

private val WindowsVector: ImageVector by lazy {
    vectorFromSvgPath(
        "ServerWindows",
        "M3 5.5L10.5 4.4V11.4H3V5.5ZM11.5 4.25L21 2.9V11.4H11.5V4.25ZM3 12.6H10.5V19.6L3 18.5V12.6ZM11.5 12.6H21V21.1L11.5 19.75V12.6Z",
    )
}

fun serverIconVector(iconId: String): ImageVector = when (iconId) {
    "mac" -> AppleVector
    "linux" -> LinuxVector
    "windows" -> WindowsVector
    "laptop" -> Icons.Rounded.LaptopMac
    "cloud" -> Icons.Rounded.Cloud
    "terminal" -> Icons.Rounded.Terminal
    "home" -> Icons.Rounded.Home
    "work" -> Icons.Rounded.Work
    else -> Icons.Rounded.Dns
}

@Composable
fun ServerNodeIcon(
    iconId: String,
    tint: Color,
    modifier: Modifier = Modifier,
    contentDescription: String? = null,
) {
    Icon(
        imageVector = serverIconVector(iconId),
        contentDescription = contentDescription?.let { tr(it) },
        tint = tint,
        modifier = modifier,
    )
}
