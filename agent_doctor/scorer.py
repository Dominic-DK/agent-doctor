"""Deterministic 5-axis rubric scorer, bottom-up aggregator, and relative benchmark calculator (v2)."""

from __future__ import annotations

import json
import math
from pathlib import Path
from typing import Any

from .analyzer import ARCHETYPE_LABELS

DEFAULT_BENCHMARKS: dict[str, Any] = {
    "version": "seed-2026.1",
    "sample_size": 250,
    "is_seed": True,
    "overall": {"mean": 54.0, "std": 16.5},
    "archetypes": {
        "minimalist-loop": {"mean": 51.0, "std": 15.0},
        "harness-architect": {"mean": 62.0, "std": 14.5},
        "swarm-commander": {"mean": 57.0, "std": 16.0},
        "pipeline-operator": {"mean": 55.0, "std": 15.5},
        "bridge-toolsmith": {"mean": 56.0, "std": 15.0},
        "multi-channel-bot": {"mean": 49.0, "std": 17.5},
    },
}

USAGE_WEIGHTS: dict[str, float] = {
    "Active": 1.5,
    "Used": 1.2,
    "Experimental": 0.7,
    "Dormant": 0.4,
}


def _norm_cdf(x: float, mean: float, std: float) -> float:
    if std <= 0:
        return 50.0
    z = (x - mean) / (std * math.sqrt(2.0))
    return round(0.5 * (1.0 + math.erf(z)) * 100.0, 1)


def _grade_tier(score: float) -> str:
    if score >= 88:
        return "S"
    if score >= 76:
        return "A"
    if score >= 62:
        return "B"
    if score >= 46:
        return "C"
    return "D"


def _axis_score(checks: list[dict[str, Any]], max_points: float = 20.0) -> float:
    applicable = [c for c in checks if c["status"] != "N/A"]
    if not applicable:
        return round(max_points * 0.5, 1)
    total_weight = sum(c["weight"] for c in applicable)
    earned = 0.0
    for c in applicable:
        if c["status"] == "PASS":
            earned += c["weight"]
        elif c["status"] == "WARN":
            earned += c["weight"] * 0.5
    return round((earned / total_weight) * max_points, 1) if total_weight > 0 else 0.0


