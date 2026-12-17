package dev.sergiomoral.loro.ui

import dev.sergiomoral.loro.data.OrchestratorExecutor
import dev.sergiomoral.loro.data.OrchestratorParticipant
import dev.sergiomoral.loro.data.OrchestratorProfile
import dev.sergiomoral.loro.data.OrchestratorSimpleSettings
import dev.sergiomoral.loro.data.OrchestratorTemplate

/**
 * CAP-29: the simple orchestrator settings work on one editable [OrchestratorProfile]. The first executor is the
 * default one; a role fills the starting skills from the server's table; one «keep quota for me» level replaces
 * the reserve numbers; and the backup engines may be automatic.
 */
internal object OrchestratorSimpleSetup {
    /** The profile as the screen edits it: the default executor first and the CAP-29 fields filled in. */
    fun initialDraft(existing: OrchestratorProfile?, available: List<String>): OrchestratorProfile {
        val profile = existing ?: OrchestratorProfile(principal = OrchestratorParticipant(available.firstOrNull().orEmpty()))
        val team = profile.executors.ifEmpty {
            profile.executor?.let { listOf(OrchestratorExecutor(id = "${it.engine}-1", engine = it.engine, model = it.model,
                effort = it.effort, mode = it.mode, default = true)) }.orEmpty()
        }
        val untouched = profile.minExecutorRemainingPercent == 0 && profile.minPrincipalRemainingPercent == 0 &&
            team.none { it.minRemainingPercent != null }
        return profile.copy(
            principal = if (profile.principal.engine.isBlank()) profile.principal.copy(engine = available.firstOrNull().orEmpty()) else profile.principal,
            executors = defaultFirst(team),
            name = profile.name.ifBlank { "Default" },
            quotaReserve = profile.quotaReserve.ifBlank { if (untouched) "none" else "" },
            fallbackAuto = profile.fallbackAuto ?: profile.fallbackEngines.isEmpty(),
        )
    }

    /** The default executor goes first and is the only one marked as default. */
    fun defaultFirst(team: List<OrchestratorExecutor>): List<OrchestratorExecutor> {
        val first = team.indexOfFirst { it.default }.coerceAtLeast(0)
        val ordered = if (first == 0) team else listOf(team[first]) + team.filterIndexed { i, _ -> i != first }
        return ordered.mapIndexed { i, worker -> worker.copy(default = i == 0) }
    }

    /** A role starts from its fixed skills; the task ratings adjust them later (the server keeps what is sent). */
    fun withRole(worker: OrchestratorExecutor, role: String, simple: OrchestratorSimpleSettings): OrchestratorExecutor =
        if (worker.role == role) worker else worker.copy(role = role, aptitudes = simple.roleAptitudes[role].orEmpty(), cost = simple.roleCosts[role] ?: worker.cost)

    /** A new executor of [engine] for everything, with the next free id. */
    fun newExecutor(team: List<OrchestratorExecutor>, engine: String, simple: OrchestratorSimpleSettings): OrchestratorExecutor {
        val n = generateSequence(1) { it + 1 }.first { candidate -> team.none { it.id == "$engine-$candidate" } }
        return OrchestratorExecutor(id = "$engine-$n", engine = engine, default = team.isEmpty(), role = "all",
            aptitudes = simple.roleAptitudes["all"].orEmpty())
    }

    /** A template replaces what is on screen; the profile keeps its [name]. */
    fun fromTemplate(template: OrchestratorTemplate, simple: OrchestratorSimpleSettings, name: String): OrchestratorProfile {
        val draft = initialDraft(template.profile, listOf(template.profile.principal.engine))
        return draft.copy(name = name, executors = draft.executors.map { worker ->
            if (worker.aptitudes.isEmpty()) worker.copy(aptitudes = simple.roleAptitudes[worker.role].orEmpty()) else worker
        })
    }

    /** What is saved: defaults marked, the old single `executor` field and an explicit `fallback_auto`. */
    fun forSave(draft: OrchestratorProfile, name: String): OrchestratorProfile {
        val team = draft.executors.mapIndexed { i, worker -> worker.copy(default = i == 0) }
        val first = team.firstOrNull()
        return draft.copy(
            name = name, executors = team,
            executor = first?.let { OrchestratorParticipant(it.engine, it.model, it.effort, it.mode) },
            fallbackAuto = draft.fallbackAuto ?: draft.fallbackEngines.isEmpty(),
        )
    }

    /** The «Not checked» choice of a capability, worded as Loro deduces it for the executor's mode. */
    fun deducedLabel(simple: OrchestratorSimpleSettings, mode: String, capability: String): String =
        if (simple.deducedCapabilities[if (mode == "plan") "plan" else "auto"]?.get(capability) == "no") "No (read only)"
        else "Not known"
}
