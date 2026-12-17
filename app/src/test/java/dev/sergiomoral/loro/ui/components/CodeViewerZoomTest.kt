package dev.sergiomoral.loro.ui.components

import org.junit.Assert.assertEquals
import org.junit.Test

class CodeViewerZoomTest {

    @Test
    fun `stepCodeFontSp clamps within min and max bounds`() {
        assertEquals(CODE_ZOOM_MIN_SP, stepCodeFontSp(CODE_ZOOM_MIN_SP, -CODE_ZOOM_STEP_SP), 0.001f)
        assertEquals(CODE_ZOOM_MAX_SP, stepCodeFontSp(CODE_ZOOM_MAX_SP, CODE_ZOOM_STEP_SP), 0.001f)
        assertEquals(13.5f, stepCodeFontSp(12f, CODE_ZOOM_STEP_SP), 0.001f)
    }

    @Test
    fun `scaleCodeFontSp ignores invalid factors and clamps valid pinch zoom`() {
        assertEquals(12f, scaleCodeFontSp(12f, 0f), 0.001f)
        assertEquals(12f, scaleCodeFontSp(12f, Float.NaN), 0.001f)
        assertEquals(18f, scaleCodeFontSp(12f, 1.5f), 0.001f)
        assertEquals(CODE_ZOOM_MAX_SP, scaleCodeFontSp(20f, 2f), 0.001f)
        assertEquals(CODE_ZOOM_MIN_SP, scaleCodeFontSp(10f, 0.5f), 0.001f)
    }

    @Test
    fun `buildWrappedLineNumbers falls back to sequential lines without layout`() {
        assertEquals("1\n2\n3", buildWrappedLineNumbers("a\nb\nc", null))
        assertEquals("1", buildWrappedLineNumbers("", null))
    }
}
