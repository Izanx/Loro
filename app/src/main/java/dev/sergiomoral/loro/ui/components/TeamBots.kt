package dev.sergiomoral.loro.ui.components

import androidx.compose.material.icons.rounded.History
import dev.sergiomoral.loro.util.ModelNames
import androidx.annotation.DrawableRes
import androidx.compose.foundation.Image
import androidx.compose.foundation.layout.offset
import androidx.compose.material.icons.rounded.Add
import androidx.compose.material.icons.rounded.Bolt
import androidx.compose.material.icons.rounded.EventRepeat
import androidx.compose.material.icons.rounded.PanTool
import androidx.compose.material.icons.rounded.SmartToy
import androidx.compose.material.icons.rounded.Stop
import androidx.compose.material.icons.rounded.Toll
import androidx.compose.ui.draw.clip
import androidx.compose.ui.graphics.ColorFilter
import androidx.compose.ui.graphics.ColorMatrix
import androidx.compose.ui.layout.ContentScale
import androidx.compose.ui.res.painterResource
import androidx.compose.ui.text.font.FontStyle
import androidx.compose.ui.text.style.TextOverflow
import dev.sergiomoral.loro.R
import dev.sergiomoral.loro.ui.theme.GeminiOutline
import dev.sergiomoral.loro.ui.theme.GeminiOutlineVariant
import dev.sergiomoral.loro.ui.theme.GeminiSuccess
import dev.sergiomoral.loro.ui.theme.GeminiSurfaceHigh
import dev.sergiomoral.loro.ui.theme.GeminiWarning
import androidx.compose.animation.core.RepeatMode
import androidx.compose.animation.core.animateFloat
import androidx.compose.animation.core.infiniteRepeatable
import androidx.compose.animation.core.rememberInfiniteTransition
import androidx.compose.animation.core.tween
import androidx.compose.foundation.BorderStroke
import androidx.compose.foundation.background
import androidx.compose.foundation.border
import androidx.compose.foundation.clickable
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.ExperimentalLayoutApi
import androidx.compose.foundation.layout.FlowRow
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.layout.width
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.shape.CircleShape
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.foundation.verticalScroll
import androidx.compose.material.icons.rounded.PlayArrow
import androidx.compose.material.icons.rounded.ToggleOff
import androidx.compose.material.icons.rounded.ToggleOn
import androidx.compose.material.icons.rounded.Edit
import androidx.compose.material.icons.rounded.Forum
import androidx.compose.material.icons.rounded.Delete
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.automirrored.rounded.VolumeUp
import androidx.compose.material.icons.rounded.Close
import androidx.compose.material.icons.rounded.EditNote
import androidx.compose.material.icons.rounded.Insights
import androidx.compose.material.icons.rounded.Shield
import androidx.compose.material3.Icon
import androidx.compose.material3.IconButton
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.Surface
import androidx.compose.runtime.Composable
import androidx.compose.runtime.getValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.alpha
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.graphics.vector.ImageVector
import androidx.compose.ui.semantics.Role
import androidx.compose.ui.semantics.contentDescription
import androidx.compose.ui.semantics.heading
import androidx.compose.ui.semantics.semantics
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.unit.Dp
import androidx.compose.ui.unit.dp
import dev.sergiomoral.loro.data.EngineNames
import dev.sergiomoral.loro.data.PostHistory
import dev.sergiomoral.loro.data.PostRun
import dev.sergiomoral.loro.data.PostRunBrief
import dev.sergiomoral.loro.data.ScheduledTask
import dev.sergiomoral.loro.ui.i18n.Text
import dev.sergiomoral.loro.ui.i18n.tr
import dev.sergiomoral.loro.ui.theme.GeminiBlue
import dev.sergiomoral.loro.ui.theme.GeminiError
import dev.sergiomoral.loro.ui.theme.GeminiSurfaceContainer
import dev.sergiomoral.loro.ui.theme.GeminiSurfaceHighest
import dev.sergiomoral.loro.ui.theme.GeminiSurfaceLow
import dev.sergiomoral.loro.ui.theme.GeminiText
import dev.sergiomoral.loro.ui.theme.GeminiTextMuted
import java.time.LocalDate
import java.time.LocalDateTime
import java.time.temporal.ChronoUnit

// «Bots» (Autómatas) as a team: the same faces, states and colours as the web (team-avatars.js, schedules.js).
// Each face is a robot of Loro's own family (res/drawable-nodpi/bot_<id>.webp, drawn by
// tools/avatar-build/loro-faces.mjs) in a round avatar whose ring and dot say how the post is.

