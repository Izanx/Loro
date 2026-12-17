package dev.sergiomoral.loro.ui.components

import dev.sergiomoral.loro.data.DiffFileItem

/** CAP-14: a folder of the changed files, with how many there are and the lines added and removed. */
internal class FolderGroup(val folder: String, val files: List<DiffFileItem>, val added: Int, val removed: Int, val measured: Boolean)

/** The files grouped by folder (sorted by name), or one group per folder only when there are two or more of them. */
internal fun folderGroups(files: List<DiffFileItem>, stats: Map<String, Pair<Int, Int>>): List<FolderGroup> {
    fun folderOf(file: DiffFileItem) = file.displayPath.ifBlank { file.path }.substringBeforeLast('/', "")
    val groups = files.groupBy(::folderOf)
    if (groups.size < 2) return emptyList()
    return groups.toSortedMap().map { (folder, list) ->
        val known = list.mapNotNull { stats[it.path] }
        FolderGroup(folder, list, known.sumOf { it.first }, known.sumOf { it.second }, known.isNotEmpty())
    }
}
