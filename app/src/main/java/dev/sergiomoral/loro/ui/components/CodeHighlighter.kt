package dev.sergiomoral.loro.ui.components

import androidx.compose.ui.graphics.Color
import androidx.compose.ui.text.AnnotatedString
import androidx.compose.ui.text.SpanStyle
import androidx.compose.ui.text.buildAnnotatedString
import androidx.compose.ui.text.font.FontStyle

/** What a piece of a code block is, for colouring it. */
enum class CodeKind { KEYWORD, STRING, NUMBER, COMMENT, FUNCTION, TYPE, PROPERTY, ADDED, REMOVED }

/** A coloured piece: characters [start, end) of the code. */
data class CodeToken(val start: Int, val end: Int, val kind: CodeKind)

/**
 * Light colouring of the code blocks of the conversation, with the same colours as the web client.
 * It is a simple scanner (comments, strings, numbers, keywords), not a parser: a language it does not know,
 * or a block that is too long, stays plain.
 */
object CodeHighlighter {
    private const val MAX_CHARS = 60_000

    private class Syntax(
        val keywords: Set<String> = emptySet(),
        val lineComments: List<String> = emptyList(),
        val blockComment: Pair<String, String>? = null,
        val quotes: String = "\"'",
        val ignoreCase: Boolean = false,
        val types: Boolean = true,
        val variables: Boolean = false,
    )

    private val cLike = setOf(
        "if", "else", "for", "while", "do", "switch", "case", "default", "break", "continue", "return", "new",
        "class", "struct", "enum", "interface", "extends", "implements", "import", "package", "public", "private",
        "protected", "static", "final", "void", "try", "catch", "finally", "throw", "throws", "this", "super",
        "null", "true", "false", "const", "let", "var", "function", "async", "await", "export", "from", "typeof",
        "instanceof", "in", "of", "yield", "abstract", "override", "fun", "val", "object", "when", "is", "as",
        "data", "sealed", "suspend", "internal", "open", "lateinit", "companion", "init", "typealias", "namespace",
        "using", "readonly", "type", "get", "set", "delete", "void", "int", "long", "float", "double", "boolean",
        "char", "byte", "short", "string", "number", "any", "unit",
    )
    private val python = setOf(
        "def", "class", "if", "elif", "else", "for", "while", "return", "import", "from", "as", "with", "try",
        "except", "finally", "raise", "pass", "break", "continue", "lambda", "yield", "global", "nonlocal", "in",
        "is", "not", "and", "or", "None", "True", "False", "async", "await", "assert", "del", "self",
    )
    private val shell = setOf(
        "if", "then", "else", "elif", "fi", "for", "while", "do", "done", "case", "esac", "function", "in", "return",
        "exit", "export", "local", "set", "unset", "source", "echo", "cd", "sudo", "true", "false", "select", "until",
    )
    private val sql = setOf(
        "select", "from", "where", "insert", "into", "values", "update", "set", "delete", "create", "table", "drop",
        "alter", "add", "index", "join", "left", "right", "inner", "outer", "on", "group", "by", "order", "having",
        "limit", "offset", "as", "and", "or", "not", "null", "is", "in", "like", "between", "distinct", "union",
        "all", "primary", "key", "foreign", "references", "default", "unique", "count", "sum", "avg", "min", "max",
        "case", "when", "then", "else", "end", "true", "false", "with", "view", "begin", "commit", "rollback",
    )
    private val css = setOf("important", "inherit", "initial", "none", "auto", "solid", "var", "calc", "url")
    private val yaml = setOf("true", "false", "null", "yes", "no", "on", "off")
    private val nginx = setOf(
        "on", "off", "always", "default", "last", "break", "redirect", "permanent", "if", "map", "set", "return",
        "rewrite", "include", "location", "server", "upstream", "events", "http", "worker_processes",
    )