def score_agent(entity: dict[str, Any]) -> dict[str, Any]:
    """Score a single agent entity across 5 orthogonal axes (0-20 each, 0-100 total)."""
    sig = entity["signals"]
    caps = set(entity["capabilities"])
    git = entity["git"]
    code_files = max(1, entity.get("scanned_files", 1))

    # 1. Contract & Determinism (schemas, explicit I/O structure, deterministic test/eval gate — no overlap with recovery)
    schema_hits = sig.get("schema_contract", 0)
    test_count = len(entity["test_files"])
    contract_checks = [
        {
            "id": "schema_contract",
            "label": "입출력 스키마/타입 계약",
            "weight": 10,
            "status": "PASS" if schema_hits >= 2 else ("WARN" if schema_hits == 1 else "FAIL"),
            "detail": f"코드 스키마/타입 신호 {schema_hits}개 파일",
        },
        {
            "id": "deterministic_gate",
            "label": "결정론 검증/테스트 게이트",
            "weight": 10,
            "status": "PASS" if test_count >= 2 else ("WARN" if (test_count == 1 or sig.get("testing_eval", 0) >= 1) else "FAIL"),
            "detail": f"테스트 코드 파일 {test_count}개, 검증 신호 {sig.get('testing_eval', 0)}개",
        },
    ]

    # 2. Control & Safety (bounds, secret hygiene, side-effect & subagent guardrails — no double-counting)
    needs_side_effect_guard = "has-side-effects" in caps or "multi-ingress" in caps
    needs_subagent_bound = "spawns-subagents" in caps
    bounds_hits = sig.get("bounds_limits", 0)
    sub_limit_hits = sig.get("subagent_limits", 0)
    secret_hits = sig.get("hardcoded_secret_suspect", 0)

    control_checks = [
        {
            "id": "execution_bounds",
            "label": "실행 상한 (timeout/max_steps/budget)",
            "weight": 8,
            "status": "PASS" if bounds_hits >= 2 else ("WARN" if bounds_hits == 1 else "FAIL"),
            "detail": f"실행 상한 코드 신호 {bounds_hits}개 파일",
        },
        {
            "id": "secret_hygiene",
            "label": "시크릿 위생 (하드코딩 부재 및 .env 템플릿)",
            "weight": 6,
            "status": "FAIL" if secret_hits > 0 else ("PASS" if entity["has_env_example"] else "WARN"),
            "detail": "하드코딩 시크릿 의심 탐지" if secret_hits > 0 else (".env 템플릿 존재, 하드코딩 없음" if entity["has_env_example"] else "하드코딩 없음(.env.example 권장)"),
        },
        {
            "id": "side_effect_guardrail",
            "label": "부작용 가드레일 (dry-run/승인/멱등성)",
            "weight": 6,
            "status": (
                "N/A"
                if not needs_side_effect_guard
                else ("PASS" if sig.get("safety_guardrails", 0) >= 2 else ("WARN" if sig.get("safety_guardrails", 0) == 1 else "FAIL"))
            ),
            "detail": "부작용 표면 없음 (N/A)" if not needs_side_effect_guard else f"가드레일 코드 신호 {sig.get('safety_guardrails', 0)}개 파일",
        },
        {
            "id": "subagent_bounds",
            "label": "서브에이전트 깊이/팬아웃/예산 통제",
            "weight": 4,
            "status": (
                "N/A"
                if not needs_subagent_bound
                else ("PASS" if sub_limit_hits >= 2 else ("WARN" if sub_limit_hits == 1 else "FAIL"))
            ),
            "detail": "서브에이전트 스폰 없음 (N/A)" if not needs_subagent_bound else f"서브에이전트 상한 신호 {sub_limit_hits}개 파일",
        },
    ]

    # 3. Observability & Recovery (structured logging, error handling/recovery, docs)
    obs_hits = sig.get("observability", 0)
    err_hits = sig.get("error_handling", 0)
    err_ratio = err_hits / code_files
    obs_checks = [
        {
            "id": "structured_logging",
            "label": "구조화 로깅 및 실행 트레이스",
            "weight": 8,
            "status": "PASS" if obs_hits >= 2 else ("WARN" if (obs_hits == 1 or len(entity["runtime_artifacts"]) >= 1) else "FAIL"),
            "detail": f"로깅/트레이스 코드 신호 {obs_hits}개, 실행 아티팩트 {len(entity['runtime_artifacts'])}개",
        },
        {
            "id": "recovery_paths",
            "label": "명시적 에러 핸들링 및 복구 경로",
            "weight": 6,
            "status": "PASS" if (err_hits >= 2 and err_ratio >= 0.15) or err_hits >= 4 else ("WARN" if err_hits >= 1 else "FAIL"),
            "detail": f"에러/복구 코드 신호 {err_hits}개 파일 (비율 {round(err_ratio * 100)}%)",
        },
        {
            "id": "documentation",
            "label": "운영/설계 문서화 (README)",
            "weight": 6,
            "status": "PASS" if (entity["has_readme"] and len(entity["readme_summary"]) >= 30) else ("WARN" if entity["has_readme"] else "FAIL"),
            "detail": "README 및 개요 문서화 완료" if entity["has_readme"] else "README 없음",
        },
    ]

    # 4. Harness & Modularity
    harness_total = len(entity["harness_files"]) + len(entity["skill_files"]) + len(entity["hook_files"])
    harness_checks = [
        {
            "id": "harness_artifacts",
            "label": "하네스/스킬/훅 구조화",
            "weight": 10,
            "status": "PASS" if harness_total >= 2 else ("WARN" if harness_total == 1 else "FAIL"),
            "detail": f"지침 {len(entity['harness_files'])}, 스킬 {len(entity['skill_files'])}, 훅 {len(entity['hook_files'])}",
        },
        {
            "id": "packaging",
            "label": "패키징 및 실행 엔트리포인트",
            "weight": 10,
            "status": "PASS" if entity["has_packaging"] else ("WARN" if sig.get("ingress_cli", 0) > 0 else "FAIL"),
            "detail": "패키지 설정 존재" if entity["has_packaging"] else "패키지 매니페스트 없음",
        },
    ]

    # 5. Maturity & Usage
    maturity_checks = [
        {
            "id": "commit_history",
            "label": "지속적 개발/운영 이력",
            "weight": 8,
            "status": "PASS" if git["commit_count"] >= 15 else ("WARN" if git["commit_count"] >= 4 else "FAIL"),
            "detail": f"총 커밋 {git['commit_count']}회 (최근 30일 {git['commits_30d']}회)",
        },
        {
            "id": "runtime_evidence",
            "label": "실제 실행/사용 흔적",
            "weight": 6,
            "status": "PASS" if (entity["usage_status"] in ("Active", "Used") or len(entity["runtime_artifacts"]) >= 1) else ("WARN" if entity["usage_status"] == "Experimental" else "FAIL"),
            "detail": f"사용 상태: {entity['usage_status']}, 아티팩트 {len(entity['runtime_artifacts'])}개",
        },
        {
            "id": "maturity_stage",
            "label": "시스템 완성도 등급",
            "weight": 6,
            "status": "PASS" if entity["maturity_stage"] == "Production System" else ("WARN" if entity["maturity_stage"] == "Active Tool" else "FAIL"),
            "detail": f"단계: {entity['maturity_stage']}",
        },
    ]

    axes = {
        "contract_determinism": _axis_score(contract_checks),
        "control_safety": _axis_score(control_checks),
        "observability_recovery": _axis_score(obs_checks),
        "harness_modularity": _axis_score(harness_checks),
        "maturity_usage": _axis_score(maturity_checks),
    }
    total_score = round(sum(axes.values()), 1)
    all_checks = contract_checks + control_checks + obs_checks + harness_checks + maturity_checks

    recommendations = [
        f"[{c['label']}] 보강 필요 — {c['detail']}"
        for c in all_checks
        if c["status"] == "FAIL"
    ][:4]

    return {
        "total": total_score,
        "tier": _grade_tier(total_score),
        "axes": axes,
        "checks": all_checks,
        "recommendations": recommendations,
    }


