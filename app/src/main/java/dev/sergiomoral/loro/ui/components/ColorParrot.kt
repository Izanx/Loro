package dev.sergiomoral.loro.ui.components

import androidx.compose.animation.core.Animatable
import androidx.compose.animation.core.LinearEasing
import androidx.compose.animation.core.animateFloat
import androidx.compose.animation.core.infiniteRepeatable
import androidx.compose.animation.core.rememberInfiniteTransition
import androidx.compose.animation.core.tween
import androidx.compose.foundation.Canvas
import androidx.compose.runtime.Composable
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.saveable.rememberSaveable
import androidx.compose.runtime.setValue
import androidx.compose.ui.Modifier
import androidx.compose.ui.geometry.CornerRadius
import androidx.compose.ui.geometry.Offset
import androidx.compose.ui.geometry.Rect
import androidx.compose.ui.geometry.Size
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.graphics.Paint
import androidx.compose.ui.graphics.Path
import androidx.compose.ui.graphics.PathFillType
import androidx.compose.ui.graphics.StrokeCap
import androidx.compose.ui.graphics.StrokeJoin
import androidx.compose.ui.graphics.drawscope.DrawScope
import androidx.compose.ui.graphics.drawscope.DrawStyle
import androidx.compose.ui.graphics.drawscope.Fill
import androidx.compose.ui.graphics.drawscope.Stroke
import androidx.compose.ui.graphics.drawscope.drawIntoCanvas
import androidx.compose.ui.graphics.drawscope.translate
import androidx.compose.ui.graphics.drawscope.withTransform
import androidx.compose.ui.graphics.vector.PathParser
import dev.sergiomoral.loro.ui.ParrotState

/*
 * C-73: the chat's avatar is the colour logo (branding/loro-cabeza.svg), not the one-ink LoroParrotGlyph. The same
 * layers, shapes and colours as the web's brand.js (COLOR_PARROT, PARROT_MARKS), in the viewBox 20 20 472 400 of
 * branding/loro-estados.html, with that file's animations. test_web_parrot_states.py keeps both in step.
 */

/** One shape of the logo, in its own coordinates. */
internal sealed interface ParrotShape {
    /** A `d` path of the SVG. */
    data class Svg(val d: String) : ParrotShape

    /** An SVG `<ellipse>`, turned by [rotation] degrees about its centre. */
    data class Oval(val cx: Float, val cy: Float, val rx: Float, val ry: Float, val rotation: Float = 0f) : ParrotShape

    /** An SVG `<rect>` with round corners (the eyes). */
    data class Pill(val x: Float, val y: Float, val width: Float, val height: Float, val radius: Float) : ParrotShape
}

/** The animated groups of the logo, like its classes on the web. */
internal enum class ParrotPart { EARS, HEAD, VISOR, EYE_LEFT, EYE_RIGHT, BEAK_LOWER, BEAK_TOP, CREST }

internal data class ParrotLayer(val name: String, val part: ParrotPart, val argb: Long, val shape: ParrotShape)