    private val keyValueLanguages = setOf("yaml", "yml", "toml", "ini", "properties", "env", "conf")
    private val jsonLike = setOf("json", "jsonc", "yaml", "yml")
    private val tripleQuoted = setOf("python", "py", "kotlin", "kt")
    private val markup = setOf("html", "xml", "svg", "vue")
    private val lua = setOf(
        "and", "break", "do", "else", "elseif", "end", "false", "for", "function", "goto", "if", "in", "local", "nil",
        "not", "or", "repeat", "return", "then", "true", "until", "while",
    )
    private val perl = setOf(
        "my", "our", "local", "sub", "if", "elsif", "else", "unless", "while", "until", "for", "foreach", "return",
        "use", "no", "package", "require", "last", "next", "redo", "print", "die", "eval", "undef", "and", "or", "not",
    )
    private val rLang = setOf(
        "function", "if", "else", "for", "while", "repeat", "break", "next", "return", "TRUE", "FALSE", "NULL", "NA",
        "library", "require", "in",
    )
    private val haskell = setOf(
        "module", "import", "where", "let", "in", "if", "then", "else", "case", "of", "do", "data", "type", "newtype",
        "class", "instance", "deriving", "qualified", "as", "hiding", "infixl", "infixr", "True", "False",
    )
    private val powershell = setOf(
        "function", "param", "if", "elseif", "else", "foreach", "for", "while", "do", "until", "switch", "return",
        "try", "catch", "finally", "throw", "break", "continue", "begin", "process", "end", "filter", "in", "exit",
        "true", "false", "null",
    )
    private val protobuf = setOf(
        "syntax", "package", "import", "option", "message", "enum", "service", "rpc", "returns", "repeated", "optional",
        "required", "oneof", "map", "reserved", "string", "bytes", "bool", "int32", "int64", "uint32", "uint64",
        "float", "double", "true", "false",
    )
    private val cmake = setOf(
        "if", "elseif", "else", "endif", "foreach", "endforeach", "while", "endwhile", "function", "endfunction",
        "macro", "endmacro", "set", "project", "add_executable", "add_library", "target_link_libraries", "include",
        "find_package", "option", "message", "return",
    )
    private val lisp = setOf(
        "define", "lambda", "let", "let*", "letrec", "if", "cond", "case", "else", "begin", "set!", "quote", "and",
        "or", "not", "defun", "defmacro", "defvar", "defparameter", "setq", "progn", "when", "unless", "do", "loop",
        "def", "defn", "fn", "ns", "require", "nil", "t", "true", "false",
    )
    private val ml = setOf(
        "let", "in", "rec", "and", "fun", "function", "match", "with", "if", "then", "else", "type", "module", "open",
        "struct", "end", "sig", "val", "begin", "do", "done", "for", "to", "while", "try", "exception", "of", "mutable",
        "true", "false", "namespace", "member", "new", "use", "yield",
    )
    private val erlang = setOf(
        "module", "export", "import", "fun", "end", "case", "of", "if", "when", "receive", "after", "try", "catch",
        "begin", "let", "and", "or", "not", "andalso", "orelse", "true", "false", "spawn", "record", "behaviour",
    )
    private val pascal = setOf(
        "program", "unit", "uses", "interface", "implementation", "procedure", "function", "begin", "end", "var",
        "const", "type", "record", "class", "if", "then", "else", "for", "to", "downto", "do", "while", "repeat",
        "until", "case", "of", "and", "or", "not", "nil", "true", "false", "try", "except", "finally", "dim", "sub",
        "as", "integer", "string", "boolean", "module", "next", "loop", "select", "end",
    )
    private val hdl = setOf(
        "module", "endmodule", "input", "output", "inout", "wire", "reg", "assign", "always", "begin", "end", "if",
        "else", "case", "endcase", "for", "parameter", "localparam", "posedge", "negedge", "entity", "architecture",
        "is", "of", "port", "signal", "process", "library", "use", "std_logic", "in", "out", "then", "when", "others",
    )
    private val fortran = setOf(
        "program", "end", "subroutine", "function", "module", "use", "implicit", "none", "integer", "real", "double",
        "precision", "character", "logical", "if", "then", "else", "elseif", "do", "while", "call", "return",
        "contains", "allocate", "deallocate", "print", "write", "read", "stop",
    )
    private val ruby = setOf(
        "def", "end", "class", "module", "if", "elsif", "else", "unless", "case", "when", "while", "until", "for",
        "do", "begin", "rescue", "ensure", "return", "yield", "require", "include", "extend", "attr_accessor", "self",
        "nil", "true", "false", "and", "or", "not", "then", "in", "super", "lambda", "proc",
    )
    private val graphql = setOf(
        "query", "mutation", "subscription", "fragment", "on", "type", "interface", "union", "enum", "input", "scalar",
        "schema", "extend", "implements", "directive", "true", "false", "null",
    )
    private val hcl = setOf(
        "resource", "data", "variable", "output", "locals", "module", "provider", "terraform", "for", "in", "if",
        "true", "false", "null", "dynamic", "count", "for_each",
    )
    private val makefile = setOf(
        "ifeq", "ifneq", "ifdef", "ifndef", "else", "endif", "include", "define", "endef", "export", "override",
        "vpath", ".PHONY", "all", "clean",
    )
    private val zig = setOf(
        "fn", "const", "var", "pub", "struct", "enum", "union", "if", "else", "while", "for", "switch", "return",
        "try", "catch", "defer", "errdefer", "comptime", "test", "and", "or", "null", "undefined", "true", "false",
        "defer", "inline", "extern", "usingnamespace", "error", "async", "await", "break", "continue", "orelse",
    )
    private val elixir = setOf(
        "def", "defp", "defmodule", "defstruct", "defmacro", "defprotocol", "defimpl", "do", "end", "fn", "if",
        "else", "unless", "case", "cond", "with", "for", "when", "in", "import", "alias", "use", "require", "nil",
        "true", "false", "and", "or", "not", "raise", "try", "rescue", "catch", "after", "receive", "quote",
    )

