package dev.sergiomoral.loro.ui.components

import dev.sergiomoral.loro.ui.LocalStartFolded
import dev.sergiomoral.loro.ui.i18n.tr
import androidx.compose.ui.semantics.Role
import androidx.compose.ui.semantics.contentDescription
import androidx.compose.ui.semantics.semantics
import androidx.compose.runtime.setValue
import androidx.compose.runtime.getValue
import androidx.compose.material3.HorizontalDivider
import androidx.compose.foundation.relocation.bringIntoViewRequester
import dev.sergiomoral.loro.data.EngineUsage
import dev.sergiomoral.loro.ui.foldIcon
import dev.sergiomoral.loro.ui.rememberPersistentBoolean
import androidx.compose.ui.draw.clip
import androidx.compose.foundation.BorderStroke
import androidx.compose.foundation.background
import androidx.compose.foundation.clickable
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.heightIn
import androidx.compose.foundation.layout.navigationBarsPadding
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.layout.statusBarsPadding
import androidx.compose.foundation.layout.width
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.verticalScroll
import androidx.compose.foundation.lazy.LazyColumn
import androidx.compose.foundation.lazy.items
import androidx.compose.foundation.shape.CircleShape
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.rounded.StarBorder
import androidx.compose.material.icons.rounded.Star
import androidx.compose.material.icons.rounded.AutoAwesome
import androidx.compose.material.icons.rounded.Bolt
import androidx.compose.material.icons.rounded.CheckCircle
import androidx.compose.material.icons.rounded.Checklist
import androidx.compose.material.icons.rounded.Close
import androidx.compose.material.icons.rounded.Hub
import androidx.compose.material.icons.rounded.Psychology
import androidx.compose.material.icons.rounded.Verified
import androidx.compose.material3.Button
import androidx.compose.material3.ButtonDefaults
import androidx.compose.material3.ExperimentalMaterial3Api
import androidx.compose.material3.Icon
import androidx.compose.material3.IconButton
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.LinearProgressIndicator
import androidx.compose.material3.ModalBottomSheet
import androidx.compose.material3.Surface
import dev.sergiomoral.loro.ui.i18n.Text
import androidx.compose.material3.rememberModalBottomSheetState
import dev.sergiomoral.loro.data.QuotaItem
import dev.sergiomoral.loro.ui.theme.GeminiError
import dev.sergiomoral.loro.ui.theme.GeminiSuccess
import dev.sergiomoral.loro.ui.theme.GeminiSurfaceHigh
import dev.sergiomoral.loro.ui.theme.GeminiWarning
import androidx.compose.runtime.Composable
import androidx.compose.runtime.remember
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.graphics.vector.ImageVector
import androidx.compose.ui.text.style.TextOverflow
import androidx.compose.ui.unit.dp
import dev.sergiomoral.loro.data.ModelItem
import dev.sergiomoral.loro.ui.theme.GeminiBlue
import dev.sergiomoral.loro.ui.theme.GeminiOnPrimary
import dev.sergiomoral.loro.ui.theme.GeminiOutline
import dev.sergiomoral.loro.ui.theme.GeminiOutlineVariant
import dev.sergiomoral.loro.ui.theme.GeminiPrimaryContainer
import dev.sergiomoral.loro.ui.theme.GeminiSecondaryContainer
import dev.sergiomoral.loro.ui.theme.GeminiSurfaceContainer
import dev.sergiomoral.loro.ui.theme.GeminiSurfaceLow
import dev.sergiomoral.loro.ui.theme.GeminiTeal
import dev.sergiomoral.loro.ui.theme.GeminiText
import dev.sergiomoral.loro.ui.theme.GeminiTextMuted
import dev.sergiomoral.loro.ui.theme.GeminiViolet

internal data class ModelVariant(
    val level: String,
    val item: ModelItem
)

internal data class BaseModelGroup(
    val baseName: String,
    val family: String,
    val variants: List<ModelVariant>
)

private val variantRegex = Regex("^(.*?)\\s*\\(([^)]+)\\)$")
private val knownLevels = setOf("low", "medium", "high", "xhigh", "max", "ultra", "minimal", "none", "default")

/** The heading of the list: whose models they are, not a version (each model says its own in its name). */
private fun familyOf(engineId: String): String = when (engineId) {
    "agy" -> "Antigravity"
    "claude" -> "Claude"
    "codex" -> "Codex"
    "opencode" -> "OpenCode"
    else -> "Models"
}

