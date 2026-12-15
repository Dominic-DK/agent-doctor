"""Whitelist-based NDA anonymization and independent value-level leak verification (v2)."""

from __future__ import annotations

import re
from typing import Any

SECRET_RE = re.compile(
    r"(sk-[A-Za-z0-9_-]{16,}|ghp_[A-Za-z0-9]{16,}|github_pat_[A-Za-z0-9_]{16,}|xox[bp]-[A-Za-z0-9-]{16,}|AIza[0-9A-Za-z_-]{25,}|AKIA[0-9A-Z]{16}|eyJ[A-Za-z0-9_-]{10,}\.[A-Za-z0-9_-]{10,}|-----BEGIN [A-Z ]+PRIVATE KEY-----)"
)
PATH_RE = re.compile(
    r"(?:(?:/Users|/home|/Volumes|/opt|/root)/[^\n\"'<>|]+|~/[^\n\"'<>|]+|[A-Za-z]:\\[^\n\"'<>|]+|\\\\[^\s\"'<>|]+\\[^\n\"'<>|]+)"
)
EMAIL_RE = re.compile(r"\b[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}\b")
GIT_URL_RE = re.compile(r"(?:git@[^\s\"']+|https?://(?:github|gitlab|bitbucket)\.[^\s\"']+)", re.I)

# Standard enum / schema values that are never sensitive even if a repo shares the same word
STANDARD_ENUM_VALUES = {
    "nda",
    "pass",
    "warn",
    "fail",
    "n/a",
    "active",
    "used",
    "experimental",
    "dormant",
    "prototype",
    "active tool",
    "production system",
    "archived / dormant",
    "minimalist-loop",
    "harness-architect",
    "swarm-commander",
    "pipeline-operator",
    "bridge-toolsmith",
    "multi-channel-bot",
    "claude",
    "agents",
    "gemini",
    "codex",
}


def _scrub_text(text: str) -> str:
    text = SECRET_RE.sub("[REDACTED_SECRET]", text)
    text = GIT_URL_RE.sub("[REDACTED_URL]", text)
    text = EMAIL_RE.sub("[REDACTED_EMAIL]", text)
    text = PATH_RE.sub("[REDACTED_PATH]", text)
    return text


def _whitelist_score(score: dict[str, Any]) -> dict[str, Any]:
    """Copy only safe numeric/structured fields from score; scrub check labels/details."""
    safe_checks = []
    for c in score.get("checks", []):
        safe_checks.append(
            {
                "id": str(c.get("id", "")),
                "label": _scrub_text(str(c.get("label", ""))),
                "status": str(c.get("status", "N/A")),
                "weight": c.get("weight", 0),
                "detail": _scrub_text(str(c.get("detail", ""))),
            }
        )
    return {
        "total": score.get("total", 0.0),
        "tier": str(score.get("tier", "D")),
        "axes": dict(score.get("axes", {})),
        "archetype_percentile": score.get("archetype_percentile", 50.0),
        "archetype_top_percent": score.get("archetype_top_percent", 50.0),
        "checks": safe_checks,
        "recommendations": [_scrub_text(str(r)) for r in score.get("recommendations", [])],
    }


def _iter_leaf_strings(obj: Any):
    """Yield only JSON value strings (never dict keys) for accurate leak verification."""
    if isinstance(obj, str):
        yield obj
    elif isinstance(obj, dict):
        for v in obj.values():
            yield from _iter_leaf_strings(v)
    elif isinstance(obj, list):
        for item in obj:
            yield from _iter_leaf_strings(item)


