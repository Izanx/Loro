package dev.sergiomoral.loro.data

import org.junit.Assert.assertEquals
import org.junit.Test

class EngineNamesTest {
    @Test
    fun builtInNamesStayAndConnectorsUseTheServerName() {
        EngineNames.learn(listOf(EngineItem("eco", "Eco"), EngineItem("claude", "Otro nombre")))
        assertEquals("Eco", EngineNames.of("eco"))
        assertEquals("Claude", EngineNames.of("claude"))
        assertEquals("Desconocido", EngineNames.of("desconocido"))
    }
}
