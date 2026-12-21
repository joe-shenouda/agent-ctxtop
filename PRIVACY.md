# Privacy Policy

Last updated: 21 December 2026

**agent-ctxtop** (the `ctxtop` terminal dashboard, the Python package `agent-ctxtop` and its MCP audit helpers) is a local-first developer tool published by Joseph Shenouda at https://github.com/joe-shenouda/agent-ctxtop. It runs on your machine and does not collect, transmit, or sell personal data.

## What agent-ctxtop does not do

- No telemetry, analytics, crash reporting, or usage tracking.
- No outbound network connections, remote API calls, no API keys and no cloud storage; a CI zero-network gate enforces this over `src/ctxtop/`.
- No user accounts, sign-in, or third-party service integrations.
- It does not upload agent transcripts, session logs, MCP configuration files or computed cost figures.
- Configured MCP servers are never spawned unless you explicitly pass `--probe` or `--probe-mcp`.

## Data on your machine

- agent-ctxtop reads local agent session files strictly read-only: Claude Code (`~/.claude/projects/*/*.jsonl`), OpenAI Codex CLI (`~/.codex/sessions/**/rollout-*.jsonl`) and Gemini CLI (`~/.gemini/tmp/**/session-*.json`), plus local MCP configuration files, to compute live context-window fill, token burn and cost estimates.
- It opens transcripts read-only and only reads newly appended bytes when tailing; it does not modify session data.
- Optional handoff files are written only to the local `.ctxtop/handoffs` path you configure, and pricing tables are built in offline (no price API is queried).

## MCP auditing

The `mcp_audit` helpers inspect local MCP configuration to estimate schema token cost. They never execute MCP servers or send tool schemas anywhere.

## Distribution

The package is published on PyPI and releases on GitHub; the server listing on M8ven links back to this policy. Those platforms process downloads under their own privacy policies.

## Data retention and deletion

Nothing is stored on any server operated by the author; there is no server-side copy. Delete any local handoff files you generated, and uninstall the package (`pip uninstall agent-ctxtop`) to remove the tool.

## Contact

Questions about this policy: Joseph Shenouda, info@shenouda.nl, or open an issue at https://github.com/joe-shenouda/agent-ctxtop/issues.
