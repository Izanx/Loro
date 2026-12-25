package dev.sergiomoral.loro.ui.components

import androidx.compose.foundation.ExperimentalFoundationApi
import kotlinx.coroutines.delay
import androidx.compose.ui.focus.onFocusChanged
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.foundation.layout.ExperimentalLayoutApi
import androidx.compose.foundation.layout.isImeVisible
import androidx.compose.foundation.layout.WindowInsets
import androidx.compose.foundation.relocation.bringIntoViewRequester
import androidx.compose.foundation.relocation.BringIntoViewRequester
import androidx.compose.ui.semantics.progressBarRangeInfo
import androidx.compose.ui.semantics.setProgress
import androidx.compose.material3.PlainTooltip
import androidx.compose.animation.animateColorAsState
import androidx.compose.animation.core.FastOutSlowInEasing
import androidx.compose.animation.core.RepeatMode
import androidx.compose.animation.core.animateDpAsState
import androidx.compose.animation.core.animateFloat
import androidx.compose.animation.core.infiniteRepeatable
import androidx.compose.animation.core.keyframes
import androidx.compose.animation.core.rememberInfiniteTransition
import androidx.compose.animation.core.tween
import androidx.compose.foundation.Canvas
import androidx.compose.foundation.background
import androidx.compose.foundation.border
import androidx.compose.foundation.gestures.detectHorizontalDragGestures
import androidx.compose.foundation.gestures.detectTapGestures
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.heightIn
import androidx.compose.material3.LocalContentColor
import androidx.compose.foundation.verticalScroll
import androidx.compose.foundation.layout.imePadding
import androidx.compose.foundation.layout.navigationBarsPadding
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.offset
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.layout.width
import androidx.compose.foundation.selection.selectable
import androidx.compose.foundation.selection.toggleable
import androidx.compose.material.icons.rounded.Check
import androidx.compose.runtime.getValue
import androidx.compose.runtime.remember
import androidx.compose.runtime.setValue
import androidx.compose.ui.draw.alpha
import androidx.compose.ui.draw.clip
import androidx.compose.ui.geometry.CornerRadius
import androidx.compose.ui.geometry.Offset
import androidx.compose.ui.geometry.Size
import androidx.compose.ui.graphics.drawscope.withTransform
import androidx.compose.ui.graphics.drawscope.Stroke
import androidx.compose.ui.graphics.graphicsLayer
import androidx.compose.ui.unit.Dp
import kotlin.math.sin
import androidx.compose.ui.input.pointer.pointerInput
import androidx.compose.ui.semantics.Role
import androidx.compose.ui.semantics.clearAndSetSemantics
import androidx.compose.ui.semantics.contentDescription
import androidx.compose.ui.semantics.semantics
import androidx.compose.ui.semantics.stateDescription
import androidx.compose.foundation.BorderStroke
import androidx.compose.foundation.layout.PaddingValues
import androidx.compose.foundation.layout.RowScope
import androidx.compose.foundation.layout.defaultMinSize
import androidx.compose.foundation.shape.CircleShape
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.foundation.text.KeyboardActions
import androidx.compose.foundation.text.KeyboardOptions
import androidx.compose.material3.AlertDialog
import androidx.compose.material3.DropdownMenu
import androidx.compose.material3.Icon
import dev.sergiomoral.loro.ui.i18n.Text
import dev.sergiomoral.loro.ui.i18n.tr
import androidx.compose.foundation.clickable
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.ColumnScope
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.Spacer
import androidx.compose.ui.Alignment
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.graphics.vector.ImageVector
import androidx.compose.material3.Button
import androidx.compose.material3.ButtonDefaults
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.minimumInteractiveComponentSize
import androidx.compose.material3.OutlinedTextField
import androidx.compose.material3.OutlinedTextFieldDefaults
import androidx.compose.material3.ProvideTextStyle
import androidx.compose.material3.TextFieldColors
import androidx.compose.runtime.Composable
import androidx.compose.ui.Modifier
import androidx.compose.ui.text.TextStyle
import androidx.compose.ui.text.input.VisualTransformation
import androidx.compose.ui.unit.dp
import dev.sergiomoral.loro.ui.theme.GeminiBlue
import dev.sergiomoral.loro.ui.theme.LoroParrotGlyph
import dev.sergiomoral.loro.ui.theme.GeminiError
import dev.sergiomoral.loro.ui.theme.GeminiOnPrimaryContainer
import dev.sergiomoral.loro.ui.theme.GeminiOutlineVariant
import dev.sergiomoral.loro.ui.theme.GeminiPrimaryContainer
import dev.sergiomoral.loro.ui.theme.GeminiSurfaceContainer
import dev.sergiomoral.loro.ui.theme.GeminiSurfaceLow
import dev.sergiomoral.loro.ui.theme.GeminiText
import dev.sergiomoral.loro.ui.theme.GeminiTextMuted

