package dev.sergiomoral.loro.ui

import dev.sergiomoral.loro.data.EndedRun
import dev.sergiomoral.loro.data.OwnerNotice
import dev.sergiomoral.loro.data.StatusResponse
import dev.sergiomoral.loro.data.WsEvent
import dev.sergiomoral.loro.ui.i18n.AppLanguage
import kotlinx.serialization.json.Json
import org.junit.After
import org.junit.Assert.assertEquals
import org.junit.Assert.assertNull
import org.junit.Test
import java.time.ZoneId
import java.time.ZonedDateTime

/** C-59: an engine out of quota is said clearly, with the reset time only when the server knew it. */
class QuotaNoticeTest {
    private val json = Json { ignoreUnknownKeys = true; isLenient = true }
    private val madrid = ZoneId.of("Europe/Madrid")
    private val now = ZonedDateTime.of(2026, 12, 10, 18, 20, 0, 0, madrid)

    @After
    fun backToSpanish() = AppLanguage.choose("es")

    @Test
    fun theNotificationSaysTheEngineAndWhenItResets() {
        AppLanguage.choose("en")
        assertEquals("Claude Code has run out of quota · resets at 19:00", quotaNoticeText("Claude Code", "2026-12-10T19:00:00+01:00", now))
        assertEquals("Claude Code has run out of quota · resets at 19:00", quotaNoticeText("Claude Code", "2026-12-10T18:00:00+00:00", now))
        assertEquals("Codex has run out of quota · resets tomorrow at 07:30", quotaNoticeText("Codex", "2026-12-11T07:30:00+01:00", now))
        assertEquals("Codex has run out of quota · resets on 14 Dec at 15:00", quotaNoticeText("Codex", "2026-12-14T15:00:00+01:00", now))
        // Unknown, unreadable or already gone: nothing is made up.
        assertEquals("Codex has run out of quota", quotaNoticeText("Codex", "", now))
        assertEquals("Codex has run out of quota", quotaNoticeText("Codex", "7pm", now))
        assertEquals("Codex has run out of quota", quotaNoticeText("Codex", "2026-12-10T17:00:00+01:00", now))
    }

    @Test
    fun itIsSaidInSpanishToo() {
        AppLanguage.choose("es")
        assertEquals("Claude se ha quedado sin cuota · se renueva a las 19:00", quotaNoticeText("Claude", "2026-12-10T19:00:00+01:00", now))
        assertEquals("Claude se ha quedado sin cuota · se renueva mañana a las 07:30", quotaNoticeText("Claude", "2026-12-11T07:30:00+01:00", now))
        assertEquals("Claude se ha quedado sin cuota", quotaNoticeText("Claude", "", now))
    }

    @Test
    fun theSocketAndTheStatusCarryIt() {
        val ev = json.decodeFromString<WsEvent>(
            """{"type":"owner_notice","notice":{"kind":"quota","title":"Claude Code","id":"c1","engine":"claude",""" +
                """"reset_at":"2026-12-10T19:00:00+01:00","conversation_id":"c1","orchestration_id":"","workdir":"/p"}}""",
        )
        assertEquals(OwnerNotice("quota", "Claude Code", "c1", "claude", "", "2026-12-10T19:00:00+01:00", "c1", "", "/p"), ev.notice)
        val status = json.decodeFromString<StatusResponse>(
            """{"recent_runs":[{"conversation_id":"c1","engine":"claude","outcome":"error","error_kind":"quota",""" +
                """"ended_at":"2026-12-10T17:20:00+00:00","quota_engine":"claude","quota_engine_name":"Claude Code","reset_at":""}]}""",
        )
        assertEquals("Claude Code", status.recentRuns.single().quotaEngineName)
    }

    @Test
    fun theMonitorTellsAQuotaEndFromAFinishedRun() {
        val quota = EndedRun("c1", "claude", "error", "quota", "2026-12-10T17:20:00+00:00", "claude", "Claude Code")
        val done = EndedRun("c2", "codex", "done", "", "2026-12-10T17:21:00+00:00")
        val runs = listOf(done, quota)
        assertEquals(quota, endedOutOfQuota(runs, "c1", 0L))
        assertNull(endedOutOfQuota(runs, "c2", 0L))
        assertNull(endedOutOfQuota(runs, "", 0L))  // the newest run finished
        assertNull(endedOutOfQuota(listOf(quota), "", ZonedDateTime.of(2026, 12, 10, 19, 0, 0, 0, madrid).toInstant().toEpochMilli()))
        assertEquals(quota, endedOutOfQuota(listOf(quota), "", now.minusMinutes(5).toInstant().toEpochMilli()))
    }
}
