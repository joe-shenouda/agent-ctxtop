"""Context bloat & token-waste analyzer, lossless continuation prompt, and HTML flamegraph report."""

from __future__ import annotations

import html
from typing import Any

from ctxtop import __version__
from ctxtop.models import DashboardSnapshot, SessionRecord


def analyze_bloat(snapshot: DashboardSnapshot) -> dict[str, Any]:
    """Identify context waste, cache misses, tool-output bloat, and cumulative MCP schema tax."""
    findings: list[dict[str, Any]] = []
    total_waste_tokens = 0

    for s in snapshot.sessions:
        attr = s.attribution
        ctx_total = max(1, attr.conversation_tokens + attr.tool_output_tokens + attr.mcp_schema_tokens)
        tool_ratio = attr.tool_output_tokens / ctx_total
        if attr.tool_output_tokens >= 10_000 and tool_ratio >= 0.40:
            waste = int(attr.tool_output_tokens * 0.5)
            total_waste_tokens += waste
            findings.append({
                "kind": "tool_output_bloat",
                "severity": "HIGH" if tool_ratio >= 0.60 else "MEDIUM",
                "session_id": s.session_id,
                "agent": s.agent,
                "wasted_tokens_est": waste,
                "message": (
                    f"Session {s.session_id[:16]} ({s.agent}) spends {tool_ratio * 100:.0f}% of context "
                    f"({attr.tool_output_tokens:,} tok) on raw tool outputs."
                ),
                "action": "Truncate verbose command outputs or export a handoff brief with 'ctxtop handoff --prompt'.",
            })

        total_in = s.usage.input_tokens + s.usage.cache_read_tokens
        if total_in >= 20_000:
            cache_hit = s.usage.cache_read_tokens / total_in
            if cache_hit < 0.25:
                findings.append({
                    "kind": "low_cache_hit",
                    "severity": "MEDIUM",
                    "session_id": s.session_id,
                    "agent": s.agent,
                    "wasted_tokens_est": int(s.usage.input_tokens * 0.35),
                    "message": (
                        f"Session {s.session_id[:16]} ({s.agent}) has only {cache_hit * 100:.0f}% prompt-cache hit rate "
                        f"({s.usage.input_tokens:,} uncached input tok)."
                    ),
                    "action": "Keep system prompts/MCP tool lists stable across turns to unlock cached input pricing.",
                })

        if s.context_fill_pct >= 75.0:
            findings.append({
                "kind": "context_rot_risk",
                "severity": "CRITICAL" if s.context_fill_pct >= 88.0 else "HIGH",
                "session_id": s.session_id,
                "agent": s.agent,
                "wasted_tokens_est": max(0, s.latest_turn_context - 20_000),
                "message": (
                    f"Session {s.session_id[:16]} ({s.agent}) is {s.context_fill_pct:.1f}% full "
                    f"({s.latest_turn_context:,}/{s.context_window:,} tok)."
                ),
                "action": f"Run 'ctxtop handoff {s.session_id} --prompt' and restart cleanly.",
            })

    total_turns = sum(max(1, s.turn_count) for s in snapshot.sessions) or 1
    if snapshot.total_mcp_schema_tokens >= 8_000:
        cumulative_mcp = snapshot.total_mcp_schema_tokens * total_turns
        total_waste_tokens += int(cumulative_mcp * 0.5)
        heaviest = sorted(snapshot.mcp_servers, key=lambda m: -m.estimated_tokens)[:3]
        names = ", ".join(f"{m.name} (~{m.estimated_tokens:,} tok)" for m in heaviest) or "configured MCP servers"
        findings.append({
            "kind": "mcp_schema_tax",
            "severity": "HIGH" if snapshot.total_mcp_schema_tokens >= 20_000 else "MEDIUM",
            "session_id": "*",
            "agent": "mcp",
            "wasted_tokens_est": int(cumulative_mcp * 0.5),
            "message": (
                f"MCP startup schemas inject ~{snapshot.total_mcp_schema_tokens:,} tok/turn "
                f"(~{cumulative_mcp:,} cumulative tok across {total_turns} turns): {names}."
            ),
            "action": "Disable unused MCP servers per workspace or split configs by project.",
        })

    penalties = {"CRITICAL": 30, "HIGH": 18, "MEDIUM": 10, "LOW": 5}
    score = max(0, 100 - sum(penalties.get(f["severity"], 5) for f in findings))
    grade = "A" if score >= 90 else ("B" if score >= 75 else ("C" if score >= 60 else ("D" if score >= 40 else "F")))

    return {
        "efficiency_score": score,
        "grade": grade,
        "estimated_reclaimable_tokens": total_waste_tokens,
        "finding_count": len(findings),
        "findings": findings,
    }


