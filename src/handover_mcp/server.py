"""MCP server exposing shared SQLite Problem / Understanding / Solution handovers."""

from __future__ import annotations

import argparse
from pathlib import Path
from typing import Annotated

from mcp.server.mcpserver import MCPServer
from pydantic import Field

from handover_mcp import __version__
from handover_mcp.db import HandoverRecord, HandoverStore

SERVER_INSTRUCTIONS = """
HandOver MCP stores structured coding context (Problem, Understanding, Solution)
in a shared local SQLite database so you can save context in one AI coding harness
(e.g., Antigravity) and resume coding seamlessly in another (e.g., Codex, Claude Code).

Recommended workflow:
1. When saving context before switching harnesses, call `save_handover` with clear,
   self-contained `problem`, `understanding`, and `solution` sections, plus
   `project_path`, `relevant_files`, `next_steps`, `verification_commands`, and
   `source_harness`.
2. When resuming work in a new harness, call `get_handover` (passing `identifier` or
   `project_path`, and `resumed_by` set to your harness name) or `list_handovers` to
   locate the active task.
3. While implementing or upon completion, call `update_progress` with `harness`,
   `note`, and `status` (`in_progress`, `blocked`, or `done`).
""".strip()


def _format_summary_list(records: list[HandoverRecord]) -> str:
    if not records:
        return "No handovers found."

    lines = [
        "| Slug | Title | Status | Source Harness | Project Path | Updated (UTC) |",
        "| :--- | :--- | :--- | :--- | :--- | :--- |",
    ]
    for rec in records:
        proj = rec.project_path or "-"
        title = rec.title.replace("|", "\\|")
        lines.append(
            f"| `{rec.slug}` | {title} | `{rec.status}` | `{rec.source_harness}` | `{proj}` | {rec.updated_at} |"
        )
    return "\n".join(lines)