internal fun groupBaseModels(models: List<ModelItem>, engineId: String): List<BaseModelGroup> {
    val grouped = linkedMapOf<String, MutableList<ModelVariant>>()
    models.forEach { item ->
        // Only a real level splits a name: «Default (recommended)» is a whole name, not the level «recommended» of «Default».
        val m = variantRegex.matchEntire(item.name.trim())?.takeIf { it.groupValues[2].trim().lowercase() in knownLevels || '#' in item.id || '@' in item.id }
        val base = m?.groupValues?.get(1)?.trim() ?: item.name.trim()
        val level = m?.groupValues?.get(2)?.trim() ?: "Default"
        grouped.getOrPut(base) { mutableListOf() }.add(ModelVariant(level, item))
    }
    val levelOrder = mapOf("Low" to 0, "Medium" to 1, "High" to 2, "XHigh" to 3, "Max" to 4, "Ultra" to 5)
    return grouped.map { (baseName, variants) ->
        val family = when {
            baseName.contains("Orchestrator", ignoreCase = true) -> "Orchestrator"
            engineId == "agy" && baseName.contains("Claude", ignoreCase = true) -> "Claude"
            else -> familyOf(engineId)
        }
        val sortedVariants = variants.sortedBy { levelOrder.entries.firstOrNull { e -> e.key.equals(it.level, ignoreCase = true) }?.value ?: 99 }
        BaseModelGroup(baseName = baseName, family = family, variants = sortedVariants)
    }
}

/**
 * The base model whose levels the sheet shows: only the one that really holds [activeModel]. An active model
 * missing from the list (renamed, from another engine, still loading) shows no levels rather than another
 * model's ones (C-15).
 */
internal fun activeBaseGroupOf(groups: List<BaseModelGroup>, activeModel: String): BaseModelGroup? =
    groups.firstOrNull { group -> group.variants.any { it.item.id == activeModel } }

/** One window of a quota in the sheet: its name and what is left, a bar and when it renews. */
@Composable
internal fun SheetQuotaRow(q: QuotaItem) {
    val pct = q.remainingPercent.coerceIn(0, 100)
    val barColor = when {
        pct >= 50 -> GeminiSuccess
        pct >= 20 -> GeminiWarning
        else -> GeminiError
    }
    Column(verticalArrangement = Arrangement.spacedBy(3.dp)) {
        Row(
            modifier = Modifier.fillMaxWidth(),
            horizontalArrangement = Arrangement.SpaceBetween,
            verticalAlignment = Alignment.CenterVertically
        ) {
            Text(text = q.displayLabel(), style = MaterialTheme.typography.labelSmall, color = GeminiText, maxLines = 1)
            Text(text = "$pct%", style = MaterialTheme.typography.labelSmall, color = barColor)
        }
        LinearProgressIndicator(
            progress = { pct / 100f },
            color = barColor,
            trackColor = GeminiSurfaceHigh,
            modifier = Modifier.fillMaxWidth().height(5.dp)
        )
        q.resetLabel()?.let { reset ->
            Text(text = reset, style = MaterialTheme.typography.labelSmall, color = GeminiTextMuted)
        }
    }
}