/** A face: its picture and its name. The same ids and order as the server's team_posts.AVATARS. */
internal data class BotFace(val id: String, @DrawableRes val picture: Int, val name: String)

internal val BOT_FACES = listOf(
    BotFace("scribe", R.drawable.bot_scribe, "Scribe"),
    BotFace("guard", R.drawable.bot_guard, "Guard"),
    BotFace("linguist", R.drawable.bot_linguist, "Linguist"),
    BotFace("lock", R.drawable.bot_lock, "Locksmith"),
    BotFace("rocket", R.drawable.bot_rocket, "Launcher"),
    BotFace("detective", R.drawable.bot_detective, "Detective"),
    BotFace("builder", R.drawable.bot_builder, "Builder"),
    BotFace("gardener", R.drawable.bot_gardener, "Gardener"),
    BotFace("doctor", R.drawable.bot_doctor, "Doctor"),
    BotFace("artist", R.drawable.bot_artist, "Artist"),
    BotFace("analyst", R.drawable.bot_analyst, "Analyst"),
    BotFace("messenger", R.drawable.bot_messenger, "Messenger"),
)

/** The face a post wears: the one chosen, else one picked from its name (the same hash as the web). */
internal fun avatarOf(task: ScheduledTask): String {
    if (BOT_FACES.any { it.id == task.avatar }) return task.avatar
    var hash = 0L
    task.name.ifBlank { task.prompt }.codePoints().forEach { hash = (hash * 31 + it) and 0xFFFFFFFFL }
    return BOT_FACES[(hash % BOT_FACES.size).toInt()].id
}

/** Plain is a face without a state (the picker, the templates). */
internal enum class BotMood { Asleep, Idle, Working, Needs, Failed, Plain }

private val FAILED_OUTCOMES = setOf("failed", "stopped", "beyond")

internal fun botMood(task: ScheduledTask): BotMood {
    val last = task.recentResults.lastOrNull()?.outcome.orEmpty()
    return when {
        task.working -> BotMood.Working
        task.proposal != null || last == "waiting" -> BotMood.Needs
        !task.enabled -> BotMood.Asleep
        last in FAILED_OUTCOMES || task.lastStatus == "failed" -> BotMood.Failed
        else -> BotMood.Idle
    }
}

/** «in 2 h 10 min» until its next time. */
internal fun untilText(iso: String, now: LocalDateTime = LocalDateTime.now()): String {
    val at = runCatching { LocalDateTime.parse(iso) }.getOrNull() ?: return ""
    val minutes = ChronoUnit.MINUTES.between(now, at)
    return when {
        minutes < 1 -> tr("any moment now")
        minutes < 60 -> tr("in {} min").replace("{}", minutes.toString())
        minutes < 48 * 60 -> tr("in {} h {} min").replaceFirst("{}", (minutes / 60).toString()).replaceFirst("{}", (minutes % 60).toString())
        else -> tr("in {} days").replace("{}", Math.round(minutes / 1440.0).toString())
    }
}

internal fun botStateText(task: ScheduledTask): String = when (botMood(task)) {
    BotMood.Working -> tr("Working now")
    BotMood.Needs -> tr("Needs you")
    BotMood.Asleep -> tr("Disabled")
    BotMood.Failed -> tr("Its last run failed")
    BotMood.Idle, BotMood.Plain -> if (task.kind == "event") tr("Waiting for something to happen") else "${tr("Acts")} ${untilText(task.nextRun)}"
}

internal fun tokensText(n: Long): String = when {
    n >= 1_000_000 -> String.format(java.util.Locale.ROOT, "%.1f M", n / 1e6)
    n >= 1000 -> String.format(java.util.Locale.ROOT, "%.1f k", n / 1e3)
    else -> n.toString()
}

/** Runs and tokens of today, from its last runs. */
internal fun spentToday(runs: List<PostRunBrief>, today: LocalDate = LocalDate.now()): Pair<Int, Long> {
    val mine = runs.filter { it.at.startsWith(today.toString()) }
    return mine.size to mine.sumOf { it.tokens }
}

internal fun dotColor(outcome: String): Color = when (outcome) {
    "reported" -> Color(0xFF22C55E)
    "applied", "applied_alone" -> Color(0xFF60A5FA)
    "discarded", "cancelled" -> Color(0xFF9CA3AF)
    "waiting" -> Color(0xFFF59E0B)
    else -> Color(0xFFEF4444)
}