    private val dashed = setOf(
        "nginx", "css", "scss", "yaml", "yml", "toml", "ini", "env", "properties", "conf", "sh", "bash", "zsh",
        "shell", "console", "dockerfile", "powershell", "ps1", "pwsh", "clojure", "clj", "scheme", "lisp", "elisp",
        "graphql", "gql", "hcl", "terraform", "tf", "makefile", "make", "http", "gherkin", "sass", "less", "stylus", "styl",
    )

    private val syntaxes: Map<String, Syntax> by lazy {
        val c = Syntax(cLike, listOf("//"), "/*" to "*/", "\"'`")
        val hash = Syntax(shell, listOf("#"), null, "\"'`", variables = true)
        val xml = Syntax(emptySet(), emptyList(), "<!--" to "-->", "\"'", types = false)
        mapOf(
            "js" to c, "javascript" to c, "jsx" to c, "ts" to c, "typescript" to c, "tsx" to c,
            "java" to c, "kotlin" to c, "kt" to c, "kts" to c, "go" to c, "rust" to c, "rs" to c, "c" to c,
            "cpp" to c, "c++" to c, "cs" to c, "csharp" to c, "swift" to c, "scala" to c, "dart" to c,
            "php" to c, "groovy" to c, "gradle" to c,
            "python" to Syntax(python, listOf("#"), null, "\"'"), "py" to Syntax(python, listOf("#"), null, "\"'"),
            "sh" to hash, "bash" to hash, "zsh" to hash, "shell" to hash, "console" to hash,
            "sql" to Syntax(sql, listOf("--"), "/*" to "*/", "\"'", ignoreCase = true, types = false),
            "json" to Syntax(setOf("true", "false", "null"), emptyList(), null, "\"", types = false),
            "jsonc" to Syntax(setOf("true", "false", "null"), listOf("//"), "/*" to "*/", "\"", types = false),
            "yaml" to Syntax(yaml, listOf("#"), null, "\"'", types = false),
            "yml" to Syntax(yaml, listOf("#"), null, "\"'", types = false),
            "toml" to Syntax(yaml, listOf("#"), null, "\"'", types = false),
            "ini" to Syntax(emptySet(), listOf("#", ";"), null, "\"'", types = false),
            "properties" to Syntax(emptySet(), listOf("#"), null, "\"'", types = false),
            "env" to Syntax(emptySet(), listOf("#"), null, "\"'", types = false),
            "conf" to Syntax(emptySet(), listOf("#"), null, "\"'", types = false),
            "nginx" to Syntax(nginx, listOf("#"), null, "\"'", types = false, variables = true),
            "css" to Syntax(css, emptyList(), "/*" to "*/", "\"'", types = false),
            "scss" to Syntax(css, listOf("//"), "/*" to "*/", "\"'", types = false),
            "html" to xml, "xml" to xml, "svg" to xml, "vue" to xml,
            "lua" to Syntax(lua, listOf("--"), "--[[" to "]]", "\"'", types = false),
            "perl" to Syntax(perl, listOf("#"), null, "\"'", types = false, variables = true), "pl" to Syntax(perl, listOf("#"), null, "\"'", types = false, variables = true),
            "r" to Syntax(rLang, listOf("#"), null, "\"'", types = false),
            "haskell" to Syntax(haskell, listOf("--"), "{-" to "-}", "\"'"), "hs" to Syntax(haskell, listOf("--"), "{-" to "-}", "\"'"),
            "powershell" to Syntax(powershell, listOf("#"), "<#" to "#>", "\"'", ignoreCase = true, types = false, variables = true),
            "ps1" to Syntax(powershell, listOf("#"), "<#" to "#>", "\"'", ignoreCase = true, types = false, variables = true),
            "pwsh" to Syntax(powershell, listOf("#"), "<#" to "#>", "\"'", ignoreCase = true, types = false, variables = true),
            "protobuf" to Syntax(protobuf, listOf("//"), "/*" to "*/", "\"'"), "proto" to Syntax(protobuf, listOf("//"), "/*" to "*/", "\"'"),
            "cmake" to Syntax(cmake, listOf("#"), null, "\"'", ignoreCase = true, types = false, variables = true),
            "clojure" to Syntax(lisp, listOf(";"), null, "\"", types = false), "clj" to Syntax(lisp, listOf(";"), null, "\"", types = false),
            "scheme" to Syntax(lisp, listOf(";"), "#|" to "|#", "\"", types = false), "lisp" to Syntax(lisp, listOf(";"), "#|" to "|#", "\"", types = false),
            "elisp" to Syntax(lisp, listOf(";"), null, "\"", types = false),
            "ocaml" to Syntax(ml, emptyList(), "(*" to "*)", "\""), "ml" to Syntax(ml, emptyList(), "(*" to "*)", "\""),
            "fsharp" to Syntax(ml, listOf("//"), "(*" to "*)", "\""), "fs" to Syntax(ml, listOf("//"), "(*" to "*)", "\""),
            "erlang" to Syntax(erlang, listOf("%"), null, "\"'", types = false), "erl" to Syntax(erlang, listOf("%"), null, "\"'", types = false),
            "elixir" to Syntax(elixir, listOf("#"), null, "\"'", types = false), "ex" to Syntax(elixir, listOf("#"), null, "\"'", types = false),
            "exs" to Syntax(elixir, listOf("#"), null, "\"'", types = false),
            "elm" to Syntax(haskell, listOf("--"), "{-" to "-}", "\""),
            "julia" to Syntax(cLike + python, listOf("#"), "#=" to "=#", "\"'"), "jl" to Syntax(cLike + python, listOf("#"), "#=" to "=#", "\"'"),
            "pascal" to Syntax(pascal, listOf("//"), "{" to "}", "'", ignoreCase = true), "pas" to Syntax(pascal, listOf("//"), "{" to "}", "'", ignoreCase = true),
            "vb" to Syntax(pascal, listOf("'"), null, "\"", ignoreCase = true), "vbnet" to Syntax(pascal, listOf("'"), null, "\"", ignoreCase = true),
            "verilog" to Syntax(hdl, listOf("//"), "/*" to "*/", "\"", types = false), "v" to Syntax(hdl, listOf("//"), "/*" to "*/", "\"", types = false),
            "sv" to Syntax(hdl, listOf("//"), "/*" to "*/", "\"", types = false),
            "vhdl" to Syntax(hdl, listOf("--"), null, "\"", ignoreCase = true, types = false),
            "fortran" to Syntax(fortran, listOf("!"), null, "\"'", ignoreCase = true, types = false),
            "ruby" to Syntax(ruby, listOf("#"), null, "\"'"), "rb" to Syntax(ruby, listOf("#"), null, "\"'"),
            "tcl" to Syntax(shell, listOf("#"), null, "\"", types = false, variables = true),
            "coffee" to Syntax(cLike, listOf("#"), "###" to "###", "\"'", types = false), "coffeescript" to Syntax(cLike, listOf("#"), "###" to "###", "\"'", types = false),
            "crystal" to Syntax(ruby, listOf("#"), null, "\"'"), "cr" to Syntax(ruby, listOf("#"), null, "\"'"),
            "d" to Syntax(cLike, listOf("//"), "/*" to "*/", "\"'`"), "zig" to Syntax(zig, listOf("//"), null, "\"'"),
            "objectivec" to Syntax(cLike, listOf("//"), "/*" to "*/", "\"'"), "objc" to Syntax(cLike, listOf("//"), "/*" to "*/", "\"'"),
            "glsl" to Syntax(cLike, listOf("//"), "/*" to "*/", "\"'"), "hlsl" to Syntax(cLike, listOf("//"), "/*" to "*/", "\"'"),
            "sass" to Syntax(css, listOf("//"), "/*" to "*/", "\"'", types = false), "less" to Syntax(css, listOf("//"), "/*" to "*/", "\"'", types = false),
            "stylus" to Syntax(css, listOf("//"), "/*" to "*/", "\"'", types = false), "styl" to Syntax(css, listOf("//"), "/*" to "*/", "\"'", types = false),
            "graphql" to Syntax(graphql, listOf("#"), null, "\"", types = false), "gql" to Syntax(graphql, listOf("#"), null, "\"", types = false),
            "hcl" to Syntax(hcl, listOf("#", "//"), "/*" to "*/", "\"", types = false),
            "terraform" to Syntax(hcl, listOf("#", "//"), "/*" to "*/", "\"", types = false), "tf" to Syntax(hcl, listOf("#", "//"), "/*" to "*/", "\"", types = false),
            "makefile" to Syntax(makefile, listOf("#"), null, "\"'", types = false, variables = true), "make" to Syntax(makefile, listOf("#"), null, "\"'", types = false, variables = true),
            "jinja" to Syntax(python, listOf("#"), "{#" to "#}", "\"'"), "jinja2" to Syntax(python, listOf("#"), "{#" to "#}", "\"'"),
            "j2" to Syntax(python, listOf("#"), "{#" to "#}", "\"'"),
            "http" to Syntax(setOf("GET", "POST", "PUT", "PATCH", "DELETE", "HEAD", "OPTIONS", "HTTP"), emptyList(), null, "\"", types = false),
            "asm" to Syntax(emptySet(), listOf(";", "#", "//"), "/*" to "*/", "\"'", ignoreCase = true, types = false),
            "gas" to Syntax(emptySet(), listOf(";", "#", "//"), "/*" to "*/", "\"'", ignoreCase = true, types = false),
            "tex" to Syntax(emptySet(), listOf("%"), null, "", types = false), "latex" to Syntax(emptySet(), listOf("%"), null, "", types = false),
            "gherkin" to Syntax(setOf("Feature", "Scenario", "Given", "When", "Then", "And", "But", "Background", "Examples"), listOf("#"), null, "\"'", types = false),
            "cobol" to Syntax(emptySet(), listOf("*>"), null, "\"'", ignoreCase = true, types = false),
            "dockerfile" to Syntax(
                setOf("from", "run", "cmd", "copy", "add", "env", "expose", "workdir", "entrypoint", "arg", "user", "volume", "label"),
                listOf("#"), null, "\"'", ignoreCase = true, types = false,
            ),
        )
    }