/** branding/loro-cabeza.svg, layer by layer and in its drawing order. */
internal val ColorParrotLayers = listOf(
    ParrotLayer("ear-l-band", ParrotPart.EARS, 0xFFC3CED9, ParrotShape.Svg("M132 222 L113 230 L113 306 L132 314 Z")),
    ParrotLayer("ear-l", ParrotPart.EARS, 0xFFFFFFFF, ParrotShape.Oval(112f, 268f, 12f, 40f)),
    ParrotLayer("ear-r-band", ParrotPart.EARS, 0xFFC3CED9, ParrotShape.Svg("M380 222 L399 230 L399 306 L380 314 Z")),
    ParrotLayer("ear-r", ParrotPart.EARS, 0xFFFFFFFF, ParrotShape.Oval(400f, 268f, 12f, 40f)),
    ParrotLayer(
        "head", ParrotPart.HEAD, 0xFFFFFFFF,
        ParrotShape.Svg(
            "M129 252 C129 182 185 138 256 138 C327 138 383 182 383 252 L383 296 C383 352 330 383 256 383 " +
                "C182 383 129 352 129 296 Z",
        ),
    ),
    ParrotLayer(
        "visor", ParrotPart.VISOR, 0xFF18202A,
        ParrotShape.Svg(
            "M155 238 C155 222 166 213 183 211 C232 207 280 207 329 211 C346 213 356 222 356 238 L356 286 " +
                "C356 302 344 314 326 314 L305 314 L284 302 L228 302 L207 314 L186 314 C168 314 155 302 155 286 Z",
        ),
    ),
    ParrotLayer("eye-l", ParrotPart.EYE_LEFT, 0xFF3DD9F5, ParrotShape.Pill(187f, 240f, 20f, 46f, 10f)),
    ParrotLayer("eye-r", ParrotPart.EYE_RIGHT, 0xFF3DD9F5, ParrotShape.Pill(305f, 240f, 20f, 46f, 10f)),
    ParrotLayer("beak-lower", ParrotPart.BEAK_LOWER, 0xFFF29E1B, ParrotShape.Oval(256f, 308f, 39f, 50f)),
    ParrotLayer(
        "beak-upper", ParrotPart.BEAK_TOP, 0xFFFBBF24,
        ParrotShape.Svg(
            "M217 304 C217 274 234 258 256 258 C278 258 295 274 295 304 C291 318 282 320 275 323 " +
                "C267 327 263 342 256 348 C249 342 245 327 237 323 C230 320 221 318 217 304 Z",
        ),
    ),
    ParrotLayer("beak-shine", ParrotPart.BEAK_TOP, 0xFFFCD34D, ParrotShape.Oval(256f, 287f, 8f, 28f)),
    ParrotLayer("nostril-l", ParrotPart.BEAK_TOP, 0xFFD98207, ParrotShape.Oval(239f, 279f, 3f, 4.5f, 25f)),
    ParrotLayer("nostril-r", ParrotPart.BEAK_TOP, 0xFFD98207, ParrotShape.Oval(273f, 279f, 3f, 4.5f, -25f)),
    ParrotLayer(
        "feather-yellow", ParrotPart.CREST, 0xFFFBBF24,
        ParrotShape.Svg("M300 150 C326 132 352 130 386 133 C378 146 368 151 362 152 L351 145 L356 154 C338 158 318 156 300 150 Z"),
    ),
    ParrotLayer(
        "feather-blue", ParrotPart.CREST, 0xFF1FB0D2,
        ParrotShape.Svg("M258 183 C276 140 316 108 372 79 C373 99 367 111 357 118 L339 118 L350 123 C318 136 282 152 258 183 Z"),
    ),
    ParrotLayer(
        "feather-red", ParrotPart.CREST, 0xFFEF3B36,
        ParrotShape.Svg("M256 184 C250 140 280 100 319 34 C333 56 334 74 329 84 L310 96 L325 95 C300 125 268 150 256 184 Z"),
    ),
    ParrotLayer(
        "feather-green", ParrotPart.CREST, 0xFF22B45F,
        ParrotShape.Svg(
            "M256 184 C228 166 214 126 236 94 C238 106 242 114 244 117 C252 98 264 86 279 76 L282 95 " +
                "C292 70 306 54 319 34 C302 78 264 122 256 184 Z",
        ),
    ),
)

/** The red of the eyes in «error» (loro-estados.html). */
internal const val PARROT_ERROR_EYES = 0xFFF87171

/** One piece of a pose's adornment: [stroke] 0 means filled. */
internal data class MarkPart(val part: String, val argb: Long, val stroke: Float, val d: String)

/**
 * The adornment of each pose (loro-estados.html), larger and simpler so it reads at 24–26 dp: thinking dots, a gear,
 * an hourglass, «?», sound waves, stars, «z» and «!». The same parts as PARROT_MARKS in brand.js.
 */