/** The colour of a state: the ring of its face and its badge. */
@Composable
private fun moodColor(mood: BotMood): Color = when (mood) {
    BotMood.Working -> GeminiBlue
    BotMood.Needs -> GeminiWarning
    BotMood.Failed -> GeminiError
    BotMood.Idle -> GeminiSuccess
    BotMood.Asleep, BotMood.Plain -> GeminiTextMuted
}

private fun badgeText(mood: BotMood): String = when (mood) {
    BotMood.Working -> "Working now"
    BotMood.Needs -> "Needs you"
    BotMood.Failed -> "Failed"
    BotMood.Asleep -> "Disabled"
    BotMood.Idle, BotMood.Plain -> "On standby"
}

/** The portrait of `faceId` in a round avatar: the ring, the dot and the «!» say its state. */
@Composable
internal fun BotAvatar(faceId: String, mood: BotMood, size: Dp = 56.dp, label: String = "") {
    val face = BOT_FACES.firstOrNull { it.id == faceId } ?: BOT_FACES.first()
    val ringColor = when (mood) {
        BotMood.Asleep, BotMood.Plain -> Color.Transparent
        BotMood.Idle -> GeminiOutlineVariant
        else -> moodColor(mood)
    }
    val pulse = if (mood == BotMood.Working) {
        val t = rememberInfiniteTransition(label = "bot")
        t.animateFloat(0f, 1f, infiniteRepeatable(tween(900), RepeatMode.Reverse), label = "pulse").value
    } else 0f
    val description = label.ifBlank { tr(face.name) }
    Box(Modifier.size(size + 8.dp).semantics { contentDescription = description }, contentAlignment = Alignment.Center) {
        if (mood == BotMood.Working) {
            Box(Modifier.size(size + 8.dp * pulse).background(GeminiBlue.copy(alpha = 0.25f * (1 - pulse) + 0.1f), CircleShape))
        }
        Image(
            painterResource(face.picture), null,
            Modifier.size(size).border(2.dp, ringColor, CircleShape).padding(3.dp).clip(CircleShape)
                .alpha(if (mood == BotMood.Asleep) 0.55f else 1f),
            contentScale = ContentScale.Crop,
            colorFilter = if (mood == BotMood.Asleep) ColorFilter.colorMatrix(ColorMatrix().apply { setToSaturation(0.15f) }) else null,
        )
        val dot = when (mood) {
            BotMood.Idle, BotMood.Working -> GeminiSuccess
            BotMood.Asleep -> GeminiOutline
            else -> null
        }
        dot?.let {
            Box(Modifier.align(Alignment.TopEnd).offset(x = (-4).dp, y = 4.dp).size(size * 0.18f)
                .background(it, CircleShape).border(2.dp, GeminiSurfaceContainer, CircleShape))
        }
        if (mood == BotMood.Needs || mood == BotMood.Failed) {
            Box(
                Modifier.align(Alignment.TopStart).size((size * 0.3f).coerceAtLeast(16.dp))
                    .background(moodColor(mood), CircleShape).border(2.dp, GeminiSurfaceContainer, CircleShape),
                contentAlignment = Alignment.Center,
            ) { androidx.compose.material3.Text("!", style = MaterialTheme.typography.labelSmall, fontWeight = FontWeight.ExtraBold, color = Color(0xFF1A1200)) }
        }
    }
}

/** The short word of its state, in its colour. */
@Composable
internal fun StateBadge(mood: BotMood) {
    val color = moodColor(mood)
    Surface(shape = RoundedCornerShape(50), color = color.copy(alpha = 0.15f)) {
        Text(badgeText(mood), Modifier.padding(horizontal = 8.dp, vertical = 2.dp), style = MaterialTheme.typography.labelSmall,
            fontWeight = FontWeight.Medium, color = color, maxLines = 1)
    }
}

/** Its last runs as coloured dots, oldest first; each says what it was. */
@Composable
internal fun RunDots(runs: List<PostRunBrief>, dot: Dp = 9.dp) {
    if (runs.isEmpty()) {
        Text("No runs yet", style = MaterialTheme.typography.labelSmall, color = GeminiTextMuted)
        return
    }
    Row(horizontalArrangement = Arrangement.spacedBy(4.dp), verticalAlignment = Alignment.CenterVertically) {
        runs.forEach { run ->
            val said = "${tr(outcomeText(run.outcome))} · ${run.at.replace('T', ' ')}"
            Box(Modifier.size(dot).background(dotColor(run.outcome), CircleShape).semantics { contentDescription = said })
        }
    }
}

