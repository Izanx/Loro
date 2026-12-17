package dev.sergiomoral.loro.ui

import dev.sergiomoral.loro.data.LiveMessage
import dev.sergiomoral.loro.data.LiveParticipant
import dev.sergiomoral.loro.data.LiveReport
import dev.sergiomoral.loro.data.LiveTask
import dev.sergiomoral.loro.data.OrchestrationLiveView
import dev.sergiomoral.loro.data.WsEvent
import dev.sergiomoral.loro.ui.components.liveReportOutcome
import dev.sergiomoral.loro.ui.i18n.AppLanguage
import kotlinx.serialization.json.Json
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertNull
import org.junit.Assert.assertTrue
import org.junit.Test
import java.time.ZoneOffset

/** ORQ-VISTA: the «Live view» JSON the server gives, and the graph and wording built from it. */
class OrchestrationLiveTest {
    @Test
    fun backRequiresHistoryOnWideScreensAndClosesCardsOnNarrowScreens() {
        assertFalse(liveCardCanGoBack(wide = true, hasSelection = true, hasHistory = false))
        assertTrue(liveCardCanGoBack(wide = true, hasSelection = true, hasHistory = true))
        assertTrue(liveCardCanGoBack(wide = false, hasSelection = true, hasHistory = false))
        assertFalse(liveCardCanGoBack(wide = false, hasSelection = false, hasHistory = false))
    }

    @Test
    fun legacyCancellationIsNeutralAndRealFailuresKeepTheirType() {
        assertTrue(orchestrationStopMark("(Cancelled)"))
        assertEquals("cancelled", orchestrationTurnEventType("error", "principal", null, "Ejecución cancelada"))
        assertEquals("error", orchestrationTurnEventType("error", "principal", null, "Run cancelled after waiting for approval"))
        assertEquals("error", orchestrationTurnEventType("error", "principal", "auth", "Run cancelled"))
        assertEquals("error", orchestrationTurnEventType("error", "executor", null, "Run cancelled"))
    }

    // The same settings as the API client.
    private val json = Json { ignoreUnknownKeys = true; isLenient = true }

    /** A real answer of `build_live` (server/tests/test_orchestration_live.py history, with a quota and a schedule). */
    private fun sample(): OrchestrationLiveView {
        val text = javaClass.getResourceAsStream("/orchestration_live.json")!!.bufferedReader().readText()
        return json.decodeFromString(OrchestrationLiveView.serializer(), text)
    }

    @Test
    fun theServerAnswerDecodesWithItsNulls() {
        val view = sample()
        assertEquals("o1", view.orchestrationId)
        assertEquals("background", view.state)
        assertEquals(listOf("principal", "codex-1", "claude-1"), view.participants.map { it.id })
        val principal = view.participants.first()
        assertTrue(principal.isPrincipal)
        assertEquals(40, principal.quota?.percent)
        assertNull(view.participants[1].quota)
        assertEquals("d3", view.participants[1].taskId)

        val tasks = view.tasks.associateBy { it.id }
        val d1 = tasks.getValue("d1")
        assertEquals("make test", d1.verification)
        assertEquals(listOf("src/a.py"), d1.report?.files)
        assertEquals(true, d1.report?.applied)
        assertEquals(2, d1.report?.commits)
        assertEquals(120L, d1.report?.usage?.get("new_tokens"))
        assertEquals(listOf("created", "finished", "applied", "commits", "scope_warning"), d1.timeline.map { it.kind })
        val d3 = tasks.getValue("d3")
        assertNull(d3.endedAt)
        assertNull(d3.report)
        assertEquals("half way", d3.now?.progress)
        assertEquals(false, d3.now?.stalled)

        assertEquals(1, view.summary.done)
        assertEquals(120L, view.summary.tokens)
        assertEquals(listOf("d3"), view.home.running)
        assertEquals(listOf("d2", "d1"), view.home.closed)
        assertEquals("Revisa", view.home.scheduled.single().prompt)
        assertNull(view.home.scheduled.single().lastRun)
        assertNull(view.questions.single().answer)
        assertEquals(listOf("Sí", "No"), view.questions.single().questions.single().options)
        assertEquals("question", view.messages.last().kind)
        assertNull(view.messages.first().taskId)
    }