internal val ColorParrotMarks = mapOf(
    ParrotState.THINKING to listOf(
        MarkPart("dot", 0xFF9AA7B6, 0f, "M46 170A16 16 0 1 0 78 170A16 16 0 1 0 46 170Z"),
        MarkPart("dot", 0xFF9AA7B6, 0f, "M89 136A19 19 0 1 0 127 136A19 19 0 1 0 89 136Z"),
        MarkPart("dot", 0xFF9AA7B6, 0f, "M134 100A22 22 0 1 0 178 100A22 22 0 1 0 134 100Z"),
    ),
    ParrotState.WORKING to listOf(
        MarkPart(
            "gear", 0xFF9AA7B6, 0f,
            "M90.4 64L109.6 64L112.8 78.4A35.2 35.2 0 0 1 124 84.8L138.4 80L148 96L136.8 105.6A35.2 35.2 0 0 1 136.8 118.4" +
                "L148 128L138.4 144L124 139.2A35.2 35.2 0 0 1 112.8 145.6L109.6 160L90.4 160L87.2 145.6A35.2 35.2 0 0 1 76 139.2L61.6 144" +
                "L52 128L63.2 118.4A35.2 35.2 0 0 1 63.2 105.6L52 96L61.6 80L76 84.8A35.2 35.2 0 0 1 87.2 78.4Z" +
                "M116 112A16 16 0 1 0 84 112A16 16 0 1 0 116 112Z",
        ),
    ),
    ParrotState.WAITING to listOf(
        MarkPart("glass", 0xFFC3CED9, 0f, "M68 48C68 88 94 100 94 112C94 124 68 136 68 176H140C140 136 114 124 114 112C114 100 140 88 140 48Z"),
        MarkPart("sand-top", 0xFFFBBF24, 0f, "M76 52H132C132 80 112 94 104 106C96 94 76 80 76 52Z"),
        MarkPart("sand-bottom", 0xFFFBBF24, 0f, "M74 172C78 152 94 142 104 140C114 142 130 152 134 172Z"),
        MarkPart("cap", 0xFF9AA7B6, 0f, "M61 30H147A9 9 0 0 1 147 48H61A9 9 0 0 1 61 30Z"),
        MarkPart("cap", 0xFF9AA7B6, 0f, "M61 176H147A9 9 0 0 1 147 194H61A9 9 0 0 1 61 176Z"),
    ),
    ParrotState.DOUBT to listOf(
        MarkPart("ask", 0xFFFBBF24, 22f, "M76 80C76 56 92 44 110 44C130 44 142 58 142 74C142 98 110 102 110 128"),
        MarkPart("ask", 0xFFFBBF24, 0f, "M97 164A13 13 0 1 0 123 164A13 13 0 1 0 97 164Z"),
    ),
    ParrotState.LISTENING to listOf(
        MarkPart("wave", 0xFF3DD9F5, 12f, "M82 248A24 24 0 0 0 82 288"),
        MarkPart("wave", 0xFF3DD9F5, 12f, "M64 232A44 44 0 0 0 64 304"),
        MarkPart("wave", 0xFF3DD9F5, 12f, "M46 216A64 64 0 0 0 46 320"),
    ),
    ParrotState.DONE to listOf(
        MarkPart("spark", 0xFFFBBF24, 0f, "M104 48L118 90L160 104L118 118L104 160L90 118L48 104L90 90Z"),
        MarkPart("spark", 0xFFFBBF24, 0f, "M440 154L447 173L466 180L447 187L440 206L433 187L414 180L433 173Z"),
        MarkPart("spark", 0xFFFBBF24, 0f, "M60 178L66 194L82 200L66 206L60 222L54 206L38 200L54 194Z"),
    ),
    ParrotState.QUOTA to listOf(
        MarkPart("z", 0xFF9AA7B6, 9f, "M410 196H434L410 220H434"),
        MarkPart("z", 0xFF9AA7B6, 11f, "M420 148H452L420 180H452"),
        MarkPart("z", 0xFF9AA7B6, 13f, "M444 82H484L444 122H484"),
    ),
    ParrotState.ERROR to listOf(
        MarkPart("bang", 0xFFF87171, 26f, "M108 52V120"),
        MarkPart("bang", 0xFFF87171, 0f, "M93 160A15 15 0 1 0 123 160A15 15 0 1 0 93 160Z"),
    ),
)

