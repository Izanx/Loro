"""Public entry point for engine helpers used by routes and adapters."""

from .agy_conversations import (
    get_cli_conversation_workdir,
    get_desktop_conversation_meta,
    list_desktop_conversations,
    list_recent_conversations,
)
from .agy_session_changes import (
    get_session_changes,
    revert_session_file_changes,
)
from .agy_transcripts import (
    agy_question_items,
    read_conversation_messages,
    search_conversations_content,
)
from .engine_messages import (
    TITLE_MAX_CHARS,
    WRAPPER_STARTS,
    extract_send_files,
    generate_smart_title,
    strip_proposal_blocks,
    strip_title_blocks,
    with_user_attachments,
)
from .engine_messages import _clean_user_transcript_content as _clean_user_transcript_content
from .engine_messages import _extract_user_attachments as _extract_user_attachments
from .engine_processes import (
    agy_env,
    get_docker_containers,
    kill_session_leftovers,
    marked_environment,
    process_group_kwargs,
    read_run_lines,
    snapshot_descendants,
    subprocess_kwargs,
    terminate_process_tree,
)
from .engine_projects import discover_projects

__all__ = [
    "TITLE_MAX_CHARS",
    "WRAPPER_STARTS",
    "agy_env",
    "agy_question_items",
    "discover_projects",
    "extract_send_files",
    "generate_smart_title",
    "get_cli_conversation_workdir",
    "get_desktop_conversation_meta",
    "get_docker_containers",
    "get_session_changes",
    "kill_session_leftovers",
    "marked_environment",
    "list_desktop_conversations",
    "list_recent_conversations",
    "process_group_kwargs",
    "read_conversation_messages",
    "read_run_lines",
    "revert_session_file_changes",
    "search_conversations_content",
    "strip_proposal_blocks",
    "snapshot_descendants",
    "strip_title_blocks",
    "subprocess_kwargs",
    "terminate_process_tree",
    "with_user_attachments",
]
