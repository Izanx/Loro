package dev.sergiomoral.loro.ui

import dev.sergiomoral.loro.data.AgentStep
import org.junit.Assert.assertEquals
import org.junit.Assert.assertTrue
import org.junit.Test

/** SUB-1: tools that ran at the same time are grouped; nothing without a start and an end is. */
class StepEntryTest {
    private fun step(index: Int, start: Long, end: Long, kind: String = "tool") =
        AgentStep(index = index, title = "t$index", kind = kind, startedMs = start, endedMs = end)

    private fun shape(entries: List<StepEntry>): List<List<Int>> = entries.map { e ->
        when (e) {
            is StepEntry.Single -> listOf(e.step.index)
            is StepEntry.Parallel -> e.steps.map { it.index }
        }
    }

    @Test
    fun overlappingToolsFormOneGroup() {
        val entries = groupParallelSteps(listOf(step(0, 1000, 5000), step(1, 1100, 3000), step(2, 1200, 6000)))
        assertEquals(listOf(listOf(0, 1, 2)), shape(entries))
        val group = entries.single() as StepEntry.Parallel
        assertEquals(1000L, group.startMs)
        assertEquals(6000L, group.endMs)
    }

    @Test
    fun oneAfterAnotherIsNotParallel() {
        val entries = groupParallelSteps(listOf(step(0, 1000, 2000), step(1, 2000, 3000), step(2, 3500, 4000)))
        assertEquals(listOf(listOf(0), listOf(1), listOf(2)), shape(entries))
        assertTrue(entries.all { it is StepEntry.Single })
    }

    @Test
    fun withoutAnEndTimeItIsNeverGrouped() {
        val entries = groupParallelSteps(listOf(step(0, 1000, 5000), step(1, 1100, 0), step(2, 1200, 6000)))
        assertEquals(listOf(listOf(0), listOf(1), listOf(2)), shape(entries))
        assertEquals(listOf(listOf(0)), shape(groupParallelSteps(listOf(step(0, 0, 0)))))
    }

    @Test
    fun thoughtsAndEventsBreakAGroupAndKeepTheirPlace() {
        val entries = groupParallelSteps(
            listOf(step(0, 1000, 5000), step(1, 1100, 4000), step(2, 1200, 1300, kind = "thought"), step(3, 1250, 4500), step(4, 1260, 4400)),
        )
        assertEquals(listOf(listOf(0, 1), listOf(2), listOf(3, 4)), shape(entries))
    }

    @Test
    fun aSecondWaveStartsItsOwnGroup() {
        val entries = groupParallelSteps(listOf(step(0, 1000, 2000), step(1, 1500, 2500), step(2, 3000, 4000), step(3, 3500, 4500)))
        assertEquals(listOf(listOf(0, 1), listOf(2, 3)), shape(entries))
    }

    @Test
    fun oneLongStepDoesNotChainSequentialToolsIntoOneGroup() {
        // A background command that lasts the whole turn, and tools that ran one after another meanwhile.
        val long = step(0, 1000, 100000)
        val sequential = (1..6).map { step(it, 2000L + it * 1000, 2500L + it * 1000) }
        val entries = groupParallelSteps(listOf(long) + sequential)
        assertTrue(entries.none { it is StepEntry.Parallel && it.steps.size > 2 })
        assertEquals(7, entries.sumOf { if (it is StepEntry.Parallel) it.steps.size else 1 as Int })
    }

    @Test
    fun anEmptyListGivesNothing() {
        assertEquals(emptyList<StepEntry>(), groupParallelSteps(emptyList()))
    }
}
