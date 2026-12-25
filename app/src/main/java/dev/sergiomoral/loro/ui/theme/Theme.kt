package dev.sergiomoral.loro.ui.theme

import dev.sergiomoral.loro.R
import androidx.compose.ui.text.ExperimentalTextApi
import androidx.compose.ui.text.font.FontVariation
import androidx.compose.ui.text.font.Font
import android.app.Activity
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.rounded.AcUnit
import androidx.compose.material.icons.rounded.Code
import androidx.compose.material.icons.rounded.DataObject
import androidx.compose.material.icons.rounded.ElectricBolt
import androidx.compose.material.icons.rounded.LocalCafe
import androidx.compose.material.icons.rounded.LocalFireDepartment
import androidx.compose.material.icons.rounded.NightsStay
import androidx.compose.material.icons.rounded.Terminal
import androidx.compose.material.icons.rounded.WbSunny
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.Typography
import androidx.compose.material3.darkColorScheme
import androidx.compose.material3.lightColorScheme
import androidx.compose.runtime.Composable
import androidx.compose.runtime.CompositionLocalProvider
import androidx.compose.runtime.Immutable
import androidx.compose.runtime.ReadOnlyComposable
import androidx.compose.runtime.SideEffect
import androidx.compose.runtime.staticCompositionLocalOf
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.graphics.PathFillType
import androidx.compose.ui.graphics.SolidColor
import androidx.compose.ui.graphics.StrokeCap
import androidx.compose.ui.graphics.StrokeJoin
import androidx.compose.ui.graphics.vector.ImageVector
import androidx.compose.ui.graphics.vector.addPathNodes
import androidx.compose.ui.graphics.vector.group
import androidx.compose.ui.graphics.vector.path
import androidx.compose.ui.platform.LocalView
import androidx.compose.ui.text.TextStyle
import androidx.compose.ui.text.font.FontFamily
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import androidx.core.view.WindowCompat

@Immutable
data class LoroPalette(
    val bg: Color,
    val surface: Color,
    val surfaceLow: Color,
    val surfaceContainer: Color,
    val surfaceHigh: Color,
    val surfaceHighest: Color,
    val outline: Color,
    val outlineVariant: Color,
    val blue: Color,
    val onPrimary: Color,
    val primaryContainer: Color,
    val onPrimaryContainer: Color,
    val violet: Color,
    val onSecondary: Color,
    val secondaryContainer: Color,
    val onSecondaryContainer: Color,
    val teal: Color,
    val onTertiary: Color,
    val tertiaryContainer: Color,
    val onTertiaryContainer: Color,
    val text: Color,
    val textMuted: Color,
    val success: Color,
    val successContainer: Color,
    val onSuccessContainer: Color,
    val warning: Color,
    val error: Color,
    val errorContainer: Color,
    val onErrorContainer: Color
)

// Exact Stitch Design System Tokens for Loro (Dark & Light)
val DarkLoroPalette = LoroPalette(
    bg = Color(0xFF0E0F14),
    surface = Color(0xFF0E0F14),
    surfaceLow = Color(0xFF171923),
    surfaceContainer = Color(0xFF1E2230),
    surfaceHigh = Color(0xFF232734),
    surfaceHighest = Color(0xFF2C3142),
    outline = Color(0xFF5A5E68),
    outlineVariant = Color(0xFF2C3142),
    blue = Color(0xFF8AB4F8),
    onPrimary = Color(0xFF003061),
    primaryContainer = Color(0xFF1E3A5F),
    onPrimaryContainer = Color(0xFFD5E3FF),
    violet = Color(0xFFC58AF9),
    onSecondary = Color(0xFF2D004F),
    secondaryContainer = Color(0xFF3D2459),
    onSecondaryContainer = Color(0xFFF1DAFF),
    teal = Color(0xFF7DD3FC),
    onTertiary = Color(0xFF003547),
    tertiaryContainer = Color(0xFF123B4F),
    onTertiaryContainer = Color(0xFFC0E8FF),
    text = Color(0xFFE8EAED),
    textMuted = Color(0xFFA7ABB6),
    success = Color(0xFF4ADE80),
    successContainer = Color(0xFF133524),
    onSuccessContainer = Color(0xFF86EFAC),
    warning = Color(0xFFFBBF24),
    error = Color(0xFFFFB4AB),
    errorContainer = Color(0xFF5C1414),
    onErrorContainer = Color(0xFFFFDAD6)
)

val LightLoroPalette = LoroPalette(
    bg = Color(0xFFF8FAFD),
    surface = Color(0xFFF8FAFD),
    surfaceLow = Color(0xFFF0F4F9),
    surfaceContainer = Color(0xFFE9EEF6),
    surfaceHigh = Color(0xFFDDE3EA),
    surfaceHighest = Color(0xFFD2D9E3),
    outline = Color(0xFF747775),
    outlineVariant = Color(0xFFC4C7C5),
    blue = Color(0xFF1558B0),
    onPrimary = Color(0xFFFFFFFF),
    primaryContainer = Color(0xFFD3E3FD),
    onPrimaryContainer = Color(0xFF041E49),
    violet = Color(0xFF7B43AD),
    onSecondary = Color(0xFFFFFFFF),
    secondaryContainer = Color(0xFFF1DAFF),
    onSecondaryContainer = Color(0xFF2D004F),
    teal = Color(0xFF006686),
    onTertiary = Color(0xFFFFFFFF),
    tertiaryContainer = Color(0xFFC2E7FF),
    onTertiaryContainer = Color(0xFF001D35),
    text = Color(0xFF1F1F1F),
    textMuted = Color(0xFF444746),
    success = Color(0xFF146C2E),
    successContainer = Color(0xFFC4EED0),
    onSuccessContainer = Color(0xFF072711),
    warning = Color(0xFF8C5000),
    error = Color(0xFFB3261E),
    errorContainer = Color(0xFFF9DEDC),
    onErrorContainer = Color(0xFF410E0B)
)

/**
 * Loro's head from the «B» silhouette (`branding/loro-silueta.svg`), simplified on the 24 grid so it reads at
 * 16–24 dp. The same paths draw the web avatar (`static/brand.js`) and the macOS menu bar icon (`tray.py`):
 * keep them in step.
 */
