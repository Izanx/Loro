package dev.sergiomoral.loro.ui

import dev.sergiomoral.loro.data.ActivityResponse
import dev.sergiomoral.loro.data.OrchestrationLiveView
import dev.sergiomoral.loro.data.OrchestratorProfile
import dev.sergiomoral.loro.data.QuotaSpent
import dev.sergiomoral.loro.ui.i18n.AppLanguage
import kotlinx.serialization.json.Json
import org.junit.After
import org.junit.Assert.assertEquals
import org.junit.Assert.assertNull
import org.junit.Assert.assertTrue
import org.junit.Test

/** 71: the cost of an orchestration as the server sends it, and its wording in both languages. */
class OrchestrationCostTest {
    private val json = Json { ignoreUnknownKeys = true; isLenient = true }

    @After
    fun backToSpanish() = AppLanguage.choose("es")

    /** The `cost` of `build_live` for server/tests/test_orchestration_cost.py (one task stopped by its cap). */
    private val live = """
        {"orchestration_id": "o1", "state": "idle",
         "tasks": [{"id": "d1", "executor_id": "claude-1", "state": "done",
                    "cost": {"tokens": 55, "input_tokens": 50, "output_tokens": 5, "stopped_by_budget": false,
                             "quota": [{"engine": "claude", "group": "Claude", "window": "5h", "percent": 9}]}},
                   {"id": "d2", "executor_id": "codex-1", "state": "failed",
                    "cost": {"tokens": 0, "input_tokens": 0, "output_tokens": 0, "quota": [], "stopped_by_budget": true}},
                   {"id": "d3", "executor_id": "codex-1", "state": "running", "cost": null}],
         "cost": {"tokens": 205, "input_tokens": 187, "output_tokens": 18, "other_tokens": 7,
                  "principal": {"tokens": 110, "input_tokens": 100, "output_tokens": 10, "quota": []},
                  "executors": [{"id": "claude-1", "engine": "claude", "tasks": 1, "tokens": 55, "input_tokens": 50,
                                 "output_tokens": 5, "quota": []}],
                  "quota": [{"engine": "claude", "group": "Claude", "window": "5h", "percent": 10}],
                  "approximate": true,
                  "budget": {"task_cap_percent": 8, "orchestration_cap_percent": 5,
                             "reached": [{"engine": "claude", "group": "Claude", "window": "5h", "percent": 10}]}}}
    """.trimIndent()

    @Test
    fun theLiveCostDecodes() {
        val view = json.decodeFromString(OrchestrationLiveView.serializer(), live)
        val cost = view.cost!!
        assertEquals(205L, cost.tokens)
        assertEquals(110L, cost.principal.tokens)
        assertEquals(7L, cost.otherTokens)
        assertEquals("claude-1", cost.executors.single().id)
        assertEquals(10, cost.quota.single().percent)
        assertEquals(5, cost.budget.orchestrationCapPercent)
        assertEquals("claude", cost.budget.reached.single().engine)
        assertEquals(9, view.tasks[0].cost?.quota?.single()?.percent)
        assertTrue(view.tasks[1].cost!!.stoppedByBudget)
        assertNull(view.tasks[2].cost)
    }

    @Test
    fun anActivityRowCarriesItsOrchestrationCost() {
        val page = json.decodeFromString(ActivityResponse.serializer(), """
            {"items": [{"id": "r1", "kind": "turn", "cost": {"tokens": 1200, "principal_tokens": 200,
              "executors": [{"id": "codex-1", "engine": "codex", "tokens": 1000}],
              "quota": [{"engine": "claude", "group": "Claude", "window": "5h", "percent": 7}], "approximate": true}},
              {"id": "r2", "kind": "turn", "cost": null}], "next": null}
        """.trimIndent())
        val cost = page.items[0].cost!!
        AppLanguage.choose("en")
        assertEquals("1.2k tokens · Principal: 200 tokens · codex-1: 1.0k tokens · ≈7% of Claude Code quota (Claude · 5h)",
            liveCostLine(cost) { if (it == "claude") "Claude Code" else it })
        AppLanguage.choose("es")
        assertEquals("1.2k tokens · Principal: 200 tokens · codex-1: 1.0k tokens · ≈7% de la cuota de Claude Code (Claude · 5h)",
            liveCostLine(cost) { if (it == "claude") "Claude Code" else it })
        assertNull(page.items[1].cost)
    }

    @Test
    fun wordingInBothLanguages() {
        AppLanguage.choose("es")
        assertEquals("≈3% de la cuota de Codex", liveQuotaWords(QuotaSpent("codex", null, "", 3), "Codex"))
        assertEquals("1.2k tokens (entrada 1.0k · salida 200)", liveTokenWords(1_200, 1_000, 200))
        assertEquals("50 tokens", liveTokenWords(50, 0, 0))
        AppLanguage.choose("en")
        assertEquals("1.2k tokens (in 1.0k · out 200)", liveTokenWords(1_200, 1_000, 200))
    }

    @Test
    fun theProfileKeepsItsCapsAndDefaultsToOff() {
        val byDefault = json.decodeFromString(OrchestratorProfile.serializer(), """{"principal": {"engine": "claude"}}""")
        assertEquals(0, byDefault.maxTaskQuotaPercent)
        assertEquals(0, byDefault.maxOrchestrationQuotaPercent)
        val on = json.decodeFromString(OrchestratorProfile.serializer(),
            """{"principal": {"engine": "claude"}, "max_task_quota_percent": 15, "max_orchestration_quota_percent": 40}""")
        assertEquals(15, on.maxTaskQuotaPercent)
        assertTrue(json.encodeToString(OrchestratorProfile.serializer(), on).contains("\"max_orchestration_quota_percent\":40"))
    }
}