/** The limits of the other engines, folded: the owner opens it to see who has room before changing engine. It remembers how it was left. */
@OptIn(androidx.compose.foundation.ExperimentalFoundationApi::class)
@Composable
private fun OtherEnginesQuotas(engines: List<EngineUsage>) {
    var open by rememberPersistentBoolean("model_sheet_other_quotas", !LocalStartFolded.current.otherQuotas)
    val requester = remember { androidx.compose.foundation.relocation.BringIntoViewRequester() }
    androidx.compose.runtime.LaunchedEffect(open) {
        if (open) {
            kotlinx.coroutines.delay(200)  // after the list has grown
            requester.bringIntoView()
        }
    }
    Column(Modifier.bringIntoViewRequester(requester), verticalArrangement = Arrangement.spacedBy(6.dp)) {
        Row(
            Modifier.fillMaxWidth().clip(RoundedCornerShape(8.dp)).clickable(role = Role.Button) { open = !open }.padding(vertical = 4.dp),
            verticalAlignment = Alignment.CenterVertically,
        ) {
            Icon(foldIcon(open), null, Modifier.size(18.dp), tint = GeminiTextMuted)
            Spacer(Modifier.width(4.dp))
            Text(text = "Other engines' limits", style = MaterialTheme.typography.labelMedium, color = GeminiTextMuted)
        }
        if (open) {
            Surface(
                shape = RoundedCornerShape(16.dp),
                color = GeminiSurfaceContainer,
                border = BorderStroke(1.dp, GeminiOutlineVariant),
                modifier = Modifier.fillMaxWidth()
            ) {
                Column(
                    Modifier.heightIn(max = 260.dp).verticalScroll(androidx.compose.foundation.rememberScrollState()).padding(12.dp),
                    verticalArrangement = Arrangement.spacedBy(12.dp),
                ) {
                    engines.forEachIndexed { index, engine ->
                        if (index > 0) HorizontalDivider(color = GeminiOutlineVariant)
                        Column(verticalArrangement = Arrangement.spacedBy(8.dp)) {
                            androidx.compose.material3.Text(engine.name.ifBlank { engine.id }, style = MaterialTheme.typography.labelMedium, color = GeminiText)
                            when {
                                engine.error.isNotBlank() -> Text(engine.error, style = MaterialTheme.typography.labelSmall, color = GeminiError)
                                engine.quotas.isEmpty() -> Text("No data yet: it appears after using this engine.", style = MaterialTheme.typography.labelSmall, color = GeminiTextMuted)
                                else -> engine.quotas.take(4).forEach { SheetQuotaRow(it) }
                            }
                        }
                    }
                }
            }
        }
    }
}

