package dev.sergiomoral.loro.ui.theme

import org.junit.Assert.assertEquals
import org.junit.Assert.assertTrue
import org.junit.Test

class ThemeCatalogTest {
    @Test
    fun catalogsHaveExpectedCountsAndUniqueIds() {
        assertEquals(10, LoroColorThemes.size)
        assertEquals(10, LoroColorThemes.map { it.id }.distinct().size)
        assertEquals(10, LoroColorThemes.map { it.icon }.distinct().size)
        assertEquals(LoroParrotBrandIcon, voxColorThemeFor("loro").icon)

        assertEquals(10, LoroFontThemes.size)
        assertEquals(10, LoroFontThemes.map { it.id }.distinct().size)

        assertEquals(6, LoroStylePresets.size)
        assertEquals(6, LoroStylePresets.map { it.id }.distinct().size)

        assertEquals(10, LoroBrandIcons.size)
        assertEquals(10, LoroBrandIcons.map { it.id }.distinct().size)
        assertEquals(LoroParrotBrandIcon, voxBrandIconFor("loro").icon)
        assertEquals("Loro", voxBrandIconFor("loro").label)
    }

    @Test
    fun theParrotIconDrawsTheCrestHeadBeakAndEyes() {
        assertEquals(4, LoroParrotBrandIcon.root.size)
        assertEquals(24f, LoroParrotBrandIcon.viewportWidth)
    }

    @Test
    fun wideFontsAreShrunkAndTheOriginalIsNot() {
        assertEquals(1f, voxFontThemeFor("loro").sizeScale)
        listOf("jetbrains", "fira", "retro_crt").forEach { id ->
            assertTrue("$id should be smaller", voxFontThemeFor(id).sizeScale < 0.9f)
        }
        LoroFontThemes.forEach { assertTrue(it.id, it.sizeScale in 0.8f..1f) }
    }

    @Test
    fun allPresetsReferenceValidPalettesAndFonts() {
        val paletteIds = LoroColorThemes.map { it.id }.toSet()
        val fontIds = LoroFontThemes.map { it.id }.toSet()
        LoroStylePresets.forEach { preset ->
            assertTrue("Missing palette ${preset.paletteId}", preset.paletteId in paletteIds)
            assertTrue("Missing font ${preset.fontId}", preset.fontId in fontIds)
            assertTrue("Invalid mode ${preset.themeMode}", preset.themeMode == "dark" || preset.themeMode == "light")
        }
    }
}