def render_continuation_prompt(session: SessionRecord) -> str:
    """Render a compact, copy-paste-ready continuation prompt for starting a clean agent session."""
    files = ", ".join(session.touched_files[:12]) if session.touched_files else "(run git status)"
    tools = ", ".join(f"{t}({c})" for t, c in session.top_tools[:6]) if session.top_tools else "none"
    errs = "\n".join(f"- {e}" for e in session.recent_errors[:5]) if session.recent_errors else "- None"
    return "\n".join([
        "<session_handoff>",
        f"Previous session: {session.session_id} ({session.agent} / {session.model}, {session.context_fill_pct:.0f}% full, {session.turn_count} turns)",
        f"Workspace: {session.cwd or '(current directory)'}",
        f"Original goal: {session.initial_prompt or 'Continue active engineering task.'}",
        f"Touched files: {files}",
        f"Primary tools used: {tools}",
        "Unresolved errors:",
        errs,
        "Instructions: Verify current workspace via `git status` and `git diff`, preserve completed edits, resolve listed errors, and finish the goal concisely without re-reading unchanged files.",
        "</session_handoff>",
    ])


def build_html_flamegraph(snapshot: DashboardSnapshot) -> str:
    """Render a self-contained dark HTML dashboard with per-session context attribution flamegraph."""
    bloat = analyze_bloat(snapshot)

    bar_rows: list[str] = []
    for s in snapshot.sessions:
        conv = max(0, s.attribution.conversation_tokens)
        tool = max(0, s.attribution.tool_output_tokens)
        mcp = max(0, s.attribution.mcp_schema_tokens)
        total = max(1, conv + tool + mcp)
        conv_pct = (conv / total) * 100
        tool_pct = (tool / total) * 100
        mcp_pct = (mcp / total) * 100
        bar_rows.append(
            f"<div class='flame-row'>"
            f"<div class='flame-head'><b>{html.escape(s.agent)}</b> · <code>{html.escape(s.session_id[:20])}</code> "
            f"<span class='muted'>({html.escape(s.model)} · {s.context_fill_pct:.1f}% fill · ${s.estimated_cost_usd:.3f})</span></div>"
            f"<div class='flame-bar' title='Conversation {conv:,} | Tool Output {tool:,} | MCP {mcp:,}'>"
            f"<div style='width:{conv_pct:.1f}%;background:#38bdf8'></div>"
            f"<div style='width:{tool_pct:.1f}%;background:#f59e0b'></div>"
            f"<div style='width:{mcp_pct:.1f}%;background:#f43f5e'></div>"
            f"</div>"
            f"<div class='flame-meta'>Conv: {conv:,} tok ({conv_pct:.0f}%) · Tool Out: {tool:,} tok ({tool_pct:.0f}%) · MCP: {mcp:,} tok ({mcp_pct:.0f}%)</div>"
            f"</div>"
        )
    flame_html = "".join(bar_rows) or "<p class='muted'>No agent sessions captured in snapshot.</p>"

    bloat_rows = "".join(
        f"<div class='finding sev-{html.escape(f['severity'].lower())}'>"
        f"<b>[{html.escape(f['severity'])}] {html.escape(f['kind'])}</b> — {html.escape(f['message'])}"
        f"<div class='muted'>Recommendation: {html.escape(f['action'])}</div></div>"
        for f in bloat["findings"]
    ) or "<p class='muted'>No context waste issues detected. Efficiency Grade A!</p>"

    mcp_rows = "".join(
        f"<tr><td><code>{html.escape(m.name)}</code></td><td>{m.tool_count}</td>"
        f"<td>~{m.estimated_tokens:,}</td><td>{html.escape(m.probe_method)}</td><td>{html.escape(m.warning or 'OK')}</td></tr>"
        for m in snapshot.mcp_servers
    ) or "<tr><td colspan='5' class='muted'>No MCP servers discovered.</td></tr>"

    return f"""<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>agent-ctxtop Session Flamegraph &amp; Bloat Report</title>
<style>
body{{margin:0;background:#070b14;color:#e2e8f0;font:14px/1.55 system-ui,-apple-system,Segoe UI,sans-serif}}
main{{max-width:1040px;margin:0 auto;padding:28px 20px 60px}}
h1{{margin:0 0 6px;font-size:24px}} h2{{font-size:14px;text-transform:uppercase;letter-spacing:.08em;color:#38bdf8;margin:26px 0 10px}}
.kpis{{display:grid;grid-template-columns:repeat(auto-fit,minmax(175px,1fr));gap:10px;margin:16px 0}}
.kpi{{background:#0f172a;border:1px solid #1e293b;border-radius:10px;padding:12px 14px}}
.kpi span{{font-size:11px;color:#94a3b8;text-transform:uppercase;display:block}}
.kpi strong{{font-size:22px;color:#f8fafc}}
.flame-row{{background:#0f172a;border:1px solid #1e293b;border-radius:10px;padding:12px 14px;margin-bottom:10px}}
.flame-head{{font-size:13px;margin-bottom:6px}}
.flame-bar{{display:flex;height:16px;border-radius:999px;overflow:hidden;background:#1e293b}}
.flame-meta{{font-size:11.5px;color:#94a3b8;margin-top:6px}}
.legend{{display:flex;gap:16px;font-size:12px;color:#cbd5e1;margin-bottom:10px}}
.dot{{display:inline-block;width:10px;height:10px;border-radius:999px;margin-right:5px}}
.finding{{background:#0f172a;border:1px solid #1e293b;border-left:4px solid #f59e0b;border-radius:8px;padding:10px 12px;margin-bottom:8px;font-size:13px}}
.finding.sev-critical{{border-left-color:#ef4444}} .finding.sev-high{{border-left-color:#f97316}}
table{{width:100%;border-collapse:collapse;background:#0f172a;border:1px solid #1e293b;font-size:12.5px}}
th,td{{padding:8px 10px;border-bottom:1px solid #1e293b;text-align:left}} th{{background:#111c33;color:#94a3b8;font-size:11px;text-transform:uppercase}}
code{{font-family:ui-monospace,Menlo,Consolas,monospace;font-size:12px}} .muted{{color:#94a3b8}}
</style>
</head>
<body>
<main>
  <h1>agent-ctxtop Token &amp; Context Flamegraph</h1>
  <div class="muted">Generated {html.escape(snapshot.generated_at)} &middot; agent-ctxtop v{html.escape(__version__)} &middot; 100% local</div>
  <div class="kpis">
    <div class="kpi"><span>Efficiency Grade</span><strong style="color:#38bdf8">{bloat['grade']} ({bloat['efficiency_score']}/100)</strong></div>
    <div class="kpi"><span>Total Cost</span><strong>${snapshot.total_cost_usd:.3f}</strong></div>
    <div class="kpi"><span>Burn Rate</span><strong>{snapshot.total_burn_tokens_per_min:,.0f} tok/m</strong></div>
    <div class="kpi"><span>MCP Startup Tax</span><strong style="color:#fb7185">~{snapshot.total_mcp_schema_tokens:,} tok</strong></div>
    <div class="kpi"><span>Reclaimable Est.</span><strong style="color:#34d399">~{bloat['estimated_reclaimable_tokens']:,} tok</strong></div>
  </div>
  <h2>Context Attribution Flamegraph</h2>
  <div class="legend">
    <span><i class="dot" style="background:#38bdf8"></i>Conversation</span>
    <span><i class="dot" style="background:#f59e0b"></i>Tool Outputs</span>
    <span><i class="dot" style="background:#f43f5e"></i>MCP Schemas</span>
  </div>
  {flame_html}
  <h2>Bloat &amp; Waste Diagnostics ({bloat['finding_count']})</h2>
  {bloat_rows}
  <h2>MCP Server Schema Overhead</h2>
  <table><thead><tr><th>Server</th><th>Tools</th><th>Est. Tokens</th><th>Probe</th><th>Status</th></tr></thead><tbody>{mcp_rows}</tbody></table>
</main>
</body>
</html>
"""
