"""Unified snapshot aggregator combining processes, sessions, MCP overhead, and burn rates."""
from __future__ import annotations
from datetime import datetime, timezone
from math import fsum
from ctxtop.config import CtxtopConfig
from ctxtop.discovery import discover_agent_processes
from ctxtop.mcp_audit import audit_mcp_configs
from ctxtop.models import DashboardSnapshot, SessionRecord
from ctxtop.parsers import SessionParserCache, discover_session_files

def sort_sessions(sessions: list[SessionRecord], sort_key: str) -> list[SessionRecord]:
    key_map = {
        "cost": lambda s: (s.is_active, s.estimated_cost_usd),
        "burn": lambda s: (s.is_active, s.burn_tokens_per_min),
        "recent": lambda s: s.updated_at,
    }
    return sorted(sessions, key=key_map.get(sort_key, lambda s: (s.is_active, s.context_fill_pct)), reverse=True)

class SnapshotCollector:
    def __init__(self, config: CtxtopConfig) -> None:
        self.config = config
        self.cache = SessionParserCache()

    def collect(self, *, sort_by: str | None = None, live_mcp_probe: bool = False, include_processes: bool = True, now: datetime | None = None) -> DashboardSnapshot:
        now = now or datetime.now(timezone.utc)
        procs = discover_agent_processes() if include_processes else []
        mcps = audit_mcp_configs(self.config, live_probe=live_mcp_probe)
        mcp_tok = sum(m.estimated_tokens for m in mcps)
        recs: list[SessionRecord] = []
        limit = self.config.daily_usd_warn
        midnight = now.astimezone(timezone.utc).replace(hour=0, minute=0, second=0, microsecond=0)
        for agent, path in discover_session_files(self.config, budget_since=midnight if limit else None):
            if agent == "claude":
                recs.append(self.cache.parse_claude_jsonl(path, self.config, mcp_schema_tokens=mcp_tok, now=now))
            elif agent == "codex":
                recs.append(self.cache.parse_codex_jsonl(path, self.config, mcp_schema_tokens=mcp_tok, now=now))
            else:
                recs.append(self.cache.parse_gemini_json(path, self.config, mcp_schema_tokens=mcp_tok, now=now))
        today = fsum(s.today_cost_usd for s in recs)
        alerts = (f"BUDGET_WARN({today:.2f} USD today)",) if limit and today >= limit else ()
        ordered = sort_sessions(recs[:self.config.ui.max_sessions], sort_by or self.config.ui.default_sort)
        active = [s for s in ordered if s.is_active]
        return DashboardSnapshot(
            generated_at=now.isoformat(timespec="seconds"), processes=tuple(procs), sessions=tuple(ordered),
            mcp_servers=tuple(mcps), total_cost_usd=sum(s.estimated_cost_usd for s in ordered),
            today_cost_usd=today, alerts=alerts,
            total_burn_tokens_per_min=sum(s.burn_tokens_per_min for s in active),
            total_burn_usd_per_hour=sum(s.burn_usd_per_hour for s in active),
            total_mcp_schema_tokens=mcp_tok, active_session_count=len(active),
        )