/** How a piece of adornment moves: about the centre of its own box. */
internal data class MarkMotion(
    val alpha: Float = 1f,
    val dx: Float = 0f,
    val dy: Float = 0f,
    val scale: Float = 1f,
    val scaleY: Float = 1f,
    val rotation: Float = 0f,
)

/**
 * The parrot at one moment, like the CSS transforms of its classes on the web: `all` turns about (256, 380), the
 * crest about (256, 184), each eye about its centre.
 */
internal data class ParrotFrame(
    val dx: Float = 0f,
    val dy: Float = 0f,
    val rotation: Float = 0f,
    val scaleX: Float = 1f,
    val scaleY: Float = 1f,
    val look: Offset = Offset.Zero,
    val leftEye: Float = 1f,
    val rightEye: Float = 1f,
    val eyeDrop: Float = 0f,
    val crestRotation: Float = 0f,
    val crestScale: Float = 1f,
    val beakLower: Float = 0f,
    val beakTop: Float = 0f,
    val adornment: MarkMotion = MarkMotion(),
    val parts: List<MarkMotion> = emptyList(),
)

private fun eyes(scale: Float, drop: Float = 0f) = ParrotFrame(leftEye = scale, rightEye = scale, eyeDrop = drop)

/** The still posture of each pose: what stays with «reduce motion» and on old messages (the same as fonts.css). */
internal fun ParrotState.still(): ParrotFrame = when (this) {
    ParrotState.IDLE -> ParrotFrame()
    ParrotState.THINKING -> ParrotFrame(rotation = 4f, look = Offset(6f, -10f))
    ParrotState.WORKING -> ParrotFrame(look = Offset(7f, 0f), crestRotation = 7f, crestScale = 1.07f)
    ParrotState.WAITING -> eyes(.7f).copy(rotation = 2f)
    ParrotState.DOUBT -> ParrotFrame(rotation = 12f, leftEye = .55f, crestRotation = 9f, crestScale = 1.05f)
    ParrotState.LISTENING -> ParrotFrame(rotation = -8f, look = Offset(-7f, 0f))
    ParrotState.TALKING -> ParrotFrame(beakLower = 9f, beakTop = -3f)
    ParrotState.DONE -> eyes(.32f, 6f)
    ParrotState.QUOTA -> eyes(.12f, 14f).copy(crestRotation = 10f)
    ParrotState.ERROR -> ParrotFrame()
}

/** The length of «done», played once; the chat then keeps the parrot in its still «done» pose. */
internal const val PARROT_DONE_MS = 1800

/**
 * The pose [ms] milliseconds into its loop (for «done», into its only run): the keyframes of loro-estados.html.
 * Each animation replaces the transform of its part, as CSS does, and the rest keeps the still posture.
 */
internal fun ParrotState.frame(ms: Float): ParrotFrame {
    val still = still()
    return when (this) {
        ParrotState.IDLE -> still.copy(
            scaleX = breathe(ms, 4000), scaleY = breathe(ms, 4000),
            look = Offset(key(phase(ms, 7000), 0f to 0f, .3f to 0f, .4f to -8f, .55f to -8f, .65f to 8f, .8f to 8f, 1f to 0f), 0f),
            leftEye = blink(ms, 4200), rightEye = blink(ms, 4200),
            crestRotation = sway(ms, 3400),
        )
        ParrotState.WORKING -> working(ms, still)
        ParrotState.THINKING -> thinking(ms, still)
        ParrotState.WAITING -> waiting(ms, still)
        ParrotState.DOUBT -> doubt(ms, still)
        ParrotState.LISTENING -> listening(ms, still)
        ParrotState.TALKING -> talking(ms, still)
        ParrotState.DONE -> done(ms, still)
        ParrotState.QUOTA -> still.copy(
            scaleX = breathe(ms, 5000), scaleY = breathe(ms, 5000),
            parts = List(3) { zz(phase(ms, 3000, 1000f * it)) },
        )
        ParrotState.ERROR -> {
            val p = phase(ms, 2200)
            val x = key(p, 0f to 0f, .08f to -8f, .16f to 8f, .24f to -8f, .32f to 8f, .4f to 0f, 1f to 0f)
            val turn = key(p, 0f to 0f, .08f to -2f, .16f to 2f, .24f to -2f, .32f to 2f, .4f to 0f, 1f to 0f)
            still.copy(dx = x, rotation = turn, adornment = pop(p))
        }
    }
}