@OptIn(ExperimentalMaterial3Api::class)
@Composable
fun ModelAgentSheet(
    models: List<ModelItem>,
    favorites: Set<String> = emptySet(),
    onToggleFavorite: (String) -> Unit = {},
    engineId: String,
    activeModel: String,
    activeEffort: String,
    activeMode: String,
    onSelectModel: (String) -> Unit,
    onSelectEffort: (String) -> Unit,
    onSelectMode: (String) -> Unit,
    onDismiss: () -> Unit,
    quotas: List<QuotaItem> = emptyList(),
    /** The other engines of the server, with their limits (folded under the active engine's). */
    otherEngines: List<EngineUsage> = emptyList(),
    titleText: String = "Agent model and mode",
    helperNotice: String? = null,
    onConfirmRetry: (() -> Unit)? = null
) {
    val sheetState = rememberModalBottomSheetState(skipPartiallyExpanded = true)
    val isOpenCode = engineId == "opencode"
    val baseGroups = remember(models, engineId) { groupBaseModels(models, engineId) }

    val activeBaseGroup = activeBaseGroupOf(baseGroups, activeModel)

    val activeVariant = activeBaseGroup?.variants?.firstOrNull { it.item.id == activeModel }
        ?: activeBaseGroup?.variants?.firstOrNull()

    val familyBuckets = remember(baseGroups, favorites) {
        val (pinned, others) = baseGroups.partition { grp -> grp.variants.any { it.item.id in favorites } }
        buildMap {
            if (pinned.isNotEmpty()) put("Favourites", pinned)
            putAll(others.groupBy { it.family })
        }
    }

    ModalBottomSheet(
        onDismissRequest = onDismiss,
        sheetState = sheetState,
        containerColor = GeminiSurfaceLow,
        dragHandle = null
    ) {
        Column(
            modifier = Modifier
                .fillMaxWidth()
                .navigationBarsPadding()
                .padding(start = 16.dp, end = 16.dp, top = 10.dp, bottom = 12.dp),
            verticalArrangement = Arrangement.spacedBy(12.dp)
        ) {
            Box(
                modifier = Modifier
                    .width(40.dp)
                    .height(4.dp)
                    .background(GeminiOutline, CircleShape)
                    .align(Alignment.CenterHorizontally)
            )

            Row(
                modifier = Modifier.fillMaxWidth(),
                verticalAlignment = Alignment.CenterVertically,
                horizontalArrangement = Arrangement.SpaceBetween
            ) {
                Text(
                    text = titleText,
                    style = MaterialTheme.typography.titleLarge,
                    color = GeminiText,
                    modifier = Modifier.weight(1f)
                )
                NamedIconButton(
                    name = tr("Close"),
                    onClick = onDismiss,
                    modifier = Modifier.size(48.dp)
                ) {
                    Box(
                        modifier = Modifier
                            .size(32.dp)
                            .background(GeminiSurfaceContainer, CircleShape),
                        contentAlignment = Alignment.Center
                    ) {
                        Icon(
                            Icons.Rounded.Close,
                            contentDescription = tr("Close"),
                            tint = GeminiTextMuted,
                            modifier = Modifier.size(18.dp)
                        )
                    }
                }
            }

            Column(
                modifier = Modifier
                    .fillMaxWidth()
                    .weight(1f, fill = false)
                    .verticalScroll(rememberScrollState()),
                verticalArrangement = Arrangement.spacedBy(14.dp)
            ) {

            if (!helperNotice.isNullOrBlank()) {
                Surface(
                    shape = RoundedCornerShape(14.dp),
                    color = GeminiPrimaryContainer.copy(alpha = 0.28f),
                    border = BorderStroke(1.dp, GeminiBlue.copy(alpha = 0.35f)),
                    modifier = Modifier.fillMaxWidth()
                ) {
                    Row(
                        modifier = Modifier.padding(horizontal = 12.dp, vertical = 10.dp),
                        verticalAlignment = Alignment.CenterVertically,
                        horizontalArrangement = Arrangement.spacedBy(8.dp)
                    ) {
                        Icon(
                            Icons.Rounded.AutoAwesome,
                            contentDescription = null,
                            tint = GeminiBlue,
                            modifier = Modifier.size(16.dp)
                        )
                        Text(
                            text = helperNotice,
                            style = MaterialTheme.typography.bodySmall,
                            color = GeminiText
                        )
                    }
                }
            }

            // Grouped Base Models
            LazyColumn(
                modifier = Modifier
                    .fillMaxWidth()
                    .heightIn(max = 260.dp),
                verticalArrangement = Arrangement.spacedBy(8.dp)
            ) {
                familyBuckets.forEach { (family, groupsInFamily) ->
                    item(key = "hdr_$family") {
                        Text(
                            text = family,
                            style = MaterialTheme.typography.labelMedium,
                            color = GeminiTextMuted,
                            modifier = Modifier.padding(horizontal = 4.dp, vertical = 2.dp)
                        )
                    }
                    items(groupsInFamily, key = { it.baseName }) { grp ->
                        val isSelected = grp.baseName == activeBaseGroup?.baseName
                        val icon = when (family) {
                            "Orchestrator" -> OrchestratorIcon
                            "Claude" -> Icons.Rounded.Psychology
                            else -> Icons.Rounded.AutoAwesome
                        }
                        val tint = when (family) {
                            "Orchestrator" -> GeminiTeal
                            "Claude" -> GeminiViolet
                            else -> GeminiBlue
                        }
                        val levelsSummary = if (grp.variants.size > 1) grp.variants.joinToString(" • ") { tr(it.level) } else ""

                        Surface(
                            shape = RoundedCornerShape(18.dp),
                            color = if (isSelected) GeminiPrimaryContainer.copy(alpha = 0.30f) else GeminiSurfaceContainer,
                            border = BorderStroke(
                                1.dp,
                                if (isSelected) GeminiBlue.copy(alpha = 0.55f) else GeminiOutlineVariant
                            ),
                            modifier = Modifier
                                .fillMaxWidth()
                                .clip(RoundedCornerShape(18.dp))
                                .clickable(role = Role.Button) {
                                    val curLevel = if (isOpenCode) "Default" else activeVariant?.level
                                    val target = grp.variants.firstOrNull { it.level.equals(curLevel, ignoreCase = true) }
                                        ?: grp.variants.firstOrNull { it.level.equals("Medium", ignoreCase = true) }
                                        ?: grp.variants.first()
                                    onSelectModel(target.item.id)
                                }
                        ) {
                            Row(
                                modifier = Modifier.padding(horizontal = 12.dp, vertical = 11.dp),
                                verticalAlignment = Alignment.CenterVertically
                            ) {
                                Icon(icon, contentDescription = null, tint = tint, modifier = Modifier.size(20.dp))
                                Spacer(modifier = Modifier.width(12.dp))
                                Column(modifier = Modifier.weight(1f)) {
                                    Row(verticalAlignment = Alignment.CenterVertically) {
                                        Text(
                                            text = grp.baseName,
                                            style = MaterialTheme.typography.titleSmall,
                                            color = GeminiText,
                                            maxLines = 2,
                                            overflow = TextOverflow.Ellipsis,
                                            modifier = Modifier.weight(1f, fill = false)
                                        )
                                        if (grp.variants.any { it.item.local }) LocalModelBadge()
                                    }
                                    val subtitle = when {
                                        isSelected && activeVariant != null && levelsSummary.isNotEmpty() ->
                                            "${tr("Active")}: ${tr(activeVariant.level)}  ($levelsSummary)"
                                        isSelected -> tr("Active")
                                        else -> levelsSummary
                                    }
                                    if (subtitle.isNotEmpty()) androidx.compose.material3.Text(
                                        text = subtitle,
                                        style = MaterialTheme.typography.bodySmall,
                                        color = if (isSelected) GeminiBlue else GeminiTextMuted,
                                        maxLines = 2,
                                        overflow = TextOverflow.Ellipsis
                                    )
                                }
                                val favoriteId = grp.variants.firstOrNull { it.item.id in favorites }?.item?.id
                                NamedIconButton(name = if (favoriteId != null) "Remove ${grp.baseName} from favourites" else "Add ${grp.baseName} to favourites", onClick = { onToggleFavorite(favoriteId ?: grp.variants.first().item.id) }) {
                                    Icon(
                                        if (favoriteId != null) Icons.Rounded.Star else Icons.Rounded.StarBorder,
                                        contentDescription = tr(if (favoriteId != null) "Remove ${grp.baseName} from favourites" else "Add ${grp.baseName} to favourites"),
                                        tint = if (favoriteId != null) GeminiBlue else GeminiTextMuted
                                    )
                                }
                                if (isSelected) {
                                    Icon(
                                        Icons.Rounded.CheckCircle,
                                        contentDescription = null,
                                        tint = GeminiBlue,
                                        modifier = Modifier.size(20.dp)
                                    )
                                }
                            }
                        }
                    }
                }
            }

            // Dynamic Level / Variant Segmented Control for selected Base Model
            if (activeBaseGroup != null && activeBaseGroup.variants.size > 1) {
                Column(verticalArrangement = Arrangement.spacedBy(6.dp)) {
                    Text(
                        text = "Level of ${activeBaseGroup.baseName}",
                        style = MaterialTheme.typography.labelMedium,
                        color = GeminiTextMuted
                    )
                    Surface(
                        shape = CircleShape,
                        color = GeminiSurfaceContainer,
                        border = BorderStroke(1.dp, GeminiOutlineVariant),
                        modifier = Modifier.fillMaxWidth()
                    ) {
                        Row(
                            modifier = Modifier.padding(4.dp),
                            horizontalArrangement = Arrangement.spacedBy(4.dp)
                        ) {
                            activeBaseGroup.variants.forEach { variant ->
                                val selected = variant.item.id == activeModel
                                Surface(
                                    shape = CircleShape,
                                    color = if (selected) GeminiBlue else Color.Transparent,
                                    modifier = Modifier
                                        .weight(1f)
                                        .clip(CircleShape)
                                        .clickable(role = Role.Button) {
                                            onSelectModel(variant.item.id)
                                            val lower = variant.level.lowercase()
                                            if (!isOpenCode && lower in setOf("low", "medium", "high", "xhigh", "max")) {
                                                onSelectEffort(lower)
                                            }
                                        }
                                ) {
                                    Box(
                                        contentAlignment = Alignment.Center,
                                        modifier = Modifier.padding(vertical = 8.dp)
                                    ) {
                                        Text(
                                            text = if (isOpenCode && variant.level == "Default") {
                                                "Default"
                                            } else {
                                                variant.level
                                            },
                                            style = MaterialTheme.typography.labelMedium,
                                            color = if (selected) GeminiOnPrimary else GeminiTextMuted,
                                            maxLines = 1
                                        )
                                    }
                                }
                            }
                        }
                    }
                }
            }

            // Execution Mode Cards
            Column(verticalArrangement = Arrangement.spacedBy(6.dp)) {
                Text(
                    text = "Run mode",
                    style = MaterialTheme.typography.labelMedium,
                    color = GeminiTextMuted
                )
                val modes = listOfNotNull(
                    ModeChoice("auto", "Auto", "Runs directly", Icons.Rounded.Bolt),
                    ModeChoice("plan", "Plan", "Plans first", Icons.Rounded.Checklist),
                    ModeChoice("accept-edits", "Edits", "Accepts edits", Icons.Rounded.Verified).takeIf { !isOpenCode },
                )
                // Three in a row; one under another when the text is very large.
                modes.chunked(if (largeText()) 1 else modes.size).forEach { row ->
                    Row(
                        modifier = Modifier.fillMaxWidth(),
                        horizontalArrangement = Arrangement.spacedBy(8.dp)
                    ) {
                        row.forEach { mode ->
                            ModeCard(
                                title = mode.title,
                                subtitle = mode.subtitle,
                                icon = mode.icon,
                                selected = activeMode == mode.id,
                                onClick = { onSelectMode(mode.id) },
                                modifier = Modifier.weight(1f)
                            )
                        }
                    }
                }
            }

            if (quotas.isNotEmpty()) {
                Column(verticalArrangement = Arrangement.spacedBy(6.dp)) {
                    Text(
                        text = "Usage limits",
                        style = MaterialTheme.typography.labelMedium,
                        color = GeminiTextMuted
                    )
                    Surface(
                        shape = RoundedCornerShape(16.dp),
                        color = GeminiSurfaceContainer,
                        border = BorderStroke(1.dp, GeminiOutlineVariant),
                        modifier = Modifier.fillMaxWidth()
                    ) {
                        Column(
                            modifier = Modifier.padding(12.dp),
                            verticalArrangement = Arrangement.spacedBy(8.dp)
                        ) {
                            quotas.take(4).forEach { q -> SheetQuotaRow(q) }
                        }
                    }
                }
            }

            // Inside the scrolling part, under the active engine's limits: opening it never pushes those out of view.
            if (otherEngines.isNotEmpty()) OtherEnginesQuotas(otherEngines)
            }

            if (onConfirmRetry != null) {
                Button(
                    onClick = onConfirmRetry,
                    shape = CircleShape,
                    colors = ButtonDefaults.buttonColors(
                        containerColor = GeminiBlue,
                        contentColor = GeminiOnPrimary
                    ),
                    modifier = Modifier.fillMaxWidth()
                ) {
                    Text(
                        text = "Retry with this model",
                        style = MaterialTheme.typography.labelLarge
                    )
                }
            } else {
                Spacer(modifier = Modifier.height(4.dp))
            }
        }
    }
}

