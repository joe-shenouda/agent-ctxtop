---
name: agent-ctxtop
description: Monitor local coding-agent context fill, token burn rate, daily USD cost budgets, and MCP startup schema token bloat across Claude Code, Codex CLI, Gemini CLI, and Cursor.
---

# agent-ctxtop

Use `ctxtop` to inspect active coding-agent sessions, diagnose MCP tool-schema token bloat, enforce daily spend warnings, and export compact handoff briefs.

## Commands

```bash
# One-shot plain dashboard or JSON snapshot
ctxtop --once
ctxtop --json

# Audit MCP startup schema token overhead (with optional live stdio probe)
ctxtop mcp-audit --probe --format json

# Export a compact Markdown handoff brief for a session
ctxtop handoff <session_id>

# Inspect effective model pricing catalog (including .ctxtop.toml overrides)
ctxtop pricing --root .

# Verify local agent paths and discovered sessions
ctxtop doctor
```

## Custom Pricing & Daily Budget (`.ctxtop.toml`)

```toml
[budget]
daily_usd_warn = 25.0

[pricing."my-custom-model"]
context_window = 200000
input_per_mtok = 2.0
output_per_mtok = 8.0
```
