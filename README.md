# HandOverMcp

A local, SQLite-backed **Model Context Protocol (MCP)** server for handing off structured coding context (**Problem**, **Understanding**, and **Solution**) across AI coding harnesses such as **Antigravity**, **Claude Code**, and **Codex**.

Instead of re-explaining a codebase or burning tokens re-investigating the same issue when switching harnesses to optimize cost or rate limits, save your distilled context once in SQLite and resume coding immediately in another harness.

## Features

- **Structured SQLite Schema (`handovers` + `handover_events`)**:
  - Core fields: `problem`, `understanding`, `solution`
  - Supporting metadata: `slug`, `title`, `project_path`, `relevant_files`, `next_steps`, `verification_commands`, `status` (`planned`, `in_progress`, `blocked`, `done`, `archived`), `source_harness`, `target_harness`, `notes`
  - Audit trail of `created`, `updated`, `resumed`, `progress`, and `completed` events across harnesses
- **Safe Concurrent Access**: SQLite `WAL` mode + `busy_timeout=5000`
- **Full-Text Search**: SQLite `FTS5` across `slug`, `title`, `problem`, `understanding`, `solution`, and `notes` (with `LIKE` fallback)
- **MCP Tools**:
  - `save_handover` — create or update a Problem / Understanding / Solution record
  - `get_handover` — load by `slug`/`id`, or fetch the latest active handover for a `project_path`
  - `list_handovers` — list recent handovers filtered by `project_path` or `status`
  - `search_handovers` — search past handovers by keyword
  - `update_progress` — append progress notes and update `status` / `solution` / `next_steps`
  - `delete_handover` — remove a handover record
- **MCP Prompts & Resources**:
  - Prompts: `save_handoff`, `resume_handoff`
  - Resources: `handover://latest`, `handover://item/{slug}`

## Database Location

By default, HandOverMcp stores data in:

```text
~/.handover-mcp/handover.db
```

You can override this in any harness using either:
- Environment variable: `HANDOVER_DB_PATH=E:\Data\handover.db`
- CLI flag: `--db E:\Data\handover.db`

Point every harness to the **same** database path to share context across all of them.

## Harness Configuration

> **Windows Note:** Launch via `python.exe -m handover_mcp.server` inside `.venv` rather than the generated `.exe` wrapper if your machine enforces Windows Application Control policies.

### 1. Antigravity (`~/.gemini/config/mcp_config.json`)

```json
{
  "mcpServers": {
    "handover": {
      "command": "E:\\Projects\\HandOverMcp\\.venv\\Scripts\\python.exe",
      "args": ["-m", "handover_mcp.server"],
      "env": {
        "HANDOVER_DB_PATH": "C:\\Users\\Admin\\.handover-mcp\\handover.db"
      }
    }
  }
}
```

### 2. Claude Code (`~/.claude.json` or project `.mcp.json`)

```json
{
  "mcpServers": {
    "handover": {
      "command": "E:\\Projects\\HandOverMcp\\.venv\\Scripts\\python.exe",
      "args": ["-m", "handover_mcp.server"],
      "env": {
        "HANDOVER_DB_PATH": "C:\\Users\\Admin\\.handover-mcp\\handover.db"
      }
    }
  }
}
```

### 3. OpenAI Codex (`~/.codex/config.toml`)

```toml
[mcp_servers.handover]
command = "E:\\Projects\\HandOverMcp\\.venv\\Scripts\\python.exe"
args = ["-m", "handover_mcp.server"]

[mcp_servers.handover.env]
HANDOVER_DB_PATH = "C:\\Users\\Admin\\.handover-mcp\\handover.db"
```

## Example Workflow

1. **In Antigravity** (research & design phase):
   > "Save our current Problem, Understanding, Solution, relevant files, and next steps to `handover` with `source_harness=antigravity`."
2. **In Codex or Claude Code** (implementation phase):
   > "Call `get_handover` from `handover` for this project with `resumed_by=codex`, then start coding from the Solution and Next Steps."
3. **After finishing**:
   > "Call `update_progress` on `handover` with `status=done` and summarize what changed."

## Development & Testing

```powershell
E:\Projects\HandOverMcp\.venv\Scripts\python.exe -m pytest E:\Projects\HandOverMcp\tests -v
```