/*
 * Loro design-system building blocks. Screens use these instead of bare Material components so
 * every button, field and dialog matches the chat (pill buttons, 16dp fields, Vox palette).
 * Signatures mirror Material's so swapping a component is a rename.
 */

val LoroFieldShape = RoundedCornerShape(16.dp)

enum class LoroButtonStyle { Tonal, Primary, Danger }

@Composable
fun voxFieldColors(): TextFieldColors = OutlinedTextFieldDefaults.colors(
    focusedTextColor = GeminiText,
    unfocusedTextColor = GeminiText,
    focusedContainerColor = GeminiSurfaceContainer,
    unfocusedContainerColor = GeminiSurfaceContainer,
    disabledContainerColor = GeminiSurfaceContainer,
    focusedBorderColor = GeminiBlue,
    unfocusedBorderColor = GeminiOutlineVariant,
    focusedLabelColor = GeminiBlue,
    unfocusedLabelColor = GeminiTextMuted,
    focusedPlaceholderColor = GeminiTextMuted,
    unfocusedPlaceholderColor = GeminiTextMuted,
    cursorColor = GeminiBlue,
)

/** Pill-shaped action button. Same call shape as Material's TextButton. */
@Composable
fun LoroTextButton(
    onClick: () -> Unit,
    modifier: Modifier = Modifier,
    enabled: Boolean = true,
    style: LoroButtonStyle = LoroButtonStyle.Tonal,
    contentPadding: PaddingValues = PaddingValues(horizontal = 14.dp, vertical = 6.dp),
    autoIcon: Boolean = true,
    content: @Composable RowScope.() -> Unit,
) {
    val (container, contentColor) = when (style) {
        LoroButtonStyle.Primary -> GeminiPrimaryContainer to GeminiOnPrimaryContainer
        LoroButtonStyle.Danger -> GeminiError.copy(alpha = 0.16f) to GeminiError
        LoroButtonStyle.Tonal -> GeminiSurfaceContainer to GeminiText
    }
    Button(
        onClick = onClick,
        modifier = modifier.defaultMinSize(minHeight = 36.dp),
        enabled = enabled,
        shape = CircleShape,
        colors = ButtonDefaults.buttonColors(
            containerColor = container,
            contentColor = contentColor,
            disabledContainerColor = GeminiSurfaceContainer.copy(alpha = 0.5f),
            disabledContentColor = GeminiTextMuted,
        ),
        border = BorderStroke(1.dp, if (style == LoroButtonStyle.Primary) GeminiBlue.copy(alpha = 0.5f) else GeminiOutlineVariant),
        contentPadding = contentPadding,
    ) {
        // The label's icon comes by itself (ButtonIcons); buttons that draw their own pass autoIcon = false.
        androidx.compose.runtime.CompositionLocalProvider(LocalButtonAutoIcon provides autoIcon) {
            ProvideTextStyle(MaterialTheme.typography.labelLarge, content = { content() })
        }
    }
}

