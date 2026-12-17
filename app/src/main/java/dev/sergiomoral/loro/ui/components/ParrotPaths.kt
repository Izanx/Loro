package dev.sergiomoral.loro.ui.components

import androidx.compose.ui.geometry.CornerRadius
import androidx.compose.ui.geometry.Offset
import androidx.compose.ui.geometry.Size
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.graphics.PathFillType
import androidx.compose.ui.graphics.drawscope.DrawScope
import androidx.compose.ui.graphics.drawscope.translate
import androidx.compose.ui.graphics.vector.PathParser
import dev.sergiomoral.loro.ui.theme.LoroParrotGlyph

/**
 * The one-ink head ([LoroParrotGlyph]) in the same 24-unit coordinates as the web and the menu bar, which live voice
 * moves with its audio ([LoroAnimatedBot]). The chat draws the colour logo instead ([ColorParrot]).
 */
internal class ParrotPaths {
    private val crestAndEars = PathParser().parsePathString(LoroParrotGlyph.CREST_AND_EARS).toPath()
    private val head = PathParser().parsePathString(LoroParrotGlyph.HEAD).toPath().apply { fillType = PathFillType.EvenOdd }
    private val beak = PathParser().parsePathString(LoroParrotGlyph.BEAK).toPath()

    fun draw(
        scope: DrawScope,
        tint: Color,
        eyeHeight: Float,
        look: Offset,
        leftEyeScale: Float = 1f,
        beakShift: Float = 0f,
        eyeTint: Color = tint,
    ) = with(scope) {
        drawPath(crestAndEars, tint)
        drawPath(head, tint)
        translate(top = beakShift) { drawPath(beak, tint) }
        drawEye(LoroParrotGlyph.LEFT_EYE_X, eyeHeight * leftEyeScale, look, eyeTint)
        drawEye(LoroParrotGlyph.RIGHT_EYE_X, eyeHeight, look, eyeTint)
    }

    private fun DrawScope.drawEye(x: Float, height: Float, look: Offset, tint: Color) {
        val top = LoroParrotGlyph.EYE_TOP + (LoroParrotGlyph.EYE_HEIGHT - height) / 2f
        drawRoundRect(
            tint,
            topLeft = Offset(x, top) + look,
            size = Size(LoroParrotGlyph.EYE_WIDTH, height),
            cornerRadius = CornerRadius(LoroParrotGlyph.EYE_WIDTH / 2f),
        )
    }
}
