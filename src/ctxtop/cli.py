"""Command-line interface for agent-ctxtop."""
from __future__ import annotations
import argparse, json, sys
from pathlib import Path
from ctxtop import __version__
from ctxtop.analytics import analyze_bloat, build_html_flamegraph, render_continuation_prompt
from ctxtop.collector import SnapshotCollector
from ctxtop.config import load_config
from ctxtop.handoff import export_handoff_brief
from ctxtop.mcp_audit import audit_mcp_configs
from ctxtop.pricing import effective_catalog
from ctxtop.tui import render_plain_dashboard, run_interactive_tui

def _cmd_dashboard(args: argparse.Namespace) -> int:
    cfg = load_config(Path(args.root).resolve())
    col = SnapshotCollector(cfg)
    if args.json:
        print(json.dumps(col.collect(sort_by=args.sort, live_mcp_probe=args.probe_mcp).to_dict(), indent=2))
        return 0
    if args.once or not sys.stdout.isatty():
        snap = col.collect(sort_by=args.sort, live_mcp_probe=args.probe_mcp)
        print(render_plain_dashboard(snap, sort_by=args.sort or cfg.ui.default_sort))
        return 0
    return run_interactive_tui(col, cfg)

def _cmd_mcp_audit(args: argparse.Namespace) -> int:
    cfg = load_config(Path(args.root).resolve())
    servers = audit_mcp_configs(cfg, live_probe=args.probe)
    if args.format == "json":
        print(json.dumps({"total_estimated_tokens": sum(s.estimated_tokens for s in servers), "servers": [s.to_dict() for s in servers]}, indent=2))
        return 0
    if not servers:
        print("No local MCP server configurations found.")
        return 0
    print(f"MCP Startup Audit — {len(servers)} server(s), ~{sum(s.estimated_tokens for s in servers):,} estimated tokens")
    for s in servers:
        err = f" [error: {s.probe_error}]" if s.probe_error else ""
        print(f"  - {s.name:20s} {s.tool_count:3d} tools ~{s.estimated_tokens:6,} tok ({s.probe_method}) {s.source_file} {s.warning}{err}")
    return 0

def _cmd_handoff(args: argparse.Namespace) -> int:
    cfg = load_config(Path(args.root).resolve())
    snap = SnapshotCollector(cfg).collect(include_processes=False)
    if not snap.sessions:
        sys.stderr.write("No sessions found to export.\n"); return 1
    target = snap.sessions[0] if not args.session_id else next(
        (s for s in snap.sessions if s.session_id == args.session_id or s.session_id.startswith(args.session_id)), None
    )
    if target is None:
        sys.stderr.write(f"Session not found: {args.session_id}\n"); return 1
    if getattr(args, "prompt", False):
        print(render_continuation_prompt(target))
        return 0
    out_p, tok = export_handoff_brief(target, cfg, output_path=Path(args.output).resolve() if args.output else None)
    print(f"Handoff exported: {out_p} (~{tok:,} tok vs {target.latest_turn_context:,} original)")
    return 0

def _cmd_bloat(args: argparse.Namespace) -> int:
    cfg = load_config(Path(args.root).resolve())
    snap = SnapshotCollector(cfg).collect(include_processes=False, live_mcp_probe=args.probe_mcp)
    report = analyze_bloat(snap)
    if args.format == "json":
        print(json.dumps(report, indent=2))
        return 0
    print(f"Context Efficiency: Grade {report['grade']} ({report['efficiency_score']}/100) | Reclaimable est.: ~{report['estimated_reclaimable_tokens']:,} tok")
    if not report["findings"]:
        print("  No context waste issues found.")
        return 0
    for f in report["findings"]:
        print(f"  - [{f['severity']}] {f['kind']}: {f['message']}")
        print(f"      Fix: {f['action']}")
    return 0

def _cmd_report(args: argparse.Namespace) -> int:
    cfg = load_config(Path(args.root).resolve())
    snap = SnapshotCollector(cfg).collect(include_processes=True, live_mcp_probe=args.probe_mcp)
    content = build_html_flamegraph(snap) if args.format == "html" else json.dumps({"snapshot": snap.to_dict(), "bloat": analyze_bloat(snap)}, indent=2)
    if args.out:
        out_path = Path(args.out).resolve()
        out_path.parent.mkdir(parents=True, exist_ok=True)
        out_path.write_text(content, encoding="utf-8")
        print(f"Wrote {args.format.upper()} report -> {out_path}")
    else:
        print(content)
    return 0

def _cmd_inspect(args: argparse.Namespace) -> int:
    cfg = load_config(Path(args.root).resolve())
    for s in SnapshotCollector(cfg).collect(include_processes=False).sessions:
        if s.session_id == args.session_id or s.session_id.startswith(args.session_id):
            print(json.dumps(s.to_dict(), indent=2)); return 0
    sys.stderr.write(f"Session not found: {args.session_id}\n"); return 1