    @Test
    fun aViewWithNullsEverywhereStillDecodes() {
        val view = json.decodeFromString(
            OrchestrationLiveView.serializer(),
            """{"orchestration_id":"o","state":"idle","participants":[{"id":"principal","role":"principal","lane":0,
              |"task_id":null,"quota":null,"step":null,"reset_at":null,"state":"idle"}],
              |"tasks":[{"id":"t","executor_id":"x","state":"stopped","created_at":null,"started_at":null,"ended_at":null,
              |"now":null,"report":{"text":"r","applied":null,"patch":null,"error_kind":null,"conversation_id":null},
              |"timeline":[{"kind":"created","at":"2026-12-10T10:00:00+00:00"}],"queued_after":null,"area":null}],
              |"summary":{"started_at":null,"last_activity_at":null},
              |"messages":[{"kind":"note","from":"x","to":"team","seq":null,"at":null,"text":"hi","task_id":null}],
              |"home":{"running":[],"planned":[],"closed":["t"],"scheduled":[]},"future_field":1}""".trimMargin(),
        )
        assertEquals("t", view.tasks.single().id)
        assertNull(view.tasks.single().report?.applied)
        assertEquals(listOf("t"), view.home.closed)
    }

    @Test
    fun theSocketEventNamesItsOrchestration() {
        val ev = json.decodeFromString<WsEvent>("""{"type":"orchestration_live","orchestration_id":"o1","team":[]}""")
        assertEquals("orchestration_live", ev.type)
        assertEquals("o1", ev.orchestrationId)
    }

    @Test
    fun theGraphForksJoinsAndKeepsWhatIsOpenNewestFirst() {
        // C-63: newest first, like `git log`; the task still open has its own row on top.
        val rows = liveGraphRows(sample())
        assertEquals(
            listOf(
                LiveGraphRow.Kind.NOW to "d3", LiveGraphRow.Kind.MERGE to "d1", LiveGraphRow.Kind.MERGE to "d2",
                LiveGraphRow.Kind.FORK to "d3", LiveGraphRow.Kind.FORK to "d2", LiveGraphRow.Kind.FORK to "d1",
            ),
            rows.map { it.kind to it.task?.id },
        )
        assertEquals(listOf(1, 1, 2, 1, 2, 1), rows.map { it.lane })
        // Lines crossing each row: the tasks still open, each on its executor's lane.
        assertEquals(
            listOf(emptyList(), listOf("d3"), listOf("d1", "d3"), listOf("d1", "d2"), listOf("d1"), emptyList()),
            rows.map { row -> row.through.map { it.taskId } },
        )
        // C-95: d3 overlaps d1 (same executor): it keeps the colour (lane 1) but is drawn in an extra column.
        assertEquals(listOf("d3" to 3), rows.first().open.map { (task, col) -> task.id to col })
        assertEquals(4, liveLaneCount(sample()))
    }

    @Test
    fun eachTaskStillOpenHasItsOwnRowWithTheOthersPassingThrough() {
        // C-63: several tasks at work: one tappable row each, on its lane.
        val tasks = listOf(
            LiveTask(id = "a", executorId = "w1", state = "running", createdAt = "2026-12-10T10:00:00+00:00"),
            LiveTask(id = "b", executorId = "w2", state = "running", createdAt = "2026-12-10T10:01:00+00:00"),
        )
        val lanes = mapOf("w1" to 1, "w2" to 2)
        val rows = liveGraphRows(tasks) { lanes[it] ?: 0 }
        assertEquals(listOf(LiveGraphRow.Kind.NOW to "b", LiveGraphRow.Kind.NOW to "a", LiveGraphRow.Kind.FORK to "b",
            LiveGraphRow.Kind.FORK to "a"), rows.map { it.kind to it.task?.id })
        // Only the lines of the rows above cross a row: a's line ends at its own dot, under b's row.
        assertEquals(listOf(emptyList(), listOf(2)), rows.take(2).map { row -> row.through.map { it.lane } })
    }

    private fun at(minute: Int) = "2026-12-10T10:%02d:00+00:00".format(minute)

    @Test
    fun twoTasksOfOneExecutorOpenTogetherDoNotShareALane() {
        val tasks = listOf(
            LiveTask(id = "a", executorId = "w1", state = "running", createdAt = at(0)),
            LiveTask(id = "b", executorId = "w1", state = "running", createdAt = at(1)),
            LiveTask(id = "c", executorId = "w1", state = "running", createdAt = at(2)),
        )
        val lanes = mapOf("w1" to 1)
        val rows = liveGraphRows(tasks, 2) { lanes[it] ?: 0 }
        val cols = rows.filter { it.kind == LiveGraphRow.Kind.NOW }.associate { it.task!!.id to it.col }
        assertEquals(mapOf("a" to 1, "b" to 2, "c" to 3), cols)
        assertTrue(rows.all { it.lane == 1 })  // the colour stays the executor's
        // The fork of c crosses the lines of a and b, each in its own column.
        val forkC = rows.first { it.kind == LiveGraphRow.Kind.FORK && it.task?.id == "c" }
        assertEquals(listOf(1, 2), forkC.through.map { it.col })
    }