    /** The coloured pieces of [code]; empty when the language is unknown or the code too long. */
    fun tokens(code: String, language: String): List<CodeToken> {
        val name = language.trim().lowercase()
        if (code.length > MAX_CHARS) return emptyList()
        if (name == "diff" || name == "patch") return diffTokens(code)
        val syntax = syntaxes[name] ?: return emptyList()
        return if (name in markup) markupTokens(code, syntax) else scan(code, syntax, name)
    }

    private fun diffTokens(code: String): List<CodeToken> {
        val out = mutableListOf<CodeToken>()
        var start = 0
        for (line in code.split('\n')) {
            val end = start + line.length
            val kind = when {
                line.startsWith("+++") || line.startsWith("---") -> CodeKind.TYPE
                line.startsWith("@@") -> CodeKind.FUNCTION
                line.startsWith("+") -> CodeKind.ADDED
                line.startsWith("-") -> CodeKind.REMOVED
                else -> null
            }
            if (kind != null && end > start) out += CodeToken(start, end, kind)
            start = end + 1
        }
        return out
    }

    private fun markupTokens(code: String, syntax: Syntax): List<CodeToken> {
        val out = mutableListOf<CodeToken>()
        var i = 0
        while (i < code.length) {
            i = when {
                code.startsWith("<!--", i) -> commentToken(code, i, out)
                startsTag(code, i) -> tagTokens(code, i, syntax, out)
                else -> i + 1
            }
        }
        return out
    }