def load_benchmarks(path: Path | None = None) -> dict[str, Any]:
    if path and path.is_file():
        try:
            return json.loads(path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            pass
    default_file = Path(__file__).resolve().parent.parent / "docs" / "benchmarks.json"
    if default_file.is_file():
        try:
            return json.loads(default_file.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            pass
    return DEFAULT_BENCHMARKS


def score_and_aggregate(analyzed: dict[str, Any], benchmarks: dict[str, Any] | None = None) -> dict[str, Any]:
    """Score every agent entity and compute bottom-up portfolio & relative benchmark summary."""
    bench = benchmarks or load_benchmarks()
    scored_agents: list[dict[str, Any]] = []

    for entity in analyzed["agent_entities"]:
        sc = score_agent(entity)
        arch = entity["archetype"]
        arch_dist = bench["archetypes"].get(arch, bench["overall"])
        pct = _norm_cdf(sc["total"], arch_dist["mean"], arch_dist["std"])
        sc["archetype_percentile"] = pct
        sc["archetype_top_percent"] = round(max(0.1, 100.0 - pct), 1)
        scored_agents.append({**entity, "score": sc})

    scored_agents.sort(key=lambda x: (-x["score"]["total"], x["name"]))

    by_archetype: dict[str, dict[str, Any]] = {}
    for ag in scored_agents:
        arch = ag["archetype"]
        bucket = by_archetype.setdefault(
            arch,
            {
                "archetype": arch,
                "label": ARCHETYPE_LABELS.get(arch, arch),
                "count": 0,
                "scores": [],
                "agents": [],
            },
        )
        bucket["count"] += 1
        bucket["scores"].append(ag["score"]["total"])
        bucket["agents"].append(
            {
                "name": ag["name"],
                "score": ag["score"]["total"],
                "tier": ag["score"]["tier"],
                "usage_status": ag["usage_status"],
                "maturity_stage": ag["maturity_stage"],
                "purpose_domain": ag["purpose_domain"],
            }
        )

    archetype_summary: list[dict[str, Any]] = []
    for arch, bucket in by_archetype.items():
        avg = round(sum(bucket["scores"]) / len(bucket["scores"]), 1)
        archetype_summary.append(
            {
                "archetype": arch,
                "label": bucket["label"],
                "count": bucket["count"],
                "avg_score": avg,
                "max_score": max(bucket["scores"]),
                "min_score": min(bucket["scores"]),
                "agents": bucket["agents"],
            }
        )
    archetype_summary.sort(key=lambda x: (-x["count"], -x["avg_score"]))

    if scored_agents:
        weighted_sum = 0.0
        weight_total = 0.0
        axis_totals = {
            "contract_determinism": 0.0,
            "control_safety": 0.0,
            "observability_recovery": 0.0,
            "harness_modularity": 0.0,
            "maturity_usage": 0.0,
        }
        for ag in scored_agents:
            w = USAGE_WEIGHTS.get(ag["usage_status"], 1.0)
            weighted_sum += ag["score"]["total"] * w
            weight_total += w
            for ax in axis_totals:
                axis_totals[ax] += ag["score"]["axes"][ax] * w
        base_score = weighted_sum / weight_total
        overall_axes = {ax: round(val / weight_total, 1) for ax, val in axis_totals.items()}
    else:
        base_score = 0.0
        overall_axes = {
            "contract_determinism": 0.0,
            "control_safety": 0.0,
            "observability_recovery": 0.0,
            "harness_modularity": 0.0,
            "maturity_usage": 0.0,
        }

    home_bonus = 0.0
    home_eco = analyzed.get("home_ecosystem")
    if home_eco:
        if home_eco.get("skills_count", 0) >= 5:
            home_bonus += 2.0
        elif home_eco.get("skills_count", 0) >= 1:
            home_bonus += 1.0
        if home_eco.get("hooks_count", 0) >= 2:
            home_bonus += 1.5
        if len(home_eco.get("present_ecosystems", [])) >= 2:
            home_bonus += 1.5
    home_bonus = min(5.0, home_bonus)

    overall_score = round(min(100.0, base_score + home_bonus), 1)
    primary_archetype = archetype_summary[0]["archetype"] if archetype_summary else "minimalist-loop"

    overall_pct = _norm_cdf(overall_score, bench["overall"]["mean"], bench["overall"]["std"])
    arch_dist = bench["archetypes"].get(primary_archetype, bench["overall"])
    primary_arch_pct = _norm_cdf(overall_score, arch_dist["mean"], arch_dist["std"])

    cap_counts: dict[str, int] = {}
    for ag in scored_agents:
        for cap in ag["capabilities"]:
            cap_counts[cap] = cap_counts.get(cap, 0) + 1

    total_agent_units = sum(max(1, len(ag.get("agent_units", []))) for ag in scored_agents)

    summary = {
        "total_repos_scanned": len(analyzed["repositories"]),
        "agent_projects_count": len(scored_agents),
        "total_agent_units": total_agent_units,
        "agent_assisted_count": len(analyzed.get("agent_assisted_repos", [])),
        "non_agent_repos_count": len(analyzed["non_agent_repos"]),
        "overall_score": overall_score,
        "overall_tier": _grade_tier(overall_score),
        "home_ecosystem_bonus": home_bonus,
        "overall_axes": overall_axes,
        "primary_archetype": primary_archetype,
        "primary_archetype_label": ARCHETYPE_LABELS.get(primary_archetype, primary_archetype),
        "relative": {
            "benchmark_version": bench.get("version", "seed"),
            "benchmark_is_seed": bench.get("is_seed", True),
            "sample_size": bench.get("sample_size", 0),
            "overall_percentile": overall_pct,
            "overall_top_percent": round(max(0.1, 100.0 - overall_pct), 1),
            "archetype_percentile": primary_arch_pct,
            "archetype_top_percent": round(max(0.1, 100.0 - primary_arch_pct), 1),
        },
        "archetypes": archetype_summary,
        "capabilities": dict(sorted(cap_counts.items(), key=lambda x: -x[1])),
    }

    return {
        "schema_version": analyzed["schema_version"],
        "scanned_at": analyzed["scanned_at"],
        "machine": analyzed["machine"],
        "machines": analyzed.get("machines", [analyzed["machine"]]),
        "roots": analyzed["roots"],
        "home_ecosystem": home_eco,
        "summary": summary,
        "agents": scored_agents,
        "agent_assisted_repos": [
            {
                "name": r["name"],
                "purpose_domain": r["purpose_domain"],
                "project_class": r.get("project_class", "agent-assisted-project"),
                "commit_count": r.get("git", {}).get("commit_count", r.get("commit_count", 0)),
            }
            for r in analyzed.get("agent_assisted_repos", [])
        ],
        "non_agent_repos": [
            {
                "name": r["name"],
                "purpose_domain": r["purpose_domain"],
                "agent_confidence": r["agent_confidence"],
                "commit_count": r.get("git", {}).get("commit_count", r.get("commit_count", 0)),
            }
            for r in analyzed["non_agent_repos"]
        ],
    }