object LoroParrotGlyph {
    /** The crest feathers and the two ear cups. */
    const val CREST_AND_EARS =
        "M12 10.6C11.2 7.4 12.8 4.2 16 1C17.3 2.8 17.3 4.6 16.5 5.6C15 7.3 13 8.6 12 10.6Z" +
        "M12.6 10.6C10.4 9.6 9.2 7 10.3 4.6C10.9 6.2 11.7 7.2 12.7 8Z" +
        "M12.2 10.5C13.3 7.6 15.8 5.2 19.6 3.6C19.8 5.4 19 6.6 18 7.1C16 7.8 13.8 8.7 12.2 10.5Z" +
        "M14.6 8.6C16.4 7.2 18.3 6.9 20.6 7.2C20 8.4 18.9 8.9 18.3 9C17 9.2 15.8 9.1 14.6 8.6Z" +
        "M4.5 12.9H3.2C2 12.9 1.3 14 1.3 15.8C1.3 17.6 2 18.7 3.2 18.7H4.5Z" +
        "M19.5 12.9H20.8C22 12.9 22.7 14 22.7 15.8C22.7 17.6 22 18.7 20.8 18.7H19.5Z"

    /** The head with the visor and the hollow around the beak cut out: fill it with [PathFillType.EvenOdd]. */
    const val HEAD =
        "M4 14.6C4 10.3 7.6 7.5 12 7.5C16.4 7.5 20 10.3 20 14.6V17.5C20 20.9 16.5 23 12 23C7.5 23 4 20.9 4 17.5Z" +
        "M7.6 11.6H16.4C17.39 11.6 18.2 12.41 18.2 13.4V15.6C18.2 16.59 17.39 17.4 16.4 17.4H15.22C15.44 18.47 15.21 19.59 14.58 20.44C13.95 21.3 13 21.8 12 21.8C11 21.8 10.05 21.3 9.42 20.44C8.79 19.59 8.56 18.47 8.78 17.4H7.6C6.61 17.4 5.8 16.59 5.8 15.6V13.4C5.8 12.41 6.61 11.6 7.6 11.6Z"

    const val BEAK =
        "M9.7 17.4C9.7 16.13 10.73 15.1 12 15.1C13.27 15.1 14.3 16.13 14.3 17.4C14.3 18.8 13.3 19.9 12 21C10.7 19.9 9.7 18.8 9.7 17.4Z"

    /** The eyes, vertical pills inside the visor. [LoroAnimatedBot] draws them itself to blink and look around. */
    const val EYE_WIDTH = 1.7f
    const val EYE_HEIGHT = 3.2f
    const val EYE_TOP = 13f
    const val LEFT_EYE_X = 7.7f
    const val RIGHT_EYE_X = 14.6f
    const val EYES =
        "M8.55 13H8.55C9.02 13 9.4 13.38 9.4 13.85V15.35C9.4 15.82 9.02 16.2 8.55 16.2H8.55C8.08 16.2 7.7 15.82 7.7 15.35V13.85C7.7 13.38 8.08 13 8.55 13Z" +
        "M15.45 13H15.45C15.92 13 16.3 13.38 16.3 13.85V15.35C16.3 15.82 15.92 16.2 15.45 16.2H15.45C14.98 16.2 14.6 15.82 14.6 15.35V13.85C14.6 13.38 14.98 13 15.45 13Z"
}

val LoroParrotBrandIcon: ImageVector by lazy {
    ImageVector.Builder(
        name = "LoroParrotBrand",
        defaultWidth = 24.dp,
        defaultHeight = 24.dp,
        viewportWidth = 24f,
        viewportHeight = 24f,
    ).apply {
        val ink = SolidColor(Color.White)
        addPath(addPathNodes(LoroParrotGlyph.CREST_AND_EARS), fill = ink)
        addPath(addPathNodes(LoroParrotGlyph.HEAD), pathFillType = PathFillType.EvenOdd, fill = ink)
        addPath(addPathNodes(LoroParrotGlyph.BEAK), fill = ink)
        addPath(addPathNodes(LoroParrotGlyph.EYES), fill = ink)
    }.build()
}

/** «Loro Live»: the parrot of [LoroParrotGlyph], smaller at the top left, with a small microphone at the bottom right. */
val LoroLiveParrotIcon: ImageVector by lazy {
    ImageVector.Builder(
        name = "LoroLiveParrot",
        defaultWidth = 24.dp,
        defaultHeight = 24.dp,
        viewportWidth = 24f,
        viewportHeight = 24f,
    ).apply {
        val ink = SolidColor(Color.White)
        group(scaleX = 0.7f, scaleY = 0.7f) {
            addPath(addPathNodes(LoroParrotGlyph.CREST_AND_EARS), fill = ink)
            addPath(addPathNodes(LoroParrotGlyph.HEAD), pathFillType = PathFillType.EvenOdd, fill = ink)
            addPath(addPathNodes(LoroParrotGlyph.BEAK), fill = ink)
            addPath(addPathNodes(LoroParrotGlyph.EYES), fill = ink)
        }
        fun strokePath(block: androidx.compose.ui.graphics.vector.PathBuilder.() -> Unit) {
            path(
                stroke = ink,
                strokeLineWidth = 1.9f,
                strokeLineCap = StrokeCap.Round,
                strokeLineJoin = StrokeJoin.Round,
                pathBuilder = block,
            )
        }
        // Small microphone, bottom right
        strokePath {
            moveTo(18f, 14f)
            arcToRelative(1.5f, 1.5f, 0f, isMoreThanHalf = false, isPositiveArc = true, 3f, 0f)
            verticalLineToRelative(2.6f)
            arcToRelative(1.5f, 1.5f, 0f, isMoreThanHalf = false, isPositiveArc = true, -3f, 0f)
            close()
        }
        strokePath {
            moveTo(16.2f, 16.4f)
            arcToRelative(3.3f, 3.3f, 0f, isMoreThanHalf = false, isPositiveArc = false, 6.6f, 0f)
        }
        strokePath {
            moveTo(19.5f, 19.7f)
            verticalLineTo(21.8f)
        }
        strokePath {
            moveTo(17.8f, 21.8f)
            horizontalLineToRelative(3.4f)
        }
    }.build()
}