internal fun outcomeText(outcome: String): String = when (outcome) {
    "waiting" -> "Waiting for your decision"
    "applied" -> "You applied it"
    "applied_alone" -> "Applied by itself"
    "discarded" -> "You discarded it"
    "reported" -> "Reported"
    "stopped" -> "Stopped at its time limit"
    "cancelled" -> "Stopped"
    "beyond" -> "Went beyond its mandate"
    else -> "Failed"
}

/** A bot on the team's board: face and state, what it looks after, its last report, its last runs and today's spending. */
@Composable
internal fun BotTile(task: ScheduledTask, role: String, modifier: Modifier = Modifier, onOpen: () -> Unit) {
    val mood = botMood(task)
    val (runs, tokens) = spentToday(task.recentResults)
    val maxDay = task.mandate?.maxRunsDay ?: 0
    val report = task.lastReport?.text?.replace(Regex("\\s+"), " ")?.trim().orEmpty()
    Surface(
        modifier.clickable(role = Role.Button, onClick = onOpen), shape = RoundedCornerShape(18.dp),
        color = GeminiSurfaceContainer, border = BorderStroke(1.dp, GeminiOutlineVariant.copy(alpha = 0.6f)),
    ) {
        Column(Modifier.padding(12.dp), verticalArrangement = Arrangement.spacedBy(10.dp)) {
            Row(horizontalArrangement = Arrangement.spacedBy(10.dp)) {
                BotAvatar(avatarOf(task), mood, 52.dp, task.name)
                Column(Modifier.weight(1f), verticalArrangement = Arrangement.spacedBy(4.dp)) {
                    Row(verticalAlignment = Alignment.Top, horizontalArrangement = Arrangement.spacedBy(6.dp)) {
                        androidx.compose.material3.Text(task.name, Modifier.weight(1f), style = MaterialTheme.typography.titleSmall,
                            fontWeight = FontWeight.SemiBold, color = GeminiText)
                        StateBadge(mood)
                    }
                    if (role.isNotBlank()) androidx.compose.material3.Text(role, maxLines = 2, overflow = TextOverflow.Ellipsis,
                        style = MaterialTheme.typography.labelSmall, color = GeminiTextMuted)
                }
            }
            Surface(shape = RoundedCornerShape(12.dp), color = GeminiSurfaceHigh, modifier = Modifier.fillMaxWidth()) {
                if (report.isNotBlank()) {
                    androidx.compose.material3.Text(report, Modifier.padding(horizontal = 10.dp, vertical = 8.dp), maxLines = 2,
                        overflow = TextOverflow.Ellipsis, style = MaterialTheme.typography.bodySmall, color = GeminiText)
                } else {
                    Text("It has not acted yet", Modifier.padding(horizontal = 10.dp, vertical = 8.dp), style = MaterialTheme.typography.bodySmall,
                        fontStyle = FontStyle.Italic, color = GeminiTextMuted)
                }
            }
            androidx.compose.material3.Text(
                if (mood == BotMood.Asleep) tr("Enable it to put it to work") else botStateText(task), style = MaterialTheme.typography.labelSmall,
                color = if (mood == BotMood.Needs || mood == BotMood.Failed) GeminiError else GeminiTextMuted,
            )
            Row(verticalAlignment = Alignment.CenterVertically) {
                Box(Modifier.weight(1f)) { if (task.recentResults.isNotEmpty()) RunDots(task.recentResults) }
                androidx.compose.material3.Text("${tokensText(tokens)} tokens ${tr("today")}", style = MaterialTheme.typography.labelSmall, color = GeminiTextMuted)
            }
            if (maxDay > 0) RunsBar(runs, maxDay)
        }
    }
}

/** Runs of today against its daily limit. */
@Composable
private fun RunsBar(runs: Int, maxDay: Int) {
    Row(verticalAlignment = Alignment.CenterVertically, horizontalArrangement = Arrangement.spacedBy(8.dp)) {
        Box(Modifier.weight(1f).height(6.dp).background(GeminiSurfaceHighest, RoundedCornerShape(3.dp))) {
            Box(Modifier.fillMaxWidth((runs.toFloat() / maxDay).coerceIn(0f, 1f)).height(6.dp)
                .background(if (runs >= maxDay) GeminiError else GeminiBlue, RoundedCornerShape(3.dp)))
        }
        androidx.compose.material3.Text("$runs/$maxDay ${tr("today")}", style = MaterialTheme.typography.labelSmall, color = GeminiTextMuted)
    }
}

