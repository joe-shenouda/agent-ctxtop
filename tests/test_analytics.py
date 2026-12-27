"""Unit tests for agent-ctxtop bloat analyzer, continuation prompt, and HTML flamegraph report."""
from __future__ import annotations

import contextlib
import io
import json
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from ctxtop.analytics import analyze_bloat, build_html_flamegraph, render_continuation_prompt
from ctxtop.cli import main
from ctxtop.models import (
    ContextAttribution,
    DashboardSnapshot,
    McpServerOverhead,
    SessionRecord,
    TokenUsage,
)


def _sample_snapshot() -> DashboardSnapshot:
    s1 = SessionRecord(
        session_id="sess-bloat-01",
        agent="claude",
        model="claude-sonnet-4-6",
        cwd="/repo/app",
        log_path="/tmp/s1.jsonl",
        started_at="2026-12-27T10:00:00Z",
        updated_at="2026-12-27T10:20:00Z",
        is_active=True,
        turn_count=18,
        usage=TokenUsage(input_tokens=60_000, output_tokens=8_000, cache_read_tokens=5_000, cache_write_tokens=4_000),
        latest_turn_context=178_000,
        context_window=200_000,
        context_fill_pct=89.0,
        estimated_cost_usd=0.64,
        burn_tokens_per_min=4200.0,
        burn_usd_per_hour=1.92,
        attribution=ContextAttribution(conversation_tokens=42_000, tool_output_tokens=110_000, mcp_schema_tokens=26_000),
        top_tools=(("Bash", 14), ("Read", 9)),
        touched_files=("src/app.py", "tests/test_app.py"),
        initial_prompt="Refactor authentication middleware",
        recent_errors=("AssertionError in test_auth",),
    )
    mcp1 = McpServerOverhead(
        name="github",
        source_file=".mcp.json",
        command="npx",
        tool_count=32,
        estimated_tokens=14_500,
        probe_method="heuristic",
        warning="HIGH_BLOAT",
    )
    mcp2 = McpServerOverhead(
        name="playwright",
        source_file=".mcp.json",
        command="npx",
        tool_count=24,
        estimated_tokens=11_500,
        probe_method="heuristic",
        warning="HIGH_BLOAT",
    )
    return DashboardSnapshot(
        generated_at="2026-12-27T10:21:00Z",
        processes=(),
        sessions=(s1,),
        mcp_servers=(mcp1, mcp2),
        total_cost_usd=0.64,
        total_burn_tokens_per_min=4200.0,
        total_burn_usd_per_hour=1.92,
        total_mcp_schema_tokens=26_000,
        active_session_count=1,
        daily_cost_usd=0.64,
    )


class AnalyticsTests(unittest.TestCase):
    def test_analyze_bloat_flags_tool_output_cache_rot_and_mcp_tax(self) -> None:
        snap = _sample_snapshot()
        res = analyze_bloat(snap)
        kinds = {f["kind"] for f in res["findings"]}
        self.assertIn("tool_output_bloat", kinds)
        self.assertIn("low_cache_hit", kinds)
        self.assertIn("context_rot_risk", kinds)
        self.assertIn("mcp_schema_tax", kinds)
        self.assertLess(res["efficiency_score"], 50)
        self.assertGreater(res["estimated_reclaimable_tokens"], 50_000)

    def test_render_continuation_prompt_contains_xml_block_and_state(self) -> None:
        prompt = render_continuation_prompt(_sample_snapshot().sessions[0])
        self.assertIn("<session_handoff>", prompt)
        self.assertIn("</session_handoff>", prompt)
        self.assertIn("Refactor authentication middleware", prompt)
        self.assertIn("src/app.py", prompt)
        self.assertIn("AssertionError in test_auth", prompt)

    def test_build_html_flamegraph_contains_attribution_and_kpis(self) -> None:
        html_doc = build_html_flamegraph(_sample_snapshot())
        self.assertIn("<!DOCTYPE html>", html_doc)
        self.assertIn("sess-bloat-01", html_doc)
        self.assertIn("Context Attribution Flamegraph", html_doc)
        self.assertIn("tool_output_bloat", html_doc)
        self.assertIn("playwright", html_doc)

    def test_cli_bloat_and_report_commands(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            out_html = Path(tmp) / "flamegraph.html"
            buf = io.StringIO()
            with contextlib.redirect_stdout(buf):
                rc1 = main(["bloat", "--root", tmp, "--format", "json"])
            self.assertEqual(rc1, 0)
            data = json.loads(buf.getvalue())
            self.assertIn("efficiency_score", data)

            buf2 = io.StringIO()
            with contextlib.redirect_stdout(buf2):
                rc2 = main(["report", "--root", tmp, "--format", "html", "--out", str(out_html)])
            self.assertEqual(rc2, 0)
            self.assertTrue(out_html.is_file())
            self.assertIn("agent-ctxtop Token &amp; Context Flamegraph", out_html.read_text(encoding="utf-8"))


if __name__ == "__main__":
    unittest.main()