@Immutable
data class LoroBrandIconOption(
    val id: String,
    val label: String,
    val icon: ImageVector,
)

val LoroBrandIcons: List<LoroBrandIconOption> = listOf(
    LoroBrandIconOption("loro", "Loro", LoroParrotBrandIcon),
    LoroBrandIconOption("terminal", "Terminal", Icons.Rounded.Terminal),
    LoroBrandIconOption("code", "Code", Icons.Rounded.Code),
    LoroBrandIconOption("braces", "Llaves", Icons.Rounded.DataObject),
    LoroBrandIconOption("bolt", "Neon", Icons.Rounded.ElectricBolt),
    LoroBrandIconOption("moon", "Luna", Icons.Rounded.NightsStay),
    LoroBrandIconOption("snow", "Arctic", Icons.Rounded.AcUnit),
    LoroBrandIconOption("coffee", "Coffee", Icons.Rounded.LocalCafe),
    LoroBrandIconOption("flame", "Fuego", Icons.Rounded.LocalFireDepartment),
    LoroBrandIconOption("sun", "Sol", Icons.Rounded.WbSunny),
)

fun voxBrandIconFor(iconId: String): LoroBrandIconOption =
    LoroBrandIcons.firstOrNull { it.id == iconId } ?: LoroBrandIcons.first()

@Immutable
data class LoroColorTheme(
    val id: String,
    val label: String,
    val dark: LoroPalette,
    val light: LoroPalette,
    val icon: ImageVector = Icons.Rounded.Code,
)

private fun ideDarkPalette(
    bg: Long, surfaceLow: Long, surfaceContainer: Long, surfaceHigh: Long, surfaceHighest: Long,
    outline: Long, outlineVariant: Long,
    primary: Long, onPrimary: Long, primaryContainer: Long, onPrimaryContainer: Long,
    secondary: Long, onSecondary: Long, secondaryContainer: Long, onSecondaryContainer: Long,
    tertiary: Long, onTertiary: Long, tertiaryContainer: Long, onTertiaryContainer: Long,
    text: Long, textMuted: Long,
    success: Long, successContainer: Long, onSuccessContainer: Long,
    warning: Long, error: Long, errorContainer: Long, onErrorContainer: Long,
) = LoroPalette(
    bg = Color(bg), surface = Color(bg), surfaceLow = Color(surfaceLow),
    surfaceContainer = Color(surfaceContainer), surfaceHigh = Color(surfaceHigh),
    surfaceHighest = Color(surfaceHighest), outline = Color(outline), outlineVariant = Color(outlineVariant),
    blue = Color(primary), onPrimary = Color(onPrimary),
    primaryContainer = Color(primaryContainer), onPrimaryContainer = Color(onPrimaryContainer),
    violet = Color(secondary), onSecondary = Color(onSecondary),
    secondaryContainer = Color(secondaryContainer), onSecondaryContainer = Color(onSecondaryContainer),
    teal = Color(tertiary), onTertiary = Color(onTertiary),
    tertiaryContainer = Color(tertiaryContainer), onTertiaryContainer = Color(onTertiaryContainer),
    text = Color(text), textMuted = Color(textMuted),
    success = Color(success), successContainer = Color(successContainer), onSuccessContainer = Color(onSuccessContainer),
    warning = Color(warning), error = Color(error), errorContainer = Color(errorContainer), onErrorContainer = Color(onErrorContainer),
)

