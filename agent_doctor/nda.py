"""Whitelist-based NDA anonymization and independent value-level leak verification (v5.0)."""

from __future__ import annotations

import re
from typing import Any

SECRET_RE = re.compile(
    r"(sk-[A-Za-z0-9_-]{16,}|gh[pos]_[A-Za-z0-9]{16,}|github_pat_[A-Za-z0-9_]{16,}|xox[a-z]-[A-Za-z0-9-]{16,}|xapp-[A-Za-z0-9-]{16,}|AIza[0-9A-Za-z_-]{25,}|AKIA[0-9A-Z]{16}|\b\d{8,10}:[A-Za-z0-9_-]{30,}\b|eyJ[A-Za-z0-9_-]{10,}\.[A-Za-z0-9_-]{10,}|-----BEGIN [A-Z ]+PRIVATE KEY-----)"
)
PATH_RE = re.compile(
    r"(?:(?:/Users|/home|/Volumes|/opt|/root|/tmp|/var|/private)/[^\s\"'<>|]+|~/[^\s\"'<>|]+|[A-Za-z]:\\[^\s\"'<>|]+|\\\\[^\s\"'<>|]+\\[^\s\"'<>|]+)"
)
EMAIL_RE = re.compile(r"\b[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}\b")
GIT_URL_RE = re.compile(r"(?:git@[^\s\"']+|https?://[^\s\"']+)", re.I)

STANDARD_ENUM_VALUES = {
    "nda", "pass", "warn", "fail", "n/a",
    "active", "used", "experimental", "dormant", "running", "registered", "disabled",
    "daemon-agent", "loop-agent", "active-subagent", "code-agent", "declarative-agent", "mcp-server", "hook-mod",
    "minimalist-loop", "harness-architect", "swarm-commander",
    "pipeline-operator", "bridge-toolsmith", "multi-channel-bot",
    "minimalist loop", "harness architect", "swarm commander",
    "pipeline operator", "bridge & toolsmith", "multi-channel bot",
    "bounds_rules", "bounds_budget", "sandbox_isolation", "log_health", "error_recovery",
    "anatomy_clarity", "config_structure", "live_running", "log_freshness", "spawn_proof",
    "io_contract", "model_tools", "role_clarity", "repo_docs", "spec_depth", "unit_test",
    "schema_contract", "execution_bounds", "secret_hygiene", "safety_guardrails",
    "observability", "error_handling", "implementation_depth", "file_commits", "activity", "verification",
    "claude", "agents", "gemini", "codex",
}

SAFE_PUBLIC_PLATFORMS = ("telegram", "discord", "slack", "naver", "tistory", "clickup", "github")


def _scrub_text(text: str) -> str:
    text = SECRET_RE.sub("[REDACTED_SECRET]", text)
    text = GIT_URL_RE.sub("[REDACTED_URL]", text)
    text = EMAIL_RE.sub("[REDACTED_EMAIL]", text)
    text = PATH_RE.sub("[REDACTED_PATH]", text)
    return text


