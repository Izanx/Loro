package dev.sergiomoral.loro.ui.components

import androidx.compose.ui.graphics.vector.PathParser
import dev.sergiomoral.loro.ui.ParrotState
import dev.sergiomoral.loro.ui.avatarHasBubble
import dev.sergiomoral.loro.ui.theme.LoroBrandIcons
import dev.sergiomoral.loro.ui.theme.LoroParrotBrandIcon
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertNotEquals
import org.junit.Assert.assertTrue
import org.junit.Test

/** C-73: the chat's avatar is the colour logo (branding/loro-cabeza.svg) with the poses of loro-estados.html. */
class ColorParrotTest {
    private fun hex(argb: Long) = "#%06X".format(argb and 0xFFFFFF)

    @Test
    fun theAvatarHasTheColoursOfTheLogo() {
        val colours = ColorParrotLayers.map { hex(it.argb) }.toSet()
        val logo = setOf(
            "#FFFFFF", "#C3CED9", "#18202A", "#3DD9F5", "#F29E1B", "#FBBF24", "#FCD34D", "#D98207",
            "#1FB0D2", "#EF3B36", "#22B45F",
        )
        assertEquals(logo, colours)
        val crest = ColorParrotLayers.filter { it.part == ParrotPart.CREST }.associate { it.name to hex(it.argb) }
        assertEquals(
            mapOf("feather-yellow" to "#FBBF24", "feather-blue" to "#1FB0D2", "feather-red" to "#EF3B36", "feather-green" to "#22B45F"),
            crest,
        )
        assertEquals("#F87171", hex(PARROT_ERROR_EYES))
    }

    @Test
    fun everyLayerOfTheLogoIsThereAndItsPathsParse() {
        assertEquals(17, ColorParrotLayers.size)
        assertEquals(ColorParrotLayers.size, ColorParrotLayers.map { it.name }.toSet().size)
        val count = ParrotPart.entries.associateWith { part -> ColorParrotLayers.count { it.part == part } }
        assertEquals(
            mapOf(
                ParrotPart.EARS to 4, ParrotPart.HEAD to 1, ParrotPart.VISOR to 1, ParrotPart.EYE_LEFT to 1, ParrotPart.EYE_RIGHT to 1,
                ParrotPart.BEAK_LOWER to 1, ParrotPart.BEAK_TOP to 4, ParrotPart.CREST to 4,
            ),
            count,
        )
        val paths = ColorParrotLayers.mapNotNull { (it.shape as? ParrotShape.Svg)?.d }
        assertEquals(9, paths.size)
        paths.forEach { d -> assertTrue(d, PathParser().parsePathString(d).toNodes().size > 3) }
    }

    @Test
    fun everyAdornmentParsesAndBelongsToItsPose() {
        assertEquals(ParrotState.entries.toSet() - setOf(ParrotState.IDLE, ParrotState.TALKING), ColorParrotMarks.keys)
        ColorParrotMarks.values.flatten().forEach { part ->
            assertTrue(part.d, PathParser().parsePathString(part.d).toNodes().size > 1)
            assertTrue(part.stroke >= 0f)
        }
        assertEquals("#F87171", hex(ColorParrotMarks.getValue(ParrotState.ERROR).first().argb))
    }

    @Test
    fun everyPoseKeepsItsOwnStillPostureWithReducedMotion() {
        val stills = ParrotState.entries.map { it.still() to ColorParrotMarks[it] }
        assertEquals(ParrotState.entries.size, stills.distinct().size)
        assertTrue(ParrotState.DONE.still().leftEye < 1f)
        assertTrue(ParrotState.QUOTA.still().leftEye < ParrotState.DONE.still().leftEye)
    }

    @Test
    fun everyPoseMovesWhenAnimated() {
        ParrotState.entries.forEach { state ->
            val frames = (0..40).map { state.frame(it * 97f) }.toSet()
            assertTrue(state.name, frames.size > 5)
        }
    }

    @Test
    fun doneHopsOnceAndLands() {
        assertEquals(0f, ParrotState.DONE.frame(0f).dy, 0.001f)
        assertTrue(ParrotState.DONE.frame(PARROT_DONE_MS * .2f).dy < -20f)
        assertEquals(ParrotState.DONE.frame(PARROT_DONE_MS.toFloat()), ParrotState.DONE.frame(PARROT_DONE_MS * 3f))
    }