val LoroColorThemes: List<LoroColorTheme> = listOf(
    LoroColorTheme("loro", "Loro", DarkLoroPalette, LightLoroPalette, LoroParrotBrandIcon),
    LoroColorTheme(
        id = "dracula",
        label = "Dracula",
        icon = Icons.Rounded.NightsStay,
        dark = ideDarkPalette(
            0xFF1E1F29, 0xFF242634, 0xFF282A36, 0xFF323546, 0xFF3D4155,
            0xFF6272A4, 0xFF3B3F54,
            0xFFBD93F9, 0xFF1A0F2E, 0xFF3D2E5E, 0xFFEDE2FF,
            0xFFFF79C6, 0xFF2F071E, 0xFF4F2442, 0xFFFFD8EE,
            0xFF8BE9FD, 0xFF00323B, 0xFF164652, 0xFFC8F5FF,
            0xFFF8F8F2, 0xFFB6BEDB,
            0xFF50FA7B, 0xFF163D24, 0xFFB7FFD0,
            0xFFF1FA8C, 0xFFFF6E6E, 0xFF5B1A1F, 0xFFFFDAD8,
        ),
        light = ideDarkPalette(
            0xFFF8F7FC, 0xFFF1EFF8, 0xFFE8E4F3, 0xFFDED8EC, 0xFFD1C9E3,
            0xFF6E6A86, 0xFFCFC9DF,
            0xFF6D28D9, 0xFFFFFFFF, 0xFFE9DDFD, 0xFF270C54,
            0xFFB82574, 0xFFFFFFFF, 0xFFFCE0EE, 0xFF420826,
            0xFF026F83, 0xFFFFFFFF, 0xFFCBEFF7, 0xFF002730,
            0xFF1E1D28, 0xFF4F4B66,
            0xFF146C2E, 0xFFC4EED0, 0xFF072711,
            0xFF8C5000, 0xFFB3261E, 0xFFF9DEDC, 0xFF410E0B,
        ),
    ),
    LoroColorTheme(
        id = "one",
        label = "One Dark",
        icon = Icons.Rounded.Code,
        dark = ideDarkPalette(
            0xFF1E222A, 0xFF232730, 0xFF282C34, 0xFF313640, 0xFF3A404D,
            0xFF5C6370, 0xFF373D49,
            0xFF61AFEF, 0xFF04253F, 0xFF1E3A52, 0xFFD1EAFF,
            0xFFC678DD, 0xFF2B0D36, 0xFF3F234B, 0xFFF3D9FC,
            0xFF56B6C2, 0xFF003238, 0xFF16454C, 0xFFC5F2F7,
            0xFFE2E6EE, 0xFFA6AEBA,
            0xFF98C379, 0xFF213B1D, 0xFFC6EBAA,
            0xFFE5C07B, 0xFFE17079, 0xFF561E24, 0xFFFFDAD9,
        ),
        light = ideDarkPalette(
            0xFFFAFAFA, 0xFFF2F3F5, 0xFFEAECEF, 0xFFDFE2E7, 0xFFD4D8DF,
            0xFF757982, 0xFFC8CDD6,
            0xFF1463DD, 0xFFFFFFFF, 0xFFD8E7FE, 0xFF06214D,
            0xFF9B2CB8, 0xFFFFFFFF, 0xFFF3DCFA, 0xFF360742,
            0xFF017687, 0xFFFFFFFF, 0xFFC7F0F6, 0xFF00272E,
            0xFF23262E, 0xFF525763,
            0xFF1A7431, 0xFFC7EED1, 0xFF072910,
            0xFF9A5700, 0xFFC0262D, 0xFFFADBD8, 0xFF410E0B,
        ),
    ),
    LoroColorTheme(
        id = "nord",
        label = "Nord",
        icon = Icons.Rounded.AcUnit,
        dark = ideDarkPalette(
            0xFF232831, 0xFF292F3B, 0xFF2E3440, 0xFF3B4252, 0xFF434C5E,
            0xFF616E88, 0xFF3E4759,
            0xFF88C0D0, 0xFF0B252D, 0xFF26434D, 0xFFD6F3FA,
            0xFFB691AF, 0xFF291625, 0xFF422F3F, 0xFFF4E2F0,
            0xFF81A1C1, 0xFF0E2236, 0xFF25394D, 0xFFD6E8FA,
            0xFFECEFF4, 0xFFB4BECE,
            0xFFA3BE8C, 0xFF283B22, 0xFFD3EBC0,
            0xFFEBCB8B, 0xFFCE898C, 0xFF522228, 0xFFFADADF,
        ),
        light = ideDarkPalette(
            0xFFF6F8FB, 0xFFECEFF4, 0xFFE5E9F0, 0xFFD8DEE9, 0xFFCBD3E1,
            0xFF687387, 0xFFC3CBD9,
            0xFF2E6F88, 0xFFFFFFFF, 0xFFD2EBF3, 0xFF092632,
            0xFF7D4D74, 0xFFFFFFFF, 0xFFEFE0EC, 0xFF2E1329,
            0xFF3B628C, 0xFFFFFFFF, 0xFFD4E4F5, 0xFF0C2138,
            0xFF242933, 0xFF4C566A,
            0xFF346D3C, 0xFFCDEBD1, 0xFF0D2912,
            0xFF8E5A00, 0xFFB02A37, 0xFFF8DADD, 0xFF40090F,
        ),
    ),
    LoroColorTheme(
        id = "tokyo",
        label = "Tokyo Night",
        icon = Icons.Rounded.ElectricBolt,
        dark = ideDarkPalette(
            0xFF16161E, 0xFF1A1B26, 0xFF24283B, 0xFF2B3047, 0xFF343B58,
            0xFF565F89, 0xFF323750,
            0xFF7AA2F7, 0xFF0A1D47, 0xFF223663, 0xFFD5E2FF,
            0xFFBB9AF7, 0xFF271347, 0xFF3A2A5C, 0xFFECE0FF,
            0xFF7DCFFF, 0xFF002D42, 0xFF153F57, 0xFFC9ECFF,
            0xFFD5DCF2, 0xFF9AA5CE,
            0xFF9ECE6A, 0xFF223B1A, 0xFFD1F2AE,
            0xFFE0AF68, 0xFFF7768E, 0xFF5A1B29, 0xFFFFD8E0,
        ),
        light = ideDarkPalette(
            0xFFF4F5F8, 0xFFE9EBF1, 0xFFDFE2EC, 0xFFD3D7E4, 0xFFC6CCE0,
            0xFF6C738B, 0xFFC2C7D6,
            0xFF2959AA, 0xFFFFFFFF, 0xFFD4E2FA, 0xFF081F4A,
            0xFF7847BD, 0xFFFFFFFF, 0xFFEAE0FA, 0xFF260E4A,
            0xFF0F6B91, 0xFFFFFFFF, 0xFFCBEBFA, 0xFF042536,
            0xFF24283B, 0xFF4E5570,
            0xFF296E2B, 0xFFCBEAC9, 0xFF0A290B,
            0xFF8F5300, 0xFFB8253E, 0xFFFADCE1, 0xFF400611,
        ),
    ),
    LoroColorTheme(
        id = "catppuccin",
        label = "Catppuccin",
        icon = Icons.Rounded.LocalCafe,
        dark = ideDarkPalette(
            0xFF181825, 0xFF1E1E2E, 0xFF262637, 0xFF313244, 0xFF3E4057,
            0xFF6C7086, 0xFF3B3D52,
            0xFF89B4FA, 0xFF091E42, 0xFF23375E, 0xFFD8E7FF,
            0xFFCBA6F7, 0xFF291145, 0xFF3E2B59, 0xFFEFE0FF,
            0xFF94E2D5, 0xFF00302A, 0xFF134740, 0xFFC8FAF0,
            0xFFCDD6F4, 0xFFA6ADC8,
            0xFFA6E3A1, 0xFF1D3D23, 0xFFCEF7CA,
            0xFFF9E2AF, 0xFFF38BA8, 0xFF5A1F31, 0xFFFFD9E3,
        ),
        light = ideDarkPalette(
            0xFFEFF1F5, 0xFFE6E9EF, 0xFFDCE0E8, 0xFFD0D5E0, 0xFFC4CAD7,
            0xFF6C6F85, 0xFFBCC0CC,
            0xFF0A54E6, 0xFFFFFFFF, 0xFFD6E3FD, 0xFF061D4F,
            0xFF7F2AEF, 0xFFFFFFFF, 0xFFEBDCFC, 0xFF2B0757,
            0xFF136F6B, 0xFFFFFFFF, 0xFFC8F0EE, 0xFF032927,
            0xFF2E303E, 0xFF505365,
            0xFF276E2B, 0xFFCBEED0, 0xFF092B0C,
            0xFF905300, 0xFFBF223B, 0xFFFBDADF, 0xFF420711,
        ),
    ),
    LoroColorTheme(
        id = "gruvbox",
        label = "Gruvbox",
        icon = Icons.Rounded.LocalFireDepartment,
        dark = ideDarkPalette(
            0xFF1D2021, 0xFF242424, 0xFF282828, 0xFF32302F, 0xFF3C3836,
            0xFF7C6F64, 0xFF443F3B,
            0xFFFABD2F, 0xFF291D00, 0xFF4A3912, 0xFFFFEAB3,
            0xFFD3869B, 0xFF33121C, 0xFF4D2B35, 0xFFFADCE4,
            0xFF8EC07C, 0xFF112A0D, 0xFF264220, 0xFFC9F0BC,
            0xFFEBDBB2, 0xFFBDAE93,
            0xFFB8BB26, 0xFF333611, 0xFFEAED9A,
            0xFFFE8019, 0xFFFB5643, 0xFF5C1B14, 0xFFFFDAD4,
        ),
        light = ideDarkPalette(
            0xFFFBF1C7, 0xFFF2E5BC, 0xFFEBDBB2, 0xFFE0CE9E, 0xFFD5C4A1,
            0xFF7C6F64, 0xFFCBB993,
            0xFF8E5200, 0xFFFFFFFF, 0xFFF4DDA6, 0xFF331B00,
            0xFF8F3F71, 0xFFFFFFFF, 0xFFEED5E3, 0xFF380D28,
            0xFF36694C, 0xFFFFFFFF, 0xFFCFE8D8, 0xFF0C2B18,
            0xFF282828, 0xFF504945,
            0xFF566600, 0xFFE3E9B5, 0xFF1D2400,
            0xFFA14400, 0xFFB82114, 0xFFF8D4CE, 0xFF400804,
        ),
    ),
    LoroColorTheme(
        id = "solarized",
        label = "Solarized",
        icon = Icons.Rounded.WbSunny,
        dark = ideDarkPalette(
            0xFF00212B, 0xFF002B36, 0xFF073642, 0xFF0E4350, 0xFF16515E,
            0xFF586E75, 0xFF164652,
            0xFF2CA9A0, 0xFF002320, 0xFF0B4747, 0xFFB8F2EC,
            0xFF9093D1, 0xFF111338, 0xFF242954, 0xFFE0E2FF,
            0xFF4AA0E0, 0xFF001F36, 0xFF0A3B5C, 0xFFC5E6FF,
            0xFFEEE8D5, 0xFFBABCBC,
            0xFF8DA300, 0xFF283607, 0xFFD7E894,
            0xFFC49500, 0xFFED7674, 0xFF561819, 0xFFFFDAD8,
        ),
        light = ideDarkPalette(
            0xFFFDF6E3, 0xFFF5EEDB, 0xFFEEE8D5, 0xFFE3DCC6, 0xFFD8D0B8,
            0xFF657B83, 0xFFCCC4AE,
            0xFF0D7370, 0xFFFFFFFF, 0xFFCBEAE7, 0xFF022726,
            0xFF4F54A3, 0xFFFFFFFF, 0xFFDFE1F7, 0xFF12153D,
            0xFF186BA4, 0xFFFFFFFF, 0xFFCFE6F7, 0xFF042338,
            0xFF1A2B30, 0xFF495D63,
            0xFF4B6900, 0xFFDDE8B5, 0xFF172400,
            0xFF855F00, 0xFFB82522, 0xFFF9D6D4, 0xFF400807,
        ),
    ),
    LoroColorTheme(
        id = "retro",
        label = "Terminal Retro",
        icon = Icons.Rounded.Terminal,
        dark = ideDarkPalette(
            0xFF040805, 0xFF08100A, 0xFF0D1910, 0xFF132417, 0xFF1A3120,
            0xFF2D6B3C, 0xFF1A3B22,
            0xFF39FF14, 0xFF021F04, 0xFF103818, 0xFFC8FFD0,
            0xFFFFB000, 0xFF261700, 0xFF3E2908, 0xFFFFE4A8,
            0xFF00E5A3, 0xFF00241A, 0xFF0A3D2F, 0xFFC2FFF0,
            0xFFD8FFE0, 0xFF78B886,
            0xFF39FF14, 0xFF0F3616, 0xFFC8FFD0,
            0xFFFFB000, 0xFFFF5555, 0xFF471212, 0xFFFFD8D8,
        ),
        light = ideDarkPalette(
            0xFFF1F5EC, 0xFFE8EFE0, 0xFFDFEAD4, 0xFFD4E2C6, 0xFFC8D9B8,
            0xFF4E6E52, 0xFFB8CCB0,
            0xFF0A6E26, 0xFFFFFFFF, 0xFFC7F0D0, 0xFF02260B,
            0xFF995700, 0xFFFFFFFF, 0xFFF7E2B8, 0xFF2F1800,
            0xFF006D5B, 0xFFFFFFFF, 0xFFC5ECE4, 0xFF00241D,
            0xFF0E2414, 0xFF3B5C43,
            0xFF0A6E26, 0xFFC7F0D0, 0xFF02260B,
            0xFF995700, 0xFFB3261E, 0xFFF9DEDC, 0xFF410E0B,
        ),
    ),
    LoroColorTheme(
        id = "monokai",
        label = "Monokai Pro",
        icon = Icons.Rounded.DataObject,
        dark = ideDarkPalette(
            0xFF1E1E1C, 0xFF242422, 0xFF2D2A2E, 0xFF373439, 0xFF423E44,
            0xFF727072, 0xFF444046,
            0xFFFFD866, 0xFF2B2100, 0xFF4C411E, 0xFFFFF0B8,
            0xFFFF6188, 0xFF3B0714, 0xFF52202E, 0xFFFFD9E2,
            0xFF78DCE8, 0xFF003036, 0xFF18444A, 0xFFCEF7FC,
            0xFFFCFCFA, 0xFFABABA7,
            0xFFA9DC76, 0xFF253B16, 0xFFD5F5B5,
            0xFFFC9867, 0xFFFF6188, 0xFF561A2B, 0xFFFFD8E2,
        ),
        light = ideDarkPalette(
            0xFFFAF9F7, 0xFFF2F0EC, 0xFFEAE7E1, 0xFFDFDCD4, 0xFFD4D0C7,
            0xFF73706B, 0xFFCBC7BE,
            0xFF8F5A00, 0xFFFFFFFF, 0xFFF8E3B5, 0xFF321C00,
            0xFFC42251, 0xFFFFFFFF, 0xFFFADCE4, 0xFF420517,
            0xFF0C6F7D, 0xFFFFFFFF, 0xFFCBEFF5, 0xFF02262C,
            0xFF22211F, 0xFF54524E,
            0xFF3E7318, 0xFFD4ECC2, 0xFF112904,
            0xFFA64B00, 0xFFC42251, 0xFFFADCE4, 0xFF420517,
        ),
    ),
)