def _anonymize_anatomy(anatomy: dict[str, Any], kind: str) -> dict[str, Any]:
    raw_tools = anatomy.get("tools_mcps", [])
    safe_tools: list[str] = []
    mcp_idx = 0
    for t in raw_tools:
        low = str(t).lower()
        matched_plat = next((p.capitalize() for p in SAFE_PUBLIC_PLATFORMS if p in low), None)
        if matched_plat:
            safe_tools.append(matched_plat)
        elif "mcp" in low:
            mcp_idx += 1
            safe_tools.append(f"MCP-{mcp_idx}")
        elif "상한" in str(t) or "subagent" in low:
            safe_tools.append(_scrub_text(str(t)))
        else:
            safe_tools.append("Tool-Adapter")

    raw_engine = str(anatomy.get("engine", ""))
    if "gpt-" in raw_engine.lower() or "codex" in raw_engine.lower():
        safe_engine = "LLM Runtime (Codex/OpenAI)"
    elif "claude" in raw_engine.lower():
        safe_engine = "LLM Runtime (Claude)"
    elif "gemini" in raw_engine.lower() or "agy" in raw_engine.lower():
        safe_engine = "LLM Runtime (Gemini)"
    elif kind == "active-subagent":
        safe_engine = "선언형 서브에이전트"
    else:
        safe_engine = "멀티턴 에이전트 루프"

    raw_contract = str(anatomy.get("contract", "")).lower()
    if "state.json" in raw_contract or "schema" in raw_contract or "typed" in raw_contract:
        safe_contract = "Typed Schema / State Contract"
    elif "read-only" in raw_contract or "dry-run" in raw_contract:
        safe_contract = "Read-Only / Dry-Run Contract"
    elif "gateway" in raw_contract:
        safe_contract = "Bounded Gateway Contract"
    else:
        safe_contract = "Contract Unverified"

    raw_trigger = str(anatomy.get("trigger", ""))
    safe_trigger = "KeepAlive Daemon" if "KeepAlive" in raw_trigger else (
        "Scheduled Daemon" if ("스케줄" in raw_trigger or "폴링" in raw_trigger or "주기" in raw_trigger) else (
            "Subagent Spawn" if "Subagent" in raw_trigger else "CLI / Code Invocation"
        )
    )

    return {
        "trigger": safe_trigger,
        "engine": safe_engine,
        "tools_mcps": safe_tools[:5],
        "contract": safe_contract,
    }


def _whitelist_score(score: dict[str, Any]) -> dict[str, Any]:
    return {
        "total": score.get("total", 0.0),
        "tier": str(score.get("tier", "D")),
        "axes": dict(score.get("axes", {})),
        "archetype_percentile": score.get("archetype_percentile", 50.0),
        "archetype_top_percent": score.get("archetype_top_percent", 50.0),
        "checks": [
            {
                "id": str(c.get("id", "")),
                "label": _scrub_text(str(c.get("label", ""))),
                "status": str(c.get("status", "N/A")),
                "weight": c.get("weight", 0),
                "detail": _scrub_text(str(c.get("detail", ""))),
            }
            for c in score.get("checks", [])
        ],
        "recommendations": [_scrub_text(str(r)) for r in score.get("recommendations", [])],
    }


def _iter_leaf_strings(obj: Any):
    if isinstance(obj, str):
        yield obj
    elif isinstance(obj, dict):
        for v in obj.values():
            yield from _iter_leaf_strings(v)
    elif isinstance(obj, list):
        for item in obj:
            yield from _iter_leaf_strings(item)


