package dev.sergiomoral.loro.ui.components

import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.automirrored.rounded.WrapText
import androidx.compose.material.icons.rounded.AttachFile
import androidx.compose.material.icons.rounded.CleaningServices
import androidx.compose.material.icons.rounded.Fullscreen
import androidx.compose.material.icons.rounded.History
import androidx.compose.material.icons.rounded.Palette
import androidx.compose.material.icons.rounded.RestartAlt
import androidx.compose.material.icons.rounded.Search
import androidx.compose.material.icons.rounded.VerticalAlignBottom
import androidx.compose.ui.graphics.vector.ImageVector

internal enum class TerminalTool(val label: String, val icon: ImageVector) {
    Search("Search the output", Icons.Rounded.Search),
    Wrap("Wrap long lines", Icons.AutoMirrored.Rounded.WrapText),
    Highlight("Highlight errors and warnings", Icons.Rounded.Palette),
    End("Go to the end", Icons.Rounded.VerticalAlignBottom),
    History("Recent commands", Icons.Rounded.History),
    Attach("Insert a file or screenshot", Icons.Rounded.AttachFile),
    Clear("Clear the screen", Icons.Rounded.CleaningServices),
    Restart("Restart this terminal", Icons.Rounded.RestartAlt),
    FullScreen("Full screen", Icons.Rounded.Fullscreen),
}