/** Four figures about the whole team, above the bots. */
@Composable
internal fun TeamSummary(posts: List<ScheduledTask>) {
    val moods = posts.map { botMood(it) }
    val working = moods.count { it == BotMood.Working }
    val needs = moods.count { it == BotMood.Needs }
    val tokens = posts.sumOf { spentToday(it.recentResults).second }
    val weekAgo = LocalDateTime.now().minusDays(7)
    val week = posts.sumOf { post -> post.recentResults.count { runCatching { LocalDateTime.parse(it.at) >= weekAgo }.getOrDefault(false) } }
    Column(verticalArrangement = Arrangement.spacedBy(8.dp)) {
        Row(horizontalArrangement = Arrangement.spacedBy(8.dp)) {
            TeamStat(Icons.Rounded.SmartToy, "Bots", posts.size.toString(), enabledCount(posts.count { it.enabled }), Modifier.weight(1f))
            if (needs > 0) {
                TeamStat(Icons.Rounded.PanTool, "Need you", needs.toString(), tr("Open them to decide"), Modifier.weight(1f), GeminiWarning)
            } else {
                TeamStat(Icons.Rounded.Bolt, "Working now", working.toString(),
                    tr("{} on standby").replace("{}", moods.count { it == BotMood.Idle }.toString()), Modifier.weight(1f))
            }
        }
        Row(horizontalArrangement = Arrangement.spacedBy(8.dp)) {
            TeamStat(Icons.Rounded.Toll, "Tokens today", tokensText(tokens), tr("Between all of them"), Modifier.weight(1f))
            TeamStat(Icons.Rounded.EventRepeat, "This week", week.toString(),
                if (week == 1) tr("1 run") else tr("{} runs").replace("{}", week.toString()), Modifier.weight(1f))
        }
    }
}

@Composable
private fun TeamStat(icon: ImageVector, title: String, value: String, detail: String, modifier: Modifier, tone: Color = GeminiText) {
    Surface(modifier, shape = RoundedCornerShape(18.dp), color = GeminiSurfaceContainer, border = BorderStroke(1.dp, GeminiOutlineVariant.copy(alpha = 0.6f))) {
        Row(Modifier.padding(horizontal = 14.dp, vertical = 10.dp), verticalAlignment = Alignment.CenterVertically) {
            Column(Modifier.weight(1f)) {
                Text(title, style = MaterialTheme.typography.labelSmall, color = GeminiTextMuted)
                androidx.compose.material3.Text(value, style = MaterialTheme.typography.headlineSmall, fontWeight = FontWeight.Bold, color = tone)
                androidx.compose.material3.Text(detail, style = MaterialTheme.typography.labelSmall, color = GeminiTextMuted, maxLines = 1, overflow = TextOverflow.Ellipsis)
            }
            Icon(icon, null, Modifier.size(24.dp), tint = GeminiBlue)
        }
    }
}

/** A template offered as a person to hire: its face, its name and a «+». */
@Composable
internal fun TemplateChip(template: ScheduledTask, onClick: () -> Unit) {
    Surface(
        Modifier.clickable(role = Role.Button, onClick = onClick), shape = RoundedCornerShape(50), color = Color.Transparent,
        border = BorderStroke(1.dp, GeminiOutlineVariant),
    ) {
        Row(Modifier.padding(start = 2.dp, end = 10.dp, top = 2.dp, bottom = 2.dp), verticalAlignment = Alignment.CenterVertically,
            horizontalArrangement = Arrangement.spacedBy(6.dp)) {
            BotAvatar(avatarOf(template), BotMood.Plain, 26.dp, template.name)
            androidx.compose.material3.Text(template.name, style = MaterialTheme.typography.labelLarge, color = GeminiText)
            Icon(Icons.Rounded.Add, null, Modifier.size(16.dp), tint = GeminiBlue)
        }
    }
}

/** The faces to choose from in the post's form. */
@OptIn(ExperimentalLayoutApi::class)
@Composable
internal fun AvatarPicker(selected: String, onSelect: (String) -> Unit) {
    Text("Its face", style = MaterialTheme.typography.labelMedium, color = GeminiTextMuted)
    FlowRow(horizontalArrangement = Arrangement.spacedBy(6.dp), verticalArrangement = Arrangement.spacedBy(6.dp)) {
        BOT_FACES.forEach { face ->
            val chosen = face.id == selected
            Box(
                Modifier.border(2.dp, if (chosen) GeminiBlue else Color.Transparent, RoundedCornerShape(12.dp))
                    .background(if (chosen) GeminiBlue.copy(alpha = 0.12f) else Color.Transparent, RoundedCornerShape(12.dp))
                    .clickable(role = Role.RadioButton) { onSelect(face.id) }.padding(4.dp),
            ) { BotAvatar(face.id, BotMood.Plain, 44.dp, tr(face.name)) }
        }
    }
}

