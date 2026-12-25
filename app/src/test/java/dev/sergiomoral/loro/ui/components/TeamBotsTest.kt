package dev.sergiomoral.loro.ui.components

import dev.sergiomoral.loro.data.PostMandate
import dev.sergiomoral.loro.data.PostProposal
import dev.sergiomoral.loro.data.PostReport
import dev.sergiomoral.loro.data.PostRunBrief
import dev.sergiomoral.loro.data.ScheduledTask
import org.junit.Assert.assertEquals
import org.junit.Test
import java.time.LocalDate

/** «Bots»: the same face and state as the web for the same post. */
class TeamBotsTest {
    private val post = ScheduledTask(id = "a", name = "Mi bot", prompt = "p")

    @Test
    fun aPostWithoutAChosenFaceGetsTheSameOneAsOnTheWeb() {
        assertEquals("messenger", avatarOf(post))  // team-avatars.js gives «messenger» for «Mi bot»
        assertEquals("doctor", avatarOf(post.copy(avatar = "doctor")))
        assertEquals("messenger", avatarOf(post.copy(avatar = "<script>")))
    }

    @Test
    fun itsMoodSaysHowItIs() {
        assertEquals(BotMood.Idle, botMood(post))
        assertEquals(BotMood.Asleep, botMood(post.copy(enabled = false)))
        assertEquals(BotMood.Working, botMood(post.copy(enabled = false, working = true)))
        assertEquals(BotMood.Needs, botMood(post.copy(recentResults = listOf(PostRunBrief(outcome = "waiting")))))
        assertEquals(BotMood.Needs, botMood(post.copy(proposal = PostProposal())))
        assertEquals(BotMood.Failed, botMood(post.copy(recentResults = listOf(PostRunBrief(outcome = "stopped")))))
        assertEquals(BotMood.Idle, botMood(post.copy(recentResults = listOf(PostRunBrief(outcome = "cancelled")))))
    }

    @Test
    fun todayCountsOnlyTodaysRunsAndTheirTokens() {
        val today = LocalDate.of(2026, 12, 24)
        val runs = listOf(PostRunBrief("2026-12-23T09:00", "reported", 900), PostRunBrief("2026-12-24T07:00", "reported", 1500),
            PostRunBrief("2026-12-24T08:00", "failed", 0))
        assertEquals(2 to 1500L, spentToday(runs, today))
        assertEquals("1.5 k", tokensText(1500))
        assertEquals("2.0 M", tokensText(2_000_000))
    }

    @Test
    fun theFormSendsTheChosenFace() {
        val draft = TaskDraft("p", "/p", "agy", "", "", "auto", "daily", "09:00", 0, "", "1", false, false)
        val body = taskFields(draft, PostDraft("Mi bot", PostMandate(), PostReport(), avatar = "artist"))
        assertEquals("\"artist\"", body["avatar"].toString())
    }
}
