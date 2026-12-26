"""Tests for HandOverMcp SQLite store and MCP server tools."""

from __future__ import annotations

import asyncio
import sys
from pathlib import Path

import pytest
from mcp import ClientSession
from mcp.client.stdio import StdioServerParameters, stdio_client

from handover_mcp.db import HandoverStore, normalize_project_path
from handover_mcp.server import create_server


def test_normalize_project_path() -> None:
    assert normalize_project_path("E:\\Projects\\MyApp\\") == normalize_project_path(
        "e:/projects/myapp"
    )
    assert normalize_project_path("  ") == ""


def test_store_save_get_update_search_delete(tmp_path: Path) -> None:
    db_file = tmp_path / "shared.db"
    store = HandoverStore(db_path=db_file)

    created = store.save_handover(
        title="Fix OAuth token refresh race",
        slug="oauth-refresh-race",
        project_path="E:\\Projects\\ApiGateway",
        problem="Concurrent API calls trigger duplicate refresh-token requests and 401 errors.",
        understanding="auth/client.py refreshes tokens without an asyncio.Lock; refresh tokens are single-use.",
        solution="Add a per-session asyncio.Lock around refresh_access_token and re-check expiry after acquiring.",
        relevant_files=["src/auth/client.py", "tests/test_auth.py"],
        next_steps="Implement the lock in AuthClient.refresh_access_token and run pytest.",
        verification_commands=["pytest tests/test_auth.py"],
        source_harness="antigravity",
        target_harness="codex",
    )

    assert created.slug == "oauth-refresh-race"
    assert created.status == "planned"
    assert created.source_harness == "antigravity"
    assert len(created.events) == 1
    assert created.events[0].action == "created"

    # Retrieve from another harness using different slash/casing for project_path
    loaded = store.get_handover(
        project_path="e:/projects/apigateway/",
        resumed_by="codex",
    )
    assert loaded is not None
    assert loaded.id == created.id
    assert "asyncio.Lock" in loaded.solution
    assert any(ev.action == "resumed" and ev.harness == "codex" for ev in loaded.events)

    # Search via FTS5
    matches = store.search_handovers("single-use refresh", project_path="E:\\Projects\\ApiGateway")
    assert len(matches) == 1
    assert matches[0].slug == "oauth-refresh-race"

    # Fallback search with punctuation
    punct_matches = store.search_handovers("auth/client.py")
    assert len(punct_matches) == 1

    # Update progress from Codex -> Claude Code
    progressed = store.update_progress(
        "oauth-refresh-race",
        harness="codex",
        note="Added asyncio.Lock in AuthClient; all 12 unit tests pass.",
        status="done",
    )
    assert progressed is not None
    assert progressed.status == "done"
    assert "Added asyncio.Lock" in progressed.notes
    assert any(ev.action == "completed" and ev.harness == "codex" for ev in progressed.events)

    # Active latest lookup skips done items unless include_done=True
    assert store.get_handover(project_path="E:\\Projects\\ApiGateway") is None
    assert (
        store.get_handover(project_path="E:\\Projects\\ApiGateway", include_done=True)
        is not None
    )

    # Upsert with same slug updates existing record
    updated = store.save_handover(
        slug="oauth-refresh-race",
        problem="Concurrent API calls trigger duplicate refresh-token requests and 401 errors.",
        understanding="Confirmed single-use refresh tokens caused race condition.",
        solution="Added asyncio.Lock and double-checked token expiry.",
        status="in_progress",
        source_harness="claude-code",
        notes="Adding integration test for expired token burst.",
    )
    assert updated.id == created.id
    assert updated.status == "in_progress"
    assert "integration test" in updated.notes

    assert store.delete_handover("oauth-refresh-race") is True
    assert store.delete_handover("oauth-refresh-race") is False


def test_store_validation(tmp_path: Path) -> None:
    store = HandoverStore(db_path=tmp_path / "val.db")
    with pytest.raises(ValueError):
        store.save_handover(problem="", understanding="u", solution="s")
    with pytest.raises(ValueError):
        store.save_handover(problem="p", understanding="u", solution="s", status="invalid")


def _extract_text(result: object) -> str:
    if isinstance(result, str):
        return result
    if isinstance(result, tuple) and result:
        return _extract_text(result[0])
    if isinstance(result, list):
        return "\n".join(getattr(item, "text", str(item)) for item in result)
    return str(result)