/** The keyboard takes a moment to settle; then the focused field is scrolled into view. */
private const val KEYBOARD_SETTLE_MS = 250L

/** Text field with the Vox look. Same parameter order as Material's OutlinedTextField. */
@OptIn(ExperimentalLayoutApi::class, ExperimentalFoundationApi::class)
@Composable
fun LoroTextField(
    value: String,
    onValueChange: (String) -> Unit,
    modifier: Modifier = Modifier,
    enabled: Boolean = true,
    readOnly: Boolean = false,
    textStyle: TextStyle = MaterialTheme.typography.bodyMedium,
    label: @Composable (() -> Unit)? = null,
    placeholder: @Composable (() -> Unit)? = null,
    leadingIcon: @Composable (() -> Unit)? = null,
    trailingIcon: @Composable (() -> Unit)? = null,
    supportingText: @Composable (() -> Unit)? = null,
    isError: Boolean = false,
    visualTransformation: VisualTransformation = VisualTransformation.None,
    keyboardOptions: KeyboardOptions = KeyboardOptions.Default,
    keyboardActions: KeyboardActions = KeyboardActions.Default,
    singleLine: Boolean = false,
    maxLines: Int = if (singleLine) 1 else Int.MAX_VALUE,
    minLines: Int = 1,
    shape: androidx.compose.ui.graphics.Shape = LoroFieldShape,
) {
    // When the keyboard comes up over a focused field, scroll it into view: what you type is always visible.
    val requester = remember { BringIntoViewRequester() }
    var focused by remember { mutableStateOf(false) }
    val keyboard = WindowInsets.isImeVisible
    LaunchedEffect(focused, keyboard) {
        if (focused && keyboard) {
            delay(KEYBOARD_SETTLE_MS)
            requester.bringIntoView()
        }
    }
    OutlinedTextField(
        value = value,
        onValueChange = onValueChange,
        modifier = modifier.bringIntoViewRequester(requester).onFocusChanged { focused = it.isFocused },
        enabled = enabled,
        readOnly = readOnly,
        textStyle = textStyle,
        label = label,
        placeholder = placeholder,
        leadingIcon = leadingIcon,
        trailingIcon = trailingIcon,
        supportingText = supportingText,
        isError = isError,
        visualTransformation = visualTransformation,
        keyboardOptions = keyboardOptions,
        keyboardActions = keyboardActions,
        singleLine = singleLine,
        maxLines = maxLines,
        minLines = minLines,
        shape = shape,
        colors = voxFieldColors(),
    )
}

/**
 * What used to be a dialog in the middle of the screen: it rises from the bottom, like the rest of the sheets of the app
 * (the thumb reaches it and the chat stays in view above). Same call shape as Material's AlertDialog, so every use of it
 * changed at once.
 */
