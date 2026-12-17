package dev.sergiomoral.loro.ui.theme

import androidx.compose.ui.graphics.Color
import androidx.compose.ui.graphics.luminance
import org.junit.Assert.assertTrue
import org.junit.Test

/** ADU-11: the colours the app writes as text keep WCAG AA (4.5:1) over the surfaces they are drawn on, in every palette. */
class PaletteContrastTest {
    private fun ratio(a: Color, b: Color): Double {
        val (hi, lo) = listOf(a.luminance(), b.luminance()).sortedDescending()
        return (hi + 0.05) / (lo + 0.05)
    }

    private fun failuresOf(id: String, mode: String, p: LoroPalette): List<String> {
        val surfaces = listOf("bg" to p.bg, "surfaceLow" to p.surfaceLow, "container" to p.surfaceContainer)
        val texts = listOf("blue" to p.blue, "violet" to p.violet, "teal" to p.teal, "success" to p.success,
            "warning" to p.warning, "error" to p.error, "text" to p.text, "textMuted" to p.textMuted)
        val pairs = texts.flatMap { (tn, tc) -> surfaces.map { (sn, sc) -> Triple("$tn on $sn", tc, sc) } } +
            Triple("onErrorContainer", p.onErrorContainer, p.errorContainer)
        return pairs.map { (name, a, b) -> name to ratio(a, b) }.filter { it.second < 4.5 }
            .map { "$id $mode ${it.first} = ${"%.2f".format(it.second)}" }
    }

    @Test fun accentsAndErrorReadOnTheCommonSurfaces() {
        val failures = LoroColorThemes.flatMap { listOf(failuresOf(it.id, "dark", it.dark), failuresOf(it.id, "light", it.light)).flatten() }
        assertTrue(failures.joinToString("\n"), failures.isEmpty())
    }
}
