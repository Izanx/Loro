package dev.sergiomoral.loro.data

/** The server's language is the choice every client shares; this phone calls "auto" "system". */
fun followSharedLanguage(client: ClientPreferences, server: String): ClientPreferences {
    if (server !in setOf("es", "en", "auto") || server == client.serverLanguage) return client
    // The first time there is nothing to follow: this phone keeps what it had.
    if (client.serverLanguage.isBlank()) return client.copy(serverLanguage = server)
    return client.copy(language = if (server == "auto") "system" else server, serverLanguage = server)
}

/** What to tell the server when the language is chosen on this phone. */
fun sharedLanguageOf(choice: String): String = if (choice == "system") "auto" else choice