fun voxColorThemeFor(paletteId: String): LoroColorTheme =
    LoroColorThemes.firstOrNull { it.id == paletteId } ?: LoroColorThemes.first()

fun voxPaletteFor(paletteId: String, darkTheme: Boolean): LoroPalette {
    val theme = voxColorThemeFor(paletteId)
    return if (darkTheme) theme.dark else theme.light
}

val LocalLoroColors = staticCompositionLocalOf { DarkLoroPalette }
val LocalLoroBrandIcon = staticCompositionLocalOf { LoroParrotBrandIcon }
val LoroBrandIcon: ImageVector @Composable @ReadOnlyComposable get() = LocalLoroBrandIcon.current

val GeminiBg: Color @Composable @ReadOnlyComposable get() = LocalLoroColors.current.bg
val GeminiSurface: Color @Composable @ReadOnlyComposable get() = LocalLoroColors.current.surface
val GeminiSurfaceLow: Color @Composable @ReadOnlyComposable get() = LocalLoroColors.current.surfaceLow
val GeminiSurfaceContainer: Color @Composable @ReadOnlyComposable get() = LocalLoroColors.current.surfaceContainer
val GeminiSurfaceHigh: Color @Composable @ReadOnlyComposable get() = LocalLoroColors.current.surfaceHigh
val GeminiSurfaceHighest: Color @Composable @ReadOnlyComposable get() = LocalLoroColors.current.surfaceHighest
val GeminiOutline: Color @Composable @ReadOnlyComposable get() = LocalLoroColors.current.outline
val GeminiOutlineVariant: Color @Composable @ReadOnlyComposable get() = LocalLoroColors.current.outlineVariant