    @Test
    fun tasksOfOneExecutorThatDoNotOverlapReuseItsLaneAndLanesGrowOnlyWithOverlap() {
        val lanes = mapOf("w1" to 1, "w2" to 2)
        val seq = listOf(
            LiveTask(id = "a", executorId = "w1", state = "done", createdAt = at(0), endedAt = at(5)),
            LiveTask(id = "b", executorId = "w1", state = "done", createdAt = at(6), endedAt = at(8)),
            LiveTask(id = "c", executorId = "w2", state = "running", createdAt = at(1)),
        )
        val rows = liveGraphRows(seq, 3) { lanes[it] ?: 0 }
        assertEquals(setOf(1, 2), rows.map { it.col }.toSet())  // different executors keep their own lanes, no extra column
        val over = seq + LiveTask(id = "d", executorId = "w1", state = "running", createdAt = at(7))
        val withOverlap = liveGraphRows(over, 3) { lanes[it] ?: 0 }
        assertEquals(3, withOverlap.first { it.task?.id == "d" }.col)
        assertEquals(1, withOverlap.first { it.task?.id == "b" }.col)  // b closed at 8, d forked at 7: b overlaps d
        assertEquals(1, withOverlap.first { it.kind == LiveGraphRow.Kind.FORK && it.task?.id == "a" }.col)
    }

    @Test
    fun extraColumnsAreSharedByAllExecutorsAndReusedWhenFree() {
        // Six past overlaps of other executors must not use up the columns of three new simultaneous tasks.
        val lanes = (1..6).associate { "o$it" to it } + ("w" to 7)
        val past = (1..6).flatMap { i ->
            listOf(
                LiveTask(id = "o${i}a", executorId = "o$i", state = "done", createdAt = at((i - 1) * 8), endedAt = at((i - 1) * 8 + 5)),
                LiveTask(id = "o${i}b", executorId = "o$i", state = "done", createdAt = at((i - 1) * 8 + 1), endedAt = at((i - 1) * 8 + 4)),
            )
        }
        val now = listOf("x", "y", "z").mapIndexed { i, id -> LiveTask(id = id, executorId = "w", state = "running", createdAt = at(50 + i)) }
        val rows = liveGraphRows(past + now, 8) { lanes[it] ?: 0 }
        assertEquals(8, rows.first { it.kind == LiveGraphRow.Kind.FORK && it.task?.id == "o6b" }.col)
        assertEquals(mapOf("x" to 7, "y" to 8, "z" to 9), rows.filter { it.kind == LiveGraphRow.Kind.NOW }.associate { it.task!!.id to it.col })
        // A column freed by a closed task is reused by the next one that needs it.
        val reuse = listOf(
            LiveTask(id = "a", executorId = "w", state = "running", createdAt = at(0)),
            LiveTask(id = "b", executorId = "w", state = "done", createdAt = at(1), endedAt = at(2)),
            LiveTask(id = "c", executorId = "w", state = "running", createdAt = at(3)),
        )
        val forks = liveGraphRows(reuse, 8) { 7 }.filter { it.kind == LiveGraphRow.Kind.FORK }.associate { it.task!!.id to it.col }
        assertEquals(mapOf("a" to 7, "b" to 8, "c" to 8), forks)
    }

    @Test
    fun extraLaneColumnsHaveACap() {
        val tasks = (0 until 12).map { LiveTask(id = "t$it", executorId = "w1", state = "running", createdAt = at(it)) }
        val rows = liveGraphRows(tasks, 2) { 1 }
        assertEquals(2 + LIVE_MAX_EXTRA_COLS - 1, rows.maxOf { it.col })
    }