def test_mcp_server_tools_prompts_resources(tmp_path: Path) -> None:
    db_file = tmp_path / "mcp.db"
    server = create_server(db_path=db_file)

    async def scenario() -> None:
        tools = await server.list_tools()
        tool_names = {t.name for t in tools}
        assert {
            "save_handover",
            "get_handover",
            "list_handovers",
            "search_handovers",
            "update_progress",
            "delete_handover",
        }.issubset(tool_names)

        save_res = await server.call_tool(
            "save_handover",
            {
                "slug": "sqlite-wal-bridge",
                "title": "Enable WAL mode for shared SQLite",
                "project_path": "E:\\Projects\\Demo",
                "problem": "Concurrent readers/writers hit database is locked.",
                "understanding": "Default rollback journal blocks readers during writes.",
                "solution": "Set PRAGMA journal_mode=WAL and busy_timeout=5000.",
                "source_harness": "antigravity",
                "next_steps": "Verify concurrent writes in tests.",
            },
        )
        save_text = _extract_text(save_res)
        assert "sqlite-wal-bridge" in save_text
        assert "Enable WAL mode" in save_text

        get_res = await server.call_tool(
            "get_handover",
            {"project_path": "e:/projects/demo", "resumed_by": "claude-code"},
        )
        get_text = _extract_text(get_res)
        assert "## Problem" in get_text
        assert "## Understanding" in get_text
        assert "## Solution" in get_text
        assert "claude-code" in get_text

        list_res = await server.call_tool("list_handovers", {"project_path": "E:\\Projects\\Demo"})
        assert "sqlite-wal-bridge" in _extract_text(list_res)

        search_res = await server.call_tool("search_handovers", {"query": "rollback journal"})
        assert "sqlite-wal-bridge" in _extract_text(search_res)

        upd_res = await server.call_tool(
            "update_progress",
            {
                "identifier": "sqlite-wal-bridge",
                "harness": "claude-code",
                "note": "WAL pragmas added and tested.",
                "status": "done",
            },
        )
        assert "done" in _extract_text(upd_res)

        prompt_res = await server.get_prompt(
            "resume_handoff",
            {"identifier": "sqlite-wal-bridge", "current_harness": "codex"},
        )
        assert prompt_res.messages

        res_contents = await server.read_resource("handover://item/sqlite-wal-bridge")
        assert "Enable WAL mode" in _extract_text(res_contents)

        del_res = await server.call_tool("delete_handover", {"identifier": "sqlite-wal-bridge"})
        assert "Deleted handover" in _extract_text(del_res)

    asyncio.run(scenario())


def test_stdio_cross_harness_roundtrip(tmp_path: Path) -> None:
    db_file = tmp_path / "cross_harness.db"
    server_params = StdioServerParameters(
        command=sys.executable,
        args=["-m", "handover_mcp.server", "--db", str(db_file)],
    )

    async def run_roundtrip() -> None:
        # Process 1: Antigravity saves Problem, Understanding, Solution
        async with stdio_client(server_params) as (read1, write1):
            async with ClientSession(read1, write1) as session1:
                await session1.initialize()
                tools_resp = await session1.list_tools()
                assert any(t.name == "save_handover" for t in tools_resp.tools)

                save_resp = await session1.call_tool(
                    "save_handover",
                    {
                        "slug": "cross-harness-stdio",
                        "project_path": "E:\\Projects\\SampleRepo",
                        "problem": "Need shared context across harnesses.",
                        "understanding": "SQLite WAL allows clean persistence across sessions.",
                        "solution": "Expose save_handover and get_handover over MCP stdio.",
                        "source_harness": "antigravity",
                        "target_harness": "codex",
                    },
                )
                assert "cross-harness-stdio" in _extract_text(save_resp.content)

        # Process 2: Codex starts fresh, loads context, and completes it
        async with stdio_client(server_params) as (read2, write2):
            async with ClientSession(read2, write2) as session2:
                await session2.initialize()
                get_resp = await session2.call_tool(
                    "get_handover",
                    {"project_path": "e:/projects/samplerepo", "resumed_by": "codex"},
                )
                get_text = _extract_text(get_resp.content)
                assert "Need shared context across harnesses." in get_text
                assert "SQLite WAL allows clean persistence across sessions." in get_text
                assert "Expose save_handover and get_handover over MCP stdio." in get_text

                upd_resp = await session2.call_tool(
                    "update_progress",
                    {
                        "identifier": "cross-harness-stdio",
                        "harness": "codex",
                        "note": "Implemented and verified.",
                        "status": "done",
                    },
                )
                assert "done" in _extract_text(upd_resp.content)

    asyncio.run(run_roundtrip())

