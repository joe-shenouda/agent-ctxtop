"""MCP configuration scanner and startup tool-schema token bloat estimator."""
from __future__ import annotations
import json, subprocess
from pathlib import Path
from ctxtop.config import CtxtopConfig, parse_toml
from ctxtop.models import McpServerOverhead
from ctxtop.pricing import estimate_text_tokens

KNOWN_PROFILES: dict[str, tuple[int, int]] = {
    "playwright": (24, 580), "github": (32, 460), "filesystem": (11, 240),
    "postgres": (6, 260), "sqlite": (6, 230), "slack": (14, 340),
    "linear": (18, 360), "notion": (16, 410), "browser": (20, 520),
    "puppeteer": (14, 430), "stripe": (22, 440), "sentry": (12, 350),
    "figma": (10, 390), "context7": (2, 300), "sequential-thinking": (1, 650),
}

def _heuristic(name: str, cmd: str) -> tuple[int, int]:
    hay = f"{name} {cmd}".lower()
    for k, (tools, per) in KNOWN_PROFILES.items():
        if k in hay:
            return tools, tools * per
    return 8, 8 * 320

def probe_mcp_tools_list_detailed(command: list[str], timeout_seconds: float = 4.0) -> tuple[tuple[int, int] | None, str]:
    """Opt-in live JSON-RPC stdio probe returning ((tool_count, tokens), error_message)."""
    if not command:
        return None, "empty command"
    msgs = (
        {"jsonrpc": "2.0", "id": 1, "method": "initialize", "params": {"protocolVersion": "2024-11-05", "capabilities": {}, "clientInfo": {"name": "ctxtop", "version": "0.1.0"}}},
        {"jsonrpc": "2.0", "method": "notifications/initialized"},
        {"jsonrpc": "2.0", "id": 2, "method": "tools/list", "params": {}},
    )
    try:
        proc = subprocess.run(command, input="\n".join(json.dumps(m) for m in msgs) + "\n", capture_output=True, text=True, timeout=timeout_seconds, check=False)
    except subprocess.TimeoutExpired:
        return None, f"probe timed out after {timeout_seconds:.1f}s"
    except Exception as exc:
        return None, f"probe launch failed: {exc}"
    for line in proc.stdout.splitlines():
        try:
            resp = json.loads(line)
        except json.JSONDecodeError:
            continue
        if isinstance(resp, dict) and resp.get("id") == 2 and isinstance(resp.get("result"), dict):
            tools = resp["result"].get("tools")
            if isinstance(tools, list):
                return (len(tools), estimate_text_tokens(json.dumps(tools, separators=(",", ":")))), ""
    stderr_snip = " ".join((proc.stderr or "").strip().splitlines())[:120]
    detail = f" ({stderr_snip})" if stderr_snip else ""
    return None, f"no tools/list response (exit {proc.returncode}){detail}"

def probe_mcp_tools_list(command: list[str], timeout_seconds: float = 4.0) -> tuple[int, int] | None:
    """Opt-in live JSON-RPC stdio probe: initialize -> tools/list -> exact token count."""
    probed, _ = probe_mcp_tools_list_detailed(command, timeout_seconds=timeout_seconds)
    return probed

def _extract_servers(path: Path, kind: str) -> list[tuple[str, list[str]]]:
    if not path.is_file():
        return []
    try:
        raw = path.read_text(encoding="utf-8")
        data = parse_toml(raw) if kind == "toml" else json.loads(raw)
    except Exception:
        return []
    section = data.get("mcp_servers" if kind == "toml" else "mcpServers") if isinstance(data, dict) else None
    if not isinstance(section, dict):
        return []
    out: list[tuple[str, list[str]]] = []
    for name, cfg in section.items():
        if not isinstance(cfg, dict):
            continue
        cmd = cfg.get("command")
        args = [str(a) for a in (cfg.get("args") or [])] if isinstance(cfg.get("args"), list) else []
        if isinstance(cmd, str) and cmd.strip():
            out.append((str(name), [cmd.strip(), *args]))
        elif isinstance(cfg.get("url"), str):
            out.append((str(name), [f"remote:{cfg['url']}"]))
    return out

def audit_mcp_configs(config: CtxtopConfig, *, live_probe: bool = False) -> list[McpServerOverhead]:
    candidates = (
        (config.workspace_root / ".mcp.json", "json"),
        (config.workspace_root / ".claude" / "settings.json", "json"),
        (config.paths.claude_dir.parent / ".claude.json", "json"),
        (config.paths.claude_dir / "settings.json", "json"),
        (config.paths.cursor_dir / "mcp.json", "json"),
        (config.paths.gemini_dir / "settings.json", "json"),
        (config.paths.codex_dir / "config.toml", "toml"),
    )
    seen: set[str] = set()
    res: list[McpServerOverhead] = []
    for path, kind in candidates:
        for name, cmd_list in _extract_servers(path, kind):
            key = f"{name}::{path}"
            if key in seen:
                continue
            seen.add(key)
            cmd_str = " ".join(cmd_list)
            is_remote = bool(cmd_list and cmd_list[0].startswith("remote:"))
            probe_error = ""
            if is_remote:
                tools, toks = _heuristic(name, cmd_str)
                method = "remote_heuristic"
            elif live_probe:
                probed, probe_error = probe_mcp_tools_list_detailed(cmd_list)
                if probed:
                    tools, toks = probed
                    method = "live_probe"
                else:
                    tools, toks = _heuristic(name, cmd_str)
                    method = "probe_failed_fallback"
            else:
                tools, toks = _heuristic(name, cmd_str)
                method = "heuristic"
            res.append(
                McpServerOverhead(
                    name,
                    str(path),
                    cmd_str[:140],
                    tools,
                    toks,
                    method,
                    "HIGH_BLOAT" if toks >= 4000 else "",
                    probe_error,
                )
            )
    res.sort(key=lambda m: m.estimated_tokens, reverse=True)
    return res