val GeminiBlue: Color @Composable @ReadOnlyComposable get() = LocalLoroColors.current.blue
val GeminiOnPrimary: Color @Composable @ReadOnlyComposable get() = LocalLoroColors.current.onPrimary
val GeminiPrimaryContainer: Color @Composable @ReadOnlyComposable get() = LocalLoroColors.current.primaryContainer
val GeminiOnPrimaryContainer: Color @Composable @ReadOnlyComposable get() = LocalLoroColors.current.onPrimaryContainer

val GeminiViolet: Color @Composable @ReadOnlyComposable get() = LocalLoroColors.current.violet
val GeminiOnSecondary: Color @Composable @ReadOnlyComposable get() = LocalLoroColors.current.onSecondary
val GeminiSecondaryContainer: Color @Composable @ReadOnlyComposable get() = LocalLoroColors.current.secondaryContainer
val GeminiOnSecondaryContainer: Color @Composable @ReadOnlyComposable get() = LocalLoroColors.current.onSecondaryContainer

val GeminiTeal: Color @Composable @ReadOnlyComposable get() = LocalLoroColors.current.teal
val GeminiOnTertiary: Color @Composable @ReadOnlyComposable get() = LocalLoroColors.current.onTertiary
val GeminiTertiaryContainer: Color @Composable @ReadOnlyComposable get() = LocalLoroColors.current.tertiaryContainer
val GeminiOnTertiaryContainer: Color @Composable @ReadOnlyComposable get() = LocalLoroColors.current.onTertiaryContainer

val GeminiText: Color @Composable @ReadOnlyComposable get() = LocalLoroColors.current.text
val GeminiTextMuted: Color @Composable @ReadOnlyComposable get() = LocalLoroColors.current.textMuted

val GeminiSuccess: Color @Composable @ReadOnlyComposable get() = LocalLoroColors.current.success
val GeminiSuccessContainer: Color @Composable @ReadOnlyComposable get() = LocalLoroColors.current.successContainer
val GeminiOnSuccessContainer: Color @Composable @ReadOnlyComposable get() = LocalLoroColors.current.onSuccessContainer

val GeminiWarning: Color @Composable @ReadOnlyComposable get() = LocalLoroColors.current.warning
val GeminiError: Color @Composable @ReadOnlyComposable get() = LocalLoroColors.current.error
val GeminiErrorContainer: Color @Composable @ReadOnlyComposable get() = LocalLoroColors.current.errorContainer
val GeminiOnErrorContainer: Color @Composable @ReadOnlyComposable get() = LocalLoroColors.current.onErrorContainer

/* Colours that do not follow the theme on purpose (the image viewer is always black, the new-device banner is always
   amber, the branch lanes are a fixed palette shared with the web). They live here so no screen hardcodes a hex. */
val ViewerInk = Color(0xFFE8EAED)
val ViewerInkMuted = Color(0xFFA7ABB6)
val WarningBannerInk = Color(0xFF1A1200)
val LiveOrbIdleColors = listOf(Color(0xFF232734), Color(0xFF2C3142))
val BranchLaneColors = listOf(
    Color(0xFF5B9BF8), Color(0xFFE8A33D), Color(0xFF45B883), Color(0xFFDB70B8),
    Color(0xFF9784F2), Color(0xFFE5735F), Color(0xFF33B6C4), Color(0xFFA9B83F),
)

