"""Stage 3 (v4.0): Individual agent-unit 5-axis scorer and bottom-up aggregator."""

from __future__ import annotations

import datetime as dt
import json
import math
from pathlib import Path
from typing import Any

ARCHETYPE_LABELS: dict[str, str] = {
    "minimalist-loop": "Minimalist Loop",
    "harness-architect": "Harness Architect",
    "swarm-commander": "Swarm Commander",
    "pipeline-operator": "Pipeline Operator",
    "bridge-toolsmith": "Bridge & Toolsmith",
    "multi-channel-bot": "Multi-Channel Bot",
}

KIND_LABELS: dict[str, str] = {
    "code-agent": "코드 에이전트",
    "declarative-agent": "선언형 에이전트 (.md/.toml)",
    "mcp-server": "MCP 서버",
    "hook-mod": "실행형 훅/모드",
    "daemon-agent": "상시 데몬/스케줄",
}

DEFAULT_BENCHMARKS: dict[str, Any] = {
    "version": "seed-2026.4",
    "sample_size": 250,
    "is_seed": True,
    "overall": {"mean": 56.0, "std": 16.0},
    "archetypes": {
        "minimalist-loop": {"mean": 52.0, "std": 15.0},
        "harness-architect": {"mean": 62.0, "std": 14.5},
        "swarm-commander": {"mean": 58.0, "std": 15.5},
        "pipeline-operator": {"mean": 56.0, "std": 15.0},
        "bridge-toolsmith": {"mean": 57.0, "std": 15.0},
        "multi-channel-bot": {"mean": 50.0, "std": 17.0},
    },
}