@OptIn(androidx.compose.material3.ExperimentalMaterial3Api::class)
@Composable
fun LoroAlertDialog(
    onDismissRequest: () -> Unit,
    confirmButton: @Composable () -> Unit,
    modifier: Modifier = Modifier,
    dismissButton: @Composable (() -> Unit)? = null,
    icon: @Composable (() -> Unit)? = null,
    title: @Composable (() -> Unit)? = null,
    text: @Composable (() -> Unit)? = null,
    /** A swipe down or a tap outside does not close it (there is something written); «Back» still asks the caller. */
    keepOpen: Boolean = false,
) {
    val held by androidx.compose.runtime.rememberUpdatedState(keepOpen)
    val mayChange = remember { { value: androidx.compose.material3.SheetValue -> value != androidx.compose.material3.SheetValue.Hidden || !held } }
    val sheetState = androidx.compose.material3.rememberModalBottomSheetState(skipPartiallyExpanded = true, confirmValueChange = mayChange)
    androidx.compose.material3.ModalBottomSheet(
        onDismissRequest = onDismissRequest,
        sheetState = sheetState,
        properties = androidx.compose.material3.ModalBottomSheetProperties(shouldDismissOnBackPress = !keepOpen),
        modifier = modifier,
        containerColor = GeminiSurfaceLow,
        contentColor = GeminiText,
        shape = RoundedCornerShape(topStart = 28.dp, topEnd = 28.dp),
    ) {
        SheetStatusBarIcons()
        androidx.activity.compose.BackHandler(enabled = keepOpen, onBack = onDismissRequest)
        androidx.compose.foundation.layout.Column(
            modifier = Modifier
                .fillMaxWidth()
                .navigationAndImePadding()
                .padding(horizontal = 20.dp)
                .padding(bottom = 16.dp),
            verticalArrangement = androidx.compose.foundation.layout.Arrangement.spacedBy(12.dp),
        ) {
            // What is long scrolls; the buttons stay in sight.
            androidx.compose.foundation.layout.Column(
                // Bounded, like the text slot of a Material dialog; no scroll of its own: what has much text brings its own
                // (a scroll inside another one has no height to measure and the app closes).
                modifier = Modifier.heightIn(max = (androidx.compose.ui.platform.LocalConfiguration.current.screenHeightDp * 0.6f).dp),
                verticalArrangement = androidx.compose.foundation.layout.Arrangement.spacedBy(12.dp),
            ) {
                icon?.let {
                    androidx.compose.runtime.CompositionLocalProvider(LocalContentColor provides GeminiBlue) { it() }
                }
                title?.let {
                    androidx.compose.runtime.CompositionLocalProvider(LocalContentColor provides GeminiText) {
                        androidx.compose.material3.ProvideTextStyle(MaterialTheme.typography.titleLarge) { it() }
                    }
                }
                text?.let {
                    androidx.compose.runtime.CompositionLocalProvider(LocalContentColor provides GeminiTextMuted) {
                        androidx.compose.material3.ProvideTextStyle(MaterialTheme.typography.bodyMedium) { it() }
                    }
                }
            }
            androidx.compose.foundation.layout.Row(
                modifier = Modifier.fillMaxWidth(),
                horizontalArrangement = androidx.compose.foundation.layout.Arrangement.spacedBy(8.dp, Alignment.End),
                verticalAlignment = Alignment.CenterVertically,
            ) {
                dismissButton?.invoke()
                confirmButton()
            }
        }
    }
}

private fun Modifier.navigationAndImePadding(): Modifier = this
    .navigationBarsPadding()
    .imePadding()

/**
 * Pill switch in the Vox palette: dark blue track with a check when on.
 *
 * With a null [onCheckedChange] the switch only shows the state: the row that holds it is the control (see
 * `SwitchRow`), so touching the text works and a screen reader reads the title and the state as one thing. When the
 * title is a separate Text next to a live switch, pass it as [label] so a screen reader names the control.
 */
@Composable
fun LoroSwitch(
    checked: Boolean,
    onCheckedChange: ((Boolean) -> Unit)?,
    modifier: Modifier = Modifier,
    enabled: Boolean = true,
    label: String? = null,
) {
    val offset by androidx.compose.animation.core.animateDpAsState(if (checked) 20.dp else 2.dp, label = "thumb")
    val track by androidx.compose.animation.animateColorAsState(if (checked) GeminiPrimaryContainer else GeminiSurfaceContainer, label = "track")
    val border by androidx.compose.animation.animateColorAsState(if (checked) GeminiBlue else GeminiOutlineVariant, label = "border")
    // The pill is 46x28 dp; the control around it is the 48 dp touch target of Android.
    androidx.compose.foundation.layout.Box(
        modifier.then(
            if (onCheckedChange != null) {
                Modifier.minimumInteractiveComponentSize()
                    .toggleable(value = checked, enabled = enabled, role = Role.Switch, onValueChange = onCheckedChange)
                    // The title is a sibling Text: TalkBack would read «switch, on» with no name (FAB84-09).
                    .then(if (label != null) Modifier.semantics { contentDescription = tr(label) } else Modifier)
            } else {
                Modifier.clearAndSetSemantics { }
            },
        ),
        contentAlignment = androidx.compose.ui.Alignment.Center,
    ) {
        androidx.compose.foundation.layout.Box(
            Modifier
                .size(width = 46.dp, height = 28.dp)
                .alpha(if (enabled) 1f else 0.45f)
                .clip(CircleShape)
                .background(track)
                .border(1.dp, border, CircleShape),
            contentAlignment = androidx.compose.ui.Alignment.CenterStart,
        ) {
            androidx.compose.foundation.layout.Box(
                Modifier.offset(x = offset).size(22.dp).clip(CircleShape).background(if (checked) GeminiBlue else GeminiTextMuted),
                contentAlignment = androidx.compose.ui.Alignment.Center,
            ) {
                if (checked) androidx.compose.material3.Icon(
                    androidx.compose.material.icons.Icons.Rounded.Check, null,
                    Modifier.size(14.dp), tint = MaterialTheme.colorScheme.onPrimary,
                )
            }
        }
    }
}

