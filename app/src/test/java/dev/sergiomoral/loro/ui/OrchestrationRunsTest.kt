package dev.sergiomoral.loro.ui

import dev.sergiomoral.loro.data.LiveDecision
import dev.sergiomoral.loro.data.LiveOwnerQuestion
import dev.sergiomoral.loro.data.LiveParticipant
import dev.sergiomoral.loro.data.LiveReport
import dev.sergiomoral.loro.data.LiveRun
import dev.sergiomoral.loro.data.LiveTask
import dev.sergiomoral.loro.data.LiveTaskNow
import dev.sergiomoral.loro.data.LiveTeam
import dev.sergiomoral.loro.data.OrchestrationLiveView
import dev.sergiomoral.loro.data.OrchestrationPlan
import kotlinx.serialization.json.Json
import org.junit.Assert.assertEquals
import org.junit.Assert.assertNull
import org.junit.Test
import java.time.LocalDate
import java.time.ZoneOffset
import java.util.Locale

/** ORQ-VISTA-2: the runs of the «Worktree» view, the task rows, the day headers and the badge. */
class OrchestrationRunsTest {
    private val json = Json { ignoreUnknownKeys = true; isLenient = true }

    /** A real answer of the isolated server: one run done and two running, with given and deduced titles. */
    private fun sample(): OrchestrationLiveView {
        val text = javaClass.getResourceAsStream("/orchestration_live_runs.json")!!.bufferedReader().readText()
        return json.decodeFromString(OrchestrationLiveView.serializer(), text)
    }

    @Test
    fun theRunsDecodeWithTheirTasksAndMessages() {
        val view = sample()
        assertEquals(listOf(1, 2, 3), view.runs.map { it.id })
        assertEquals(listOf(2, 3), view.currentRuns)
        assertEquals(listOf("done", "running", "running"), view.runs.map { it.state })
        assertEquals("ORQ-VISTA-2 · pestaña Worktree", view.tasks.first { it.batch == 2 }.title)
        assertEquals(setOf(1, 2, 3), view.messages.map { it.run }.toSet())
    }

    @Test
    fun theNewestRunningRunByDefaultAndTheChosenOneWhileItRuns() {
        val view = sample()
        assertEquals(3, livePickRun(view.runs, view.currentRuns, null)?.id)
        assertEquals(2, livePickRun(view.runs, view.currentRuns, 2)?.id)
        assertEquals(3, livePickRun(view.runs, listOf(3), 2)?.id)
        assertEquals(3, livePickRun(view.runs, emptyList(), null)?.id)  // none running: the last one
        assertNull(livePickRun(emptyList(), emptyList(), null))
        assertEquals(listOf(3, 2), liveRunningRuns(view).map { it.id })
    }

    @Test
    fun aRunKeepsOnlyItsTasksPeopleMessagesAndWhatWaitsInIt() {
        val view = sample().let {
            it.copy(team = LiveTeam(
                decisions = listOf(LiveDecision(id = "x", taskId = it.runs[0].tasks[0])),
                ownerQuestions = listOf(LiveOwnerQuestion(id = "q", taskId = it.runs[1].tasks[0])),
            ), home = it.home.copy(plan = OrchestrationPlan()))
        }
        val second = liveRunView(view, view.runs[1])
        assertEquals(view.runs[1].tasks, second.tasks.map { it.id })
        assertEquals(1, second.tasksTotal)
        assertEquals(listOf(2), second.messages.map { it.run }.distinct())
        assertEquals(listOf("principal", "agy-1"), second.participants.map { it.id })
        assertEquals(1, second.summary.running)
        assertEquals(second.tasks.map { it.id }, second.home.running)
        assertEquals(0, second.team.decisions.size)
        assertEquals(1, second.team.ownerQuestions.size)
        assertEquals(OrchestrationPlan(), second.home.plan)  // a running run shows the plan waiting for «Go ahead»
        val first = liveRunView(view, view.runs[0])
        assertEquals(1, first.summary.done)
        assertEquals(first.tasks.map { it.id }, first.home.closed)
        assertEquals(1, first.team.decisions.size)
        assertNull(first.home.plan)
    }