private fun working(ms: Float, still: ParrotFrame): ParrotFrame {
    val fan = phase(ms, 1300)
    return still.copy(
        dy = key(fan, 0f to 0f, .5f to -10f, 1f to 0f),
        crestRotation = key(fan, 0f to 0f, .5f to 7f, 1f to 0f),
        crestScale = key(fan, 0f to 1f, .5f to 1.07f, 1f to 1f),
        look = Offset(key(phase(ms, 1600), 0f to -7f, .5f to 7f, 1f to -7f), 0f),
        leftEye = blink(ms, 3000), rightEye = blink(ms, 3000),
        parts = listOf(MarkMotion(rotation = 360f * phase(ms, 2400))),
    )
}

private fun thinking(ms: Float, still: ParrotFrame): ParrotFrame {
    val p = phase(ms, 3200)
    val up = key(p, 0f to 0f, .3f to 1f, .7f to 1f, 1f to 0f)
    return still.copy(
        rotation = 4f * up,
        look = Offset(6f * up, -10f * up),
        parts = List(3) {
            val dot = phase(ms, 1500, 250f * it)
            MarkMotion(
                alpha = key(dot, 0f to 0f, .3f to 1f, .7f to 1f, 1f to 0f),
                dy = key(dot, 0f to 6f, .3f to 0f, .7f to 0f, 1f to 6f),
            )
        },
    )
}

private fun waiting(ms: Float, still: ParrotFrame): ParrotFrame {
    val p = phase(ms, 3600)
    val slowBlink = key(p, 0f to 1f, .8f to 1f, .88f to .1f, 1f to 1f)
    val sand = phase(ms, 4000)
    return still.copy(
        rotation = key(p, 0f to -2f, .5f to 2f, 1f to -2f),
        leftEye = slowBlink, rightEye = slowBlink,
        crestRotation = sway(ms, 3600),
        adornment = MarkMotion(rotation = key(sand, 0f to 0f, .74f to 0f, .88f to 180f, 1f to 180f)),
        parts = listOf(
            MarkMotion(),
            MarkMotion(scaleY = key(sand, 0f to 1f, .72f to 0f, 1f to 0f)),
            MarkMotion(scaleY = key(sand, 0f to .15f, .72f to 1f, 1f to 1f)),
        ),
    )
}

private fun doubt(ms: Float, still: ParrotFrame): ParrotFrame {
    val p = phase(ms, 2800)
    val tilt = key(p, 0f to 0f, .15f to 0f, .25f to 1f, .85f to 1f, 1f to 0f)
    val perk = key(p, 0f to 0f, .2f to 0f, .3f to 1f, .8f to 1f, 1f to 0f)
    return still.copy(
        rotation = 12f * tilt,
        leftEye = 1f - .45f * tilt,
        crestRotation = 9f * perk,
        crestScale = 1f + .05f * perk,
        adornment = pop(p),
    )
}

private fun listening(ms: Float, still: ParrotFrame): ParrotFrame {
    val lean = key(phase(ms, 2600), 0f to 0f, .3f to -8f, .7f to -8f, 1f to 0f)
    return still.copy(
        rotation = lean,
        leftEye = blink(ms, 5000), rightEye = blink(ms, 5000),
        parts = List(3) {
            val wave = phase(ms, 1500, 200f * it)
            MarkMotion(alpha = key(wave, 0f to 0f, .3f to 1f, 1f to 0f), dx = key(wave, 0f to 10f, 1f to -12f))
        },
    )
}

private fun talking(ms: Float, still: ParrotFrame): ParrotFrame {
    val beat = phase(ms, 600)
    val open = ease(if (beat < .5f) beat * 2f else 2f - beat * 2f)
    val nod = key(phase(ms, 1200), 0f to 0f, .5f to 1f, 1f to 0f)
    return still.copy(
        beakLower = 9f * open,
        beakTop = -3f * open,
        rotation = 1.5f * nod,
        dy = -2f * nod,
        leftEye = blink(ms, 3600), rightEye = blink(ms, 3600),
    )
}