private fun colorSchemeFrom(p: LoroPalette, darkTheme: Boolean) = if (darkTheme) {
    darkColorScheme(
        primary = p.blue, onPrimary = p.onPrimary, primaryContainer = p.primaryContainer, onPrimaryContainer = p.onPrimaryContainer,
        secondary = p.violet, onSecondary = p.onSecondary, secondaryContainer = p.secondaryContainer, onSecondaryContainer = p.onSecondaryContainer,
        tertiary = p.teal, onTertiary = p.onTertiary, tertiaryContainer = p.tertiaryContainer, onTertiaryContainer = p.onTertiaryContainer,
        background = p.bg, onBackground = p.text, surface = p.surface, onSurface = p.text,
        surfaceVariant = p.surfaceContainer, onSurfaceVariant = p.textMuted,
        surfaceContainerLowest = p.bg, surfaceContainerLow = p.surfaceLow, surfaceContainer = p.surfaceContainer,
        surfaceContainerHigh = p.surfaceHigh, surfaceContainerHighest = p.surfaceHighest,
        outline = p.outline, outlineVariant = p.outlineVariant,
        error = p.error, onError = Color(0xFF690005), errorContainer = p.errorContainer, onErrorContainer = p.onErrorContainer
    )
} else {
    lightColorScheme(
        primary = p.blue, onPrimary = p.onPrimary, primaryContainer = p.primaryContainer, onPrimaryContainer = p.onPrimaryContainer,
        secondary = p.violet, onSecondary = p.onSecondary, secondaryContainer = p.secondaryContainer, onSecondaryContainer = p.onSecondaryContainer,
        tertiary = p.teal, onTertiary = p.onTertiary, tertiaryContainer = p.tertiaryContainer, onTertiaryContainer = p.onTertiaryContainer,
        background = p.bg, onBackground = p.text, surface = p.surface, onSurface = p.text,
        surfaceVariant = p.surfaceContainer, onSurfaceVariant = p.textMuted,
        surfaceContainerLowest = Color(0xFFFFFFFF), surfaceContainerLow = p.surfaceLow, surfaceContainer = p.surfaceContainer,
        surfaceContainerHigh = p.surfaceHigh, surfaceContainerHighest = p.surfaceHighest,
        outline = p.outline, outlineVariant = p.outlineVariant,
        error = p.error, onError = Color(0xFFFFFFFF), errorContainer = p.errorContainer, onErrorContainer = p.onErrorContainer
    )
}

/*
 * Same typefaces as the web client (chat.html / setup.html), bundled so they also work in the
 * FOSS build without Google Play Services: Alata for headlines, Instrument Sans for text and
 * menus, Source Code Pro for code and the terminal.
 */
private val LoroDisplay = FontFamily(Font(R.font.alata_regular, FontWeight.Normal))

@OptIn(ExperimentalTextApi::class)
private fun variable(resId: Int, weight: Int) =
    Font(resId, FontWeight(weight), variationSettings = FontVariation.Settings(FontVariation.weight(weight)))

/** Geologica SemiBold, only for the product name «Loro» (branding/fonts, OFL); the rest of the UI keeps its fonts. */
internal val LoroNameFont = FontFamily(variable(R.font.geologica, 600))

private fun variableFamily(resId: Int) = FontFamily(
    variable(resId, 400),
    variable(resId, 500),
    variable(resId, 600),
    variable(resId, 700),
)

private val DefaultSans = variableFamily(R.font.instrument_sans)
private val DefaultMono = FontFamily(
    variable(R.font.source_code_pro, 400),
    variable(R.font.source_code_pro, 500),
    variable(R.font.source_code_pro, 600),
)
private val InterFamily = variableFamily(R.font.inter)
private val JetBrainsFamily = variableFamily(R.font.jetbrains_mono)
private val FiraCodeFamily = variableFamily(R.font.fira_code)
private val IbmPlexSansFamily = variableFamily(R.font.ibm_plex_sans)
private val IbmPlexMonoFamily = FontFamily(Font(R.font.ibm_plex_mono, FontWeight.Normal))
private val SpaceGroteskFamily = variableFamily(R.font.space_grotesk)
private val Vt323Family = FontFamily(Font(R.font.vt323_regular, FontWeight.Normal))
private val UbuntuFamily = FontFamily(Font(R.font.ubuntu_regular, FontWeight.Normal))
private val JakartaFamily = variableFamily(R.font.plus_jakarta_sans)
private val LiterataFamily = variableFamily(R.font.literata)
private val RobotoMonoFamily = variableFamily(R.font.roboto_mono)

data class LoroFontTheme(
    val id: String,
    val label: String,
    val subtitle: String,
    val display: FontFamily,
    val sans: FontFamily,
    val mono: FontFamily,
    /** Size correction: fonts differ a lot at the same sp (monospace ones are about 36% wider). */
    val sizeScale: Float = 1f,
)

val LoroFontThemes: List<LoroFontTheme> = listOf(
    LoroFontTheme("loro", "Loro", "Alata + Instrument", LoroDisplay, DefaultSans, DefaultMono),
    LoroFontTheme("inter", "Inter", "Clean and modern", InterFamily, InterFamily, DefaultMono, sizeScale = 0.94f),
    LoroFontTheme("jetbrains", "JetBrains Mono", "Monospaced, for code", JetBrainsFamily, JetBrainsFamily, JetBrainsFamily, sizeScale = 0.85f),
    LoroFontTheme("fira", "Fira Code", "Code ligatures", FiraCodeFamily, FiraCodeFamily, FiraCodeFamily, sizeScale = 0.86f),
    LoroFontTheme("ibm_plex", "IBM Plex", "Technical engineering", IbmPlexSansFamily, IbmPlexSansFamily, IbmPlexMonoFamily),
    LoroFontTheme("space", "Space Grotesk", "Modern geometric", SpaceGroteskFamily, SpaceGroteskFamily, JetBrainsFamily, sizeScale = 0.97f),
    LoroFontTheme("retro_crt", "Retro CRT", "Terminal 1984", Vt323Family, IbmPlexMonoFamily, Vt323Family, sizeScale = 0.86f),
    LoroFontTheme("ubuntu", "Ubuntu", "Linux classic", UbuntuFamily, UbuntuFamily, IbmPlexMonoFamily),
    LoroFontTheme("jakarta", "Plus Jakarta", "Soft and readable", JakartaFamily, JakartaFamily, RobotoMonoFamily, sizeScale = 0.96f),
    LoroFontTheme("literata", "Literata", "Editorial style", LiterataFamily, LiterataFamily, DefaultMono, sizeScale = 0.97f),
)

data class LoroStylePreset(
    val id: String,
    val label: String,
    val subtitle: String,
    val paletteId: String,
    val fontId: String,
    val themeMode: String,
)

