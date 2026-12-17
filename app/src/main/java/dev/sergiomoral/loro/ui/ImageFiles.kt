package dev.sergiomoral.loro.ui

private val IMAGE_PATH = Regex("""[^\n]+\.(png|jpe?g|gif|webp|bmp)""", RegexOption.IGNORE_CASE)

/** A single path or name of an image the full-screen viewer can draw. */
internal fun isImagePath(path: String): Boolean = IMAGE_PATH.matches(path.trim())

/** Largest side decoded for the viewer: bigger bitmaps cannot be drawn. */
internal fun imageSampleSize(width: Int, height: Int, limit: Int = 4096): Int {
    var sample = 1
    while (maxOf(width, height) / sample > limit) sample *= 2
    return sample
}
