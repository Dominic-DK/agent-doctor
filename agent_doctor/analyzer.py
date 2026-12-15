"""Classify discovered repositories into agent entities, capabilities, archetypes, and inferred purpose (v2)."""

from __future__ import annotations

import datetime as dt
from typing import Any

ARCHETYPE_LABELS: dict[str, str] = {
    "minimalist-loop": "Minimalist Loop",
    "harness-architect": "Harness Architect",
    "swarm-commander": "Swarm Commander",
    "pipeline-operator": "Pipeline Operator",
    "bridge-toolsmith": "Bridge & Toolsmith",
    "multi-channel-bot": "Multi-Channel Bot",
}


def _days_since(iso_str: str | None) -> int | None:
    if not iso_str:
        return None
    try:
        parsed = dt.datetime.fromisoformat(iso_str.replace("Z", "+00:00"))
        if parsed.tzinfo is None:
            parsed = parsed.replace(tzinfo=dt.timezone.utc)
        delta = dt.datetime.now(tz=dt.timezone.utc) - parsed
        return max(0, delta.days)
    except ValueError:
        return None


def _detect_capabilities(repo: dict[str, Any]) -> list[str]:
    sig = repo["signals"]
    caps: list[str] = []

    if sig.get("agent_loop", 0) > 0 or (sig.get("ingress_cli", 0) > 0 and sig.get("llm_sdk", 0) > 0):
        caps.append("single-loop")
    if sig.get("llm_sdk", 0) > 0 or sig.get("mcp_signal", 0) > 0:
        caps.append("has-tools")
    if sig.get("side_effects", 0) > 0:
        caps.append("has-side-effects")
    if sig.get("subagent_spawn", 0) > 0:
        caps.append("spawns-subagents")
    if sig.get("ingress_messaging", 0) > 0 or (sig.get("ingress_server", 0) > 0 and sig.get("ingress_schedule", 0) > 0):
        caps.append("multi-ingress")
    if repo["harness_files"] or repo["skill_files"] or repo["hook_files"]:
        caps.append("harness-governed")
    if sig.get("ingress_schedule", 0) > 0 or repo["purpose_domain"] in ("Media & Content Automation", "GPU & ML Pipeline"):
        caps.append("pipeline-workflow")
    if sig.get("mcp_signal", 0) > 0:
        caps.append("mcp-bridge")

    return sorted(set(caps))


