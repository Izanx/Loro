package dev.sergiomoral.loro.util

import dev.sergiomoral.loro.data.ActiveRunInfo
import dev.sergiomoral.loro.data.ActiveRunStep
import dev.sergiomoral.loro.data.ModelItem
import dev.sergiomoral.loro.data.RunStepSummary
import dev.sergiomoral.loro.data.RunSummaryInfo
import dev.sergiomoral.loro.data.SessionInfo
import dev.sergiomoral.loro.data.StatusResponse
import org.junit.After
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertTrue
import org.junit.Before
import org.junit.Test
import java.time.ZoneId
import java.time.ZonedDateTime

class LiveNoticeTest {
    @Before
    fun theEngineNamedItsModels() = ModelNames.learn(listOf(
        ModelItem("claude-opus-5-5", "Opus 5.5", alias = "opus"),
        ModelItem("claude-opus-5-5@high", "Opus 5.5 (high)", alias = "opus@high"),
    ))

    @After
    fun forgetTheNames() = ModelNames.forget()

    private val now = ZonedDateTime.of(2026, 12, 20, 12, 0, 0, 0, ZoneId.of("Europe/Madrid"))

    private fun task(key: String, project: String = key, engine: String = "claude", model: String = "opus", step: String = "",
                     waiting: String = "", started: Long = 0L) =
        LiveTask(key = key, conversationId = key, workdir = "/p/$project", project = project, engine = engine, model = model,
            step = step, waiting = waiting, startedMs = started)

    @Test
    fun the_step_says_the_verb_and_only_the_file_or_a_short_command() {
        assertEquals("Leyendo MEMORY.md", LiveNotice.stepPhrase(RunStepSummary(label = "Reading",
            paths = listOf("/Users/someone/.claude/projects/-Users-someone-AndroidStudioProjects-VoxNode/memory/MEMORY.md"))))
        assertEquals("Ejecutando ./gradlew test", LiveNotice.stepPhrase(RunStepSummary(label = "Running", command = "cd /x && ./gradlew test")))
        assertEquals("Leyendo a.kt", LiveNotice.stepPhrase(RunStepSummary(label = "Reading", detail = "C:\\src\\a.kt")))
        val long = LiveNotice.stepPhrase(RunStepSummary(label = "Running", command = "python script.py --flag uno dos tres cuatro cinco seis"))
        assertTrue(long.endsWith("…"))
        assertTrue(long.length < 60)
        assertEquals("", LiveNotice.stepPhrase(null))
    }

    @Test
    fun one_task_is_titled_by_its_project_and_several_by_how_many() {
        assertEquals("VoxNode", LiveNotice.title(listOf(task("VoxNode"))))
        assertEquals("Loro trabajando", LiveNotice.title(listOf(task("a", project = ""))))  // private notices
        assertEquals("3 tareas en marcha", LiveNotice.title(listOf(task("a"), task("b"), task("c"))))
    }

    @Test
    fun what_waits_for_the_owner_goes_first_then_the_oldest_and_at_most_four() {
        val tasks = listOf(task("Web", step = "Ejecutando tests", started = 3), task("VoxNode", step = "Leyendo a.md", started = 1),
            task("Docs", waiting = "permission", started = 5), task("D", started = 6), task("E", started = 7), task("F", started = 8))
        val lines = LiveNotice.lines(tasks)
        assertEquals("Docs · Esperando tu permiso", lines[0])
        assertEquals("VoxNode · Leyendo a.md", lines[1])
        assertEquals("Web · Ejecutando tests", lines[2])
        assertEquals("y 2 más", lines.last())
        assertEquals(5, lines.size)
        assertEquals("Permiso", LiveNotice.chipText(tasks))
        assertEquals("3", LiveNotice.chipText(tasks.take(3).map { it.copy(waiting = "") }))
        assertEquals("Leyendo", LiveNotice.chipText(listOf(task("a", step = "Leyendo a.md"))))
    }

    @Test
    fun an_orchestration_says_how_many_executors_work() {
        val orchestration = task("O", engine = "orchestrator").copy(working = 3, workingEngines = listOf("codex", "claude"))
        assertEquals("O · 3 ejecutores trabajando", LiveNotice.lines(listOf(orchestration, task("B", step = "x"))).first())
        assertEquals(listOf("codex" to "", "claude" to ""), LiveNotice.enginesInUse(listOf(orchestration)))
    }

