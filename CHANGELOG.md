# Changelog

All notable changes to this project are documented here. The format follows [Keep a Changelog](https://keepachangelog.com/en/1.1.0/) and this project adheres to [Semantic Versioning](https://semver.org/spec/v2.0.0.html).

## [0.2.0] - 2026-12-28

### Added

- Explicit MCP `--probe` failure reporting (`probe_failed_fallback` with `probe_error`) and `remote_heuristic` classification for URL-based MCP entries.
- Windows coding-agent process discovery via PowerShell `Win32_Process` (`_discover_windows_processes`).
- Custom `[pricing."<model>"]` overrides and `[budget] daily_usd_warn` alerts (`BUDGET_WARN(x.xx USD today)`) in `.ctxtop.toml` (`#4`).
- Read-only SQLite (`?mode=ro&immutable=1`) Cursor workspace session reader for `state.vscdb` (`#6`).
- Root `SKILL.md` for AI-agent discoverability.

### Changed

- README: added the PyPI badge and a live `pipx`/`uvx` install line now that the package is published on PyPI.
- `[project.urls]` Homepage now points at the independent project page https://www.shenouda.nl/agent-ctxtop/, with the page source under `docs/shenouda-page/` and a project-page link in the README.


### Fixed

- Show snapshot alerts, including `BUDGET_WARN`, below the live dashboard header in both the session and MCP views.
- Hardened the aggregate `ci-ok` job: it now always runs (`if: always()`) and fails unless every required job succeeded, so skipped or failed jobs can no longer satisfy branch protection or Dependabot auto-merge.

## [0.1.2] - 2026-12-19

### Added

- The live TUI shows a rolling token trend for each active session. Set `ui.sparkline_samples` to keep 1–60 minutes of history (default 8).

## [0.1.1] - 2026-12-18

### Changed

- Restored the PEP 517 build-system floor to setuptools>=68.0; Dependabot now ignores setuptools and wheel bumps.
- Dependabot auto-merge now matches the real fetch-metadata update-type values and only auto-merges patch and minor updates (never major).
- Handoff brief tool counts now singularize correctly (`1 call` instead of `1 calls`) with a unit test.
- Rewrote README with a pain-vs-payoff table, live output preview, Quick Start fix and collapsed reference sections; added a PyPI OIDC trusted publishing workflow.

## [0.1.0] - 2026-12-18

### Added

- Initial release: local htop-style live terminal dashboard for Claude Code, OpenAI Codex CLI and Gemini CLI sessions showing context-window fill, token burn, USD cost, alerts and discovered agent processes.
- MCP startup schema bloat auditor with heuristic server profiles and opt-in live stdio `tools/list` probing.
- One-key Markdown handoff brief exporter, incremental JSONL/JSON transcript parsers and an offline pricing catalog.
- Interactive curses TUI with automatic plain-text and JSON fallback for non-TTY pipes and Windows.
- CLI commands: `ctxtop`, `--once`, `--json`, `mcp-audit`, `handoff`, `inspect`, `pricing` and `doctor`.
- Cross-platform CI matrix (Ubuntu and Windows on Python 3.10, 3.12 and 3.13) and zero-network import gate; 4 unit and integration tests.