/** Rounded checkbox matching LoroSwitch. */
@Composable
fun LoroCheckbox(checked: Boolean, onCheckedChange: (Boolean) -> Unit, modifier: Modifier = Modifier) {
    androidx.compose.foundation.layout.Box(
        modifier
            .size(22.dp)
            .clip(RoundedCornerShape(7.dp))
            .background(if (checked) GeminiBlue else GeminiSurfaceContainer)
            .border(1.5.dp, if (checked) GeminiBlue else GeminiOutlineVariant, RoundedCornerShape(7.dp))
            .toggleable(value = checked, role = Role.Checkbox, onValueChange = onCheckedChange),
        contentAlignment = androidx.compose.ui.Alignment.Center,
    ) {
        if (checked) androidx.compose.material3.Icon(
            androidx.compose.material.icons.Icons.Rounded.Check, null, Modifier.size(15.dp),
            tint = MaterialTheme.colorScheme.onPrimary,
        )
    }
}

/**
 * Custom slider: thick rounded track, filled part in the accent colour, outlined thumb and a
 * floating value label while dragging.
 */
@Composable
fun LoroSlider(
    value: Float,
    onValueChange: (Float) -> Unit,
    onValueChangeFinished: () -> Unit = {},
    valueRange: ClosedFloatingPointRange<Float>,
    accentColor: androidx.compose.ui.graphics.Color = GeminiBlue,
    label: (Float) -> String = { String.format(dev.sergiomoral.loro.ui.i18n.AppLanguage.locale, "%.2f", it) },
    modifier: Modifier = Modifier,
) {
    var dragging by androidx.compose.runtime.remember { androidx.compose.runtime.mutableStateOf(false) }
    val span = valueRange.endInclusive - valueRange.start
    val fraction = ((value - valueRange.start) / span).coerceIn(0f, 1f)
    val trackColor = GeminiSurfaceContainer
    val outline = GeminiOutlineVariant
    val thumbFill = GeminiSurfaceLow
    // ADU-16: the gesture handlers live across recompositions: they must call the latest lambdas and measure the current width.
    val onChange by androidx.compose.runtime.rememberUpdatedState(onValueChange)
    val onFinished by androidx.compose.runtime.rememberUpdatedState(onValueChangeFinished)
    androidx.compose.foundation.layout.BoxWithConstraints(modifier.fillMaxWidth().height(44.dp)) {
        val widthPx = constraints.maxWidth.toFloat()
        val thumbRadius = with(androidx.compose.ui.platform.LocalDensity.current) { 11.dp.toPx() }
        fun valueAt(x: Float): Float {
            val usable = (widthPx - 2 * thumbRadius).coerceAtLeast(1f)
            val f = ((x - thumbRadius) / usable).coerceIn(0f, 1f)
            return valueRange.start + f * span
        }
        androidx.compose.foundation.Canvas(
            Modifier
                .fillMaxWidth()
                .height(44.dp)
                .pointerInput(valueRange, widthPx) {
                    detectTapGestures { onChange(valueAt(it.x)); onFinished() }
                }
                .pointerInput(valueRange, widthPx) {
                    detectHorizontalDragGestures(
                        onDragStart = { dragging = true; onChange(valueAt(it.x)) },
                        onDragEnd = { dragging = false; onFinished() },
                        onDragCancel = { dragging = false; onFinished() },
                    ) { change, _ -> onChange(valueAt(change.position.x)) }
                }
                .semantics {
                    stateDescription = label(value)
                    // A screen reader or switch control can adjust it without dragging.
                    progressBarRangeInfo = androidx.compose.ui.semantics.ProgressBarRangeInfo(value, valueRange)
                    setProgress { target -> onValueChange(target.coerceIn(valueRange)); onValueChangeFinished(); true }
                },
        ) {
            val cy = size.height * 0.62f
            val trackH = 8.dp.toPx()
            val usable = size.width - 2 * thumbRadius
            val x = thumbRadius + usable * fraction
            drawRoundRect(trackColor, Offset(thumbRadius, cy - trackH / 2), Size(usable, trackH), CornerRadius(trackH / 2))
            drawRoundRect(outline, Offset(thumbRadius, cy - trackH / 2), Size(usable, trackH), CornerRadius(trackH / 2), style = Stroke(1.dp.toPx()))
            drawRoundRect(accentColor, Offset(thumbRadius, cy - trackH / 2), Size(x - thumbRadius, trackH), CornerRadius(trackH / 2))
            drawCircle(thumbFill, thumbRadius, Offset(x, cy))
            drawCircle(accentColor, thumbRadius, Offset(x, cy), style = Stroke(3.dp.toPx()))
            drawCircle(accentColor, thumbRadius * 0.38f, Offset(x, cy))
        }
        if (dragging) {
            val density = androidx.compose.ui.platform.LocalDensity.current
            val xDp = with(density) { (thumbRadius + (widthPx - 2 * thumbRadius) * fraction).toDp() }
            androidx.compose.material3.Surface(
                shape = CircleShape,
                color = accentColor,
                modifier = Modifier.offset(x = xDp - 22.dp, y = (-6).dp).width(44.dp),
            ) {
                androidx.compose.material3.Text(
                    tr(label(value)), style = MaterialTheme.typography.labelSmall,
                    color = MaterialTheme.colorScheme.onPrimary,
                    textAlign = androidx.compose.ui.text.style.TextAlign.Center,
                    modifier = Modifier.padding(vertical = 3.dp),
                )
            }
        }
    }
}