    @Test
    fun timesOfAnotherDayCarryTheShortDateAndRunningTasksCountTheirMinutes() {
        val zone = ZoneOffset.UTC
        val today = java.time.LocalDate.of(2026, 12, 12)
        assertEquals("09:05", liveStamp("2026-12-12T09:05:00+00:00", today, zone))
        assertEquals("11/12 14:05", liveStamp("2026-12-11T14:05:00+00:00", today, zone))
        assertEquals("", liveStamp(null, today, zone))
        val start = "2026-12-12T09:00:00+00:00"
        val at = isoMillis(start)
        assertEquals("In progress · 22 min", liveRunningFor(start, at + 22 * 60_000 + 30_000))
        assertEquals("In progress · 1 h 5 min", liveRunningFor(start, at + 65 * 60_000))
        assertEquals("app.js", liveShortDetail("/repo/web/app.js"))
        assertEquals("make test", liveShortDetail("make test"))
    }

    @Test
    fun aTaskStoppedByTheOwnerSaysSoWithItsReason() {
        // C-64: «Stopped by you» in its timeline (the reason as detail) and in its row.
        assertEquals("Detenido por ti" to "otro enfoque", liveTimelineText("stopped_by_owner", "otro enfoque"))
        val task = LiveTask(id = "a", state = "stopped", stoppedByOwner = true, stopReason = "otro enfoque", seconds = 120)
        assertTrue(liveTaskFacts(task).startsWith("Detenido por ti"))
        assertFalse(task.open)
        assertTrue(LiveTask(state = "waiting_answer").open)
    }

    @Test
    fun theLiveViewReadsTheNewFieldsOfC61ToC65() {
        val view = Json { ignoreUnknownKeys = true }.decodeFromString(OrchestrationLiveView.serializer(), """
            {"orchestration_id": "o1", "participants": [{"id": "w1", "task_ids": ["b", "a"]}],
             "tasks": [{"id": "a", "state": "running", "now": {"step": "Editando app.js",
               "recent": [{"kind": "text", "text": "Pruebo"}], "activity": [{"kind": "tool", "label": "Editando",
               "detail": "/r/app.js", "state": "done"}]}},
               {"id": "b", "state": "stopped", "stopped_by_owner": true, "stop_reason": "no"}]}
        """.trimIndent())
        assertEquals(listOf("b", "a"), view.participants.single().taskIds)
        assertEquals("Pruebo", view.tasks[0].now?.recent?.single()?.text)
        assertEquals("/r/app.js", view.tasks[0].now?.activity?.single()?.detail)
        assertTrue(view.tasks[1].stoppedByOwner)
        assertEquals("no", view.tasks[1].stopReason)
    }

    @Test
    fun aQueuedTaskDrawsDashedAndAnUnknownExecutorGoesOnThePrincipalLane() {
        val tasks = listOf(
            LiveTask(id = "a", executorId = "w1", state = "running", createdAt = "2026-12-10T10:00:00+00:00"),
            LiveTask(id = "b", executorId = "w1", state = "queued", createdAt = "2026-12-10T10:01:00+00:00", queuedAfter = "a"),
            LiveTask(id = "c", executorId = "ghost", state = "done", createdAt = "2026-12-10T10:02:00+00:00",
                endedAt = "2026-12-10T10:02:00+00:00"),
        )
        val lanes = mapOf("principal" to 0, "w1" to 1)
        val rows = liveGraphRows(tasks) { lanes[it] ?: 0 }
        // At the same time a fork goes before a merge.
        assertEquals(listOf(LiveGraphRow.Kind.NOW, LiveGraphRow.Kind.NOW, LiveGraphRow.Kind.MERGE, LiveGraphRow.Kind.FORK,
            LiveGraphRow.Kind.FORK, LiveGraphRow.Kind.FORK), rows.map { it.kind })
        val ghost = rows[3]  // newest first: the fork of «c»
        assertEquals(0, ghost.lane)
        val queued = ghost.through.single { it.taskId == "b" }
        assertTrue(queued.queued)
        assertFalse(ghost.through.single { it.taskId == "a" }.queued)
        assertEquals(listOf("b", "a"), rows.take(2).map { it.task?.id })
        // A task closed without an end time (stopped) closes at its last known time, and does not show as open now.
        val noEnd = liveGraphRows(listOf(
            LiveTask(id = "x", executorId = "w1", state = "stopped", createdAt = "2026-12-10T10:00:00+00:00"),
            LiveTask(id = "y", executorId = "w2", state = "done", createdAt = "2026-12-10T10:01:00+00:00",
                endedAt = "2026-12-10T10:02:00+00:00"),
        )) { if (it == "w1") 1 else 2 }
        assertEquals(listOf(LiveGraphRow.Kind.MERGE, LiveGraphRow.Kind.FORK, LiveGraphRow.Kind.MERGE, LiveGraphRow.Kind.FORK),
            noEnd.map { it.kind })
        assertTrue(noEnd.all { row -> row.through.none { it.taskId == "x" } })
        assertTrue(liveGraphRows(emptyList()) { 0 }.isEmpty())
    }

