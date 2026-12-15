"""Stage 3 (v5.0): 3-bucket classifier, Agent Anatomy builder, 5-axis scorer, and bottom-up aggregator."""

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

LIVE_KIND_LABELS: dict[str, str] = {
    "daemon-agent": "상시 · 스케줄 데몬",
    "loop-agent": "코드 루프 에이전트",
    "active-subagent": "실전 서브에이전트",
}

INFRA_KIND_LABELS: dict[str, str] = {
    "mcp-server": "MCP 서버",
    "hook-mod": "실행형 훅/모드",
}

KIND_WEIGHTS: dict[str, float] = {
    "daemon-agent": 1.8,
    "loop-agent": 1.4,
    "active-subagent": 1.1,
}

FORK_REPOS = {"MiroFish-Ko", "forks", "agentlab", "mlx"}

DEFAULT_BENCHMARKS: dict[str, Any] = {
    "version": "seed-2026.5",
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


def _infer_usage(cand: dict[str, Any]) -> str:
    dspec = cand.get("daemon_spec")
    if dspec:
        if dspec.get("is_disabled"):
            return "Disabled"
        if dspec.get("is_loaded"):
            return "Running"
        return "Registered"

    spawns = int(cand.get("spawn_count", 0))
    fg = cand.get("file_git", {})
    commits = fg.get("commits", 0)
    c30 = fg.get("commits_30d", 0)
    days = _days_since(fg.get("last_commit"))

    if spawns >= 10 or c30 >= 2 or (days is not None and days <= 14 and commits >= 2):
        return "Active"
    if spawns >= 2 or (days is not None and days <= 60 and commits >= 2):
        return "Used"
    if days is not None and days > 120:
        return "Dormant"
    return "Experimental"


def _default_archetype(cand: dict[str, Any], live_kind: str) -> str:
    sig = cand.get("signals", {})
    low_repo = cand["repo_name"].lower()
    low_path = cand["rel_path"].lower()
    low_name = cand["agent_name"].lower()

    if live_kind == "daemon-agent":
        if sig.get("messaging_ingress") or "hermes" in low_name:
            return "multi-channel-bot"
        if "wiki" in low_name or "scrum" in low_name:
            return "harness-architect"
        return "pipeline-operator"

    if sig.get("messaging_ingress"):
        return "multi-channel-bot"
    if any(k in low_repo or k in low_path or k in low_name for k in ("reelforge", "shorts", "dealer", "newsroom", "colab", "cupa", "finance")):
        return "pipeline-operator"
    if any(k in low_name for k in ("critic", "auditor", "qa", "verifier", "guard", "review", "wiki", "harnist")):
        return "harness-architect"
    if live_kind == "active-subagent" or sig.get("subagent_spawn"):
        return "swarm-commander"
    return "minimalist-loop"


def _default_role_summary(cand: dict[str, Any]) -> str:
    snippet = cand.get("snippet", "")
    for ln in snippet.splitlines():
        stripped = ln.strip()
        low = stripped.lower()
        if low.startswith(("description:", "description =")):
            val = stripped.split(":", 1)[1] if ":" in stripped else stripped.split("=", 1)[1]
            val = val.strip().strip("\"'")
            if len(val) >= 6:
                return val[:130]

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
            return clean[:130]
    return f"{cand['repo_name']}의 {cand['agent_name']}"


def _build_anatomy(cand: dict[str, Any], live_kind: str) -> dict[str, Any]:
    if cand.get("anatomy"):
        return cand["anatomy"]

    sig = cand.get("signals", {})
    spawns = int(cand.get("spawn_count", 0))
    if live_kind == "active-subagent":
        trigger = f"Subagent 스폰 ({spawns}회 호출)" if spawns > 0 else "Subagent 정의 (최근 활성)"
        engine = "선언형 프롬프트 · 모델/도구 지정" if sig.get("has_model_or_tools") else "선언형 프롬프트 (상위 모델 상속)"
        tools = ["도구·권한 명시됨"] if sig.get("has_model_or_tools") else ["상위 세션 도구 상속"]
        contract = "입출력 형식 + 검증 지침" if (sig.get("has_io_contract") and sig.get("has_verification")) else (
            "입출력 형식 명시" if sig.get("has_io_contract") else "자유 텍스트 출력 (계약 미정의)"
        )
        return {"trigger": trigger, "engine": engine, "tools_mcps": tools, "contract": contract}

    # Code loop agent
    trigger = "서브에이전트 / 워크플로우 호출" if sig.get("subagent_spawn") else "CLI / 코드 함수 호출"
    engine = "멀티턴 에이전트 루프 (상한 보유)" if sig.get("execution_bounds") else "코드 에이전트 루프 (상한 미확인)"
    tools: list[str] = []
    if sig.get("subagent_spawn"):
        tools.append("Subagent Spawn")
    if sig.get("messaging_ingress"):
        tools.append("Messaging/Webhook")
    if not tools:
        tools.append("LLM SDK + 로컬 도구")
    contract = "Typed Schema + 단위 테스트" if (sig.get("schema_contract") and cand.get("has_unit_test")) else (
        "Typed Schema / 상태 파일" if sig.get("schema_contract") else "명시적 스키마 미정의"
    )
    return {"trigger": trigger, "engine": engine, "tools_mcps": tools, "contract": contract}


def score_live_agent(cand: dict[str, Any], live_kind: str, usage: str) -> tuple[dict[str, Any], list[str]]:
    """Score one live agent across 5 v5.0 axes (0-100) and generate actionable doctor_warnings."""
    sig = cand.get("signals", {})
    lines = cand.get("lines", 0)
    has_test = bool(cand.get("has_unit_test"))
    fg = cand.get("file_git", {})
    commits = fg.get("commits", 0)
    c30 = fg.get("commits_30d", 0)
    spawns = int(cand.get("spawn_count", 0))
    dspec = cand.get("daemon_spec") or {}
    warnings: list[str] = []

    if live_kind == "daemon-agent":
        # 1. I/O Contract & Verification
        contract_checks = [
            {
                "id": "io_contract",
                "label": "입출력 · 상태 계약",
                "weight": 12,
                "status": "PASS" if sig.get("schema_contract") else "WARN",
                "detail": "구조화 스키마/상태 파일 확인됨" if sig.get("schema_contract") else "명시적 입출력 스키마 보강 권장",
            },
            {
                "id": "verification",
                "label": "사전 검증 / 드라이런 게이트",
                "weight": 8,
                "status": "PASS" if dspec.get("has_dry_run_or_lock") else "WARN",
                "detail": "--dry-run / lock / STOP 안전장치 보유" if dspec.get("has_dry_run_or_lock") else "드라이런 또는 실행 락 미확인",
            },
        ]
        # 2. Control & Safety
        hard_stop = dspec.get("hard_stop_enabled")
        max_turns = dspec.get("max_turns")
        bounds_ok = bool(dspec.get("has_budget_or_cap")) and (hard_stop is not False)
        if hard_stop is False:
            warnings.append(f"도구 루프 강제 중단 꺼짐 (hard_stop_enabled=false, max_turns={max_turns or '?'})")
        if not dspec.get("has_budget_or_cap"):
            warnings.append("실행 횟수·비용 상한(--budget / --max-posts / timeout) 미확인")
        if dspec.get("sandbox_danger"):
            warnings.append("과도한 샌드박스 권한 (--sandbox danger-full-access) — 최소 권한 격리 권장")

        sandbox_status = "FAIL" if dspec.get("sandbox_danger") else (
            "PASS" if dspec.get("group_sessions_isolated") else "WARN"
        )
        control_checks = [
            {
                "id": "bounds_budget",
                "label": "루프 · 비용 · 발행량 상한",
                "weight": 8,
                "status": "PASS" if bounds_ok else ("WARN" if dspec.get("has_budget_or_cap") else "FAIL"),
                "detail": "하드 스톱 꺼짐 (보강 필요)" if hard_stop is False else ("예산/횟수 상한 명시됨" if dspec.get("has_budget_or_cap") else "상한 미확인"),
            },
            {
                "id": "sandbox_isolation",
                "label": "권한 · 샌드박스 · 세션 격리",
                "weight": 6,
                "status": sandbox_status,
                "detail": "--sandbox danger-full-access 사용 중" if dspec.get("sandbox_danger") else ("세션 격리 / 안전 계약 확인" if sandbox_status == "PASS" else "권한 격리 수준 명시 권장"),
            },
            {
                "id": "secret_hygiene",
                "label": "시크릿 분리 (plist 하드코딩 부재)",
                "weight": 6,
                "status": "FAIL" if sig.get("secret_suspect") else "PASS",
                "detail": "plist/스크립트에 시크릿 노출 의심" if sig.get("secret_suspect") else "하드코딩 시크릿 없음",
            },
        ]
        # 3. Observability & Recovery
        rec_err = int(dspec.get("recent_errors", 0))
        if not dspec.get("has_log_path"):
            warnings.append("표준 출력/에러 로그 파일 경로 미설정")
        elif rec_err > 0:
            warnings.append(f"최근 로그 끝부분에서 에러 흔적 {rec_err}건 감지")

        obs_checks = [
            {
                "id": "log_health",
                "label": "전용 로그 및 무에러 상태",
                "weight": 10,
                "status": "FAIL" if not dspec.get("has_log_path") else ("WARN" if rec_err > 0 else "PASS"),
                "detail": "로그 경로 미지정" if not dspec.get("has_log_path") else (f"최근 로그 에러 {rec_err}건" if rec_err > 0 else "로그 경로 설정 및 최근 무에러"),
            },
            {
                "id": "error_recovery",
                "label": "장애 복구 · 예외 처리",
                "weight": 10,
                "status": "PASS" if sig.get("error_handling") else "WARN",
                "detail": "KeepAlive / 예외 복구 경로 확인" if sig.get("error_handling") else "명시적 재시도/복구 보강 권장",
            },
        ]
        # 4. Architecture
        arch_checks = [
            {
                "id": "anatomy_clarity",
                "label": "트리거 · 엔진 · 도구 분리 완성도",
                "weight": 12,
                "status": "PASS" if len((cand.get("anatomy") or {}).get("tools_mcps", [])) >= 1 else "WARN",
                "detail": "연결 도구/채널/엔진 명확히 구성됨",
            },
            {
                "id": "config_structure",
                "label": "데몬 설정 · 런타임 구조화",
                "weight": 8,
                "status": "PASS" if lines >= 20 else "WARN",
                "detail": f"타겟 코드/설정 {lines}줄",
            },
        ]
        # 5. Live Proof & Usage
        usage_checks = [
            {
                "id": "live_running",
                "label": "launchd 실시간 활성 상태",
                "weight": 12,
                "status": "PASS" if dspec.get("is_loaded") else "WARN",
                "detail": "현재 실행/로드됨 (Running)" if dspec.get("is_loaded") else "등록됨 (현재 대기/미로드)",
            },
            {
                "id": "log_freshness",
                "label": "최근 실행 · 로그 신선도",
                "weight": 8,
                "status": "PASS" if c30 >= 2 else "WARN",
                "detail": f"상태: {usage}",
            },
        ]

    elif live_kind == "active-subagent":
        if not sig.get("has_io_contract"):
            warnings.append("입출력 형식/스키마 지침 미정의 — 호출자 결합 시 출력 드리프트 위험")
        if not sig.get("has_bounds_or_rules"):
            warnings.append("금지 규칙 · 실행 제약 조건 미명시")

        contract_checks = [
            {"id": "io_contract", "label": "입출력 형식 · 스키마 지침", "weight": 12, "status": "PASS" if sig.get("has_io_contract") else "FAIL", "detail": "입출력 형식 명시" if sig.get("has_io_contract") else "입출력 형식 없음"},
            {"id": "verification", "label": "검증 · 근거 기준 명시", "weight": 8, "status": "PASS" if sig.get("has_verification") else "WARN", "detail": "검증 절차 포함" if sig.get("has_verification") else "검증 절차 보강 권장"},
        ]
        control_checks = [
            {"id": "bounds_rules", "label": "금지 · 제약 · 상한 규칙", "weight": 10, "status": "PASS" if sig.get("has_bounds_or_rules") else "FAIL", "detail": "제약 규칙 명시" if sig.get("has_bounds_or_rules") else "제약 규칙 없음"},
            {"id": "model_tools", "label": "모델 · 도구 권한 고정", "weight": 10, "status": "PASS" if sig.get("has_model_or_tools") else "WARN", "detail": "모델/도구 명시됨" if sig.get("has_model_or_tools") else "상위 세션 권한 상속"},
        ]
        obs_checks = [
            {"id": "role_clarity", "label": "역할 · 목표 명확성", "weight": 12, "status": "PASS" if sig.get("has_role_or_goal") else "FAIL", "detail": "역할 정의됨" if sig.get("has_role_or_goal") else "역할 불명확"},
            {"id": "repo_docs", "label": "상위 프로젝트 문서화", "weight": 8, "status": "PASS" if cand.get("repo_has_readme") else "WARN", "detail": "README 존재" if cand.get("repo_has_readme") else "README 없음"},
        ]
        arch_checks = [
            {"id": "spec_depth", "label": "지침 완성도", "weight": 12, "status": "PASS" if lines >= 45 else ("WARN" if lines >= 20 else "FAIL"), "detail": f"{lines}줄"},
            {"id": "unit_test", "label": "연결된 평가/테스트", "weight": 8, "status": "PASS" if has_test else "WARN", "detail": "대응 테스트 존재" if has_test else "전용 테스트 없음"},
        ]
        usage_checks = [
            {"id": "spawn_proof", "label": "세션 실제 스폰 횟수", "weight": 12, "status": "PASS" if spawns >= 5 else ("WARN" if spawns >= 2 else "FAIL"), "detail": f"실제 세션 스폰 {spawns}회"},
            {"id": "file_commits", "label": "지속적 유지보수 이력", "weight": 8, "status": "PASS" if commits >= 3 else ("WARN" if commits >= 1 else "FAIL"), "detail": f"파일 커밋 {commits}회 (최근 30일 {c30}회)"},
        ]

    else:
        # Code loop agent
        if not sig.get("schema_contract"):
            warnings.append("입출력 타입/스키마 계약 미정의 — 상위 레이어 결합 시 드리프트 위험")
        if not sig.get("execution_bounds"):
            warnings.append("루프 실행 상한(max_steps / timeout / budget) 미확인")
        if not has_test:
            warnings.append("대응 자동 테스트 파일 부재")

        contract_checks = [
            {"id": "schema_contract", "label": "입출력 스키마/타입 계약", "weight": 12, "status": "PASS" if sig.get("schema_contract") else "FAIL", "detail": "스키마/타입 정의됨" if sig.get("schema_contract") else "명시적 스키마 없음"},
            {"id": "unit_test", "label": "대응 자동 테스트 게이트", "weight": 8, "status": "PASS" if has_test else "FAIL", "detail": "대응 테스트 확인됨" if has_test else "대응 테스트 없음"},
        ]
        control_checks = [
            {"id": "execution_bounds", "label": "실행 상한 (timeout/max_steps)", "weight": 8, "status": "PASS" if sig.get("execution_bounds") else "FAIL", "detail": "실행 상한 설정됨" if sig.get("execution_bounds") else "실행 상한 없음"},
            {"id": "safety_guardrails", "label": "안전 가드레일 (dry-run/락/검증)", "weight": 6, "status": "PASS" if sig.get("safety_guardrails") else "WARN", "detail": "가드레일 코드 포함" if sig.get("safety_guardrails") else "가드레일 보강 권장"},
            {"id": "secret_hygiene", "label": "시크릿 위생", "weight": 6, "status": "FAIL" if sig.get("secret_suspect") else ("PASS" if cand.get("repo_has_env_example") else "WARN"), "detail": "하드코딩 시크릿 의심" if sig.get("secret_suspect") else ("환경변수 분리 양호" if cand.get("repo_has_env_example") else "하드코딩 없음(.env.example 권장)")},
        ]
        obs_checks = [
            {"id": "observability", "label": "구조화 로깅/트레이스", "weight": 10, "status": "PASS" if sig.get("observability") else "FAIL", "detail": "로깅/트레이스 포함" if sig.get("observability") else "로깅/트레이스 없음"},
            {"id": "error_handling", "label": "에러 핸들링 및 복구", "weight": 10, "status": "PASS" if sig.get("error_handling") else "FAIL", "detail": "예외/복구 경로 포함" if sig.get("error_handling") else "예외 처리 없음"},
        ]
        arch_checks = [
            {"id": "implementation_depth", "label": "구현 완성도", "weight": 12, "status": "PASS" if lines >= 80 else ("WARN" if lines >= 30 else "FAIL"), "detail": f"{lines}줄"},
            {"id": "repo_docs", "label": "상위 프로젝트 문서화", "weight": 8, "status": "PASS" if cand.get("repo_has_readme") else "WARN", "detail": "README 존재" if cand.get("repo_has_readme") else "README 없음"},
        ]
        usage_checks = [
            {"id": "file_commits", "label": "파일 수정 · 진화 이력", "weight": 10, "status": "PASS" if commits >= 5 else ("WARN" if commits >= 2 else "FAIL"), "detail": f"파일 커밋 {commits}회 (최근 30일 {c30}회)"},
            {"id": "activity", "label": "실사용 활동성", "weight": 10, "status": "PASS" if usage == "Active" else ("WARN" if usage == "Used" else "FAIL"), "detail": f"상태: {usage}"},
        ]

    axes = {
        "contract_determinism": _axis_score(contract_checks),
        "control_safety": _axis_score(control_checks),
        "observability_recovery": _axis_score(obs_checks),
        "harness_modularity": _axis_score(arch_checks),
        "maturity_usage": _axis_score(usage_checks),
    }
    total = round(sum(axes.values()), 1)
    checks = contract_checks + control_checks + obs_checks + arch_checks + usage_checks
    recs = [f"[{c['label']}] 보강 필요 — {c['detail']}" for c in checks if c["status"] == "FAIL"][:3]

    return (
        {"total": total, "tier": _grade_tier(total), "axes": axes, "checks": checks, "recommendations": recs},
        warnings[:4],
    )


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
    """Split candidates into 3 strict buckets (live_agents, archived_drafts, supporting_infra) and score ONLY live_agents."""
    bench = benchmarks or load_benchmarks()
    verdict_map = verdicts or {}

    live_agents: list[dict[str, Any]] = []
    archived_drafts: list[dict[str, Any]] = []
    supporting_infra: list[dict[str, Any]] = []
    excluded_count = 0

    for cand in mined.get("candidates", []):
        cid = cand["candidate_id"]
        repo = cand["repo_name"]
        raw_kind = cand["kind"]
        v = verdict_map.get(cid)

        # 1) External forks & verdict exclusions
        if repo in FORK_REPOS or cand.get("repo_is_fork_hint"):
            excluded_count += 1
            continue
        if v is not None and (not v.get("is_real_agent", False) or v.get("ownership") in ("not-agent", "fork")):
            excluded_count += 1
            continue

        role_summary = str((v or {}).get("role_summary") or _default_role_summary(cand))
        usage = _infer_usage(cand)
        spawns = int(cand.get("spawn_count", 0))
        c30 = int(cand.get("file_git", {}).get("commits_30d", 0))

        # 2) Bucket 3: Supporting Infra (MCP servers & guard hooks)
        if raw_kind in ("mcp-server", "hook-mod") or cand.get("bucket_hint") == "infra":
            supporting_infra.append(
                {
                    "candidate_id": cid,
                    "name": cand["agent_name"],
                    "repo_name": repo,
                    "rel_path": cand["rel_path"],
                    "kind": raw_kind,
                    "kind_label": INFRA_KIND_LABELS.get(raw_kind, raw_kind),
                    "role_summary": role_summary,
                    "usage_status": usage,
                    "lines": cand.get("lines", 0),
                    "source_machine": cand.get("source_machine", mined.get("machine", {}).get("label", "local")),
                }
            )
            continue

        # 3) Bucket 2: Archived / One-off Drafts (never pollute live score)
        dspec = cand.get("daemon_spec") or {}
        if raw_kind == "daemon-agent" and dspec.get("is_disabled"):
            archived_drafts.append(
                {
                    "candidate_id": cid,
                    "agent_name": cand["agent_name"],
                    "repo_name": repo,
                    "rel_path": cand["rel_path"],
                    "kind": raw_kind,
                    "reason": "비활성(.disabled) 방치 데몬 — 정리 검토",
                    "spawn_count": spawns,
                    "usage_status": "Disabled",
                    "source_machine": cand.get("source_machine", "local"),
                }
            )
            continue

        if raw_kind == "declarative-agent" and spawns < 2 and c30 < 3:
            archived_drafts.append(
                {
                    "candidate_id": cid,
                    "agent_name": cand["agent_name"],
                    "repo_name": repo,
                    "rel_path": cand["rel_path"],
                    "kind": raw_kind,
                    "reason": f"일회용/미사용 초안 (세션 스폰 {spawns}회)",
                    "spawn_count": spawns,
                    "usage_status": usage,
                    "source_machine": cand.get("source_machine", "local"),
                }
            )
            continue

        if raw_kind == "code-agent" and usage == "Dormant":
            archived_drafts.append(
                {
                    "candidate_id": cid,
                    "agent_name": cand["agent_name"],
                    "repo_name": repo,
                    "rel_path": cand["rel_path"],
                    "kind": raw_kind,
                    "reason": "120일 이상 미수정 방치 코드 에이전트",
                    "spawn_count": spawns,
                    "usage_status": "Dormant",
                    "source_machine": cand.get("source_machine", "local"),
                }
            )
            continue

        # 4) Bucket 1: Live Agents (daemon-agent | loop-agent | active-subagent)
        live_kind = (
            "daemon-agent"
            if raw_kind == "daemon-agent"
            else ("active-subagent" if raw_kind == "declarative-agent" else "loop-agent")
        )
        archetype = (v or {}).get("archetype")
        if archetype not in ARCHETYPE_LABELS:
            archetype = _default_archetype(cand, live_kind)

        anatomy = _build_anatomy(cand, live_kind)
        sc, doctor_warnings = score_live_agent(cand, live_kind, usage)
        arch_dist = bench["archetypes"].get(archetype, bench["overall"])
        pct = _norm_cdf(sc["total"], arch_dist["mean"], arch_dist["std"])
        sc["archetype_percentile"] = pct
        sc["archetype_top_percent"] = round(max(0.1, 100.0 - pct), 1)

        live_agents.append(
            {
                "candidate_id": cid,
                "agent_name": cand["agent_name"],
                "repo_name": repo,
                "rel_path": cand["rel_path"],
                "kind": live_kind,
                "kind_label": LIVE_KIND_LABELS[live_kind],
                "archetype": archetype,
                "archetype_label": ARCHETYPE_LABELS[archetype],
                "role_summary": role_summary,
                "usage_status": usage,
                "spawn_count": spawns,
                "lines": cand.get("lines", 0),
                "has_unit_test": bool(cand.get("has_unit_test")),
                "file_git": cand.get("file_git", {}),
                "anatomy": anatomy,
                "doctor_warnings": doctor_warnings,
                "source_machine": cand.get("source_machine", mined.get("machine", {}).get("label", "local")),
                "score": sc,
            }
        )

    # Sort live_agents: daemons first in default display, or by score inside each kind
    kind_order = {"daemon-agent": 0, "loop-agent": 1, "active-subagent": 2}
    live_agents.sort(key=lambda a: (kind_order.get(a["kind"], 9), -a["score"]["total"], a["agent_name"]))
    archived_drafts.sort(key=lambda a: (a["repo_name"], a["agent_name"]))
    supporting_infra.sort(key=lambda a: (a["kind"], a["repo_name"], a["name"]))

    # Bottom-up by Kind (Live Agents only)
    by_kind: dict[str, dict[str, Any]] = {}
    for ag in live_agents:
        k = ag["kind"]
        b = by_kind.setdefault(k, {"kind": k, "label": ag["kind_label"], "count": 0, "scores": []})
        b["count"] += 1
        b["scores"].append(ag["score"]["total"])
    kind_summary = sorted(
        [{"kind": k, "label": b["label"], "count": b["count"], "avg_score": round(sum(b["scores"]) / len(b["scores"]), 1)} for k, b in by_kind.items()],
        key=lambda x: kind_order.get(x["kind"], 9),
    )

    # Bottom-up by Archetype (Live Agents only)
    by_arch: dict[str, dict[str, Any]] = {}
    for ag in live_agents:
        arch = ag["archetype"]
        b = by_arch.setdefault(arch, {"archetype": arch, "label": ag["archetype_label"], "count": 0, "scores": []})
        b["count"] += 1
        b["scores"].append(ag["score"]["total"])
    archetype_summary = sorted(
        [
            {
                "archetype": arch,
                "label": b["label"],
                "count": b["count"],
                "avg_score": round(sum(b["scores"]) / len(b["scores"]), 1),
                "max_score": max(b["scores"]),
                "min_score": min(b["scores"]),
            }
            for arch, b in by_arch.items()
        ],
        key=lambda x: (-x["count"], -x["avg_score"]),
    )

    # Bottom-up by Machine
    by_machine: dict[str, dict[str, Any]] = {}
    for ag in live_agents:
        ml = ag["source_machine"]
        b = by_machine.setdefault(ml, {"machine": ml, "live_count": 0, "daemon_count": 0, "loop_count": 0, "subagent_count": 0, "scores": []})
        b["live_count"] += 1
        if ag["kind"] == "daemon-agent":
            b["daemon_count"] += 1
        elif ag["kind"] == "loop-agent":
            b["loop_count"] += 1
        else:
            b["subagent_count"] += 1
        b["scores"].append(ag["score"]["total"])
    machine_summary = [
        {
            "machine": ml,
            "live_count": b["live_count"],
            "daemon_count": b["daemon_count"],
            "loop_count": b["loop_count"],
            "subagent_count": b["subagent_count"],
            "avg_score": round(sum(b["scores"]) / len(b["scores"]), 1),
        }
        for ml, b in sorted(by_machine.items())
    ]

    # Weighted overall score across live_agents ONLY
    if live_agents:
        w_sum = 0.0
        w_tot = 0.0
        ax_tot = {k: 0.0 for k in ("contract_determinism", "control_safety", "observability_recovery", "harness_modularity", "maturity_usage")}
        for ag in live_agents:
            w = KIND_WEIGHTS.get(ag["kind"], 1.0)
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
        "live_agents_count": len(live_agents),
        "total_agents_count": len(live_agents),
        "daemon_agents_count": sum(1 for a in live_agents if a["kind"] == "daemon-agent"),
        "loop_agents_count": sum(1 for a in live_agents if a["kind"] == "loop-agent"),
        "active_subagents_count": sum(1 for a in live_agents if a["kind"] == "active-subagent"),
        "archived_drafts_count": len(archived_drafts),
        "supporting_infra_count": len(supporting_infra),
        "repos_with_agents_count": len({a["repo_name"] for a in live_agents}),
        "excluded_candidates_count": excluded_count,
        "warnings_total": sum(len(a["doctor_warnings"]) for a in live_agents),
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
        "machines": machine_summary,
    }

    return {
        "schema_version": "5.0",
        "scanned_at": mined["scanned_at"],
        "machine": mined["machine"],
        "machines": mined.get("machines", [mined["machine"]]),
        "home_ecosystem": he,
        "summary": summary,
        "live_agents": live_agents,
        "agents": live_agents,  # alias for viewer backwards-compatibility
        "archived_drafts": archived_drafts,
        "supporting_infra": supporting_infra,
    }