    @Test
    fun the_quota_of_one_task_with_its_reset_and_of_several_engines_lowest_first() {
        val one = listOf(task("VoxNode"))
        assertEquals("Claude · Opus 5.5 · 62 % de cuota, se renueva a las 18:40",
            LiveNotice.quotaLine(one, mapOf("claude" to QuotaReading(62, "2026-12-20T17:40:00Z")), now))
        assertEquals("Claude · Opus 5.5 · 62 % de cuota, se renueva mañana a las 09:00",
            LiveNotice.quotaLine(one, mapOf("claude" to QuotaReading(62, "2026-12-21T08:00:00Z")), now))
        assertEquals("Claude · Opus 5.5 · Queda poca cuota: 12 %", LiveNotice.quotaLine(one, mapOf("claude" to QuotaReading(12, "")), now))
        assertEquals("Claude · Opus 5.5", LiveNotice.quotaLine(one, emptyMap(), now))  // an engine that does not tell its quota
        val two = listOf(task("A"), task("B", engine = "codex", model = ""))
        assertEquals("Codex 30 % · Claude 62 %",
            LiveNotice.quotaLine(two, mapOf("claude" to QuotaReading(62, ""), "codex" to QuotaReading(30, "")), now))
        assertEquals("Queda poca cuota: Codex 12 % · Claude 62 %",
            LiveNotice.quotaLine(two, mapOf("claude" to QuotaReading(62, ""), "codex" to QuotaReading(12, "")), now))
        assertTrue(LiveNotice.lowQuota(two, mapOf("codex" to QuotaReading(12, ""))))
        assertFalse(LiveNotice.lowQuota(two, mapOf("codex" to QuotaReading(40, ""))))
    }

    @Test
    fun a_model_is_shown_by_its_name_and_the_default_says_nothing() {
        assertEquals("Opus 5.5 (high)", LiveNotice.modelName("claude-opus-5-5@high"))
        assertEquals("Opus 5.5 (high)", LiveNotice.modelName("opus@high"))
        assertEquals("gpt-5.1-codex", LiveNotice.modelName("gpt-5.1-codex"))
        assertEquals("", LiveNotice.modelName("default"))
        assertEquals("", LiveNotice.modelName(""))
        assertEquals("Claude · Opus 5.5 (high) · 62 % de cuota",
            LiveNotice.quotaLine(listOf(task("A", model = "opus@high")), mapOf("claude" to QuotaReading(62, "")), now))
        assertEquals("Claude", LiveNotice.quotaLine(listOf(task("A", model = "default")), emptyMap(), now))
    }

    @Test
    fun the_tasks_of_a_new_server_and_the_one_task_of_an_older_one() {
        val status = StatusResponse(runs = listOf(
            RunSummaryInfo(conversationId = "c1", engine = "claude", workdir = "/copies/x", project = "/Users/a/VoxNode", model = "opus",
                step = RunStepSummary(label = "Reading", paths = listOf("/Users/a/VoxNode/README.md")), startedAt = "2026-12-20T10:00:00Z"),
            RunSummaryInfo(conversationId = "c2", engine = "codex", workdir = "/Users/a/Web", pendingKind = "permission",
                pendingPermissionId = "p9"),
            RunSummaryInfo(conversationId = "c3", engine = "agy", workdir = "/Users/a/Old", running = false),
        ))
        val tasks = liveTasks(status, private = false)
        assertEquals(listOf("VoxNode", "Web"), tasks.map { it.project })  // the project, not the copy; c3 is not working
        assertEquals("Leyendo README.md", tasks[0].step)
        assertEquals("p9", tasks[1].permissionId)
        assertTrue(tasks[0].startedMs > 0)
        assertEquals(listOf("", ""), liveTasks(status, private = true).map { it.project })

        val older = StatusResponse(session = SessionInfo(engine = "claude", workdir = "/Users/a/VoxNode"),
            activeRun = ActiveRunInfo(running = true, conversationId = "c1",
                steps = listOf(ActiveRunStep(label = "Editing", paths = listOf("/Users/a/VoxNode/a.kt")))))
        val one = liveTasks(older, private = false).single()
        assertEquals("VoxNode" to "Editando a.kt", one.project to one.step)
        assertTrue(liveTasks(StatusResponse(), private = false).isEmpty())
    }

    @Test
    fun a_new_conversation_that_gets_its_id_has_not_ended() {
        val unnamed = task("claude@/p/A", project = "A").copy(conversationId = "")
        val named = task("c1", project = "A")
        assertTrue(LiveNotice.ended(mapOf(unnamed.key to unnamed), mapOf(named.key to named)).isEmpty())
        assertEquals(listOf("c1"), LiveNotice.ended(mapOf(named.key to named), emptyMap()).map { it.key })
        val other = task("c2", project = "B")
        assertEquals(1, LiveNotice.ended(mapOf(unnamed.key to unnamed), mapOf(other.key to other)).size)
    }
}