def anonymize_audit(audit: dict[str, Any]) -> tuple[dict[str, Any], list[str]]:
    """Produce a strictly whitelisted NDA-safe copy of a v5.0 3-bucket audit payload."""
    forbidden: list[str] = []
    machine_alias: dict[str, str] = {}

    for i, m in enumerate(audit.get("machines", [audit.get("machine", {})]), start=1):
        lbl = str(m.get("label", ""))
        machine_alias[lbl] = f"Machine-{i}"
        if lbl and lbl.lower() not in ("local-machine", "merged", "unknown") and len(lbl) >= 3:
            forbidden.append(lbl)

    repo_alias_map: dict[str, str] = {}

    def _repo_alias(rname: str) -> str:
        if rname not in repo_alias_map:
            repo_alias_map[rname] = f"Project-{len(repo_alias_map) + 1:02d}"
            if len(rname) >= 3 and rname.lower() not in STANDARD_ENUM_VALUES and not rname.startswith("LaunchAgents"):
                forbidden.append(rname)
        return repo_alias_map[rname]

    nda_live: list[dict[str, Any]] = []
    for idx, ag in enumerate(audit.get("live_agents", audit.get("agents", [])), start=1):
        r_alias = _repo_alias(str(ag.get("repo_name", "")))
        prefix = "Daemon" if ag.get("kind") == "daemon-agent" else ("LoopAgent" if ag.get("kind") == "loop-agent" else "Subagent")
        a_alias = f"{prefix}-{idx:02d}"
        orig_name = str(ag.get("agent_name", ""))
        if len(orig_name) >= 4 and orig_name.lower() not in STANDARD_ENUM_VALUES:
            forbidden.append(orig_name)

        nda_live.append(
            {
                "candidate_id": f"{r_alias}::{a_alias}",
                "agent_name": a_alias,
                "repo_name": r_alias,
                "rel_path": a_alias,
                "kind": str(ag.get("kind", "loop-agent")),
                "kind_label": str(ag.get("kind_label", "")),
                "archetype": str(ag.get("archetype", "minimalist-loop")),
                "archetype_label": str(ag.get("archetype_label", "")),
                "role_summary": f"{ag.get('archetype_label', '')} · {ag.get('kind_label', '')}",
                "usage_status": str(ag.get("usage_status", "")),
                "spawn_count": int(ag.get("spawn_count", 0)),
                "lines": ag.get("lines", 0),
                "has_unit_test": bool(ag.get("has_unit_test")),
                "file_git": {"commits": ag.get("file_git", {}).get("commits", 0), "commits_30d": ag.get("file_git", {}).get("commits_30d", 0)},
                "anatomy": _anonymize_anatomy(ag.get("anatomy", {}), str(ag.get("kind", ""))),
                "doctor_warnings": [_scrub_text(str(w)) for w in ag.get("doctor_warnings", [])],
                "source_machine": machine_alias.get(str(ag.get("source_machine", "")), "Machine-1"),
                "score": _whitelist_score(ag.get("score", {})),
            }
        )

    nda_drafts = [
        {
            "candidate_id": f"Draft-{i:03d}",
            "agent_name": f"Draft-{i:03d}",
            "repo_name": _repo_alias(str(d.get("repo_name", ""))),
            "rel_path": f"Draft-{i:03d}",
            "kind": str(d.get("kind", "declarative-agent")),
            "reason": _scrub_text(str(d.get("reason", ""))),
            "spawn_count": int(d.get("spawn_count", 0)),
            "usage_status": str(d.get("usage_status", "")),
            "source_machine": machine_alias.get(str(d.get("source_machine", "")), "Machine-1"),
        }
        for i, d in enumerate(audit.get("archived_drafts", []), start=1)
    ]

    nda_infra = [
        {
            "candidate_id": f"Infra-{i:02d}",
            "name": f"{'MCP' if x.get('kind') == 'mcp-server' else 'Hook'}-{i:02d}",
            "repo_name": _repo_alias(str(x.get("repo_name", ""))),
            "rel_path": f"Infra-{i:02d}",
            "kind": str(x.get("kind", "hook-mod")),
            "kind_label": str(x.get("kind_label", "")),
            "role_summary": str(x.get("kind_label", "")),
            "usage_status": str(x.get("usage_status", "")),
            "lines": x.get("lines", 0),
            "source_machine": machine_alias.get(str(x.get("source_machine", "")), "Machine-1"),
        }
        for i, x in enumerate(audit.get("supporting_infra", []), start=1)
    ]

    raw_s = audit.get("summary", {})
    nda_machines_summary = [
        {**ms, "machine": machine_alias.get(str(ms.get("machine", "")), f"Machine-{i + 1}")}
        for i, ms in enumerate(raw_s.get("machines", []))
    ]
    nda_summary = {
        "live_agents_count": raw_s.get("live_agents_count", len(nda_live)),
        "total_agents_count": raw_s.get("total_agents_count", len(nda_live)),
        "daemon_agents_count": raw_s.get("daemon_agents_count", 0),
        "loop_agents_count": raw_s.get("loop_agents_count", 0),
        "active_subagents_count": raw_s.get("active_subagents_count", 0),
        "archived_drafts_count": len(nda_drafts),
        "supporting_infra_count": len(nda_infra),
        "repos_with_agents_count": len({a["repo_name"] for a in nda_live}),
        "excluded_candidates_count": raw_s.get("excluded_candidates_count", 0),
        "warnings_total": raw_s.get("warnings_total", 0),
        "overall_score": raw_s.get("overall_score", 0.0),
        "overall_tier": str(raw_s.get("overall_tier", "D")),
        "home_ecosystem_bonus": raw_s.get("home_ecosystem_bonus", 0.0),
        "overall_axes": dict(raw_s.get("overall_axes", {})),
        "primary_archetype": str(raw_s.get("primary_archetype", "")),
        "primary_archetype_label": str(raw_s.get("primary_archetype_label", "")),
        "relative": dict(raw_s.get("relative", {})),
        "kinds": list(raw_s.get("kinds", [])),
        "archetypes": list(raw_s.get("archetypes", [])),
        "machines": nda_machines_summary,
    }

    he = audit.get("home_ecosystem")
    nda_payload: dict[str, Any] = {
        "schema_version": "5.0",
        "mode": "nda",
        "scanned_at": str(audit.get("scanned_at", ""))[:10],
        "machines": [{"label": f"Machine-{i + 1}", "os": str(m.get("os", "unknown")), "arch": str(m.get("arch", "unknown"))} for i, m in enumerate(audit.get("machines", [audit.get("machine", {})]))],
        "home_ecosystem": (
            {
                "present_ecosystems": [str(e) for e in he.get("present_ecosystems", [])],
                "skills_count": he.get("skills_count", 0),
                "hooks_count": he.get("hooks_count", 0),
                "mcp_configs": he.get("mcp_configs", 0),
                "session_logs_count": he.get("session_logs_count", 0),
            }
            if he
            else None
        ),
        "summary": nda_summary,
        "live_agents": nda_live,
        "agents": nda_live,
        "archived_drafts": nda_drafts,
        "supporting_infra": nda_infra,
    }
    return nda_payload, sorted(set(forbidden))