def _classify_agent_relevance(repo: dict[str, Any], caps: list[str]) -> tuple[bool, str, float, list[str]]:
    """Distinguish true agent runtime/callable infra from ordinary apps merely built with agents."""
    sig = repo["signals"]
    reasons: list[str] = []

    has_app_marker = len(repo.get("app_markers", [])) > 0
    hook_code_cnt = len(repo.get("hook_code_files", []))
    mcp_impl_cnt = sig.get("mcp_server_impl", 0)
    loop_cnt = sig.get("agent_loop", 0)
    sub_cnt = sig.get("subagent_spawn", 0)
    llm_cnt = sig.get("llm_sdk", 0)
    msg_cnt = sig.get("ingress_messaging", 0)
    harness_cnt = len(repo["harness_files"]) + len(repo["skill_files"]) + len(repo["hook_files"])

    # 1) True agent runtime: executes an agent loop, spawns subagents, or runs a messaging bot with LLM
    is_runtime_agent = (
        loop_cnt >= 1
        or sub_cnt >= 2
        or (llm_cnt >= 1 and msg_cnt >= 1)
        or (llm_cnt >= 2 and not has_app_marker and (sig.get("ingress_cli", 0) >= 1 or sig.get("ingress_schedule", 0) >= 1))
    )

    # 2) Callable agent infra: MCP server implementation, executable hooks/mods, or dedicated governance harness with code/hooks
    is_callable_infra = (
        mcp_impl_cnt >= 1
        or (hook_code_cnt >= 1 and not has_app_marker)
        or (repo["purpose_domain"] == "Knowledge & Governance Harness" and (hook_code_cnt >= 1 or loop_cnt >= 1 or len(repo["harness_files"]) >= 1) and repo["scanned_files"] >= 2 and not has_app_marker)
    )

    # Consumer/web/mobile apps without MCP server impl or real agent loop are NOT agents themselves
    if has_app_marker and mcp_impl_cnt == 0 and loop_cnt == 0 and not (llm_cnt >= 1 and msg_cnt >= 1):
        is_runtime_agent = False
        is_callable_infra = False

    # Build explicit evidence file list so users can immediately see WHERE the agent lives
    sf = repo.get("signal_files", {})
    evidence_paths: list[str] = []
    for key in ("agent_loop", "mcp_server_impl", "subagent_spawn", "llm_sdk"):
        for p in sf.get(key, [])[:2]:
            if p not in evidence_paths:
                evidence_paths.append(p)
    for p in repo.get("hook_code_files", [])[:2]:
        if p not in evidence_paths:
            evidence_paths.append(p)

    # Never classify as agent if there is zero concrete code evidence
    if not evidence_paths:
        is_runtime_agent = False
        is_callable_infra = False

    if is_runtime_agent:
        project_class = "agent-runtime"
    elif is_callable_infra:
        project_class = "agent-callable-infra"
    elif llm_cnt > 0 or harness_cnt > 0 or sig.get("mcp_signal", 0) > 0:
        project_class = "agent-assisted-project"
    else:
        project_class = "plain-project"

    score = 0.0
    if loop_cnt > 0:
        score += 0.45
        reasons.append(f"에이전트 실행 루프 ({loop_cnt}개 코드 파일)")
    if mcp_impl_cnt > 0:
        score += 0.45
        reasons.append(f"MCP 서버 구현체 ({mcp_impl_cnt}개 코드 파일)")
    if sub_cnt > 0:
        score += 0.30
        reasons.append(f"서브에이전트/워커 스폰 ({sub_cnt}개 코드 파일)")
    if llm_cnt > 0:
        score += 0.25
        reasons.append(f"LLM SDK 호출 ({llm_cnt}개 코드 파일)")
    if hook_code_cnt > 0:
        score += 0.35
        reasons.append(f"실행형 훅/모드 코드 ({hook_code_cnt}개 파일)")
    if msg_cnt > 0:
        score += 0.20
        reasons.append(f"메시징/웹훅 인그레스 ({msg_cnt}개 코드 파일)")
    if has_app_marker and project_class == "agent-assisted-project":
        reasons.append(f"일반 앱/웹 본체 감지 ({', '.join(repo.get('app_markers', [])[:2])}) — 에이전트 자체 아님")

    is_agent = project_class in ("agent-runtime", "agent-callable-infra")
    confidence = min(1.0, round(score, 2))
    return is_agent, project_class, confidence, reasons, evidence_paths[:4]


def _classify_archetype(repo: dict[str, Any], caps: list[str]) -> str:
    sig = repo["signals"]
    domain = repo["purpose_domain"]

    # 1. Pipeline Operator takes precedence for clear media/ML/content/ERP automation pipelines
    if domain in ("Media & Content Automation", "GPU & ML Pipeline") and sig.get("subagent_spawn", 0) < 3:
        return "pipeline-operator"

    # 2. Multi-Channel Bot: strong messaging/webhook ingress
    if "multi-ingress" in caps and sig.get("ingress_messaging", 0) >= 2:
        return "multi-channel-bot"

    # 3. Swarm Commander: multi-agent / subagent orchestration
    if "spawns-subagents" in caps and sig.get("subagent_spawn", 0) >= 2:
        return "swarm-commander"

    # 4. Harness Architect: governance/wiki/hooks/skills systems
    if "harness-governed" in caps and (
        domain == "Knowledge & Governance Harness"
        or len(repo["hook_files"]) >= 1
        or len(repo["skill_files"]) >= 2
    ):
        return "harness-architect"

    # 5. Bridge & Toolsmith: dedicated MCP servers, relays, and device/messaging bridges
    if domain == "Messaging & Device Bridge" or ("mcp-bridge" in caps and sig.get("mcp_signal", 0) >= 1):
        return "bridge-toolsmith"

    # 6. Pipeline workflow fallback
    if "pipeline-workflow" in caps:
        return "pipeline-operator"

    return "minimalist-loop"


