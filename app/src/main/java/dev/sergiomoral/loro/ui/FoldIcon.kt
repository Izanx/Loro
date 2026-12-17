package dev.sergiomoral.loro.ui

import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.rounded.ChevronRight
import androidx.compose.material.icons.rounded.ExpandMore
import androidx.compose.ui.graphics.vector.ImageVector

/**
 * The arrow of everything that folds, with one rule for the whole app: it shows the STATE, as the folders of a file
 * explorer do. Open: pointing down (the content hangs under it). Closed: pointing right.
 */
fun foldIcon(open: Boolean): ImageVector = if (open) Icons.Rounded.ExpandMore else Icons.Rounded.ChevronRight
