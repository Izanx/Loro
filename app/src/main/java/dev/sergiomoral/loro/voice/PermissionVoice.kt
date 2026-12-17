package dev.sergiomoral.loro.voice

/** What a spoken answer means for a pending permission request. */
enum class VoiceDecision { Approve, Reject }

// Approving runs a command or edits files, so it needs an explicit word: a stray «sí», «vale» or «ok» (a
// television, someone else in the room, a misheard word) must never authorise anything. Words that people say in
// ordinary talk («adelante» to someone coming in, «allow», «proceed») are not on the list either (ADR-25).
// Rejecting is the safe direction, so it stays generous.
private val APPROVE_WORDS = setOf(
    "aprueba", "aprobar", "aprobado", "apruébalo", "apruebalo", "acepto", "aceptar", "autoriza", "autorizo", "autorizar",
    // English: explicit words only, never a loose "yes" or "ok".
    "approve", "approved", "authorize", "authorise",
)
private val REJECT_WORDS = setOf(
    "no", "rechaza", "rechazar", "rechazado", "denegar", "deniega", "cancela", "cancelar", "para", "deténlo", "detenlo",
    "reject", "rejected", "deny", "cancel", "stop",
)

/** The whole utterance must be one of the words (ignoring case and final punctuation); anything longer is not an answer. */
fun voicePermissionDecision(utterance: String): VoiceDecision? {
    val normalized = utterance.trim().lowercase().trimEnd('.', '!', '?', ',', ' ')
    return when (normalized) {
        in APPROVE_WORDS -> VoiceDecision.Approve
        in REJECT_WORDS -> VoiceDecision.Reject
        else -> null
    }
}

private val OPTION_WORDS = listOf("uno", "dos", "tres", "cuatro", "cinco", "seis")
private val ENGLISH_OPTIONS = listOf("one", "two", "three", "four", "five", "six", "first", "second", "third", "fourth", "fifth", "sixth")
private val ORDINAL_WORDS = listOf("primera", "segunda", "tercera", "cuarta", "quinta", "sexta", "primero", "segundo", "tercero", "cuarto", "quinto", "sexto")

/**
 * Which option a spoken answer picks, for a question with [count] options: «1», «dos», «opción tres», «la primera».
 * Null when the utterance is not clearly one option, so nothing is answered by accident (VOZ-11).
 */
fun voiceOptionIndex(utterance: String, count: Int): Int? {
    val normalized = utterance.trim().lowercase().trimEnd('.', '!', '?', ',', ' ')
        .removePrefix("opción ").removePrefix("opcion ").removePrefix("la ").removePrefix("el ")
        .removePrefix("option ").removePrefix("the ")
    val index = when {
        normalized.toIntOrNull() != null -> normalized.toInt() - 1
        normalized in OPTION_WORDS -> OPTION_WORDS.indexOf(normalized)
        normalized in ORDINAL_WORDS -> ORDINAL_WORDS.indexOf(normalized) % 6
        normalized in ENGLISH_OPTIONS -> ENGLISH_OPTIONS.indexOf(normalized) % 6
        else -> -1
    }
    return index.takeIf { it in 0 until count }
}