    @Test
    fun aTaskRowSaysHowItEndedHowLongAndHowManyFiles() {
        val done = LiveTask(state = "done", seconds = 240, report = LiveReport(files = listOf("a", "b", "c")))
        // Already translated (Spanish, the default language).
        assertEquals("Hecho · 4 min · 3 archivo(s)", liveTaskFacts(done))
        assertEquals("Esperando respuesta", liveTaskFacts(LiveTask(state = "waiting_answer")))  // C-61: what it does now
        assertEquals("Con problemas · 5 s", liveTaskFacts(LiveTask(state = "done_with_problems", seconds = 5)))
        assertEquals("Result: failed", liveResultWords("failed"))
        assertEquals("Result: stopped", liveResultWords("stopped"))
    }

    @Test
    fun aPlanWaitingForGoAheadShowsInTheNewestRunAlthoughItsTurnEnded() {  // 73
        val plan = OrchestrationPlan(id = "p1", status = "pending")
        val view = OrchestrationLiveView(
            runs = listOf(LiveRun(id = 1, state = "done"), LiveRun(id = 2, state = "done")),
            home = dev.sergiomoral.loro.data.LiveHome(plan = plan),
        )
        assertEquals(plan, liveRunView(view, view.runs[1]).home.plan)
        assertNull(liveRunView(view, view.runs[0]).home.plan)  // an older run never shows it
    }

    @Test
    fun aTaskWaitingForThePermissionSaysSoAndItsExecutorToo() {  // 72
        val asks = LiveTask(id = "t1", executorId = "codex-1", state = "waiting_answer", now = LiveTaskNow(waiting = true))
        assertEquals("Waiting for your permission", liveTaskStateWords(asks))
        assertEquals("Waiting for an answer", liveTaskStateWords(asks.copy(now = LiveTaskNow())))
        assertEquals("Esperando tu permiso", liveTaskFacts(asks))
        val codex = LiveParticipant(id = "codex-1", state = "waiting_answer", taskId = "t1")
        assertEquals("Waiting for your permission", liveParticipantStateWords(codex, listOf(asks)))
        assertEquals("Waiting for an answer", liveParticipantStateWords(codex, listOf(asks.copy(now = null))))
        assertEquals("At work", liveParticipantStateWords(codex.copy(state = "working"), listOf(asks)))
    }

    @Test
    fun aQueuedTaskSaysQueuedNotInProgress() {  // 74
        assertEquals("Queued", liveResultWords("queued"))
        assertEquals("En cola", liveTaskFacts(LiveTask(state = "queued")))
        assertEquals("Result: in progress", liveResultWords("running"))
    }

    @Test
    fun tasksAreGroupedByDayWithTodayAndYesterday() {
        val tasks = listOf(
            LiveTask(id = "a", createdAt = "2026-12-11T09:00:00+00:00"),
            LiveTask(id = "b", createdAt = "2026-12-11T08:00:00+00:00"),
            LiveTask(id = "c", createdAt = "2026-12-10T22:00:00+00:00"),
            LiveTask(id = "d", createdAt = "2026-12-08T10:00:00+00:00"),
        )
        val days = liveTasksByDay(tasks, ZoneOffset.UTC)
        assertEquals(listOf(listOf("a", "b"), listOf("c"), listOf("d")), days.map { (_, group) -> group.map { it.id } })
        val today = LocalDate.of(2026, 12, 11)
        assertEquals("Today", liveDayLabel(days[0].first!!, today, Locale.ENGLISH))
        assertEquals("Yesterday", liveDayLabel(days[1].first!!, today, Locale.ENGLISH))
        assertEquals("martes, 8 de diciembre", liveDayLabel(days[2].first!!, today, Locale.forLanguageTag("es")))
        assertEquals("Tuesday, December 8", liveDayLabel(days[2].first!!, today, Locale.ENGLISH))
    }

    @Test
    fun theBadgeCountsWhatWaitsForTheOwnerAndTheSuggestions() {
        val view = OrchestrationLiveView(
            orchestrationId = "o1", state = "waiting_answer",
            team = LiveTeam(ownerQuestions = listOf(LiveOwnerQuestion(id = "q1"), LiveOwnerQuestion(id = "q2"))),
            tasks = listOf(LiveTask(now = LiveTaskNow(waiting = true)), LiveTask()),
        )
        assertEquals(4, liveAttention(view))
        assertEquals(0, liveAttention(null))
        assertEquals(0, liveAttention(OrchestrationLiveView()))
        val live = OrchestrationLiveState(orchestrationId = "o1", data = view)
        assertEquals(6, liveBadgeCount(live, "o1", 2))
        assertEquals(2, liveBadgeCount(live, "other", 2))  // another orchestration's data never counts
        assertEquals(0, liveBadgeCount(OrchestrationLiveState(), null, 0))
    }
}