    @Test
    fun statesAndTimelineAreWordedFromTheirCodes() {
        assertEquals("Waiting for quota", liveState("waiting_quota").words)
        assertEquals(LiveTone.ERROR, liveState("not_done").tone)
        assertTrue(liveState("done").finished)
        assertFalse(liveState("running").finished)
        assertEquals("Idle", liveState("something_new").words)
        assertEquals("Waiting for your answer", liveHeadline("waiting_answer"))
        assertEquals("Nothing working now", liveHeadline("?"))
    }

    @Test
    fun anExecutorHearsWhatIsAboutItsTasks() {
        val view = sample()
        val codex = liveMessagesFor(view, "codex-1").map { it.kind }
        // Its instructions, its report, the scope warning about its task and its note; not claude-1's lines.
        // C-67: newest first, like the graph.
        assertEquals(listOf("note", "warning", "report", "instruction", "instruction"), codex)
        val principal = liveMessagesFor(view, "principal").map { it.kind }
        assertTrue("note" !in principal)
        assertEquals(view.messages.asReversed(), liveMessagesFor(view))
        assertEquals(listOf("d2", "d1"), liveHomeTasks(view, view.home.closed + "missing").map { it.id })
        assertEquals(listOf("d2", "d1"), liveHomeTasks(view, listOf("d1", "d2")).map { it.id })  // running and planned too
    }

    @Test
    fun everyListGoesNewestFirstAndEqualTimesKeepTheLaterOneFirst() {  // C-67
        val at = listOf("2026-12-11T09:00:00Z", "2026-12-11T10:00:00Z", "2026-12-10T23:00:00Z", "2026-12-11T10:00:00Z")
        val items = at.mapIndexed { index, time -> index + 1 to time }
        assertEquals(listOf(4, 2, 1, 3), liveNewestFirst(items) { it.second }.map { it.first })
        assertEquals("msg:7", liveMessageKey(LiveMessage(seq = 7)))
        assertEquals("note:d1:2026-12-11T10:00:00Z", liveMessageKey(LiveMessage(taskId = "d1", at = "2026-12-11T10:00:00Z")))
    }

    @Test
    fun smallFormats() {
        assertEquals("45 s", liveDuration(45))
        assertEquals("4 min", liveDuration(240))
        assertEquals("2 h 5 min", liveDuration(7500))
        assertEquals("950", liveTokens(950))
        assertEquals("12.3k", liveTokens(12_300))
        assertEquals("1.2M", liveTokens(1_234_567))
        assertEquals("10:05", liveClock("2026-12-10T10:05:00+00:00", ZoneOffset.UTC))
        assertEquals("", liveClock(null))
        assertEquals("Codex · gpt-5", liveModelLine("Codex", "gpt-5"))
        assertEquals("Codex", liveModelLine("Codex", ""))
    }

    @Test
    fun exportFileNamesMatchTheServer() { // 58: orchestration_export.slug
        assertEquals("loro-arregla-el-login.html", orchestrationExportName("Arregla el Login!", "html"))
        assertEquals("loro-orchestration.svg", orchestrationExportName("", "svg"))
        assertEquals("loro-etc-x.html", orchestrationExportName("../../etc\"x", "html"))
    }

    @Test
    fun theReportSaysItsChangesWereAppliedOnce() {
        // Pruebas web 2, observación 3: a parallel report already ends with that sentence.
        AppLanguage.choose("en")
        try {
            val parallel = LiveReport(text = "Done.\n\nChanges applied to the project.", applied = true, commits = 2, files = listOf("a.py"))
            assertEquals("2 commit(s) linked.", liveReportOutcome(parallel))
            assertEquals("Changes applied to the project.", liveReportOutcome(LiveReport(text = "Done.", applied = true, files = listOf("a.py"))))
            // C-67: nothing changed, nothing applied to say.
            assertEquals("", liveReportOutcome(LiveReport(text = "Done.\n\nNo file changes.", applied = true)))
        } finally {
            AppLanguage.choose("es")
        }
    }