USAGE_WEIGHTS: dict[str, float] = {
    "Active": 1.5,
    "Used": 1.2,
    "Experimental": 0.8,
    "Dormant": 0.45,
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


def _days_since(iso_str: str | None) -> int | None:
    if not iso_str:
        return None
    try:
        parsed = dt.datetime.fromisoformat(iso_str.replace("Z", "+00:00"))
        if parsed.tzinfo is None:
            parsed = parsed.replace(tzinfo=dt.timezone.utc)
        return max(0, (dt.datetime.now(tz=dt.timezone.utc) - parsed).days)
    except ValueError:
        return None


def _axis_score(checks: list[dict[str, Any]], max_points: float = 20.0) -> float:
    applicable = [c for c in checks if c["status"] != "N/A"]
    if not applicable:
        return round(max_points * 0.5, 1)
    total_w = sum(c["weight"] for c in applicable)
    earned = sum(c["weight"] * (1.0 if c["status"] == "PASS" else 0.5 if c["status"] == "WARN" else 0.0) for c in applicable)
    return round((earned / total_w) * max_points, 1) if total_w > 0 else 0.0


def _infer_usage(file_git: dict[str, Any]) -> str:
    commits = file_git.get("commits", 0)
    c30 = file_git.get("commits_30d", 0)
    days = _days_since(file_git.get("last_commit"))
    if days is not None and days > 120:
        return "Dormant"
    if c30 >= 2 or (days is not None and days <= 14 and commits >= 2):
        return "Active"
    if commits >= 2 or (days is not None and days <= 45):
        return "Used"
    return "Experimental"


def _default_archetype(cand: dict[str, Any]) -> str:
    kind = cand["kind"]
    sig = cand.get("signals", {})
    low_repo = cand["repo_name"].lower()
    low_path = cand["rel_path"].lower()
    if kind == "daemon-agent":
        return "multi-channel-bot" if sig.get("messaging_ingress") else "pipeline-operator"
    if kind == "mcp-server":
        return "bridge-toolsmith"
    if kind == "hook-mod":
        return "harness-architect"
    if sig.get("messaging_ingress"):
        return "multi-channel-bot"
    if sig.get("subagent_spawn") or kind == "declarative-agent":
        if any(k in low_repo or k in low_path for k in ("newsroom", "dealer", "reelforge", "shorts", "colab", "cupa")):
            return "pipeline-operator"
        return "swarm-commander" if kind == "code-agent" else "harness-architect"
    if any(k in low_repo or k in low_path for k in ("reelforge", "shorts", "dealer", "colab", "cupa", "pipeline")):
        return "pipeline-operator"
    return "minimalist-loop"


def _default_role_summary(cand: dict[str, Any]) -> str:
    """Extract clean human-readable role description (never raw shebangs or YAML key headers)."""
    snippet = cand.get("snippet", "")
    # 1) Prefer explicit YAML/TOML description field
    for ln in snippet.splitlines():
        stripped = ln.strip()
        low = stripped.lower()
        if low.startswith(("description:", "description =")):
            val = stripped.split(":", 1)[1] if ":" in stripped else stripped.split("=", 1)[1]
            val = val.strip().strip("\"'")
            if len(val) >= 6:
                return val[:120]

    # 2) Otherwise pick first meaningful prose/docstring/comment line
    skip_prefixes = (
        "#!", "!/", "---", "name:", "name =", "model:", "model =", "tools:", "tools =",
        "import ", "from ", "const ", "let ", "var ", "export ", "def ", "class ", "async ",
        "license:", "version:", "sandbox", "reasoning_effort", "```",
    )
    for ln in snippet.splitlines():
        raw = ln.strip()
        if any(raw.lower().startswith(p) for p in skip_prefixes):
            continue
        clean = raw.lstrip("#\"'/*-> ").rstrip("\"'")
        if len(clean) >= 14 and not clean.startswith(("{", "}", "[", "]", "http", "//", "!/")):
            return clean[:120]
    return f"{cand['repo_name']} 내부 {KIND_LABELS.get(cand['kind'], cand['kind'])} ({cand['agent_name']})"


def score_single_agent(cand: dict[str, Any], usage: str) -> dict[str, Any]:
    """Score one individual agent entity (code/MCP/hook or declarative) across 5 axes (0-100)."""
    kind = cand["kind"]
    sig = cand.get("signals", {})
    lines = cand.get("lines", 0)
    has_test = bool(cand.get("has_unit_test"))
    fg = cand.get("file_git", {})
    commits = fg.get("commits", 0)
    c30 = fg.get("commits_30d", 0)

    if kind == "declarative-agent":
        contract_checks = [
            {"id": "io_contract", "label": "입출력 형식/계약 명시", "weight": 12, "status": "PASS" if sig.get("has_io_contract") else "FAIL", "detail": "입출력 형식 지침 포함" if sig.get("has_io_contract") else "입출력 형식 명시 없음"},
            {"id": "verification", "label": "검증/근거 기준 명시", "weight": 8, "status": "PASS" if sig.get("has_verification") else "WARN", "detail": "검증 기준 명시" if sig.get("has_verification") else "검증 절차 보강 권장"},
        ]
        control_checks = [
            {"id": "bounds_rules", "label": "금지/제약/상한 규칙", "weight": 10, "status": "PASS" if sig.get("has_bounds_or_rules") else "FAIL", "detail": "제약 규칙 명시" if sig.get("has_bounds_or_rules") else "실행 제약/금지 규칙 없음"},
            {"id": "model_tools", "label": "모델·도구·권한 고정", "weight": 10, "status": "PASS" if sig.get("has_model_or_tools") else "WARN", "detail": "모델/도구 설정 포함" if sig.get("has_model_or_tools") else "모델/도구 명시 권장"},
        ]
        obs_checks = [
            {"id": "role_clarity", "label": "역할·목표 명확성", "weight": 10, "status": "PASS" if sig.get("has_role_or_goal") else "FAIL", "detail": "역할/목표 정의됨" if sig.get("has_role_or_goal") else "역할 정의 불명확"},
            {"id": "repo_docs", "label": "상위 프로젝트 문서화", "weight": 10, "status": "PASS" if cand.get("repo_has_readme") else "WARN", "detail": "README 존재" if cand.get("repo_has_readme") else "README 없음"},
        ]
        structure_checks = [
            {"id": "spec_depth", "label": "지침 완성도 (분량·구조)", "weight": 12, "status": "PASS" if lines >= 45 else ("WARN" if lines >= 20 else "FAIL"), "detail": f"{lines}줄"},
            {"id": "unit_test", "label": "연결된 테스트/평가", "weight": 8, "status": "PASS" if has_test else "WARN", "detail": "대응 테스트 존재" if has_test else "전용 테스트 없음"},
        ]
    else:
        contract_checks = [
            {"id": "schema_contract", "label": "입출력 스키마/타입 계약", "weight": 10, "status": "PASS" if sig.get("schema_contract") else "FAIL", "detail": "타입/스키마 정의됨" if sig.get("schema_contract") else "명시적 스키마 없음"},
            {"id": "unit_test", "label": "대응 단위 테스트 존재", "weight": 10, "status": "PASS" if has_test else "FAIL", "detail": "대응 테스트 파일 확인" if has_test else "대응 테스트 파일 없음"},
        ]
        control_checks = [
            {"id": "execution_bounds", "label": "실행 상한 (timeout/max_steps)", "weight": 8, "status": "PASS" if sig.get("execution_bounds") else "FAIL", "detail": "상한/타임아웃 설정됨" if sig.get("execution_bounds") else "실행 상한 없음"},
            {"id": "secret_hygiene", "label": "시크릿 위생", "weight": 6, "status": "FAIL" if sig.get("secret_suspect") else ("PASS" if cand.get("repo_has_env_example") else "WARN"), "detail": "하드코딩 시크릿 의심" if sig.get("secret_suspect") else ("환경변수 분리 양호" if cand.get("repo_has_env_example") else "하드코딩 없음(.env.example 권장)")},
            {"id": "guardrails", "label": "안전 가드레일 (dry-run/승인/멱등성)", "weight": 6, "status": "PASS" if sig.get("safety_guardrails") else "WARN", "detail": "가드레일 코드 포함" if sig.get("safety_guardrails") else "가드레일 보강 권장"},
        ]
        obs_checks = [
            {"id": "observability", "label": "구조화 로깅/트레이스", "weight": 10, "status": "PASS" if sig.get("observability") else "FAIL", "detail": "로깅/트레이스 포함" if sig.get("observability") else "로깅/트레이스 없음"},
            {"id": "error_handling", "label": "에러 핸들링 및 재시도", "weight": 10, "status": "PASS" if sig.get("error_handling") else "FAIL", "detail": "예외/복구 경로 포함" if sig.get("error_handling") else "예외 처리 없음"},
        ]
        structure_checks = [
            {"id": "implementation_depth", "label": "구현 완성도 (모듈 규모)", "weight": 12, "status": "PASS" if lines >= 80 else ("WARN" if lines >= 30 else "FAIL"), "detail": f"{lines}줄"},
            {"id": "repo_docs", "label": "상위 프로젝트 문서화", "weight": 8, "status": "PASS" if cand.get("repo_has_readme") else "WARN", "detail": "README 존재" if cand.get("repo_has_readme") else "README 없음"},
        ]

    usage_checks = [
        {"id": "file_commits", "label": "에이전트 파일 수정/진화 이력", "weight": 10, "status": "PASS" if commits >= 5 else ("WARN" if commits >= 2 else "FAIL"), "detail": f"파일 커밋 {commits}회 (최근 30일 {c30}회)"},
        {"id": "activity", "label": "실사용 활동성", "weight": 10, "status": "PASS" if usage == "Active" else ("WARN" if usage == "Used" else "FAIL"), "detail": f"상태: {usage}"},
    ]

    axes = {
        "contract_determinism": _axis_score(contract_checks),
        "control_safety": _axis_score(control_checks),
        "observability_recovery": _axis_score(obs_checks),
        "harness_modularity": _axis_score(structure_checks),
        "maturity_usage": _axis_score(usage_checks),
    }
    total = round(sum(axes.values()), 1)
    checks = contract_checks + control_checks + obs_checks + structure_checks + usage_checks
    recs = [f"[{c['label']}] 보강 필요 — {c['detail']}" for c in checks if c["status"] == "FAIL"][:3]

    return {"total": total, "tier": _grade_tier(total), "axes": axes, "checks": checks, "recommendations": recs}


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


def score_and_aggregate(
    mined: dict[str, Any],
    verdicts: dict[str, dict[str, Any]] | None = None,
    benchmarks: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Filter candidates via verdicts (or offline fallback), score each agent individually, and aggregate bottom-up."""
    bench = benchmarks or load_benchmarks()
    verdict_map = verdicts or {}

    scored_agents: list[dict[str, Any]] = []
    excluded_count = 0

    for cand in mined.get("candidates", []):
        cid = cand["candidate_id"]
        v = verdict_map.get(cid)
        if v is not None:
            if not v.get("is_real_agent", False) or v.get("ownership") in ("not-agent", "fork"):
                excluded_count += 1
                continue
            archetype = v.get("archetype") if v.get("archetype") in ARCHETYPE_LABELS else _default_archetype(cand)
            role_summary = str(v.get("role_summary") or _default_role_summary(cand))
        else:
            # Offline fallback: skip obvious external forks
            if cand.get("repo_is_fork_hint"):
                excluded_count += 1
                continue
            archetype = _default_archetype(cand)
            role_summary = _default_role_summary(cand)

        usage = _infer_usage(cand.get("file_git", {}))
        sc = score_single_agent(cand, usage)
        arch_dist = bench["archetypes"].get(archetype, bench["overall"])
        pct = _norm_cdf(sc["total"], arch_dist["mean"], arch_dist["std"])
        sc["archetype_percentile"] = pct
        sc["archetype_top_percent"] = round(max(0.1, 100.0 - pct), 1)

        scored_agents.append(
            {
                "candidate_id": cid,
                "agent_name": cand["agent_name"],
                "repo_name": cand["repo_name"],
                "repo_root_commit": cand.get("repo_root_commit"),
                "rel_path": cand["rel_path"],
                "kind": cand["kind"],
                "kind_label": KIND_LABELS.get(cand["kind"], cand["kind"]),
                "archetype": archetype,
                "archetype_label": ARCHETYPE_LABELS[archetype],
                "role_summary": role_summary,
                "usage_status": usage,
                "lines": cand.get("lines", 0),
                "has_unit_test": bool(cand.get("has_unit_test")),
                "file_git": cand.get("file_git", {}),
                "source_machine": cand.get("source_machine", mined.get("machine", {}).get("label", "local")),
                "score": sc,
            }
        )

    scored_agents.sort(key=lambda a: (-a["score"]["total"], a["repo_name"], a["agent_name"]))

    # 1) Bottom-up by Kind
    by_kind: dict[str, dict[str, Any]] = {}
    for ag in scored_agents:
        k = ag["kind"]
        b = by_kind.setdefault(k, {"kind": k, "label": ag["kind_label"], "count": 0, "scores": []})
        b["count"] += 1
        b["scores"].append(ag["score"]["total"])
    kind_summary = sorted(
        [{"kind": k, "label": b["label"], "count": b["count"], "avg_score": round(sum(b["scores"]) / len(b["scores"]), 1)} for k, b in by_kind.items()],
        key=lambda x: (-x["count"], -x["avg_score"]),
    )

    # 2) Bottom-up by Archetype
    by_arch: dict[str, dict[str, Any]] = {}
    for ag in scored_agents:
        arch = ag["archetype"]
        b = by_arch.setdefault(arch, {"archetype": arch, "label": ag["archetype_label"], "count": 0, "scores": [], "agents": []})
        b["count"] += 1
        b["scores"].append(ag["score"]["total"])
        b["agents"].append({"agent_name": ag["agent_name"], "repo_name": ag["repo_name"], "score": ag["score"]["total"], "tier": ag["score"]["tier"], "kind": ag["kind"]})
    archetype_summary = sorted(
        [
            {
                "archetype": arch,
                "label": b["label"],
                "count": b["count"],
                "avg_score": round(sum(b["scores"]) / len(b["scores"]), 1),
                "max_score": max(b["scores"]),
                "min_score": min(b["scores"]),
                "agents": b["agents"][:12],
            }
            for arch, b in by_arch.items()
        ],
        key=lambda x: (-x["count"], -x["avg_score"]),
    )

    # 3) Bottom-up by Repository (shows all agents inside each repo!)
    by_repo: dict[str, dict[str, Any]] = {}
    for ag in scored_agents:
        rname = ag["repo_name"]
        b = by_repo.setdefault(rname, {"repo_name": rname, "count": 0, "scores": [], "kinds": {}, "agents": []})
        b["count"] += 1
        b["scores"].append(ag["score"]["total"])
        b["kinds"][ag["kind"]] = b["kinds"].get(ag["kind"], 0) + 1
        b["agents"].append(ag)
    repo_summary = sorted(
        [
            {
                "repo_name": rname,
                "agent_count": b["count"],
                "avg_score": round(sum(b["scores"]) / len(b["scores"]), 1),
                "max_score": max(b["scores"]),
                "kinds": b["kinds"],
                "agents": b["agents"],
            }
            for rname, b in by_repo.items()
        ],
        key=lambda x: (-x["agent_count"], -x["avg_score"], x["repo_name"]),
    )

    # Weighted overall score across all individual agents
    if scored_agents:
        w_sum = 0.0
        w_tot = 0.0
        ax_tot = {k: 0.0 for k in ("contract_determinism", "control_safety", "observability_recovery", "harness_modularity", "maturity_usage")}
        for ag in scored_agents:
            w = USAGE_WEIGHTS.get(ag["usage_status"], 1.0)
            w_sum += ag["score"]["total"] * w
            w_tot += w
            for ax in ax_tot:
                ax_tot[ax] += ag["score"]["axes"][ax] * w
        base_score = w_sum / w_tot
        overall_axes = {ax: round(val / w_tot, 1) for ax, val in ax_tot.items()}
    else:
        base_score = 0.0
        overall_axes = {k: 0.0 for k in ("contract_determinism", "control_safety", "observability_recovery", "harness_modularity", "maturity_usage")}

    home_bonus = 0.0
    he = mined.get("home_ecosystem")
    if he:
        if he.get("skills_count", 0) >= 5:
            home_bonus += 2.0
        elif he.get("skills_count", 0) >= 1:
            home_bonus += 1.0
        if he.get("hooks_count", 0) >= 2:
            home_bonus += 1.5
        if len(he.get("present_ecosystems", [])) >= 2:
            home_bonus += 1.5
    home_bonus = min(5.0, home_bonus)

    overall_score = round(min(100.0, base_score + home_bonus), 1)
    primary_arch = archetype_summary[0]["archetype"] if archetype_summary else "minimalist-loop"
    overall_pct = _norm_cdf(overall_score, bench["overall"]["mean"], bench["overall"]["std"])
    arch_dist = bench["archetypes"].get(primary_arch, bench["overall"])
    arch_pct = _norm_cdf(overall_score, arch_dist["mean"], arch_dist["std"])

    summary = {
        "total_agents_count": len(scored_agents),
        "repos_with_agents_count": len(repo_summary),
        "excluded_candidates_count": excluded_count,
        "judged_by_agent": bool(verdict_map),
        "overall_score": overall_score,
        "overall_tier": _grade_tier(overall_score),
        "home_ecosystem_bonus": home_bonus,
        "overall_axes": overall_axes,
        "primary_archetype": primary_arch,
        "primary_archetype_label": ARCHETYPE_LABELS.get(primary_arch, primary_arch),
        "relative": {
            "benchmark_version": bench.get("version", "seed"),
            "benchmark_is_seed": bench.get("is_seed", True),
            "sample_size": bench.get("sample_size", 0),
            "overall_percentile": overall_pct,
            "overall_top_percent": round(max(0.1, 100.0 - overall_pct), 1),
            "archetype_percentile": arch_pct,
            "archetype_top_percent": round(max(0.1, 100.0 - arch_pct), 1),
        },
        "kinds": kind_summary,
        "archetypes": archetype_summary,
    }

    return {
        "schema_version": "4.0",
        "scanned_at": mined["scanned_at"],
        "machine": mined["machine"],
        "machines": mined.get("machines", [mined["machine"]]),
        "home_ecosystem": he,
        "summary": summary,
        "repos": repo_summary,
        "agents": scored_agents,
    }
