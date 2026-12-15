"""Merge multiple machine/root candidate mines with content-hash & mirror deduplication (v5.0)."""

from __future__ import annotations

from typing import Any


def _candidate_merge_key(cand: dict[str, Any], machine_label: str) -> str:
    kind = cand.get("kind", "")
    if kind == "daemon-agent":
        return f"daemon:{machine_label}:{cand['agent_name']}"
    chash = cand.get("content_hash")
    if kind in ("code-agent", "mcp-server", "hook-mod") and chash:
        return f"code:{kind}:{cand['agent_name']}:{chash}"
    if kind == "declarative-agent":
        root_c = cand.get("repo_root_commit")
        # Deduplicate .claude/agents/X.md vs .codex/agents/X.toml mirrors inside the same repo
        repo_id = f"git:{root_c}" if root_c else f"local:{cand['repo_name']}"
        return f"decl:{repo_id}:{cand['agent_name'].lower()}"
    root_commit = cand.get("repo_root_commit")
    if root_commit:
        return f"git:{root_commit}::{cand['rel_path']}"
    return f"local:{machine_label}::{cand['repo_name']}::{cand['rel_path']}"


def _rank_candidate(cand: dict[str, Any]) -> tuple[int, int, str, int]:
    fg = cand.get("file_git", {})
    has_git = 1 if cand.get("repo_root_commit") else 0
    return (has_git, int(fg.get("commits", 0)), str(fg.get("last_commit") or ""), int(cand.get("lines", 0)))


def merge_mined(mined_list: list[dict[str, Any]]) -> dict[str, Any]:
    """Merge multiple candidates.json payloads deterministically while summing cross-machine spawn counts."""
    if not mined_list:
        raise ValueError("At least one candidates.json is required to merge.")

    machines_by_label: dict[str, dict[str, Any]] = {}
    cands_by_key: dict[str, dict[str, Any]] = {}
    timestamps: list[str] = []

    merged_home: dict[str, Any] = {
        "present_ecosystems": set(),
        "skills_count": 0,
        "hooks_count": 0,
        "mcp_configs": 0,
        "session_logs_count": 0,
        "details": {},
    }
    has_home = False

    for payload in mined_list:
        if payload.get("scanned_at"):
            timestamps.append(str(payload["scanned_at"]))

        src_machines = payload.get("machines") or [payload.get("machine", {"label": "unknown", "os": "unknown", "arch": "unknown"})]
        for m in src_machines:
            lbl = m.get("label", "unknown")
            if lbl != "merged":
                machines_by_label[lbl] = m

        m_label = payload.get("machine", {}).get("label", "unknown")
        he = payload.get("home_ecosystem")
        if he:
            has_home = True
            merged_home["present_ecosystems"].update(he.get("present_ecosystems", []))
            merged_home["skills_count"] = max(merged_home["skills_count"], he.get("skills_count", 0))
            merged_home["hooks_count"] = max(merged_home["hooks_count"], he.get("hooks_count", 0))
            merged_home["mcp_configs"] = max(merged_home["mcp_configs"], he.get("mcp_configs", 0))
            merged_home["session_logs_count"] += he.get("session_logs_count", 0)

        for cand in payload.get("candidates", []):
            src_m = cand.get("source_machine", m_label)
            key = _candidate_merge_key(cand, src_m)
            tagged = {**cand, "source_machine": src_m}
            prev = cands_by_key.get(key)
            if prev is None:
                cands_by_key[key] = tagged
            else:
                # Sum spawn_count only when merging from a different machine; keep max on same-machine mirror
                if prev.get("source_machine") != src_m:
                    combined_spawns = int(prev.get("spawn_count", 0)) + int(tagged.get("spawn_count", 0))
                else:
                    combined_spawns = max(int(prev.get("spawn_count", 0)), int(tagged.get("spawn_count", 0)))
                winner = tagged if _rank_candidate(tagged) > _rank_candidate(prev) else prev
                cands_by_key[key] = {**winner, "spawn_count": combined_spawns}

    return {
        "schema_version": "5.0",
        "scanned_at": max(timestamps) if timestamps else "1970-01-01T00:00:00+00:00",
        "machine": {"label": "merged", "os": "multi", "arch": "multi"},
        "machines": list(machines_by_label.values()),
        "home_ecosystem": (
            {**merged_home, "present_ecosystems": sorted(merged_home["present_ecosystems"])}
            if has_home
            else None
        ),
        "candidates": list(cands_by_key.values()),
    }
