"""Whitelist-based NDA anonymization and independent value-level leak verification (v4.0)."""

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

STANDARD_ENUM_VALUES = {
    "nda", "pass", "warn", "fail", "n/a",
    "active", "used", "experimental", "dormant",
    "code-agent", "declarative-agent", "mcp-server", "hook-mod", "daemon-agent",
    "minimalist-loop", "harness-architect", "swarm-commander",
    "pipeline-operator", "bridge-toolsmith", "multi-channel-bot",
    "minimalist loop", "harness architect", "swarm commander",
    "pipeline operator", "bridge & toolsmith", "multi-channel bot",
    "bounds_rules", "io_contract", "model_tools", "role_clarity", "repo_docs",
    "spec_depth", "unit_test", "schema_contract", "execution_bounds",
    "secret_hygiene", "guardrails", "observability", "error_handling",
    "implementation_depth", "file_commits", "activity", "verification",
    "claude", "agents", "gemini", "codex",
}


def _scrub_text(text: str) -> str:
    text = SECRET_RE.sub("[REDACTED_SECRET]", text)
    text = GIT_URL_RE.sub("[REDACTED_URL]", text)
    text = EMAIL_RE.sub("[REDACTED_EMAIL]", text)
    text = PATH_RE.sub("[REDACTED_PATH]", text)
    return text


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
    """Produce a strictly whitelisted NDA-safe copy of a v4.0 audit payload."""
    forbidden: list[str] = []

    for m in audit.get("machines", [audit.get("machine", {})]):
        lbl = str(m.get("label", ""))
        if lbl and lbl.lower() not in ("local-machine", "merged", "unknown") and len(lbl) >= 3:
            forbidden.append(lbl)

    repo_alias_map: dict[str, str] = {}
    agent_alias_map: dict[str, str] = {}

    nda_agents: list[dict[str, Any]] = []
    for idx, ag in enumerate(audit.get("agents", []), start=1):
        rname = str(ag.get("repo_name", ""))
        if rname not in repo_alias_map:
            repo_alias_map[rname] = f"Project-{len(repo_alias_map) + 1:02d}"
            if len(rname) >= 3 and rname.lower() not in STANDARD_ENUM_VALUES:
                forbidden.append(rname)
        r_alias = repo_alias_map[rname]
        a_alias = f"Agent-{idx:03d}"
        cid = str(ag.get("candidate_id", f"{rname}::{idx}"))
        agent_alias_map[cid] = a_alias

        orig_ag_name = str(ag.get("agent_name", ""))
        if len(orig_ag_name) >= 4 and orig_ag_name.lower() not in STANDARD_ENUM_VALUES:
            forbidden.append(orig_ag_name)

        nda_agents.append(
            {
                "candidate_id": f"{r_alias}::{a_alias}",
                "agent_name": a_alias,
                "repo_name": r_alias,
                "rel_path": f"{a_alias}",
                "kind": str(ag.get("kind", "code-agent")),
                "kind_label": str(ag.get("kind_label", "")),
                "archetype": str(ag.get("archetype", "minimalist-loop")),
                "archetype_label": str(ag.get("archetype_label", "")),
                "role_summary": f"{ag.get('archetype_label', '')} · {ag.get('kind_label', '')}",
                "usage_status": str(ag.get("usage_status", "")),
                "lines": ag.get("lines", 0),
                "has_unit_test": bool(ag.get("has_unit_test")),
                "file_git": {"commits": ag.get("file_git", {}).get("commits", 0), "commits_30d": ag.get("file_git", {}).get("commits_30d", 0)},
                "score": _whitelist_score(ag.get("score", {})),
            }
        )

    nda_by_repo: dict[str, list[dict[str, Any]]] = {}
    for ag in nda_agents:
        nda_by_repo.setdefault(ag["repo_name"], []).append(ag)

    nda_repos = [
        {
            "repo_name": r_alias,
            "agent_count": len(ags),
            "avg_score": round(sum(a["score"]["total"] for a in ags) / len(ags), 1),
            "max_score": max(a["score"]["total"] for a in ags),
            "kinds": {k: sum(1 for a in ags if a["kind"] == k) for k in sorted({a["kind"] for a in ags})},
            "agents": ags,
        }
        for r_alias, ags in sorted(nda_by_repo.items(), key=lambda x: (-len(x[1]), x[0]))
    ]

    raw_s = audit.get("summary", {})
    safe_archetypes = []
    for a in raw_s.get("archetypes", []):
        safe_archetypes.append(
            {
                "archetype": str(a.get("archetype", "")),
                "label": str(a.get("label", "")),
                "count": a.get("count", 0),
                "avg_score": a.get("avg_score", 0.0),
                "max_score": a.get("max_score", 0.0),
                "min_score": a.get("min_score", 0.0),
            }
        )

    nda_summary = {
        "total_agents_count": raw_s.get("total_agents_count", 0),
        "repos_with_agents_count": raw_s.get("repos_with_agents_count", 0),
        "excluded_candidates_count": raw_s.get("excluded_candidates_count", 0),
        "judged_by_agent": bool(raw_s.get("judged_by_agent", False)),
        "overall_score": raw_s.get("overall_score", 0.0),
        "overall_tier": str(raw_s.get("overall_tier", "D")),
        "home_ecosystem_bonus": raw_s.get("home_ecosystem_bonus", 0.0),
        "overall_axes": dict(raw_s.get("overall_axes", {})),
        "primary_archetype": str(raw_s.get("primary_archetype", "")),
        "primary_archetype_label": str(raw_s.get("primary_archetype_label", "")),
        "relative": dict(raw_s.get("relative", {})),
        "kinds": list(raw_s.get("kinds", [])),
        "archetypes": safe_archetypes,
    }

    he = audit.get("home_ecosystem")
    nda_payload: dict[str, Any] = {
        "schema_version": "4.0",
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
        "repos": nda_repos,
        "agents": nda_agents,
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
            low_val.startswith(prefix) for prefix in ("bridge & toolsmith", "minimalist loop", "harness architect", "swarm commander", "pipeline operator", "multi-channel bot")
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
        "total_agents_count": s["total_agents_count"],
        "kind_counts": {k["kind"]: k["count"] for k in s.get("kinds", [])},
        "archetype_counts": {a["archetype"]: a["count"] for a in s.get("archetypes", [])},
    }