/**
 * Segmented pill selector, the same look as the Archivos / Diffs / Terminal switcher.
 * When the options do not fit in one row, a pill broken over two lines looks wrong: each option then
 * becomes its own pill and they wrap like chips.
 */
@OptIn(androidx.compose.foundation.layout.ExperimentalLayoutApi::class)
@Composable
fun <T> LoroSegmented(options: List<Pair<T, String>>, selected: T, onSelect: (T) -> Unit, modifier: Modifier = Modifier) {
    val style = MaterialTheme.typography.labelMedium
    val measurer = androidx.compose.ui.text.rememberTextMeasurer()
    val density = androidx.compose.ui.platform.LocalDensity.current
    val labels = options.map { tr(it.second) }
    androidx.compose.foundation.layout.BoxWithConstraints(modifier) {
        // Each option: its text plus 12 dp each side, 2 dp between them, 3 dp of padding and the 1 dp outline around.
        val needed = with(density) {
            labels.sumOf { measurer.measure(it, style, maxLines = 1).size.width }.toDp()
        } + 24.dp * labels.size + 2.dp * (labels.size - 1) + 8.dp
        val fits = needed <= maxWidth
        val option: @Composable (Int, Boolean) -> Unit = { index, alone ->
            val (value, _) = options[index]
            val isSelected = value == selected
            androidx.compose.material3.Surface(
                shape = CircleShape,
                color = if (isSelected) GeminiPrimaryContainer else if (alone) GeminiSurfaceContainer else androidx.compose.ui.graphics.Color.Transparent,
                border = if (alone) BorderStroke(1.dp, if (isSelected) GeminiPrimaryContainer else GeminiOutlineVariant) else null,
                modifier = Modifier.clip(CircleShape).selectable(isSelected, role = Role.Tab) { onSelect(value) },
            ) {
                androidx.compose.material3.Text(
                    labels[index],
                    style = style,
                    maxLines = 1,
                    color = if (isSelected) GeminiOnPrimaryContainer else GeminiTextMuted,
                    modifier = Modifier.padding(horizontal = 12.dp, vertical = if (alone) 8.dp else 6.dp),
                )
            }
        }
        if (fits) {
            androidx.compose.material3.Surface(
                shape = CircleShape,
                color = GeminiSurfaceContainer,
                border = BorderStroke(1.dp, GeminiOutlineVariant),
            ) {
                androidx.compose.foundation.layout.Row(
                    Modifier.padding(3.dp),
                    horizontalArrangement = androidx.compose.foundation.layout.Arrangement.spacedBy(2.dp),
                ) { options.indices.forEach { option(it, false) } }
            }
        } else {
            androidx.compose.foundation.layout.FlowRow(
                horizontalArrangement = androidx.compose.foundation.layout.Arrangement.spacedBy(6.dp),
                verticalArrangement = androidx.compose.foundation.layout.Arrangement.spacedBy(6.dp),
            ) { options.indices.forEach { option(it, true) } }
        }
    }
}