def anonymize_audit(audit: dict[str, Any]) -> tuple[dict[str, Any], list[str]]:
    """Produce a strictly whitelisted NDA-safe copy of an audit payload and return forbidden tokens."""
    forbidden: list[str] = []

    for m in audit.get("machines", [audit.get("machine", {})]):
        lbl = str(m.get("label", ""))
        if lbl and lbl.lower() not in ("local-machine", "merged", "unknown") and len(lbl) >= 3:
            forbidden.append(lbl)

    # Index-based alias assignment prevents collisions even when two agents share the same name
    nda_agents: list[dict[str, Any]] = []
    alias_by_index: dict[int, str] = {}
    name_to_aliases: dict[str, list[str]] = {}

    for idx, ag in enumerate(audit.get("agents", []), start=1):
        alias = f"Agent-{idx:02d}"
        alias_by_index[idx - 1] = alias
        orig_name = str(ag.get("name", ""))
        name_to_aliases.setdefault(orig_name, []).append(alias)
        if len(orig_name) >= 3 and orig_name.lower() not in STANDARD_ENUM_VALUES:
            forbidden.append(orig_name)
        if ag.get("path"):
            forbidden.append(str(ag["path"]))

        safe_units = [
            {
                "unit_name": f"Unit-{u_idx:02d}",
                "unit_id": f"{alias}/Unit-{u_idx:02d}",
                "kind": str(u.get("kind", "agent-loop")),
                "kind_label": str(u.get("kind_label", "")),
                "kinds": [str(k) for k in u.get("kinds", [])],
                "file_count": len(u.get("files", [])),
            }
            for u_idx, u in enumerate(ag.get("agent_units", []), start=1)
        ]

        nda_agents.append(
            {
                "name": alias,
                "archetype": str(ag.get("archetype", "minimalist-loop")),
                "archetype_label": str(ag.get("archetype_label", "")),
                "capabilities": [str(c) for c in ag.get("capabilities", [])],
                "agent_units": safe_units,
                "purpose_domain": str(ag.get("purpose_domain", "General")),
                "inferred_purpose": f"{ag.get('purpose_domain', 'General')} ({ag.get('archetype_label', '')})",
                "usage_status": str(ag.get("usage_status", "")),
                "maturity_stage": str(ag.get("maturity_stage", "")),
                "agent_confidence": ag.get("agent_confidence", 0.0),
                "commit_count": ag.get("git", {}).get("commit_count", ag.get("commit_count", 0)),
                "commits_30d": ag.get("git", {}).get("commits_30d", ag.get("commits_30d", 0)),
                "score": _whitelist_score(ag.get("score", {})),
            }
        )

    for r in audit.get("agent_assisted_repos", []):
        rn = str(r.get("name", ""))
        if len(rn) >= 3 and rn.lower() not in STANDARD_ENUM_VALUES:
            forbidden.append(rn)

    for r in audit.get("non_agent_repos", []):
        rn = str(r.get("name", ""))
        if len(rn) >= 3 and rn.lower() not in STANDARD_ENUM_VALUES:
            forbidden.append(rn)

    # Whitelist summary fields explicitly
    raw_s = audit.get("summary", {})
    alias_cursor: dict[str, int] = {}
    safe_archetypes = []
    for arch_item in raw_s.get("archetypes", []):
        safe_ag_refs = []
        for a in arch_item.get("agents", []):
            orig = str(a.get("name", ""))
            aliases = name_to_aliases.get(orig, ["Agent-XX"])
            pos = alias_cursor.get(orig, 0)
            chosen = aliases[min(pos, len(aliases) - 1)]
            alias_cursor[orig] = pos + 1
            safe_ag_refs.append(
                {
                    "name": chosen,
                    "score": a.get("score", 0.0),
                    "tier": str(a.get("tier", "D")),
                    "usage_status": str(a.get("usage_status", "")),
                    "maturity_stage": str(a.get("maturity_stage", "")),
                    "purpose_domain": str(a.get("purpose_domain", "")),
                }
            )
        safe_archetypes.append(
            {
                "archetype": str(arch_item.get("archetype", "")),
                "label": str(arch_item.get("label", "")),
                "count": arch_item.get("count", 0),
                "avg_score": arch_item.get("avg_score", 0.0),
                "max_score": arch_item.get("max_score", 0.0),
                "min_score": arch_item.get("min_score", 0.0),
                "agents": safe_ag_refs,
            }
        )

    nda_summary = {
        "total_repos_scanned": raw_s.get("total_repos_scanned", 0),
        "agent_projects_count": raw_s.get("agent_projects_count", 0),
        "total_agent_units": raw_s.get("total_agent_units", 0),
        "agent_assisted_count": raw_s.get("agent_assisted_count", 0),
        "non_agent_repos_count": raw_s.get("non_agent_repos_count", 0),
        "overall_score": raw_s.get("overall_score", 0.0),
        "overall_tier": str(raw_s.get("overall_tier", "D")),
        "home_ecosystem_bonus": raw_s.get("home_ecosystem_bonus", 0.0),
        "overall_axes": dict(raw_s.get("overall_axes", {})),
        "primary_archetype": str(raw_s.get("primary_archetype", "")),
        "primary_archetype_label": str(raw_s.get("primary_archetype_label", "")),
        "relative": dict(raw_s.get("relative", {})),
        "archetypes": safe_archetypes,
        "capabilities": dict(raw_s.get("capabilities", {})),
    }

    nda_machines = [
        {"label": f"Machine-{i + 1}", "os": str(m.get("os", "unknown")), "arch": str(m.get("arch", "unknown"))}
        for i, m in enumerate(audit.get("machines", [audit.get("machine", {})]))
    ]

    he = audit.get("home_ecosystem")
    nda_payload: dict[str, Any] = {
        "schema_version": str(audit.get("schema_version", "1.1")),
        "mode": "nda",
        "scanned_at": str(audit.get("scanned_at", ""))[:10],
        "machines": nda_machines,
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
        "agents": nda_agents,
    }
    return nda_payload, sorted(set(forbidden))


def verify_nda_clean(nda_payload: dict[str, Any], forbidden_tokens: list[str]) -> list[str]:
    """Verify NDA payload by inspecting ONLY leaf value strings (never schema keys)."""
    leaks: list[str] = []
    values = list(_iter_leaf_strings(nda_payload))

    for val in values:
        if SECRET_RE.search(val):
            leaks.append("SECRET_PATTERN")
        if PATH_RE.search(val):
            leaks.append("ABSOLUTE_PATH")
        if EMAIL_RE.search(val):
            leaks.append("EMAIL_PATTERN")
        if GIT_URL_RE.search(val):
            leaks.append("GIT_URL_PATTERN")

        low_val = val.lower()
        if low_val in STANDARD_ENUM_VALUES:
            continue
        for tok in forbidden_tokens:
            if len(tok) >= 3 and re.search(rf"(?<![A-Za-z0-9]){re.escape(tok.lower())}(?![A-Za-z0-9])", low_val):
                leaks.append(f"TOKEN:{tok}")

    return sorted(set(leaks))


def build_opt_in_submission(nda_payload: dict[str, Any], forbidden_tokens: list[str] | None = None) -> dict[str, Any]:
    """Build minimal anonymous numeric payload for opt-in benchmark submission with mandatory NDA check."""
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
        "agent_projects_count": s["agent_projects_count"],
        "archetype_counts": {a["archetype"]: a["count"] for a in s.get("archetypes", [])},
    }
