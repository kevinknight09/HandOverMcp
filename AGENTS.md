# AGENTS.md — Automated Setup & Usage Guide for HandOverMcp

If a user shares this file (or asks you to set up **HandOverMcp** after cloning this repository), follow the steps below to install the package and configure their AI coding harnesses automatically.

---

## Automated Setup Procedure (For AI Agents)

### 1. Inspect the Environment
Determine:
- **OS**: Windows, macOS, or Linux.
- **Repository root (`<REPO_ROOT>`)**: The directory containing this `AGENTS.md` and `pyproject.toml`.
- **Python 3.11+**: Verify `python --version` (or `py -3 --version` on Windows / `python3 --version` on macOS/Linux) is `>= 3.11`. If not, stop and ask the user to install Python 3.11+ (or `uv`).

### 2. Create `.venv` and Install `handover-mcp`
From `<REPO_ROOT>`:

- **Windows (PowerShell):**
  ```powershell
  python -m venv .venv
  .\.venv\Scripts\python.exe -m pip install -e .
  ```
  - Python executable path (`<PYTHON_PATH>`): `<REPO_ROOT>\.venv\Scripts\python.exe`

- **macOS / Linux:**
  ```bash
  python3 -m venv .venv
  .venv/bin/python -m pip install -e .
  ```
  - Python executable path (`<PYTHON_PATH>`): `<REPO_ROOT>/.venv/bin/python`

*(Skip `python -m venv .venv` if `.venv` already exists, and just ensure `handover_mcp` is installed in it.)*

### 3. Verify the Server CLI Works
Run:
```text
<PYTHON_PATH> -m handover_mcp.server --help
```
Confirm it exits with code `0` and prints usage for `handover-mcp`.

> **Windows Note:** Always configure harnesses to run `<PYTHON_PATH>` with `"-m", "handover_mcp.server"` rather than `.venv\Scripts\handover-mcp.exe` to avoid Windows Application Control policy blocks.

### 4. Determine the Shared SQLite Database Path
By default, `handover_mcp` stores everything in:
- Windows: `%USERPROFILE%\.handover-mcp\handover.db`
- macOS / Linux: `~/.handover-mcp/handover.db`

Every harness using that default automatically shares the same database. If the user requests a custom path, set `HANDOVER_DB_PATH` to that exact same path in **every** harness.

### 5. Register `handover` in Installed Harnesses
Check which harnesses the user wants configured (or detect existing config directories in their home folder) and **merge** the `"handover"` entry into their config files without overwriting existing MCP servers.

> **Important:** Escape backslashes (`\\`) in JSON strings and double-quoted TOML strings on Windows.

#### A. Antigravity (`~/.gemini/config/mcp_config.json`)
Read `~/.gemini/config/mcp_config.json` (create it if missing) and add/update `"handover"` under `"mcpServers"`:
```json
{
  "mcpServers": {
    "handover": {
      "command": "<PYTHON_PATH>",
      "args": ["-m", "handover_mcp.server"]
    }
  }
}
```

#### B. Claude Code (`~/.claude.json` or project `.mcp.json`)
Read `~/.claude.json` (or `.mcp.json` if the user wants project-scoped config) and add/update `"handover"` under `"mcpServers"`:
```json
{
  "mcpServers": {
    "handover": {
      "command": "<PYTHON_PATH>",
      "args": ["-m", "handover_mcp.server"]
    }
  }
}
```

#### C. OpenAI Codex (`~/.codex/config.toml`)
Read `~/.codex/config.toml` (create it if missing) and add/update `[mcp_servers.handover]`:
```toml
[mcp_servers.handover]
command = "<PYTHON_PATH>"
args = ["-m", "handover_mcp.server"]
```

*(Optional custom DB path: add `"env": { "HANDOVER_DB_PATH": "<SHARED_DB_PATH>" }` in JSON configs, or `[mcp_servers.handover.env]` with `HANDOVER_DB_PATH = "<SHARED_DB_PATH>"` in `config.toml`.)*

### 6. Finalize & Instruct the User
After editing the config file(s):
1. Tell the user which config files were created/updated and where the shared SQLite DB will live.
2. Tell the user to **refresh MCP servers / restart** the configured harnesses (or start a new chat session) so the 6 `handover` tools load:
   - `save_handover`
   - `get_handover`
   - `list_handovers`
   - `search_handovers`
   - `update_progress`
   - `delete_handover`
3. Suggest verifying in a fresh session by asking: *"Call `list_handovers` on `handover`."*

---

## Using HandOverMcp Across Harnesses

- **Before switching away from a harness:** Call `save_handover` with `problem`, `understanding`, `solution`, `project_path`, `relevant_files`, `next_steps`, `verification_commands`, and `source_harness`.
- **When resuming in a new harness:** Call `get_handover` (with `project_path` or `identifier` and `resumed_by=<current_harness>`), then mark it `in_progress` with `update_progress`.
- **When finished or blocked:** Call `update_progress` with `harness=<current_harness>`, `status=done` (or `blocked`), and a summary `note`.