val LoroStylePresets: List<LoroStylePreset> = listOf(
    LoroStylePreset("loro", "Loro", "Original · Dark", "loro", "loro", "dark"),
    LoroStylePreset("retro_crt", "Terminal 1984", "Green CRT phosphor", "retro", "retro_crt", "dark"),
    LoroStylePreset("tokyo_ide", "Tokyo IDE", "Neon + JetBrains", "tokyo", "jetbrains", "dark"),
    LoroStylePreset("dracula_fira", "Dracula Dev", "Purple + Fira Code", "dracula", "fira", "dark"),
    LoroStylePreset("gruvbox_plex", "Gruvbox Lab", "Amber + IBM Plex", "gruvbox", "ibm_plex", "dark"),
    LoroStylePreset("paper_docs", "Paper Docs", "Light + Literata", "catppuccin", "literata", "light"),
)

fun voxFontThemeFor(fontId: String): LoroFontTheme =
    LoroFontThemes.firstOrNull { it.id == fontId } ?: LoroFontThemes.first()

val LocalLoroFonts = staticCompositionLocalOf { LoroFontThemes.first() }

val LoroSans: FontFamily @Composable @ReadOnlyComposable get() = LocalLoroFonts.current.sans
val LoroMono: FontFamily @Composable @ReadOnlyComposable get() = LocalLoroFonts.current.mono

private fun baseTypography(fontTheme: LoroFontTheme) = Typography(
    displaySmall = TextStyle(
        fontFamily = fontTheme.display,
        fontWeight = FontWeight.Normal,
        fontSize = 30.sp,
        lineHeight = 38.sp,
        letterSpacing = (-0.25).sp
    ),
    headlineMedium = TextStyle(
        fontFamily = fontTheme.display,
        fontWeight = FontWeight.Normal,
        fontSize = 22.sp,
        lineHeight = 28.sp
    ),
    titleLarge = TextStyle(
        fontFamily = fontTheme.sans,
        fontWeight = FontWeight.SemiBold,
        fontSize = 18.sp,
        lineHeight = 24.sp
    ),
    titleMedium = TextStyle(
        fontFamily = fontTheme.sans,
        fontWeight = FontWeight.SemiBold,
        fontSize = 16.sp,
        lineHeight = 22.sp
    ),
    titleSmall = TextStyle(
        fontFamily = fontTheme.sans,
        fontWeight = FontWeight.SemiBold,
        fontSize = 14.sp,
        lineHeight = 20.sp,
        letterSpacing = 0.1.sp
    ),
    bodyLarge = TextStyle(
        fontFamily = fontTheme.sans,
        fontWeight = FontWeight.Normal,
        fontSize = 16.sp,
        lineHeight = 24.sp
    ),
    bodyMedium = TextStyle(
        fontFamily = fontTheme.sans,
        fontWeight = FontWeight.Normal,
        fontSize = 14.sp,
        lineHeight = 21.sp,
        letterSpacing = 0.1.sp
    ),
    bodySmall = TextStyle(
        fontFamily = fontTheme.sans,
        fontWeight = FontWeight.Normal,
        fontSize = 12.sp,
        lineHeight = 18.sp,
        letterSpacing = 0.2.sp
    ),
    labelLarge = TextStyle(
        fontFamily = fontTheme.sans,
        fontWeight = FontWeight.Medium,
        fontSize = 14.sp,
        lineHeight = 20.sp,
        letterSpacing = 0.1.sp
    ),
    labelMedium = TextStyle(
        fontFamily = fontTheme.sans,
        fontWeight = FontWeight.Medium,
        fontSize = 12.sp,
        lineHeight = 16.sp,
        letterSpacing = 0.3.sp
    ),
    labelSmall = TextStyle(
        fontFamily = fontTheme.sans,
        fontWeight = FontWeight.Medium,
        fontSize = 11.sp,
        lineHeight = 14.sp,
        letterSpacing = 0.4.sp
    )
)

private fun typographyFor(fontTheme: LoroFontTheme): Typography {
    val base = baseTypography(fontTheme)
    val scale = fontTheme.sizeScale
    if (scale == 1f) return base
    // ADU-17: shrunk fonts never go under 11 sp (11 sp is already the smallest style at 100 %).
    fun TextStyle.scaled(): TextStyle {
        val size = maxOf((fontSize * scale).value, 11f)
        val ratio = size / fontSize.value
        return copy(fontSize = size.sp, lineHeight = lineHeight * (if (fontSize.value * scale >= 11f) scale else ratio))
    }
    return base.copy(
        displaySmall = base.displaySmall.scaled(), headlineMedium = base.headlineMedium.scaled(),
        titleLarge = base.titleLarge.scaled(), titleMedium = base.titleMedium.scaled(), titleSmall = base.titleSmall.scaled(),
        bodyLarge = base.bodyLarge.scaled(), bodyMedium = base.bodyMedium.scaled(), bodySmall = base.bodySmall.scaled(),
        labelLarge = base.labelLarge.scaled(), labelMedium = base.labelMedium.scaled(), labelSmall = base.labelSmall.scaled(),
    )
}

@Composable
fun LoroTheme(
    darkTheme: Boolean = true,
    paletteId: String = "loro",
    fontId: String = "loro",
    iconId: String = "auto",
    content: @Composable () -> Unit
) {
    val colorTheme = voxColorThemeFor(paletteId)
    val palette = if (darkTheme) colorTheme.dark else colorTheme.light
    val fontTheme = voxFontThemeFor(fontId)
    val brandIcon = if (iconId == "auto") colorTheme.icon else voxBrandIconFor(iconId).icon
    val colorScheme = colorSchemeFrom(palette, darkTheme)
    val view = LocalView.current
    if (!view.isInEditMode) {
        SideEffect {
            val window = (view.context as? Activity)?.window
            if (window != null) {
                val ctrl = WindowCompat.getInsetsController(window, view)
                ctrl.isAppearanceLightStatusBars = !darkTheme
                ctrl.isAppearanceLightNavigationBars = !darkTheme
            }
        }
    }
    CompositionLocalProvider(
        LocalLoroColors provides palette,
        LocalLoroFonts provides fontTheme,
        LocalLoroBrandIcon provides brandIcon
    ) {
        MaterialTheme(
            colorScheme = colorScheme,
            typography = androidx.compose.runtime.remember(fontTheme) { typographyFor(fontTheme) },
            content = content
        )
    }
}