private class ModeChoice(val id: String, val title: String, val subtitle: String, val icon: ImageVector)

@Composable
private fun ModeCard(
    title: String,
    subtitle: String,
    icon: ImageVector,
    selected: Boolean,
    onClick: () -> Unit,
    modifier: Modifier = Modifier
) {
    Surface(
        shape = RoundedCornerShape(16.dp),
        color = if (selected) GeminiSecondaryContainer.copy(alpha = 0.50f) else GeminiSurfaceContainer,
        border = BorderStroke(
            1.dp,
            if (selected) GeminiViolet.copy(alpha = 0.6f) else GeminiOutlineVariant
        ),
        modifier = modifier.clip(RoundedCornerShape(16.dp)).clickable(role = Role.Button) { onClick() }
    ) {
        Column(
            modifier = Modifier.padding(horizontal = 10.dp, vertical = 10.dp),
            verticalArrangement = Arrangement.spacedBy(3.dp)
        ) {
            Row(
                verticalAlignment = Alignment.CenterVertically,
                horizontalArrangement = Arrangement.spacedBy(4.dp)
            ) {
                Icon(
                    icon,
                    contentDescription = null,
                    tint = if (selected) GeminiViolet else GeminiTextMuted,
                    modifier = Modifier.size(16.dp)
                )
                Text(
                    text = title,
                    style = MaterialTheme.typography.labelMedium,
                    color = GeminiText,
                    maxLines = 1
                )
            }
            Text(
                text = subtitle,
                style = MaterialTheme.typography.bodySmall,
                color = GeminiTextMuted,
                maxLines = 1,
                overflow = TextOverflow.Ellipsis
            )
        }
    }
}


/** «Local»: the model runs on the owner's computer (Ollama, LM Studio… through OpenCode), so it has no quota. */
@Composable
private fun LocalModelBadge() {
    Spacer(modifier = Modifier.width(6.dp))
    Surface(
        shape = RoundedCornerShape(6.dp),
        color = GeminiTeal.copy(alpha = 0.16f),
        border = BorderStroke(1.dp, GeminiTeal.copy(alpha = 0.45f)),
        modifier = Modifier.semantics { contentDescription = tr("Runs on this computer: no quota.") }
    ) {
        Text(
            text = tr("Local"),
            style = MaterialTheme.typography.labelSmall,
            color = GeminiTeal,
            modifier = Modifier.padding(horizontal = 6.dp, vertical = 1.dp)
        )
    }
}