    @Test
    fun closedFoldsPastFiveAndTheRestStartOpen() {
        assertTrue(liveFoldDefault("closed", 5))
        assertFalse(liveFoldDefault("closed", 6))
        assertTrue(liveFoldDefault("running", 40))
        assertTrue(liveFoldDefault("graph", 0))
        assertTrue(liveFoldDefault("talk", 31))
        assertFalse(liveFoldDefault("card-instruction", 0))
        assertFalse(liveFoldDefault("talk:all", 31))  // «Show all (N)» starts off
    }

    @Test
    fun freeParticipantsSeparateFromThoseAtWorkAndStartFolded() {
        val principal = LiveParticipant(id = "principal", role = "principal", state = "idle")
        val working = LiveParticipant(id = "codex-1", state = "working", taskIds = listOf("t1"))
        val waiting = LiveParticipant(id = "claude-1", state = "waiting_tasks")
        val free = LiveParticipant(id = "agy-1", state = "idle")
        val idleWithTask = LiveParticipant(id = "codex-2", state = "idle", taskId = "t9")
        assertTrue(liveIsFree(free))
        assertFalse(liveIsFree(principal))  // the principal never goes to «Free»
        assertFalse(liveIsFree(working))
        assertFalse(liveIsFree(idleWithTask))
        val (busy, rest) = liveSplitParticipants(listOf(principal, free, working, waiting, idleWithTask))
        assertEquals(listOf("principal", "codex-1", "claude-1", "codex-2"), busy.map { it.id })
        assertEquals(listOf("agy-1"), rest.map { it.id })
        assertFalse(liveFoldDefault("free", 3))  // folded until the owner opens it
    }

    @Test
    fun theTeamPopupWithTenAlmostAllFreeKeepsTheWorkingOnTopAndTheRestUnderOneFold() {
        // The popup of «Team · N» uses the same split as the live view: one «Free» fold, folded by default.
        val people = listOf(LiveParticipant(id = "principal", role = "principal", state = "idle"),
            LiveParticipant(id = "sonnet-1", state = "working", taskIds = listOf("t1"))) +
            (1..8).map { LiveParticipant(id = "haiku-$it", state = "idle") }
        val (busy, free) = liveSplitParticipants(people)
        assertEquals(listOf("principal", "sonnet-1"), busy.map { it.id })
        assertEquals(8, free.size)
        assertEquals(4, free.chunked(2).size)  // two per row
        assertFalse(liveFoldDefault("free", free.size))
    }

    @Test
    fun aRetiredExecutorIsListedOnlyWhileItWorksButKeepsItsLane() {
        val principal = LiveParticipant(id = "principal", role = "principal", state = "idle")
        val retiredDone = LiveParticipant(id = "haiku", lane = 2, removed = true, listed = false)
        val retiredBusy = LiveParticipant(id = "sonnet", lane = 3, removed = true, state = "working", taskIds = listOf("t1"))
        val oldServer = LiveParticipant(id = "codex-1", state = "working", taskIds = listOf("t2"))  // no `listed`: all shown
        val people = listOf(principal, retiredDone, retiredBusy, oldServer)
        assertEquals(listOf("principal", "sonnet", "codex-1"), liveTeamPeople(people).map { it.id })
        val (busy, rest) = liveSplitParticipants(people + LiveParticipant(id = "agy-1", state = "idle"))
        assertEquals(listOf("principal", "sonnet", "codex-1"), busy.map { it.id })
        assertEquals(listOf("agy-1"), rest.map { it.id })  // «Free · N» counts only the listed
        assertEquals(4, people.size)  // the diagram still sees every lane
    }

    @Test
    fun theShortNameIsThePrincipalOrTheExecutorIdOrTheSubagentName() {
        AppLanguage.choose("en")
        try {
            assertEquals("Principal", liveName(LiveParticipant(id = "principal", role = "principal")))
            assertEquals("codex-1", liveName(LiveParticipant(id = "codex-1")))
            assertEquals("Explore code", liveName(LiveParticipant(id = "toolu_1", name = "Explore code")))
        } finally {
            AppLanguage.choose("es")
        }
    }

    @Test
    fun longListsKeepTheirFiveNewest() {
        val list = (1..7).toList()
        assertEquals(listOf(3, 4, 5, 6, 7), liveRecent(list, all = false))
        assertEquals(listOf(1, 2, 3, 4, 5), liveRecent(list, all = false, newestFirst = true))
        assertEquals(list, liveRecent(list, all = true))
        assertEquals(listOf(1, 2), liveRecent(listOf(1, 2), all = false))
    }
}