private fun done(ms: Float, still: ParrotFrame): ParrotFrame {
    val p = (ms / PARROT_DONE_MS).coerceIn(0f, 1f)
    val fan = key(p, 0f to 0f, .5f to 1f, 1f to 0f)
    return still.copy(
        dy = key(p, 0f to 0f, .2f to -22f, .35f to 0f, .6f to 0f, 1f to 0f),
        scaleX = key(p, 0f to 1f, .2f to 1.02f, .35f to 1.03f, .6f to 1f, 1f to 1f),
        scaleY = key(p, 0f to 1f, .2f to 1.02f, .35f to .97f, .6f to 1f, 1f to 1f),
        crestRotation = 7f * fan,
        crestScale = 1f + .07f * fan,
        parts = List(3) {
            val spark = ((ms - 200f * it) / 1400f).coerceIn(0f, 1f)
            MarkMotion(
                alpha = key(spark, 0f to 0f, .4f to 1f, .6f to 1f, 1f to 0f),
                scale = key(spark, 0f to .3f, .4f to 1f, .6f to 1f, 1f to .3f),
                rotation = key(spark, 0f to 0f, .4f to 45f, .6f to 45f, 1f to 0f),
            )
        },
    )
}

private fun breathe(ms: Float, period: Int) = key(phase(ms, period), 0f to 1f, .5f to 1.018f, 1f to 1f)

private fun blink(ms: Float, period: Int) = key(phase(ms, period), 0f to 1f, .92f to 1f, .95f to .1f, 1f to 1f)

private fun sway(ms: Float, period: Int) = key(phase(ms, period), 0f to 0f, .5f to -4f, 1f to 0f)

private fun pop(p: Float) = MarkMotion(
    alpha = key(p, 0f to 0f, .18f to 0f, .28f to 1f, .36f to 1f, .82f to 1f, .92f to 0f, 1f to 0f),
    dy = key(p, 0f to 10f, .18f to 10f, .28f to -6f, .36f to 0f, .82f to 0f, .92f to -4f, 1f to -4f),
    scale = key(p, 0f to .4f, .18f to .4f, .28f to 1.15f, .36f to 1f, .82f to 1f, .92f to .9f, 1f to .9f),
)

private fun zz(p: Float) = MarkMotion(
    alpha = key(p, 0f to 0f, .25f to 1f, 1f to 0f),
    dx = 24f * p,
    dy = 10f - 50f * p * p,
)

/**
 * Where [ms] falls in a loop of [period] ms that starts [delay] ms late, from 0 to 1. Before its start it waits at 0,
 * the first keyframe, like a CSS animation-delay with fill-mode «both» (fonts.css), instead of wrapping to the end.
 */
internal fun phase(ms: Float, period: Int, delay: Float = 0f): Float = if (ms < delay) 0f else (ms - delay) % period / period

private fun ease(x: Float) = x * x * (3f - 2f * x)

/** CSS-like keyframes: [stops] are (offset, value) pairs, eased in and out between each two. */
internal fun key(p: Float, vararg stops: Pair<Float, Float>): Float {
    val next = stops.indexOfFirst { it.first >= p }
    if (next <= 0) return if (next == 0) stops[0].second else stops.last().second
    val (from, a) = stops[next - 1]
    val (to, b) = stops[next]
    return a + (b - a) * ease((p - from) / (to - from))
}

/** One loop long enough that its restart is never seen. */
private const val CLOCK_MS = 840_000

/**
 * The chat's and welcome's avatar: Loro's colour logo in [state]. It loops only when [animated] and the system
 * leaves animations on (ANIMATOR_DURATION_SCALE ≠ 0); «done» plays once and then stays in its still pose. Size it with [modifier]:
 * the head, crest to chin, fills the height and the adornments overflow the box.
 */