/** The bot's own page: last report, spending, history and contract, without opening the conversation. */
@Composable
internal fun BotPage(
    task: ScheduledTask, history: PostHistory?, onClose: () -> Unit,
    actions: BotActions, role: String = "",
) {
    val mood = botMood(task)
    FullScreenLayer(GeminiSurfaceLow, onClose) {
        Column(Modifier.fillMaxSize().padding(horizontal = 16.dp, vertical = 10.dp)) {
            Row(Modifier.fillMaxWidth(), verticalAlignment = Alignment.CenterVertically) {
                BotAvatar(avatarOf(task), mood, 84.dp, task.name)
                Spacer(Modifier.width(12.dp))
                Column(Modifier.weight(1f), verticalArrangement = Arrangement.spacedBy(3.dp)) {
                    androidx.compose.material3.Text(task.name, Modifier.semantics { heading() }, style = MaterialTheme.typography.titleLarge,
                        fontWeight = FontWeight.SemiBold, color = GeminiText)
                    StateBadge(mood)
                    if (role.isNotBlank()) androidx.compose.material3.Text(role, style = MaterialTheme.typography.bodySmall, color = GeminiTextMuted)
                    androidx.compose.material3.Text(botStateText(task), style = MaterialTheme.typography.bodySmall,
                        color = if (mood == BotMood.Needs || mood == BotMood.Failed) GeminiError else GeminiText)
                    androidx.compose.material3.Text("${scheduleText(task)} · ${task.project.substringAfterLast('/')} · ${EngineNames.of(task.engine)}${modelSuffix(task)}",
                        style = MaterialTheme.typography.labelSmall, color = GeminiTextMuted)
                }
                IconButton(onClick = onClose, Modifier.align(Alignment.Top)) { Icon(Icons.Rounded.Close, tr("Close"), tint = GeminiTextMuted) }
            }
            Column(Modifier.weight(1f).verticalScroll(rememberScrollState()).padding(top = 10.dp), verticalArrangement = Arrangement.spacedBy(10.dp)) {
                BotButtons(task, history?.experience?.firstOrNull()?.conversation.orEmpty(), actions)
                PostAutonomy(task, actions.onAnswer)
                BotReport(task, actions.onListen)
                BotSpending(task, history?.experience.orEmpty())
                BotHistory(history?.experience.orEmpty(), actions.onOpenConversation)
                BotContract(task)
            }
        }
    }
}

/** What can be done from a bot's page. */
internal class BotActions(
    val onRun: () -> Unit, val onStop: () -> Unit, val onToggle: () -> Unit, val onEdit: () -> Unit, val onDelete: () -> Unit,
    val onListen: () -> Unit, val onAnswer: (Boolean) -> Unit, val onOpenConversation: (String) -> Unit,
    val onHistory: () -> Unit,
)

@OptIn(ExperimentalLayoutApi::class)
@Composable
private fun BotButtons(task: ScheduledTask, lastConversation: String, actions: BotActions) {
    FlowRow(horizontalArrangement = Arrangement.spacedBy(6.dp)) {
        if (task.working) LoroActionButton(Icons.Rounded.Stop, "Stop", actions.onStop, LoroButtonStyle.Primary)
        else LoroActionButton(Icons.Rounded.PlayArrow, "Act now", actions.onRun, LoroButtonStyle.Primary)
        LoroActionButton(if (task.enabled) Icons.Rounded.ToggleOff else Icons.Rounded.ToggleOn, if (task.enabled) "Disable" else "Enable", actions.onToggle)
        LoroActionButton(Icons.Rounded.Edit, "View and edit", actions.onEdit)
        if (lastConversation.isNotBlank()) LoroActionButton(Icons.Rounded.Forum, "Open the conversation", { actions.onOpenConversation(lastConversation) })
        LoroActionButton(Icons.Rounded.History, "History", actions.onHistory)
        LoroActionButton(Icons.Rounded.Delete, "Delete", actions.onDelete, LoroButtonStyle.Danger)
    }
}