    private fun commentToken(code: String, from: Int, out: MutableList<CodeToken>): Int {
        val end = code.indexOf("-->", from + 4).let { if (it < 0) code.length else it + 3 }
        out += CodeToken(from, end, CodeKind.COMMENT)
        return end
    }

    private fun startsTag(code: String, i: Int): Boolean {
        val next = code.getOrNull(i + 1) ?: return false
        return code[i] == '<' && (next.isLetter() || next == '/' || next == '!')
    }

    private fun isMarkupName(ch: Char) = ch.isLetterOrDigit() || ch == '-' || ch == ':' || ch == '_'

    /** Colours one tag (name, attributes and their values) and returns where it ends. */
    private fun tagTokens(code: String, from: Int, syntax: Syntax, out: MutableList<CodeToken>): Int {
        var j = from + 1
        if (code[j] == '/' || code[j] == '!') j++
        val nameStart = j
        while (j < code.length && isMarkupName(code[j])) j++
        if (j > nameStart) out += CodeToken(nameStart, j, CodeKind.KEYWORD)
        while (j < code.length && code[j] != '>') j = attributeToken(code, j, syntax, out)
        return j
    }

    /** One step inside a tag: a quoted value, an attribute name or a character to skip. Returns the next position. */
    private fun attributeToken(code: String, start: Int, syntax: Syntax, out: MutableList<CodeToken>): Int {
        val ch = code[start]
        var j = start
        if (ch in syntax.quotes) {
            j = code.indexOf(ch, start + 1).let { if (it < 0) code.length else it + 1 }
            out += CodeToken(start, j, CodeKind.STRING)
        } else if (ch.isLetter()) {
            while (j < code.length && (isMarkupName(code[j]) || code[j] == '@')) j++
            out += CodeToken(start, j, CodeKind.PROPERTY)
        } else {
            j++
        }
        return j
    }