/** Context menu in the Vox style: rounded card with a thin outline, pill-shaped rows. */
@Composable
fun LoroDropdownMenu(
    expanded: Boolean,
    onDismissRequest: () -> Unit,
    modifier: Modifier = Modifier,
    content: @Composable ColumnScope.() -> Unit,
) {
    DropdownMenu(
        expanded = expanded,
        onDismissRequest = onDismissRequest,
        modifier = modifier.width(210.dp),
        shape = RoundedCornerShape(20.dp),
        containerColor = GeminiSurfaceContainer,
        tonalElevation = 0.dp,
        shadowElevation = 8.dp,
        border = BorderStroke(1.dp, GeminiOutlineVariant),
        content = {
            Column(Modifier.padding(horizontal = 6.dp), verticalArrangement = Arrangement.spacedBy(2.dp)) {
                content()
            }
        },
    )
}

/** One row of [LoroDropdownMenu]: icon + label, 44dp tall, rounded highlight on press. */
@Composable
fun LoroMenuItem(
    text: String,
    icon: ImageVector,
    onClick: () -> Unit,
    modifier: Modifier = Modifier,
    danger: Boolean = false,
    accent: Boolean = false,
) {
    val tint = when {
        danger -> GeminiError
        accent -> GeminiBlue
        else -> GeminiTextMuted
    }
    Row(
        modifier = modifier
            .fillMaxWidth()
            .defaultMinSize(minHeight = 44.dp)
            .clip(RoundedCornerShape(14.dp))
            .clickable(role = Role.Button, onClick = onClick)
            .padding(horizontal = 12.dp),
        verticalAlignment = Alignment.CenterVertically,
        horizontalArrangement = Arrangement.spacedBy(14.dp),
    ) {
        Icon(icon, contentDescription = null, tint = tint, modifier = Modifier.size(20.dp))
        Text(
            text,
            color = if (danger) GeminiError else GeminiText,
            style = MaterialTheme.typography.bodyMedium,
        )
    }
}