@Composable
private fun BotSection(icon: ImageVector?, title: String, content: @Composable () -> Unit) {
    Surface(shape = RoundedCornerShape(18.dp), color = GeminiSurfaceContainer) {
        Column(Modifier.fillMaxWidth().padding(12.dp), verticalArrangement = Arrangement.spacedBy(6.dp)) {
            Row(verticalAlignment = Alignment.CenterVertically, horizontalArrangement = Arrangement.spacedBy(6.dp)) {
                icon?.let { Icon(it, null, Modifier.size(18.dp), tint = GeminiBlue) }
                Text(title, Modifier.semantics { heading() }, style = MaterialTheme.typography.titleSmall, color = GeminiText)
            }
            content()
        }
    }
}

@Composable
private fun BotReport(task: ScheduledTask, onListen: () -> Unit) {
    BotSection(Icons.Rounded.EditNote, "Last report") {
        val report = task.lastReport?.takeIf { it.text.isNotBlank() }
        if (report == null) {
            Text("It has not reported anything yet.", style = MaterialTheme.typography.bodySmall, color = GeminiTextMuted)
            return@BotSection
        }
        Row(verticalAlignment = Alignment.CenterVertically) {
            androidx.compose.material3.Text(report.at.replace('T', ' '), Modifier.weight(1f), style = MaterialTheme.typography.labelSmall, color = GeminiTextMuted)
            LoroTextButton(onClick = onListen, autoIcon = false) {
                Icon(Icons.AutoMirrored.Rounded.VolumeUp, null, Modifier.size(16.dp))
                Spacer(Modifier.width(4.dp))
                Text("Listen")
            }
        }
        androidx.compose.material3.Text(report.text, style = MaterialTheme.typography.bodyMedium, color = GeminiText)
    }
}

@Composable
private fun BotSpending(task: ScheduledTask, experience: List<PostRun>) {
    BotSection(Icons.Rounded.Insights, "Spending") {
        val (runs, tokens) = spentToday(task.recentResults)
        val last = experience.firstOrNull()
        val maxDay = task.mandate?.maxRunsDay ?: 0
        Row(horizontalArrangement = Arrangement.spacedBy(12.dp)) {
            SpendFigure("Last run", last?.let { "${tokensText(it.tokens)} tokens · ${it.minutes} min" } ?: "—", Modifier.weight(1f))
            SpendFigure("Today", "${tokensText(tokens)} tokens", Modifier.weight(1f))
            SpendFigure("Runs today", if (maxDay > 0) "$runs / $maxDay" else "$runs", Modifier.weight(1f))
        }
        if (maxDay > 0) {
            Box(Modifier.fillMaxWidth().height(6.dp).background(GeminiSurfaceHighest, RoundedCornerShape(3.dp))) {
                Box(Modifier.fillMaxWidth((runs.toFloat() / maxDay).coerceIn(0f, 1f)).height(6.dp)
                    .background(if (runs >= maxDay) GeminiError else GeminiBlue, RoundedCornerShape(3.dp)))
            }
        }
        Text("Tokens of the last 7 days", style = MaterialTheme.typography.labelSmall, color = GeminiTextMuted)
        WeekBars(experience)
    }
}

@Composable
private fun SpendFigure(label: String, value: String, modifier: Modifier) {
    Column(modifier) {
        Text(label, style = MaterialTheme.typography.labelSmall, color = GeminiTextMuted)
        androidx.compose.material3.Text(value, style = MaterialTheme.typography.bodyMedium, fontWeight = FontWeight.SemiBold, color = GeminiText)
    }
}

@Composable
private fun WeekBars(experience: List<PostRun>) {
    val today = LocalDate.now()
    val days = (6 downTo 0).map { today.minusDays(it.toLong()) }
    val totals = days.map { day -> experience.filter { it.at.startsWith(day.toString()) }.sumOf { it.tokens } }
    val top = (totals.maxOrNull() ?: 0L).coerceAtLeast(1L)
    Row(Modifier.fillMaxWidth().height(70.dp), horizontalArrangement = Arrangement.spacedBy(6.dp), verticalAlignment = Alignment.Bottom) {
        days.forEachIndexed { i, day ->
            Column(Modifier.weight(1f), horizontalAlignment = Alignment.CenterHorizontally) {
                Box(Modifier.fillMaxWidth().height((2 + 48 * totals[i] / top).toInt().dp)
                    .background(GeminiBlue.copy(alpha = 0.7f), RoundedCornerShape(topStart = 3.dp, topEnd = 3.dp))
                    .semantics { contentDescription = "$day · ${tokensText(totals[i])} tokens" })
                androidx.compose.material3.Text(
                    day.dayOfWeek.getDisplayName(java.time.format.TextStyle.NARROW, dev.sergiomoral.loro.ui.i18n.AppLanguage.locale),
                    style = MaterialTheme.typography.labelSmall, color = GeminiTextMuted,
                )
            }
        }
    }
}

