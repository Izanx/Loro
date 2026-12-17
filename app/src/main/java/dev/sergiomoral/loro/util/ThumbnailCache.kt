package dev.sergiomoral.loro.util

/**
 * The most recent thumbnails already decoded, by address: a list that scrolls out and back must not download and decode
 * every image again (ADV-11). Least recently used goes first; [limit] entries at most.
 */
class ThumbnailCache<T : Any>(private val limit: Int) {
    private val entries = object : LinkedHashMap<String, T>(16, 0.75f, true) {
        override fun removeEldestEntry(eldest: MutableMap.MutableEntry<String, T>?): Boolean = size > limit
    }

    @Synchronized fun get(key: String): T? = entries[key]

    @Synchronized fun put(key: String, value: T) {
        entries[key] = value
    }

    @Synchronized fun size(): Int = entries.size
}

/** The sampling that brings an image of [width]×[height] to about [target] pixels on its longest side, never below 1. */
fun sampleSizeFor(width: Int, height: Int, target: Int = 512): Int {
    var sample = 1
    val longest = maxOf(width, height)
    while (longest / (sample * 2) >= target) sample *= 2
    return sample
}