def _infer_usage_and_maturity(repo: dict[str, Any]) -> tuple[str, str]:
    git = repo["git"]
    commits = git["commit_count"]
    commits_30d = git["commits_30d"]
    days_commit = _days_since(git["last_commit_date"])
    days_mod = _days_since(repo["last_modified"])
    recent_days = days_commit if days_commit is not None else days_mod
    has_artifacts = len(repo["runtime_artifacts"]) > 0
    has_tests = len(repo["test_files"]) > 0
    has_pkg = repo["has_packaging"]

    # Check recency FIRST so abandoned old repos are not misclassified as Active/Used
    if recent_days is not None and recent_days > 120:
        usage = "Dormant"
        maturity = "Archived / Dormant"
        return usage, maturity

    if commits_30d >= 5 or (recent_days is not None and recent_days <= 14 and (commits >= 5 or has_artifacts)):
        usage = "Active"
    elif (recent_days is not None and recent_days <= 60) and (commits >= 5 or has_artifacts):
        usage = "Used"
    elif commits >= 2 or repo["scanned_files"] >= 4:
        usage = "Experimental"
    else:
        usage = "Dormant"

    if commits >= 20 and has_pkg and (has_tests or has_artifacts) and repo["has_readme"]:
        maturity = "Production System"
    elif commits >= 6 and (has_pkg or repo["has_readme"] or has_artifacts):
        maturity = "Active Tool"
    else:
        maturity = "Prototype"

    return usage, maturity


def _infer_purpose(repo: dict[str, Any], archetype: str) -> str:
    if repo["readme_title"] and repo["readme_summary"]:
        return f"{repo['readme_title']} — {repo['readme_summary']}"
    if repo["readme_title"]:
        return repo["readme_title"]
    if repo["readme_summary"]:
        return repo["readme_summary"]
    return f"{repo['purpose_domain']} 영역의 {ARCHETYPE_LABELS.get(archetype, archetype)} 구현체로 추정"


def analyze_discovery(discovery: dict[str, Any]) -> dict[str, Any]:
    """Enrich discovery payload with agent classification, capabilities, archetype, usage, and purpose."""
    analyzed_repos: list[dict[str, Any]] = []
    agent_entities: list[dict[str, Any]] = []
    assisted_repos: list[dict[str, Any]] = []
    non_agent_repos: list[dict[str, Any]] = []

    for repo in discovery["repositories"]:
        caps = _detect_capabilities(repo)
        is_agent, project_class, confidence, reasons, evidence_paths = _classify_agent_relevance(repo, caps)
        archetype = _classify_archetype(repo, caps)
        usage, maturity = _infer_usage_and_maturity(repo)
        inferred_purpose = _infer_purpose(repo, archetype)

        enriched = {
            **repo,
            "is_agent_project": is_agent,
            "project_class": project_class,
            "agent_confidence": confidence,
            "detection_reasons": reasons,
            "evidence_paths": evidence_paths,
            "capabilities": caps,
            "archetype": archetype,
            "archetype_label": ARCHETYPE_LABELS[archetype],
            "usage_status": usage,
            "maturity_stage": maturity,
            "inferred_purpose": inferred_purpose,
        }
        analyzed_repos.append(enriched)
        if is_agent:
            agent_entities.append(enriched)
        elif project_class == "agent-assisted-project":
            assisted_repos.append(enriched)
        else:
            non_agent_repos.append(enriched)

    return {
        **discovery,
        "repositories": analyzed_repos,
        "agent_entities": agent_entities,
        "agent_assisted_repos": assisted_repos,
        "non_agent_repos": non_agent_repos,
    }
