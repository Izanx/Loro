package dev.sergiomoral.loro.ui

private const val COMPARED_CHARS = 80

private fun normalized(text: String): String = text.filterNot { it.isWhitespace() }.take(COMPARED_CHARS)

/** Whether a message already on screen is the prompt of the turn that is running. */
fun isSamePrompt(shown: String, runningPrompt: String): Boolean {
    val a = normalized(shown)
    val b = normalized(runningPrompt)
    return a.isNotEmpty() && b.isNotEmpty() && (a.startsWith(b) || b.startsWith(a))
}

/**
 * How many history messages to keep before adding the turn that is still running. The transcript may
 * already hold its prompt and part of the answer: the prompt stays (it carries the attached images),
 * the partial answer goes, because the live one replaces it.
 *
 * [userTexts] holds the text of each user message and null for the others, in order.
 */
fun messagesBeforeRunningTurn(userTexts: List<String?>, runningPrompt: String): Int {
    val last = userTexts.indexOfLast { it != null }
    if (last < 0 || !isSamePrompt(userTexts[last].orEmpty(), runningPrompt)) return userTexts.size
    return last + 1
}