@Composable
private fun BotHistory(experience: List<PostRun>, onOpenConversation: (String) -> Unit) {
    BotSection(Icons.Rounded.EditNote, "History") {
        Text("What it did and what you did with it. A new model inherits it, and the post is reminded of it.",
            style = MaterialTheme.typography.labelSmall, color = GeminiTextMuted)
        if (experience.isEmpty()) Text("Nothing yet.", style = MaterialTheme.typography.bodySmall, color = GeminiTextMuted)
        experience.forEach { run -> HistoryRow(run, onOpenConversation) }
    }
}

@Composable
private fun HistoryRow(run: PostRun, onOpenConversation: (String) -> Unit) {
    Row(horizontalArrangement = Arrangement.spacedBy(10.dp)) {
        Box(Modifier.padding(top = 5.dp).size(10.dp).background(dotColor(run.outcome), CircleShape))
        Column(Modifier.weight(1f)) {
            Text(outcomeText(run.outcome), style = MaterialTheme.typography.bodyMedium, color = GeminiText)
            val facts = listOf(
                run.at.replace('T', ' '), ModelNames.of(run.model).ifBlank { tr("Default") },
                if (run.minutes > 0) "${run.minutes} min" else "", if (run.tokens > 0) "${tokensText(run.tokens)} tokens" else "",
                when (run.files) { 0 -> ""; 1 -> tr("1 file"); else -> tr("{} files").replace("{}", run.files.toString()) },
            ).filter { it.isNotBlank() }.joinToString(" · ")
            androidx.compose.material3.Text(facts, style = MaterialTheme.typography.labelSmall, color = GeminiTextMuted)
            if (run.summary.isNotBlank()) androidx.compose.material3.Text("«${run.summary}»", style = MaterialTheme.typography.bodySmall, color = GeminiText)
            auditLine(run).takeIf { it.isNotBlank() }?.let { androidx.compose.material3.Text(it, style = MaterialTheme.typography.labelSmall, color = GeminiText) }
            if (run.reason.isNotBlank()) androidx.compose.material3.Text("${tr("Why")}: ${run.reason}", style = MaterialTheme.typography.bodySmall, color = GeminiText)
            if (run.conversation.isNotBlank()) LoroActionButton(Icons.Rounded.Forum, "Open the conversation", { onOpenConversation(run.conversation) })
        }
    }
}

@Composable
private fun BotContract(task: ScheduledTask) {
    BotSection(Icons.Rounded.Shield, "Its contract") {
        androidx.compose.material3.Text(mandateText(task.mandate), style = MaterialTheme.typography.bodySmall, color = GeminiText)
        eventsText(task).takeIf { it.isNotEmpty() }?.let {
            androidx.compose.material3.Text(it, style = MaterialTheme.typography.labelSmall, color = GeminiTextMuted)
        }
        androidx.compose.material3.Text(task.prompt, style = MaterialTheme.typography.labelSmall, color = GeminiTextMuted)
    }
}

/** The bots of the team: one column on a phone, more on a wide screen. `roleOf` says what each one looks after. */
@Composable
internal fun BotBoard(posts: List<ScheduledTask>, roleOf: (ScheduledTask) -> String, onOpen: (ScheduledTask) -> Unit) {
    if (posts.isEmpty()) return
    TeamSummary(posts)
    androidx.compose.foundation.layout.BoxWithConstraints(Modifier.fillMaxWidth()) {
        val columns = (maxWidth / 300.dp).toInt().coerceIn(1, 4)
        Column(verticalArrangement = Arrangement.spacedBy(10.dp)) {
            posts.chunked(columns).forEach { row ->
                Row(horizontalArrangement = Arrangement.spacedBy(10.dp)) {
                    row.forEach { post -> BotTile(post, roleOf(post), Modifier.weight(1f)) { onOpen(post) } }
                    repeat(columns - row.size) { Spacer(Modifier.weight(1f)) }
                }
            }
        }
    }
}

/** While a bot works its face moves: the list is asked again every few seconds until it finishes. */
@Composable
internal fun FollowWorking(working: Boolean, refresh: () -> Unit) {
    androidx.compose.runtime.LaunchedEffect(working) {
        while (working) {
            kotlinx.coroutines.delay(5000)
            refresh()
        }
    }
}

/** «1 enabled», «3 enabled»: Spanish needs the singular apart. */
internal fun enabledCount(count: Int): String =
    if (count == 1) tr("1 enabled") else tr("{} enabled").replace("{}", count.toString())
