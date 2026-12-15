"""Merge multiple machine audits (e.g. home MacBook + work MacBook) deterministically (v2)."""

from __future__ import annotations

from typing import Any

from .scorer import load_benchmarks, score_and_aggregate


def _repo_merge_key(ag: dict[str, Any], machine_label: str) -> str:
    root_commit = ag.get("git", {}).get("root_commit")
    if root_commit:
        return f"git:{root_commit}"
    return f"local:{machine_label}:{ag['name']}"


def _rank_tuple(ag: dict[str, Any]) -> tuple[int, float, str, str]:
    git = ag.get("git", {})
    commits = int(git.get("commit_count", ag.get("commit_count", 0)))
    score = float(ag.get("score", {}).get("total", 0.0))
    last_date = str(git.get("last_commit_date") or "")
    name = str(ag.get("name", ""))
    return (commits, score, last_date, name)


def merge_audits(audits: list[dict[str, Any]]) -> dict[str, Any]:
    """Merge audit payloads from multiple machines without losing identity or determinism."""
    if not audits:
        raise ValueError("At least one audit JSON is required to merge.")

    versions = {a.get("schema_version", "1.0") for a in audits}
    schema_version = sorted(versions)[-1]

    machines_by_label: dict[str, dict[str, Any]] = {}
    roots: list[str] = []
    repos_by_key: dict[str, dict[str, Any]] = {}
    assisted_by_name: dict[str, dict[str, Any]] = {}
    non_agents_by_name: dict[str, dict[str, Any]] = {}
    scanned_timestamps: list[str] = []

    merged_home: dict[str, Any] = {
        "present_ecosystems": set(),
        "skills_count": 0,
        "hooks_count": 0,
        "mcp_configs": 0,
        "session_logs_count": 0,
        "details": {},
    }
    has_home = False

    for audit in audits:
        if audit.get("scanned_at"):
            scanned_timestamps.append(str(audit["scanned_at"]))

        # Flatten machines properly so merging a previously merged audit preserves all real machines
        src_machines = audit.get("machines") or [audit.get("machine", {"label": "unknown", "os": "unknown", "arch": "unknown"})]
        for m in src_machines:
            lbl = m.get("label", "unknown")
            if lbl != "merged":
                machines_by_label[lbl] = m

        primary_machine_label = audit.get("machine", {}).get("label", "unknown")
        roots.extend(audit.get("roots", []))

        home = audit.get("home_ecosystem")
        if home:
            has_home = True
            merged_home["present_ecosystems"].update(home.get("present_ecosystems", []))
            merged_home["skills_count"] = max(merged_home["skills_count"], home.get("skills_count", 0))
            merged_home["hooks_count"] = max(merged_home["hooks_count"], home.get("hooks_count", 0))
            merged_home["mcp_configs"] = max(merged_home["mcp_configs"], home.get("mcp_configs", 0))
            merged_home["session_logs_count"] += home.get("session_logs_count", 0)
            for eco_name, det in home.get("details", {}).items():
                prev_det = merged_home["details"].get(eco_name, {"skills": 0, "hooks": 0, "mcp_configs": 0, "session_logs": 0})
                merged_home["details"][eco_name] = {
                    "skills": max(prev_det["skills"], det.get("skills", 0)),
                    "hooks": max(prev_det["hooks"], det.get("hooks", 0)),
                    "mcp_configs": max(prev_det["mcp_configs"], det.get("mcp_configs", 0)),
                    "session_logs": prev_det["session_logs"] + det.get("session_logs", 0),
                }

        for ag in audit.get("agents", []):
            m_lbl = ag.get("source_machine", primary_machine_label)
            key = _repo_merge_key(ag, m_lbl)
            tagged = {**ag, "source_machine": m_lbl}
            prev = repos_by_key.get(key)
            if prev is None or _rank_tuple(tagged) > _rank_tuple(prev):
                repos_by_key[key] = tagged

        for aa in audit.get("agent_assisted_repos", []):
            commits = aa.get("commit_count", aa.get("git", {}).get("commit_count", 0))
            assisted_by_name[aa["name"]] = {
                "name": aa["name"],
                "purpose_domain": aa.get("purpose_domain", "General"),
                "project_class": "agent-assisted-project",
                "git": {"commit_count": commits},
            }

        for na in audit.get("non_agent_repos", []):
            commits = na.get("commit_count", na.get("git", {}).get("commit_count", 0))
            non_agents_by_name[na["name"]] = {
                "name": na["name"],
                "purpose_domain": na.get("purpose_domain", "General"),
                "agent_confidence": na.get("agent_confidence", 0.0),
                "git": {"commit_count": commits},
            }

    agent_list = list(repos_by_key.values())
    agent_names = {a["name"] for a in agent_list}
    assisted_list = [aa for name, aa in assisted_by_name.items() if name not in agent_names]
    assisted_names = {a["name"] for a in assisted_list}
    non_agent_list = [na for name, na in non_agents_by_name.items() if name not in agent_names and name not in assisted_names]

    analyzed_merged = {
        "schema_version": schema_version,
        "scanned_at": max(scanned_timestamps) if scanned_timestamps else "1970-01-01T00:00:00+00:00",
        "machine": {"label": "merged", "os": "multi", "arch": "multi"},
        "machines": list(machines_by_label.values()),
        "roots": sorted(set(roots)),
        "home_ecosystem": (
            {
                **merged_home,
                "present_ecosystems": sorted(merged_home["present_ecosystems"]),
            }
            if has_home
            else None
        ),
        "repositories": agent_list + assisted_list + non_agent_list,
        "agent_entities": agent_list,
        "agent_assisted_repos": assisted_list,
        "non_agent_repos": non_agent_list,
    }
    return score_and_aggregate(analyzed_merged, load_benchmarks())