def verify_nda_clean(nda_payload: dict[str, Any], forbidden_tokens: list[str]) -> list[str]:
    """Verify NDA payload by inspecting ONLY leaf value strings (never schema keys)."""
    leaks: list[str] = []
    for val in _iter_leaf_strings(nda_payload):
        if SECRET_RE.search(val):
            leaks.append("SECRET_PATTERN")
        if PATH_RE.search(val):
            leaks.append("ABSOLUTE_PATH")
        if EMAIL_RE.search(val):
            leaks.append("EMAIL_PATTERN")
        if GIT_URL_RE.search(val):
            leaks.append("GIT_URL_PATTERN")
        low_val = val.lower()
        if low_val in STANDARD_ENUM_VALUES or any(
            low_val.startswith(prefix)
            for prefix in ("bridge & toolsmith", "minimalist loop", "harness architect", "swarm commander", "pipeline operator", "multi-channel bot")
        ):
            continue
        for tok in forbidden_tokens:
            if len(tok) >= 3 and re.search(rf"(?<![A-Za-z0-9]){re.escape(tok.lower())}(?![A-Za-z0-9])", low_val):
                leaks.append(f"TOKEN:{tok}")
    return sorted(set(leaks))


def build_opt_in_submission(nda_payload: dict[str, Any], forbidden_tokens: list[str] | None = None) -> dict[str, Any]:
    leaks = verify_nda_clean(nda_payload, forbidden_tokens or [])
    if leaks:
        raise RuntimeError(f"Refusing to build opt-in submission due to NDA leak: {leaks}")
    s = nda_payload["summary"]
    return {
        "schema_version": nda_payload["schema_version"],
        "submitted_month": str(nda_payload.get("scanned_at", ""))[:7],
        "overall_score": s["overall_score"],
        "overall_tier": s["overall_tier"],
        "overall_axes": s["overall_axes"],
        "primary_archetype": s["primary_archetype"],
        "live_agents_count": s["live_agents_count"],
        "daemon_agents_count": s["daemon_agents_count"],
        "loop_agents_count": s["loop_agents_count"],
        "active_subagents_count": s["active_subagents_count"],
        "archetype_counts": {a["archetype"]: a["count"] for a in s.get("archetypes", [])},
    }
