package dev.sergiomoral.loro.data

import kotlinx.serialization.SerialName
import kotlinx.serialization.Serializable

@Serializable
data class TerminalExecResponse(
    val ok: Boolean = false,
    val returncode: Int = 0,
    val stdout: String = "",
    val stderr: String = "",
    val workdir: String = ""
)

@Serializable
data class NamedTerminal(
    val id: String,
    val name: String,
    val running: Boolean,
    /** A command is in the foreground. */
    val busy: Boolean = false,
    /** Long commands that have ended since it opened. */
    val finished: Int = 0,
)

@Serializable
data class TerminalInputResult(@SerialName("at_prompt") val atPrompt: Boolean = false)

@Serializable
data class TerminalInventory(val supported: Boolean, val sessions: List<NamedTerminal> = emptyList())

@Serializable
data class TerminalOutput(
    val text: String,
    val cursor: Int,
    val running: Boolean,
    val reset: Boolean = false,
    val returncode: Int? = null,
)

@Serializable
data class TerminalProfile(
    val name: String,
    val command: String,
    val confirm: Boolean = false,
    val source: String = "saved"
)

@Serializable
data class TerminalProfiles(val profiles: List<TerminalProfile> = emptyList())