def _cmd_pricing(args: argparse.Namespace) -> int:
    cfg = load_config(Path(args.root).resolve())
    catalog = effective_catalog(cfg.pricing_overrides)
    if args.format == "json":
        print(json.dumps([m.__dict__ for m in catalog], indent=2)); return 0
    print(f"{'MODEL PREFIX':18s} {'WINDOW':10s} {'IN/1M':8s} {'OUT/1M':8s} {'C-READ':8s} {'C-WRITE':8s}")
    for m in catalog:
        print(f"{m.model_prefix:18s} {m.context_window:10,d} ${m.input_per_mtok:6.2f}  ${m.output_per_mtok:6.2f}  ${m.cache_read_per_mtok:6.3f}  ${m.cache_write_per_mtok:6.2f}")
    return 0

def _cmd_doctor(args: argparse.Namespace) -> int:
    cfg = load_config(Path(args.root).resolve())
    snap = SnapshotCollector(cfg).collect()
    print(f"ctxtop doctor (v{__version__})\n  Root     : {cfg.workspace_root}\n  Config   : {cfg.config_file or '(defaults)'}")
    print(f"  Claude   : {cfg.paths.claude_dir} ({'found' if cfg.paths.claude_dir.exists() else 'missing'})")
    print(f"  Codex    : {cfg.paths.codex_dir} ({'found' if cfg.paths.codex_dir.exists() else 'missing'})")
    print(f"  Gemini   : {cfg.paths.gemini_dir} ({'found' if cfg.paths.gemini_dir.exists() else 'missing'})")
    print(f"  Cursor   : {cfg.paths.cursor_dir} ({'found' if cfg.paths.cursor_dir.exists() else 'missing'})")
    print(f"  Live     : {len(snap.processes)} proc(s), {len(snap.sessions)} session(s) ({snap.active_session_count} active)")
    print(f"  MCP      : {len(snap.mcp_servers)} server(s) (~{snap.total_mcp_schema_tokens:,} startup tokens)")
    return 0

def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(prog="ctxtop", description="htop-style live token, context, MCP bloat & cost X-Ray.")
    p.add_argument("--version", action="version", version=f"agent-ctxtop {__version__}")
    p.add_argument("--root", default="."); p.add_argument("--once", action="store_true")
    p.add_argument("--json", action="store_true"); p.add_argument("--probe-mcp", action="store_true")
    p.add_argument("--sort", choices=["context", "cost", "burn", "recent"], default=None)
    p.set_defaults(func=_cmd_dashboard)
    sub = p.add_subparsers(dest="subcommand")
    pm = sub.add_parser("mcp-audit", help="Audit startup MCP schema token bloat")
    pm.add_argument("--root", default="."); pm.add_argument("--probe", action="store_true")
    pm.add_argument("--format", choices=["text", "json"], default="text"); pm.set_defaults(func=_cmd_mcp_audit)
    ph = sub.add_parser("handoff", help="Export compact Markdown handoff brief or continuation prompt")
    ph.add_argument("session_id", nargs="?", default=None); ph.add_argument("--output", default=None)
    ph.add_argument("--prompt", action="store_true", help="Print copy-paste-ready <session_handoff> prompt to stdout")
    ph.add_argument("--root", default="."); ph.set_defaults(func=_cmd_handoff)
    pb = sub.add_parser("bloat", help="Analyze context waste, cache misses, tool-output bloat, and MCP tax")
    pb.add_argument("--root", default="."); pb.add_argument("--probe-mcp", action="store_true")
    pb.add_argument("--format", choices=["text", "json"], default="text"); pb.set_defaults(func=_cmd_bloat)
    pr = sub.add_parser("report", help="Export self-contained HTML session flamegraph or JSON analytics report")
    pr.add_argument("--root", default="."); pr.add_argument("--probe-mcp", action="store_true")
    pr.add_argument("--format", choices=["html", "json"], default="html")
    pr.add_argument("--out", default=None, help="Output file path")
    pr.set_defaults(func=_cmd_report)
    pi = sub.add_parser("inspect", help="Inspect single session JSON")
    pi.add_argument("session_id"); pi.add_argument("--root", default="."); pi.set_defaults(func=_cmd_inspect)
    pp = sub.add_parser("pricing", help="Show built-in and custom model pricing catalog")
    pp.add_argument("--root", default="."); pp.add_argument("--format", choices=["text", "json"], default="text"); pp.set_defaults(func=_cmd_pricing)
    pd = sub.add_parser("doctor", help="Diagnose local discovery paths")
    pd.add_argument("--root", default="."); pd.set_defaults(func=_cmd_doctor)
    return p

def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    return int(args.func(args))