@Composable
internal fun ColorParrot(state: ParrotState, animated: Boolean, modifier: Modifier = Modifier) {
    val reduceMotion = reducedMotion()
    val move = animated && !reduceMotion
    val finish = remember { Animatable(0f) }
    var finished by rememberSaveable { mutableStateOf(false) }
    LaunchedEffect(state, move) {
        if (state == ParrotState.DONE && move && !finished) {
            finish.animateTo(1f, tween(PARROT_DONE_MS, easing = LinearEasing))
            finished = true
        }
    }

    val shown = state
    val paths = remember { ColorParrotPaths() }
    // Keyed by the pose: a new pose gets a new clock that starts at 0, so its adornments begin their own run (the
    // hourglass whole, the dots one after another) and not halfway through the previous pose's loop.
    val clock = if (move && shown != ParrotState.DONE) {
        androidx.compose.runtime.key(shown) {
            rememberInfiniteTransition(label = "colour parrot").animateFloat(
                initialValue = 0f,
                targetValue = CLOCK_MS.toFloat(),
                animationSpec = infiniteRepeatable(tween(CLOCK_MS, easing = LinearEasing)),
                label = "colour parrot clock",
            )
        }
    } else null

    Canvas(modifier) {
        val frame = when {
            shown == ParrotState.DONE && move && !finished -> shown.frame(finish.value * PARROT_DONE_MS)
            clock != null -> shown.frame(clock.value)
            else -> shown.still()
        }
        val unit = size.height / HEAD_HEIGHT
        withTransform({
            translate(size.width / 2f - HEAD_CENTRE_X * unit, -HEAD_TOP * unit)
            scale(unit, unit, pivot = Offset.Zero)
        }) {
            paths.draw(this, shown, frame)
        }
    }
}

/** The head's box in the logo, crest to chin: the part that fills the avatar. */
private const val HEAD_TOP = 34f
private const val HEAD_HEIGHT = 349f
private const val HEAD_CENTRE_X = 256f
private val BODY_PIVOT = Offset(256f, 380f)
private val CREST_PIVOT = Offset(256f, 184f)

/**
 * The outline of the silhouette, so the white head and ears do not vanish on a light theme: the same shapes stroked
 * and drawn first, under the fills (only the outer half of the line shows), as one layer at [PARROT_OUTLINE_ALPHA]
 * so overlaps do not darken. 28 units are about 1 dp at 24–26 dp. The same as OUTLINE in brand.js.
 */
internal const val PARROT_OUTLINE_ARGB = 0xFF18202A
internal const val PARROT_OUTLINE_ALPHA = 0.5f
internal const val PARROT_OUTLINE_WIDTH = 28f
internal val ParrotOutlineParts = setOf(ParrotPart.EARS, ParrotPart.HEAD, ParrotPart.CREST)
private val OUTLINE_BOUNDS = Rect(0f, 0f, 512f, 460f)

/** The logo's shapes, parsed once. */
internal class ColorParrotPaths {
    private val svg = ColorParrotLayers.mapNotNull { layer ->
        (layer.shape as? ParrotShape.Svg)?.let { layer.name to PathParser().parsePathString(it.d).toPath() }
    }.toMap()
    private val marks = ColorParrotMarks.mapValues { (_, parts) ->
        parts.map { part -> PathParser().parsePathString(part.d).toPath().apply { fillType = PathFillType.EvenOdd } }
    }

    private val outlineLayer = Paint().apply { alpha = PARROT_OUTLINE_ALPHA }
    private val outlineStyle = Stroke(PARROT_OUTLINE_WIDTH, join = StrokeJoin.Round)

    fun draw(scope: DrawScope, state: ParrotState, frame: ParrotFrame) = with(scope) {
        withTransform({
            translate(frame.dx, frame.dy)
            rotate(frame.rotation, BODY_PIVOT)
            scale(frame.scaleX, frame.scaleY, BODY_PIVOT)
        }) {
            drawOutline(frame)
            ColorParrotLayers.forEach { layer -> drawLayer(layer, state, frame) }
        }
        drawMarks(state, frame)
    }