def create_server(db_path: str | Path | None = None) -> MCPServer:
    """Create and configure the HandOver MCP server instance."""
    store = HandoverStore(db_path=db_path)

    mcp = MCPServer(
        name="handover-mcp",
        title="HandOver MCP",
        version=__version__,
        description="Shared SQLite context bridge (Problem, Understanding, Solution) across AI coding harnesses.",
        instructions=SERVER_INSTRUCTIONS,
    )

    @mcp.tool(
        name="save_handover",
        title="Save Handover Context",
        description=(
            "Save or update a structured Problem, Understanding, and Solution record in the "
            "shared SQLite database so another coding harness (Codex, Claude Code, Antigravity) "
            "can resume the task immediately."
        ),
    )
    def save_handover(
        problem: Annotated[
            str,
            Field(description="Clear statement of the bug, feature, or task to solve."),
        ],
        understanding: Annotated[
            str,
            Field(
                description="Root cause, codebase findings, architecture notes, constraints, and edge cases."
            ),
        ],
        solution: Annotated[
            str,
            Field(
                description="Concrete implementation plan, chosen design, and key changes to make."
            ),
        ],
        title: Annotated[
            str,
            Field(description="Short human-readable title. Auto-derived from problem if omitted."),
        ] = "",
        slug: Annotated[
            str,
            Field(
                description="Optional stable identifier (e.g. 'fix-oauth-refresh'). Passing an existing slug updates that handover."
            ),
        ] = "",
        project_path: Annotated[
            str,
            Field(description="Absolute path to the workspace/repository root."),
        ] = "",
        relevant_files: Annotated[
            list[str] | None,
            Field(description="Optional list of key file paths or symbol locations."),
        ] = None,
        next_steps: Annotated[
            str,
            Field(description="Exact starting point or remaining tasks for the next harness."),
        ] = "",
        verification_commands: Annotated[
            list[str] | None,
            Field(description="Commands to run after coding to verify the solution."),
        ] = None,
        status: Annotated[
            str,
            Field(description="One of: planned, in_progress, blocked, done, archived."),
        ] = "planned",
        source_harness: Annotated[
            str,
            Field(description="Harness saving this context (e.g. antigravity, codex, claude-code)."),
        ] = "unknown",
        target_harness: Annotated[
            str,
            Field(description="Optional intended next harness (e.g. codex, claude-code, any)."),
        ] = "",
        notes: Annotated[
            str,
            Field(description="Optional extra note appended to the progress log."),
        ] = "",
    ) -> str:
        record = store.save_handover(
            problem=problem,
            understanding=understanding,
            solution=solution,
            title=title or None,
            slug=slug or None,
            project_path=project_path or None,
            relevant_files=relevant_files,
            next_steps=next_steps or None,
            verification_commands=verification_commands,
            status=status,
            source_harness=source_harness,
            target_harness=target_harness or None,
            notes=notes or None,
        )
        return (
            f"Saved handover `{record.slug}` (id: `{record.id}`) to `{store.db_path}`.\n\n"
            + record.to_markdown()
        )

    @mcp.tool(
        name="get_handover",
        title="Get Handover Context",
        description=(
            "Retrieve a saved Problem / Understanding / Solution handover by slug or id, "
            "or get the most recent active handover (optionally filtered by project_path)."
        ),
    )
    def get_handover(
        identifier: Annotated[
            str,
            Field(
                description="Handover slug or id. Leave empty to fetch the latest active handover."
            ),
        ] = "",
        project_path: Annotated[
            str,
            Field(description="Optional workspace/repository path filter when identifier is empty."),
        ] = "",
        include_done: Annotated[
            bool,
            Field(description="Include 'done' or 'archived' handovers when fetching latest."),
        ] = False,
        resumed_by: Annotated[
            str,
            Field(
                description="Optional harness name (e.g. codex, claude-code) to log a 'resumed' event."
            ),
        ] = "",
    ) -> str:
        record = store.get_handover(
            identifier=identifier or None,
            project_path=project_path or None,
            include_done=include_done,
            resumed_by=resumed_by or None,
        )
        if record is None:
            scope = f" for project `{project_path}`" if project_path else ""
            target = f" matching `{identifier}`" if identifier else ""
            return f"No handover found{target}{scope} in `{store.db_path}`."
        return record.to_markdown()

    @mcp.tool(
        name="list_handovers",
        title="List Handovers",
        description="List saved handovers ordered by most recently updated.",
    )
    def list_handovers(
        project_path: Annotated[
            str,
            Field(description="Optional workspace/repository path filter."),
        ] = "",
        status: Annotated[
            str,
            Field(description="Optional status filter: planned, in_progress, blocked, done, archived."),
        ] = "",
        limit: Annotated[
            int,
            Field(description="Maximum number of handovers to return (1-100)."),
        ] = 20,
    ) -> str:
        records = store.list_handovers(
            project_path=project_path or None,
            status=status or None,
            limit=limit,
        )
        return _format_summary_list(records)

    @mcp.tool(
        name="search_handovers",
        title="Search Handovers",
        description="Full-text search across saved Problem, Understanding, Solution, and notes.",
    )
    def search_handovers(
        query: Annotated[
            str,
            Field(description="Search keywords or phrase."),
        ],
        project_path: Annotated[
            str,
            Field(description="Optional workspace/repository path filter."),
        ] = "",
        limit: Annotated[
            int,
            Field(description="Maximum number of matches to return (1-50)."),
        ] = 10,
    ) -> str:
        records = store.search_handovers(
            query=query,
            project_path=project_path or None,
            limit=limit,
        )
        return _format_summary_list(records)

    @mcp.tool(
        name="update_progress",
        title="Update Handover Progress",
        description=(
            "Append an implementation note from the current harness and optionally update "
            "the handover's status, solution, or next_steps."
        ),
    )
    def update_progress(
        identifier: Annotated[
            str,
            Field(description="Handover slug or id to update."),
        ],
        harness: Annotated[
            str,
            Field(description="Current harness name (e.g. codex, claude-code, antigravity)."),
        ] = "unknown",
        note: Annotated[
            str,
            Field(description="Progress update, findings, or summary of code changes made."),
        ] = "",
        status: Annotated[
            str,
            Field(description="Optional new status: planned, in_progress, blocked, done, archived."),
        ] = "",
        solution: Annotated[
            str,
            Field(description="Optional updated solution text if the design changed."),
        ] = "",
        next_steps: Annotated[
            str,
            Field(description="Optional updated next_steps text."),
        ] = "",
    ) -> str:
        record = store.update_progress(
            identifier=identifier,
            harness=harness,
            note=note,
            status=status or None,
            solution=solution or None,
            next_steps=next_steps if next_steps != "" else None,
        )
        if record is None:
            return f"Handover `{identifier}` not found in `{store.db_path}`."
        return f"Updated handover `{record.slug}` (status: `{record.status}`).\n\n" + record.to_markdown()

    @mcp.tool(
        name="delete_handover",
        title="Delete Handover",
        description="Permanently delete a handover record by slug or id.",
    )
    def delete_handover(
        identifier: Annotated[
            str,
            Field(description="Handover slug or id to delete."),
        ],
    ) -> str:
        deleted = store.delete_handover(identifier)
        if not deleted:
            return f"Handover `{identifier}` not found."
        return f"Deleted handover `{identifier}` from `{store.db_path}`."

    @mcp.prompt(
        name="save_handoff",
        title="Save Handoff Context",
        description="Prompt template to distill the current session into Problem, Understanding, and Solution.",
    )
    def save_handoff_prompt(
        source_harness: str = "antigravity",
        target_harness: str = "",
    ) -> str:
        target_note = f" for `{target_harness}`" if target_harness else ""
        return (
            f"Summarize our current task{target_note} and call `save_handover` with:\n"
            f"- `source_harness`: `{source_harness}`\n"
            f"- `target_harness`: `{target_harness}`\n"
            "- `project_path`: current workspace root path\n"
            "- `problem`: exact problem statement or feature goal\n"
            "- `understanding`: root cause, explored files, constraints, and edge cases\n"
            "- `solution`: step-by-step implementation plan\n"
            "- `relevant_files`: key files to touch\n"
            "- `next_steps`: exact first coding step for the next harness\n"
            "- `verification_commands`: tests/linters to run\n"
        )

    @mcp.prompt(
        name="resume_handoff",
        title="Resume From Handoff",
        description="Prompt template to load a saved handover and begin coding immediately.",
    )
    def resume_handoff_prompt(
        identifier: str = "",
        project_path: str = "",
        current_harness: str = "codex",
    ) -> str:
        return (
            "Load the saved context by calling `get_handover` with:\n"
            f"- `identifier`: `{identifier}` (leave empty for latest active)\n"
            f"- `project_path`: `{project_path}`\n"
            f"- `resumed_by`: `{current_harness}`\n\n"
            "Then review Problem, Understanding, Solution, Relevant Files, and Next Steps, "
            "call `update_progress` to set status to `in_progress`, and start implementing. "
            "When finished and verified, call `update_progress` with status `done`."
        )

    @mcp.resource(
        "handover://latest",
        name="latest_handover",
        title="Latest Active Handover",
        description="Markdown rendering of the most recently updated active handover.",
        mime_type="text/markdown",
    )
    def latest_handover_resource() -> str:
        record = store.get_handover()
        if record is None:
            return "No active handovers stored."
        return record.to_markdown()

    @mcp.resource(
        "handover://item/{slug}",
        name="handover_by_slug",
        title="Handover By Slug",
        description="Markdown rendering of a specific handover identified by slug.",
        mime_type="text/markdown",
    )
    def handover_by_slug_resource(slug: str) -> str:
        record = store.get_handover(identifier=slug, include_done=True)
        if record is None:
            return f"Handover `{slug}` not found."
        return record.to_markdown()

    return mcp


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        prog="handover-mcp",
        description="Run the HandOver MCP server backed by a shared SQLite database.",
    )
    parser.add_argument(
        "--db",
        dest="db_path",
        default=None,
        help="Path to the SQLite database file (defaults to HANDOVER_DB_PATH or ~/.handover-mcp/handover.db).",
    )
    parser.add_argument(
        "--transport",
        choices=["stdio", "sse", "streamable-http"],
        default="stdio",
        help="MCP transport mode (default: stdio).",
    )
    return parser.parse_args(argv)


def main(argv: list[str] | None = None) -> None:
    args = parse_args(argv)
    server = create_server(db_path=args.db_path)
    server.run(transport=args.transport)


if __name__ == "__main__":
    main()
