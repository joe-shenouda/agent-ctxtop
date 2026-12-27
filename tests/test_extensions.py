"""Unit tests for probe failure reporting, Windows discovery, custom pricing/budget, and Cursor SQLite reader."""
from __future__ import annotations

import json
import sqlite3
import subprocess
import tempfile
import unittest
from datetime import datetime, timezone
from pathlib import Path
from unittest import mock

from ctxtop.collector import SnapshotCollector
from ctxtop.config import CtxtopConfig, PathsConfig, _parse_toml_fallback, load_config
from ctxtop.discovery import _discover_windows_processes, discover_agent_processes
from ctxtop.mcp_audit import audit_mcp_configs
from ctxtop.models import TokenUsage
from ctxtop.pricing import estimate_cost_usd
from ctxtop.tui import render_plain_dashboard


class TestCtxtopExtensions(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name).resolve()

    def tearDown(self) -> None:
        self.tmp.cleanup()

    def test_mcp_probe_failure_and_remote_classification(self) -> None:
        (self.root / ".mcp.json").write_text(
            json.dumps(
                {
                    "mcpServers": {
                        "broken-local": {"command": "/nonexistent-binary-ctxtop-test", "args": []},
                        "cloud-remote": {"url": "https://mcp.example.com/sse"},
                    }
                }
            ),
            encoding="utf-8",
        )
        empty = self.root / "empty"
        empty.mkdir()
        cfg = CtxtopConfig(
            workspace_root=self.root,
            paths=PathsConfig(claude_dir=empty, codex_dir=empty, gemini_dir=empty, cursor_dir=empty),
        )
        servers = {s.name: s for s in audit_mcp_configs(cfg, live_probe=True)}
        self.assertEqual(servers["broken-local"].probe_method, "probe_failed_fallback")
        self.assertTrue(servers["broken-local"].probe_error)
        self.assertEqual(servers["cloud-remote"].probe_method, "remote_heuristic")
        self.assertEqual(servers["cloud-remote"].probe_error, "")

    def test_windows_process_discovery_parses_win32_process_json(self) -> None:
        payload = json.dumps(
            [
                {"ProcessId": 1001, "WorkingSetSize": 104857600, "CommandLine": "node C:\\Users\\dev\\@anthropic-ai\\claude-code\\cli.js"},
                {"ProcessId": 1002, "WorkingSetSize": 52428800, "CommandLine": "C:\\Program Files\\Cursor\\Cursor.exe"},
                {"ProcessId": 1003, "WorkingSetSize": 10485760, "CommandLine": "notepad.exe notes.txt"},
            ]
        )

        def fake_run(*args, **kwargs):
            return subprocess.CompletedProcess(args[0], 0, stdout=payload, stderr="")

        procs = _discover_windows_processes(run_cmd=fake_run)
        self.assertEqual({p.agent for p in procs}, {"claude", "cursor"})
        by_pid = {p.pid: p for p in procs}
        self.assertEqual(by_pid[1001].rss_mb, 100.0)

        with mock.patch("ctxtop.discovery.platform.system", return_value="Windows"):
            dispatched = discover_agent_processes(run_cmd=fake_run)
            self.assertEqual(len(dispatched), 2)

    def test_custom_pricing_overrides_and_daily_budget_alert(self) -> None:
        toml_text = (
            "[budget]\n"
            "daily_usd_warn = 5.0\n\n"
            '[pricing."my-custom-llm"]\n'
            "context_window = 128000\n"
            "input_per_mtok = 10.0\n"
            "output_per_mtok = 30.0\n"
        )
        # Verify fallback TOML parser handles quoted keys cleanly too
        fb = _parse_toml_fallback(toml_text)
        self.assertEqual(fb["pricing"]["my-custom-llm"]["input_per_mtok"], 10.0)

        claude_dir = self.root / "claude"
        proj = claude_dir / "projects" / "demo"
        proj.mkdir(parents=True)
        now = datetime(2026, 12, 24, 12, 0, 0, tzinfo=timezone.utc)
        (proj / "sess1.jsonl").write_text(
            json.dumps(
                {
                    "timestamp": "2026-12-24T11:55:00Z",
                    "cwd": str(self.root),
                    "message": {
                        "role": "assistant",
                        "model": "my-custom-llm-v1",
                        "usage": {"input_tokens": 500_000, "output_tokens": 100_000},
                        "content": "Done.",
                    },
                }
            )
            + "\n",
            encoding="utf-8",
        )
        empty = self.root / "empty"
        empty.mkdir()
        (self.root / ".ctxtop.toml").write_text(
            toml_text
            + f'\n[paths]\nclaude_dir = "{claude_dir.as_posix()}"\n'
            + f'codex_dir = "{empty.as_posix()}"\n'
            + f'gemini_dir = "{empty.as_posix()}"\n'
            + f'cursor_dir = "{empty.as_posix()}"\n',
            encoding="utf-8",
        )
        cfg = load_config(self.root)
        self.assertEqual(cfg.budget.daily_usd_warn, 5.0)
        self.assertEqual(len(cfg.pricing_overrides), 1)

        cost = estimate_cost_usd(TokenUsage(input_tokens=500_000, output_tokens=100_000), "my-custom-llm-v1", overrides=cfg.pricing_overrides)
        self.assertAlmostEqual(cost, 8.0, places=4)

        snap = SnapshotCollector(cfg).collect(include_processes=False, now=now)
        self.assertAlmostEqual(snap.daily_cost_usd, 8.0, places=4)
        self.assertTrue(any("BUDGET_WARN(8.00 USD today)" in a for a in snap.alerts))
        rendered = render_plain_dashboard(snap)
        self.assertIn("BUDGET_WARN(8.00 USD today)", rendered)

    def test_cursor_readonly_sqlite_reader_and_graceful_missing_tables(self) -> None:
        cursor_dir = self.root / "cursor"
        ws_ok = cursor_dir / "workspaceStorage" / "abc12345"
        ws_ok.mkdir(parents=True)
        db_ok = ws_ok / "state.vscdb"
        conn = sqlite3.connect(db_ok)
        conn.execute("CREATE TABLE ItemTable (key TEXT PRIMARY KEY, value TEXT)")
        chat_payload = {
            "tabs": [
                {
                    "bubbles": [
                        {"type": "user", "text": "Fix the auth middleware bug", "createdAt": 1798113000000},
                        {
                            "type": "ai",
                            "modelName": "claude-sonnet-4",
                            "text": "Updated token verification.",
                            "tokenCount": {"inputTokens": 4200, "outputTokens": 800},
                            "createdAt": 1798113300000,
                        },
                    ]
                }
            ]
        }
        conn.execute("INSERT INTO ItemTable (key, value) VALUES (?, ?)", ("workbench.panel.aichat.view.aichat.chatdata", json.dumps(chat_payload)))
        conn.commit()
        conn.close()

        # Also create a DB with missing ItemTable to confirm graceful skip
        ws_empty = cursor_dir / "workspaceStorage" / "empty999"
        ws_empty.mkdir(parents=True)
        db_empty = ws_empty / "state.vscdb"
        conn2 = sqlite3.connect(db_empty)
        conn2.execute("CREATE TABLE OtherTable (id INTEGER)")
        conn2.commit()
        conn2.close()

        empty = self.root / "empty"
        empty.mkdir()
        cfg = CtxtopConfig(
            workspace_root=self.root,
            paths=PathsConfig(claude_dir=empty, codex_dir=empty, gemini_dir=empty, cursor_dir=cursor_dir),
        )
        snap = SnapshotCollector(cfg).collect(include_processes=False, now=datetime(2026, 12, 24, 12, 0, 0, tzinfo=timezone.utc))
        cursor_sessions = [s for s in snap.sessions if s.agent == "cursor"]
        self.assertEqual(len(cursor_sessions), 1)
        self.assertEqual(cursor_sessions[0].session_id, "abc12345")
        self.assertEqual(cursor_sessions[0].model, "claude-sonnet-4")
        self.assertGreaterEqual(cursor_sessions[0].usage.input_tokens, 4200)
        self.assertIn("Fix the auth middleware bug", cursor_sessions[0].initial_prompt)


if __name__ == "__main__":
    unittest.main()
