package dev.sergiomoral.loro.voice

import dev.sergiomoral.loro.ui.i18n.tr


/** An order said out loud that the app carries out itself, without spending an agent turn. */
sealed class VoiceCommand {
    data class OpenDestination(val destination: String) : VoiceCommand()
    data class SwitchProject(val name: String) : VoiceCommand()
    /** «repite», «otra vez»: read the last answer again. */
    data object RepeatLast : VoiceCommand()
    /** «salta», «calla»: stop talking now, keep listening. */
    data object SkipSpeech : VoiceCommand()
    /** «qué me espera»: say what is pending of the user. */
    data object WhatIsWaiting : VoiceCommand()
}

private val FIXED_DESTINATIONS = mapOf(
    "abre la consola" to "terminal",
    "abre la terminal" to "terminal",
    "muestra los cambios" to "git",
    "abre git" to "git",
    "abre los cambios" to "git",
    "abre los archivos" to "files",
    "abre el explorador" to "files",
    "haz commit" to "commit",
    "prepara un commit" to "commit",
    "open the console" to "terminal",
    "open the terminal" to "terminal",
    "show the changes" to "git",
    "open git" to "git",
    "open the files" to "files",
    "open the explorer" to "files",
    "make a commit" to "commit",
)

private val REPEAT_PHRASES = setOf("repite", "repitelo", "repite eso", "otra vez", "repite la respuesta", "vuelve a leer", "repeat", "repeat that", "say that again", "read it again")
private val SKIP_PHRASES = setOf("salta", "calla", "para de hablar", "cállate", "silencio", "skip", "stop talking", "be quiet", "callate")

private val WAITING_PHRASES = setOf(
    "que me espera", "que me esperan", "que tengo pendiente", "que me he perdido",
    "what is waiting for me", "what's waiting for me", "what did i miss"
)

/**
 * Reads a spoken order. Accents and final punctuation do not matter; anything else is left to the agent.
 * Pure on purpose: the same rules are tested without a device (IDEA-02, IDEA-07).
 */
fun parseVoiceCommand(text: String): VoiceCommand? {
    val normalized = java.text.Normalizer.normalize(text.trim().lowercase(), java.text.Normalizer.Form.NFD)
        .replace(Regex("""\p{M}+"""), "")
        .replace(Regex("[¡¿]"), "")
        .trim('.', '!', '?', ' ')
        .replace(Regex("\\s+"), " ")
    FIXED_DESTINATIONS[normalized]?.let { return VoiceCommand.OpenDestination(it) }
    if (normalized in REPEAT_PHRASES) return VoiceCommand.RepeatLast
    if (normalized in SKIP_PHRASES) return VoiceCommand.SkipSpeech
    if (normalized in WAITING_PHRASES) return VoiceCommand.WhatIsWaiting
    Regex("^(?:cambia (?:al|a) proyecto|switch to project) (.+)$").matchEntire(normalized)
        ?.groupValues?.getOrNull(1)?.let { return VoiceCommand.SwitchProject(it) }
    return null
}

/**
 * What a local command result says out loud: one short sentence, not the whole output (IDEA-03, IDEA-12).
 * Null when the command has nothing worth saying.
 */
fun spokenLocalSummary(command: String, changes: Int?, exitCode: Int?): String? = when (command) {
    "/tests", "/lint", "/run" -> {
        val name = command.removePrefix("/")
        when {
            exitCode == null -> null
            exitCode == 0 -> tr("$name: passed.")
            else -> tr("$name: failed, code $exitCode. Check the details on screen.")
        }
    }
    "/estado" -> when (changes) {
        null -> null
        0 -> tr("The project is clean, no changes.")
        else -> tr("There are $changes pending changes.")
    }
    else -> null
}

/** The end of a turn that changed files, said after the answer: which files, in a sentence (IDEA-03). */
fun spokenChangesSummary(files: List<String>): String? {
    val names = files.map { it.substringAfterLast('/') }.distinct()
    return when (names.size) {
        0 -> null
        1 -> tr("I changed one file: ${names[0]}.")
        2, 3 -> tr("I changed ${names.size} files: ${names.dropLast(1).joinToString(", ")} and ${names.last()}.")
        else -> tr("I changed ${names.size} files, including ${names.take(2).joinToString(", ")} and ${names[2]}.")
    }
}