    @Test
    fun errorShakesAndQuotaSleeps() {
        assertNotEquals(0f, ParrotState.ERROR.frame(2200 * .16f).dx)
        assertEquals(ParrotState.QUOTA.still().leftEye, ParrotState.QUOTA.frame(1234f).leftEye, 0f)
    }

    @Test
    fun keyframesEaseBetweenStops() {
        assertEquals(0f, key(0f, 0f to 0f, .5f to 10f, 1f to 0f), 0f)
        assertEquals(10f, key(.5f, 0f to 0f, .5f to 10f, 1f to 0f), 0f)
        assertEquals(5f, key(.25f, 0f to 0f, .5f to 10f, 1f to 0f), 0.001f)
        assertEquals(.25f, phase(1250f, 1000), 0.001f)
        // Before its delay a loop waits at its first keyframe (CSS fill-mode «both»); it does not wrap to its end.
        assertEquals(0f, phase(0f, 1000, 250f), 0f)
        assertEquals(0f, phase(249f, 1000, 250f), 0f)
        assertEquals(.5f, phase(750f, 1000, 250f), 0.001f)
    }

    @Test
    fun aPoseStartedFromZeroBeginsItsAdornmentsInOrder() {
        // The clock is keyed by the pose (ColorParrot), so a new pose reads its frames from 0: the dots come one by one...
        val dots = ParrotState.THINKING.frame(0f).parts
        assertEquals(listOf(0f, 0f, 0f), dots.map { it.alpha })
        assertEquals(0f, ParrotState.THINKING.frame(249f).parts[1].alpha, 0f)
        assertEquals(0f, ParrotState.THINKING.frame(499f).parts[2].alpha, 0f)
        assertTrue(ParrotState.THINKING.frame(100f).parts[0].alpha > 0f)
        assertTrue(ParrotState.THINKING.frame(600f).parts[2].alpha > 0f)
        // ...the hourglass starts whole and upright, with its top sand full...
        val hourglass = ParrotState.WAITING.frame(0f)
        assertEquals(0f, hourglass.adornment.rotation, 0f)
        assertEquals(1f, hourglass.parts[1].scaleY, 0f)
        // ...the waves and the «z» wait for their turn too, and «done» starts on its first frame.
        assertEquals(listOf(0f, 0f, 0f), ParrotState.LISTENING.frame(0f).parts.map { it.alpha })
        assertEquals(0f, ParrotState.LISTENING.frame(199f).parts[1].alpha, 0f)
        assertEquals(0f, ParrotState.QUOTA.frame(999f).parts[1].alpha, 0f)
        assertEquals(0f, ParrotState.QUOTA.frame(1999f).parts[2].alpha, 0f)
        assertEquals(0f, ParrotState.DONE.frame(0f).parts.sumOf { it.alpha.toDouble() }.toFloat(), 0f)
    }

    @Test
    fun theOutlineFramesHeadEarsAndCrestWithTheLogoInk() {
        assertEquals(setOf(ParrotPart.EARS, ParrotPart.HEAD, ParrotPart.CREST), ParrotOutlineParts)
        assertEquals("#18202A", hex(PARROT_OUTLINE_ARGB))
        assertEquals("#18202A", hex(ColorParrotLayers.first { it.part == ParrotPart.VISOR }.argb))
        assertTrue(PARROT_OUTLINE_ALPHA in 0.3f..0.7f)
        // About 1 dp at 26 dp: the head box is 349 units high, and only the outer half of the stroke shows.
        val visibleDp = PARROT_OUTLINE_WIDTH / 2f / (349f / 26f)
        assertTrue(visibleDp.toString(), visibleDp in 0.8f..1.3f)
        // The outline never changes the logo's own colours: the fills are still there, drawn on top of it.
        assertTrue(ColorParrotLayers.any { it.part == ParrotPart.HEAD && hex(it.argb) == "#FFFFFF" })
    }

    @Test
    fun onlyAnotherIconGoesInABubbleAndTheParrotGoesBare() {
        assertFalse(avatarHasBubble(LoroParrotBrandIcon))
        val others = LoroBrandIcons.filter { it.id != "loro" }
        assertTrue(others.isNotEmpty())
        others.forEach { assertTrue(it.id, avatarHasBubble(it.icon)) }
    }
}