/** Loro's head ([LoroParrotGlyph]) with organic blinking, side-looking eyes, breathing and speaking pulse. */
@Composable
fun LoroAnimatedBot(
    size: Dp,
    tint: Color,
    isWorking: Boolean = true,
    isThinking: Boolean = false,
    isSpeaking: Boolean = false,
    energy: Float = 0.35f,
    waveClock: Float = 0f,
    modifier: Modifier = Modifier,
) {
    val life = rememberInfiniteTransition(label = "loro_bot_life")
    val eyeOpen by life.animateFloat(
        initialValue = 1f,
        targetValue = 1f,
        animationSpec = infiniteRepeatable(
            animation = keyframes {
                durationMillis = 4200
                1f at 0
                1f at 3600
                0.08f at 3710
                1f at 3840
                1f at 4200
            },
            repeatMode = RepeatMode.Restart
        ),
        label = "eye_open"
    )
    val lookX by life.animateFloat(
        initialValue = 0f,
        targetValue = 0f,
        animationSpec = infiniteRepeatable(
            animation = keyframes {
                durationMillis = 5600
                0f at 0
                0f at 1100
                1.15f at 1650
                1.15f at 2650
                0f at 3200
                -1.15f at 3750
                -1.15f at 4650
                0f at 5200
                0f at 5600
            },
            repeatMode = RepeatMode.Restart
        ),
        label = "look_x"
    )
    val breath by life.animateFloat(
        initialValue = -1f,
        targetValue = 1f,
        animationSpec = infiniteRepeatable(
            animation = tween(2200, easing = FastOutSlowInEasing),
            repeatMode = RepeatMode.Reverse
        ),
        label = "breath"
    )

    val floatY = when {
        !isWorking -> breath * 1.2f
        isSpeaking -> sin(waveClock) * (2.5f + energy * 3.0f)
        else -> breath * 2.4f + sin(waveClock) * energy * 1.2f
    }
    val scale = if (!isWorking) 0.98f else 1f + energy * 0.08f
    val tilt = when {
        !isWorking -> 0f
        isThinking -> lookX * 4.5f
        else -> lookX * 2.2f
    }
    val eyeDx = when {
        !isWorking -> lookX * 0.4f
        isThinking -> lookX * 1.15f
        isSpeaking -> lookX * 0.45f
        else -> lookX * 0.9f
    }
    val eyeDy = when {
        !isWorking -> 0f
        isThinking -> -0.65f + breath * 0.25f
        isSpeaking -> sin(waveClock * 2f) * 0.45f
        else -> breath * 0.2f
    }

    val parrot = remember { ParrotPaths() }
    Canvas(
        modifier = modifier
            .size(size)
            .graphicsLayer {
                translationY = floatY
                scaleX = scale
                scaleY = scale
                rotationZ = tilt
            }
    ) {
        val s = this.size.minDimension / 24f
        withTransform({ scale(s, s, pivot = Offset.Zero) }) {
            val speakBoost = if (isSpeaking) 0.28f * (sin(waveClock * 2f) + 1f) * 0.5f else 0f
            val eyeHeight = (LoroParrotGlyph.EYE_HEIGHT + 2f * speakBoost) * eyeOpen
            parrot.draw(this, tint, eyeHeight, Offset(eyeDx, eyeDy))
        }
    }
}

/**
 * An icon button that tells its name on long press (and on hover with a mouse), so no icon stays a guess.
 * The name is also what a screen reader says.
 */
@OptIn(androidx.compose.material3.ExperimentalMaterial3Api::class)
@Composable
fun NamedIconButton(
    name: String,
    onClick: () -> Unit,
    modifier: Modifier = Modifier,
    enabled: Boolean = true,
    content: @Composable () -> Unit,
) {
    androidx.compose.material3.TooltipBox(
        positionProvider = androidx.compose.material3.TooltipDefaults.rememberPlainTooltipPositionProvider(),
        tooltip = { PlainTooltip { androidx.compose.material3.Text(name) } },
        state = androidx.compose.material3.rememberTooltipState(),
    ) {
        androidx.compose.material3.IconButton(onClick = onClick, modifier = modifier, enabled = enabled, content = content)
    }
}