    private fun scan(code: String, syntax: Syntax, name: String): List<CodeToken> =
        Scanner(code, syntax, name).run()

    /** Walks the code once, left to right, turning each piece into a token. */
    private class Scanner(val code: String, val syntax: Syntax, val name: String) {
        val out = mutableListOf<CodeToken>()
        var i = 0
        var lineStart = true  // only whitespace so far on this line
        val directive = name == "nginx"
        val keyLanguage = name in keyValueLanguages

        fun run(): List<CodeToken> {
            while (i < code.length) step()
            return out
        }

        private fun add(end: Int, kind: CodeKind?) {
            if (kind != null) out += CodeToken(i, end, kind)
            i = end
            lineStart = false
        }

        private fun step() {
            val ch = code[i]
            when {
                ch == '\n' -> { lineStart = true; i++ }
                ch == ' ' || ch == '\t' || ch == '\r' -> i++
                else -> if (!tryToken(ch)) punctuation(ch)
            }
        }

        private fun tryToken(ch: Char): Boolean = comment() || string(ch) || number(ch) || variable(ch) || word(ch)

        private fun comment(): Boolean {
            val marker = syntax.lineComments.firstOrNull { code.startsWith(it, i) }
            if (marker != null) {
                add(code.indexOf('\n', i).let { if (it < 0) code.length else it }, CodeKind.COMMENT)
                return true
            }
            val block = syntax.blockComment ?: return false
            if (!code.startsWith(block.first, i)) return false
            val end = code.indexOf(block.second, i + block.first.length)
            add(if (end < 0) code.length else end + block.second.length, CodeKind.COMMENT)
            return true
        }

        private fun string(ch: Char): Boolean {
            if (ch !in syntax.quotes) return false
            val triple = if (name in tripleQuoted) 3 else 1
            val end = stringEnd(code, i, triple)
            val key = name in jsonLike && nextNonSpace(code, end) == ':'
            add(end, if (key) CodeKind.PROPERTY else CodeKind.STRING)
            return true
        }

