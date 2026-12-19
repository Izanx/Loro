"""The one list of what each agent tool is called on screen (web and Android) and by voice.

Names come from the four engines, some already normalised by their adapter (`run_command`, `view_file`…).
A tool that is not listed is shown with its own name, never hidden.
"""

from __future__ import annotations

from typing import Any

from .i18n import tr
from .mcp_config import TOOL_TITLES, TOOL_TITLES_EN

_GROUPS: tuple[tuple[str, str, tuple[str, ...]], ...] = (
    ("Running", "terminal", ("run_command", "exec", "bash", "shell", "PowerShell")),
    ("Reading", "description", ("view_file", "read_file", "read")),
    ("Editing", "edit", ("edit_file", "replace_file_content", "multi_replace_file_content", "apply_patch")),
    ("Writing", "note_add", ("write_file", "write_to_file", "write")),
    ("Searching the code", "search", ("grep_search", "grep", "codebase_search")),
    ("Finding files", "folder_open", ("find_files", "find_by_name", "glob")),
    ("Listing folder", "folder", ("list_dir", "list")),
    ("Searching the web", "travel_explore", ("search_web", "websearch", "web_search")),
    ("Reading a page", "public", ("read_url", "read_url_content", "webfetch")),
    ("Launching a subagent", "hub", ("invoke_subagent", "Task", "Agent", "task", "spawn_agent")),
    ("Defining a subagent", "hub", ("define_subagent",)),
    ("Managing subagents", "hub", ("manage_subagents", "wait_agent", "close_agent")),
    ("Waiting for the subagents in the background", "hourglass_top", ("wait_background_subagents",)),
    ("Message to another agent", "mail", ("send_message", "SendMessage", "send_input")),
    ("Updating the plan", "checklist",
     ("update_checklist", "update_steps", "update_plan", "todowrite", "TodoWrite", "TaskCreate", "TaskUpdate", "TaskList", "TaskGet")),
    ("Changing focus", "center_focus_strong", ("update_focus",)),
    ("Managing a task", "tune", ("manage_task", "TaskStop", "TaskOutput", "BashOutput", "KillShell", "wait", "write_stdin")),
    ("Watching a task", "visibility", ("Monitor",)),
    ("Scheduling a task", "schedule", ("schedule", "ScheduleWakeup", "CronCreate", "CronList", "CronDelete")),
    ("Asking", "help", ("ask_question", "question", "AskUserQuestion")),
    ("Changing plan mode", "flag", ("exit_plan_mode", "ExitPlanMode", "EnterPlanMode")),
    ("Generating an image", "image", ("generate_image",)),
    ("Running JavaScript", "javascript", ("js",)),
    ("Searching extensions", "storefront", ("search_marketplace",)),
    ("Searching tools", "extension", ("ToolSearch", "tool_search_call")),
    ("Using a skill", "school", ("Skill", "skill")),
    ("External tool", "extension", ("call_mcp_tool",)),
    ("Invalid tool", "error", ("invalid",)),
    ("Thinking", "psychology", ("thinking", "reasoning", "thought")),
    ("Preparing context", "memory", ("system_message", "ephemeral_message")),
    ("Writing the answer", "auto_awesome", ("agent_response",)),
    ("Working in a separate copy", "call_split", ("separate_copy",)),
    ("Read only: the project is busy", "visibility", ("read_only_turn",)),
)
_SPANISH = {
    "Running": "Ejecutando",
    "Reading": "Leyendo",
    "Editing": "Editando",
    "Writing": "Escribiendo",
    "Searching the code": "Buscando en el código",
    "Finding files": "Buscando archivos",
    "Listing folder": "Listando carpeta",
    "Searching the web": "Buscando en la web",
    "Reading a page": "Leyendo una página",
    "Launching a subagent": "Lanzando un subagente",
    "Defining a subagent": "Definiendo un subagente",
    "Managing subagents": "Gestionando subagentes",
    "Waiting for the subagents in the background": "Esperando a los subagentes en segundo plano",
    "Message to another agent": "Mensaje a otro agente",
    "Updating the plan": "Actualizando el plan",
    "Changing focus": "Cambiando de foco",
    "Managing a task": "Gestionando una tarea",
    "Watching a task": "Vigilando una tarea",
    "Scheduling a task": "Programando una tarea",
    "Asking": "Preguntando",
    "Changing plan mode": "Cambiando el modo plan",
    "Generating an image": "Generando una imagen",
    "Running JavaScript": "Ejecutando JavaScript",
    "Searching extensions": "Buscando extensiones",
    "Searching tools": "Buscando herramientas",
    "Using a skill": "Usando una skill",
    "External tool": "Herramienta externa",
    "Invalid tool": "Herramienta no válida",
    "Thinking": "Razonando",
    "Preparing context": "Preparando el contexto",
    "Working in a separate copy": "Trabajando en una copia aparte",
    "Read only: the project is busy": "Solo lectura: el proyecto está ocupado",
    "Writing the answer": "Redactando la respuesta",
}
_LABELS = {name: (label, icon) for label, icon, names in _GROUPS for name in names}


def describe_tool(name: str) -> tuple[str, str]:
    """(text, Material icon) for a tool name."""
    raw = (name or "").strip()
    if raw in _LABELS:
        label, icon = _LABELS[raw]
        return tr(_SPANISH[label], label), icon
    # Loro's own MCP tools arrive as mcp__loro__loro_git, loro_loro_git or loro_git.
    raw = raw.replace("voxnode", "loro")  # compat: names saved in conversations from before the rename
    short = raw.removeprefix("mcp__loro__").removeprefix("loro_loro_")
    own = short if short in TOOL_TITLES else f"loro_{short.removeprefix('loro_')}"
    if own in TOOL_TITLES and "loro" in raw:
        return f"Loro: {tr(TOOL_TITLES[own], TOOL_TITLES_EN.get(own, TOOL_TITLES[own]))}", "hub"
    if raw.startswith("mcp__"):
        server, _, tool = raw.removeprefix("mcp__").partition("__")
        return f"{server}: {tool.replace('_', ' ')}", "extension"
    return raw.replace("_", " ") or tr("Procesando", "Working"), "bolt"


def with_tool_label(step: dict[str, Any]) -> dict[str, Any]:
    """The step or status event with `label` and `icon` added (a copy; other dicts are returned as they are)."""
    name = step.get("tool_name")
    if not isinstance(name, str) or not name:
        return step
    label, icon = describe_tool(name)
    return {**step, "label": label, "icon": icon}


def label_messages(messages: list[dict[str, Any]]) -> list[dict[str, Any]]:
    return [
        {**m, "steps": [with_tool_label(s) for s in m["steps"]]} if m.get("steps") else m
        for m in messages
    ]