    private fun DrawScope.drawOutline(frame: ParrotFrame) {
        drawIntoCanvas { canvas ->
            canvas.saveLayer(OUTLINE_BOUNDS, outlineLayer)
            ColorParrotLayers.filter { it.part in ParrotOutlineParts }.forEach { layer ->
                if (layer.part == ParrotPart.CREST) {
                    withTransform({
                        rotate(frame.crestRotation, CREST_PIVOT)
                        scale(frame.crestScale, frame.crestScale, CREST_PIVOT)
                    }) { drawShape(layer, Color(PARROT_OUTLINE_ARGB), outlineStyle) }
                } else {
                    drawShape(layer, Color(PARROT_OUTLINE_ARGB), outlineStyle)
                }
            }
            canvas.restore()
        }
    }

    private fun DrawScope.drawLayer(layer: ParrotLayer, state: ParrotState, frame: ParrotFrame) {
        val color = Color(if (state == ParrotState.ERROR && layer.part.isEye()) PARROT_ERROR_EYES else layer.argb)
        when (layer.part) {
            ParrotPart.CREST -> withTransform({
                rotate(frame.crestRotation, CREST_PIVOT)
                scale(frame.crestScale, frame.crestScale, CREST_PIVOT)
            }) { drawShape(layer, color) }
            ParrotPart.EYE_LEFT, ParrotPart.EYE_RIGHT -> translate(frame.look.x, frame.look.y) {
                val pill = layer.shape as ParrotShape.Pill
                val scale = if (layer.part == ParrotPart.EYE_LEFT) frame.leftEye else frame.rightEye
                val height = pill.height * scale
                drawRoundRect(
                    color,
                    topLeft = Offset(pill.x, pill.y + (pill.height - height) / 2f + frame.eyeDrop),
                    size = Size(pill.width, height),
                    cornerRadius = CornerRadius(pill.radius, pill.radius * scale),
                )
            }
            ParrotPart.BEAK_LOWER -> translate(top = frame.beakLower) { drawShape(layer, color) }
            ParrotPart.BEAK_TOP -> translate(top = frame.beakTop) { drawShape(layer, color) }
            else -> drawShape(layer, color)
        }
    }

    private fun DrawScope.drawShape(layer: ParrotLayer, color: Color, style: DrawStyle = Fill) {
        when (val shape = layer.shape) {
            is ParrotShape.Svg -> drawPath(svg.getValue(layer.name), color, style = style)
            is ParrotShape.Oval -> withTransform({ rotate(shape.rotation, Offset(shape.cx, shape.cy)) }) {
                drawOval(
                    color, Offset(shape.cx - shape.rx, shape.cy - shape.ry), Size(shape.rx * 2f, shape.ry * 2f), style = style,
                )
            }
            is ParrotShape.Pill -> drawRoundRect(
                color, Offset(shape.x, shape.y), Size(shape.width, shape.height), CornerRadius(shape.radius), style = style,
            )
        }
    }

    private fun DrawScope.drawMarks(state: ParrotState, frame: ParrotFrame) {
        val parts = ColorParrotMarks[state] ?: return
        val shapes = marks.getValue(state)
        val box = shapes.map(Path::getBounds).reduce { a, b ->
            Rect(minOf(a.left, b.left), minOf(a.top, b.top), maxOf(a.right, b.right), maxOf(a.bottom, b.bottom))
        }
        val group = frame.adornment
        withTransform({
            translate(group.dx, group.dy)
            rotate(group.rotation, box.center)
            scale(group.scale, group.scale, box.center)
        }) {
            parts.forEachIndexed { index, part ->
                val motion = frame.parts.getOrNull(index) ?: MarkMotion()
                val bounds = shapes[index].getBounds()
                val pivot = if (part.part.startsWith("sand")) bounds.bottomCenter else bounds.center
                withTransform({
                    translate(motion.dx, motion.dy)
                    rotate(motion.rotation, pivot)
                    scale(motion.scale, motion.scale * motion.scaleY, pivot)
                }) {
                    val style = if (part.stroke > 0f) Stroke(part.stroke, cap = StrokeCap.Round, join = StrokeJoin.Round) else Fill
                    drawPath(shapes[index], Color(part.argb), alpha = group.alpha * motion.alpha, style = style)
                }
            }
        }
    }
}

private fun ParrotPart.isEye() = this == ParrotPart.EYE_LEFT || this == ParrotPart.EYE_RIGHT
