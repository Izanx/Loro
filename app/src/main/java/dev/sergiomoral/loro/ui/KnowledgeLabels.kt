package dev.sergiomoral.loro.ui

import androidx.compose.runtime.staticCompositionLocalOf

/** The name of a memory category; one this version does not know (a newer server) shows its own name. */
internal fun memoryCategoryLabel(id: String): String = MEMORY_CATEGORIES.firstOrNull { it.first == id }?.second ?: id

/** The files a memory may be outdated for: at most three, then how many more («a, b, c +2»). */
internal fun changedFilesText(paths: List<String>): String =
    paths.take(CHANGED_FILES_SHOWN).joinToString(", ") + if (paths.size > CHANGED_FILES_SHOWN) " +${paths.size - CHANGED_FILES_SHOWN}" else ""

private const val CHANGED_FILES_SHOWN = 3

/** «Still valid» on a memory that may be outdated; provided by the activity (the screen keeps its signature). */
internal val LocalMemoryConfirm = staticCompositionLocalOf<(String) -> Unit> { {} }