        private fun followsWordChar(): Boolean = code.getOrNull(i - 1)?.let { it.isLetterOrDigit() || it == '_' } ?: false

        private fun isNumberChar(c: Char) = c.isLetterOrDigit() || c == '.' || c == '_'

        private fun number(ch: Char): Boolean {
            if (!ch.isDigit() || followsWordChar()) return false
            var j = i + 1
            while (j < code.length && isNumberChar(code[j])) j++
            add(j, CodeKind.NUMBER)
            return true
        }

        private fun variable(ch: Char): Boolean {
            if (ch != '$' || !syntax.variables) return false
            var j = i + 1
            if (code.getOrNull(j) == '{') {
                j = code.indexOf('}', j).let { if (it < 0) code.length else it + 1 }
            } else {
                while (j < code.length && (code[j].isLetterOrDigit() || code[j] == '_')) j++
            }
            add(maxOf(j, i + 1), if (j > i + 1) CodeKind.TYPE else null)
            return true
        }

        private fun isWordChar(c: Char) = c.isLetterOrDigit() || c == '_' || (c == '-' && name in dashed)

        private fun word(ch: Char): Boolean {
            if (!(ch.isLetter() || ch == '_' || ch == '@')) return false
            var j = i + 1
            while (j < code.length && isWordChar(code[j])) j++
            val word = code.substring(i, j)
            val lookup = if (syntax.ignoreCase) word.lowercase() else word
            val kind = when {
                directive && lineStart -> CodeKind.PROPERTY
                lookup in syntax.keywords -> CodeKind.KEYWORD
                keyLanguage && lineStart && nextNonSpace(code, j).let { it == ':' || it == '=' } -> CodeKind.PROPERTY
                nextNonSpace(code, j) == '(' -> CodeKind.FUNCTION
                syntax.types && word.first().isUpperCase() -> CodeKind.TYPE
                else -> null
            }
            add(j, kind)
            return true
        }

        /** After ; { } an nginx directive starts again; a list dash keeps the line start for YAML keys. */
        private fun punctuation(ch: Char) {
            lineStart = (directive && ch in ";{}") || (lineStart && ch == '-')
            i++
        }
    }

    private fun stringEnd(code: String, start: Int, triple: Int): Int {
        val quote = code[start]
        if (triple == 3 && code.startsWith("$quote$quote$quote", start)) {
            val end = code.indexOf("$quote$quote$quote", start + 3)
            return if (end < 0) code.length else end + 3
        }
        var j = start + 1
        while (j < code.length) {
            if (code[j] == '\\') j += 2
            else if (code[j] == quote) return j + 1
            else if (code[j] == '\n' && quote != '`') return j
            else j++
        }
        return code.length
    }

    private fun nextNonSpace(code: String, from: Int): Char? {
        var j = from
        while (j < code.length && (code[j] == ' ' || code[j] == '\t')) j++
        return code.getOrNull(j)
    }

    /** Code blocks are dark in every theme (the colours below are made for it) and so is their plain text. */
    val background = Color(0xFF0A0C10)
    val plainText = Color(0xFFE8EAED)

    internal val palette = mapOf(
        CodeKind.KEYWORD to Color(0xFFC4B5FD), CodeKind.STRING to Color(0xFF86EFAC), CodeKind.NUMBER to Color(0xFFFDBA74),
        CodeKind.COMMENT to Color(0xFF8B93A5), CodeKind.FUNCTION to Color(0xFF93C5FD), CodeKind.TYPE to Color(0xFF67E8F9),
        CodeKind.PROPERTY to Color(0xFFF0ABFC), CodeKind.ADDED to Color(0xFF86EFAC), CodeKind.REMOVED to Color(0xFFFB7185),
    )

    /** [code] with its pieces coloured; plain when there is nothing to colour. */
    fun annotated(code: String, language: String): AnnotatedString {
        val tokens = tokens(code, language)
        if (tokens.isEmpty()) return AnnotatedString(code)
        return buildAnnotatedString {
            append(code)
            for (token in tokens) {
                val style = SpanStyle(
                    color = palette.getValue(token.kind),
                    fontStyle = if (token.kind == CodeKind.COMMENT) FontStyle.Italic else null,
                )
                addStyle(style, token.start, minOf(token.end, code.length))
            }
        }
    }
}
