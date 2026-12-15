"""Actionable repair prescriptions for agent-doctor v5.0 audits."""

from __future__ import annotations

from typing import Any, Optional

AXES: tuple[str, ...] = (
    "contract_determinism",
    "control_safety",
    "observability_recovery",
    "harness_modularity",
    "maturity_usage",
)

AXIS_LABELS = {
    "contract_determinism": "계약·결정성",
    "control_safety": "제어·안전",
    "observability_recovery": "관측·복구",
    "harness_modularity": "하네스·모듈성",
    "maturity_usage": "성숙도·사용성",
}

# Kept in sync with scorer.score_live_agent's daemon, loop, and subagent checks.
CHECK_AXES = {
    "io_contract": AXES[0], "verification": AXES[0], "schema_contract": AXES[0],
    "unit_test": AXES[0],
    "bounds_budget": AXES[1], "sandbox_isolation": AXES[1], "secret_hygiene": AXES[1],
    "bounds_rules": AXES[1], "model_tools": AXES[1], "execution_bounds": AXES[1],
    "safety_guardrails": AXES[1],
    "log_health": AXES[2], "error_recovery": AXES[2], "observability": AXES[2],
    "error_handling": AXES[2], "role_clarity": AXES[2], "repo_docs": AXES[2],
    "anatomy_clarity": AXES[3], "config_structure": AXES[3], "spec_depth": AXES[3],
    "implementation_depth": AXES[3],
    "live_running": AXES[4], "log_freshness": AXES[4], "spawn_proof": AXES[4],
    "file_commits": AXES[4], "activity": AXES[4],
}

CHECK_ACTIONS = {
    "io_contract": ("입출력 형식과 상태 계약 추가", "입력, 출력, 상태 파일의 필드와 예시를 명시하세요."),
    "verification": ("실행 전 검증 게이트 추가", "변경 작업 전에 dry-run 또는 잠금 검사를 수행하고 실패 시 중단하세요."),
    "schema_contract": ("입출력 스키마 정의", "입력과 출력 타입을 스키마로 고정하고 유효하지 않은 값을 거부하세요."),
    "unit_test": ("회귀 테스트 추가", "정상·경계·실패 사례를 검증하는 자동 테스트를 추가하세요."),
    "bounds_budget": ("비용과 횟수 상한 설정", "예산, 최대 반복 횟수, 시간 제한을 설정하고 상한 도달 시 안전하게 종료하세요."),
    "execution_bounds": ("실행 시간과 반복 상한 설정", "timeout과 max_steps를 명시하고 초과 시 정리 후 종료하세요."),
    "sandbox_isolation": ("최소 권한 샌드박스 적용", "필요한 경로와 도구만 허용하고 세션별 작업 공간을 분리하세요."),
    "secret_hygiene": ("시크릿을 환경변수로 분리", "비밀값을 코드와 설정 파일에서 제거하고 환경변수 또는 시크릿 저장소에서 읽으세요."),
    "safety_guardrails": ("변경 전 안전 가드 추가", "실행 전에 입력을 검증하고 dry-run 및 명시적 중단 조건을 제공하세요."),
    "bounds_rules": ("금지 규칙과 작업 경계 명시", "허용 범위, 금지 작업, 종료 조건을 프롬프트에 구체적으로 적으세요."),
    "model_tools": ("모델과 도구 권한 고정", "작업에 필요한 모델과 허용 도구만 명시하고 권한 상속을 점검하세요."),
    "log_health": ("전용 로그 경로 설정", "표준 출력과 오류를 회전 가능한 로그 파일에 기록하고 최근 오류를 확인하세요."),
    "observability": ("구조화 로그와 추적 정보 추가", "작업 ID, 단계, 결과, 소요 시간을 구조화해 기록하세요."),
    "error_recovery": ("재시도와 복구 경로 정의", "일시 오류만 제한 횟수로 재시도하고 영구 오류는 기록한 뒤 안전하게 종료하세요."),
    "error_handling": ("예외 처리와 복구 경로 추가", "예상 가능한 실패를 구분해 처리하고 복구 불가 시 원인을 기록하세요."),
    "role_clarity": ("역할과 완료 조건 명확화", "담당 역할, 목표, 산출물, 완료 판정 기준을 첫 부분에 적으세요."),
    "repo_docs": ("프로젝트 사용 문서 추가", "README에 목적, 실행 방법, 설정, 검증 명령을 기록하세요."),
    "anatomy_clarity": ("호출·엔진·도구 경로 문서화", "트리거, 실행 엔진, 외부 도구와 각 경계를 짧게 구분해 적으세요."),
    "config_structure": ("데몬 설정 구조화", "실행 경로, 환경, 로그, 재시작 및 상한 설정을 명시적인 설정 항목으로 분리하세요."),
    "spec_depth": ("작업 지침의 검증 가능한 세부사항 보강", "절차, 예외, 출력 형식, 근거 기준을 단계별로 구체화하세요."),
    "implementation_depth": ("핵심 실행 경로 구현 보강", "입력 검증, 핵심 처리, 오류 경로와 종료 동작을 완결된 코드로 구현하세요."),
    "live_running": ("데몬 로드 상태 점검", "설정을 검증한 뒤 서비스 매니저에 등록하고 실행 상태와 종료 코드를 확인하세요."),
    "log_freshness": ("최근 실행 기록 유지", "정기 실행을 구성하고 최근 실행 시각과 결과를 로그 또는 상태 파일에 남기세요."),
    "spawn_proof": ("실제 호출 검증 사례 추가", "대표 작업으로 에이전트를 호출하고 입력, 결과, 실패 여부를 기록하세요."),
    "file_commits": ("변경 이력과 유지보수 기록 추가", "작은 단위로 변경을 기록하고 각 변경의 목적과 검증 결과를 남기세요."),
    "activity": ("실사용 경로에서 에이전트 실행", "실제 사용 시나리오를 정해 반복 실행하고 결과와 오류를 기록하세요."),
}


def _axis_for(check_id: str, kind: str) -> str:
    # scorer reuses these IDs across axes for different live-agent kinds.
    if check_id == "unit_test" and kind == "active-subagent":
        return AXES[3]
    if check_id == "repo_docs" and kind != "active-subagent":
        return AXES[3]
    return CHECK_AXES.get(check_id, AXES[0])


def _tier(score: float) -> str:
    if score >= 88:
        return "S"
    if score >= 76:
        return "A"
    if score >= 62:
        return "B"
    if score >= 46:
        return "C"
    return "D"


def _status(check: dict[str, Any]) -> str:
    return str(check.get("status", "N/A")).upper()


def _subagent_snippet(check_id: str, title: str, rel_path: str = "") -> str:
    if check_id == "model_tools":
        if rel_path.lower().endswith(".toml"):
            return """# .codex/agents/*.toml 상단에 모델과 최소 권한 샌드박스를 명시
model = "gpt-5"
sandbox_mode = "read-only"
reasoning_effort = "high\""""
        return """# 기존 .md frontmatter에 아래 키를 병합
model: sonnet
tools: [Read, Grep, Glob, Bash]"""
    if check_id == "role_clarity":
        return """## 역할 및 목표
- 담당 역할: 지정된 범위의 분석 또는 구현을 전담한다.
- 완료 조건: 검증 명령 통과 결과와 근거 파일 경로를 반환한다."""
    if check_id == "bounds_rules":
        return """## 금지 규칙 및 실행 경계
- 허용된 경로 바깥의 파일은 절대 수정하지 않는다.
- 확인하지 않은 파일이나 실행하지 않은 테스트 결과를 추측해 보고하지 않는다.
- 최대 반복 횟수를 넘기거나 동일 오류가 2회 반복되면 즉시 중단하고 보고한다."""
    if check_id == "verification":
        return """## 검증 및 근거 기준
- 완료 보고 전 지정된 테스트·린트 명령을 직접 실행한다.
- 모든 판정과 수정 보고에는 `file:line` 근거와 실제 종료 코드를 남긴다."""
    if check_id == "unit_test":
        return """## 자동 검증 사례

| 사례 | 입력 | 기대 결과 |
| --- | --- | --- |
| 정상 입력 | 필수 필드가 유효한 요청 | 성공 상태와 계약된 출력 필드 |
| 누락 입력 | 필수 필드가 없는 요청 | 명시적 검증 오류, 외부 변경 없음 |
| 경계 입력 | 최대 허용 크기 또는 횟수 | 상한 내 완료 또는 안전한 거부 |

호출 전후의 부작용을 확인하고, 각 행을 자동화된 회귀 테스트로 구현한다."""
    if check_id == "spawn_proof":
        return """## 실제 호출 기록
- 시나리오와 입력 식별자:
- 호출 시각과 실행 환경:
- 종료 상태와 출력 요약:
- 검증 기준 및 결과:
- 실패 시 오류와 재현 방법:

민감한 입력값은 기록하지 않고, 성공 및 실패 사례를 각각 남긴다."""
    return f"""## {title}

### 입력
- 요청: 호출자가 제공한 작업 설명
- 대상: 지정된 저장소와 파일 경로만

### 출력 형식
1. 변경 요약
2. 수정 파일 경로
3. 검증 명령과 결과
4. 남은 위험 또는 막힌 항목"""


def _loop_snippet(check_id: str, title: str) -> str:
    templates = {
        "schema_contract": '''from typing import TypedDict

class AgentInput(TypedDict):
    task: str

class AgentOutput(TypedDict):
    status: str
    result: str

def validate_input(payload: object) -> AgentInput:
    if not isinstance(payload, dict) or not isinstance(payload.get("task"), str):
        raise ValueError("payload.task must be a string")
    return {"task": payload["task"]}

def make_output(status: str, result: str) -> AgentOutput:
    return {"status": status, "result": result}''',
        "unit_test": '''import unittest

class AgentContractTests(unittest.TestCase):
    def test_rejects_missing_task(self):
        with self.assertRaises(ValueError):
            validate_input({})

    def test_output_has_required_fields(self):
        result = make_output("ok", "done")
        self.assertEqual(set(result), {"status", "result"})''',
        "execution_bounds": '''import time

MAX_STEPS = 20
TIMEOUT_SECONDS = 60

def run_bounded(step, state):
    started = time.monotonic()
    for _ in range(MAX_STEPS):
        if time.monotonic() - started >= TIMEOUT_SECONDS:
            raise TimeoutError("agent execution timed out")
        state, done = step(state)
        if done:
            return state
    raise RuntimeError("agent exceeded MAX_STEPS")''',
        "bounds_budget": '''MAX_STEPS = 20
MAX_BUDGET_USD = 2.00

def within_budget(step_count: int, spent_usd: float) -> bool:
    return 0 <= step_count < MAX_STEPS and 0 <= spent_usd < MAX_BUDGET_USD''',
        "safety_guardrails": '''def approve_mutation(*, dry_run: bool, apply_requested: bool,
                    lock_acquired: bool, validated: bool) -> bool:
    return validated and lock_acquired and (dry_run or apply_requested)''',
        "secret_hygiene": '''import os

def load_api_token() -> str:
    token = os.environ.get("AGENT_API_TOKEN")
    if not token:
        raise RuntimeError("AGENT_API_TOKEN is required")
    return token''',
        "observability": '''import json
import logging
import time

logger = logging.getLogger("agent")
def log_step(run_id: str, step: str, outcome: str, started: float) -> None:
    logger.info(json.dumps({"run_id": run_id, "step": step, "outcome": outcome,
                            "duration_seconds": round(time.monotonic() - started, 3)}))''',
        "error_handling": '''import logging
import time

logger = logging.getLogger(__name__)
def retry_transient(operation, *, attempts: int = 3):
    for attempt in range(attempts):
        try:
            return operation()
        except (TimeoutError, ConnectionError):
            logger.exception("transient agent failure; attempt %s/%s", attempt + 1, attempts)
            if attempt + 1 == attempts:
                raise
            time.sleep(2 ** attempt)''',
        "implementation_depth": '''def run_agent(payload: dict, process_task) -> dict:
    task = payload.get("task")
    if not isinstance(task, str) or not task.strip():
        raise ValueError("task is required")
    result = process_task(task)
    return {"status": "ok", "result": result}''',
        "verification": '''def verify_before_apply(validate, apply_change, payload):
    validated = validate(payload)
    if not validated:
        raise ValueError("preflight validation failed")
    return apply_change(payload)''',
        "error_recovery": '''import time

def retry_with_backoff(operation, *, attempts=3):
    for attempt in range(attempts):
        try:
            return operation()
        except (TimeoutError, ConnectionError):
            if attempt + 1 == attempts:
                raise
            time.sleep(min(2 ** attempt, 8))''',
        "repo_docs": '''# Agent

## 목적
이 에이전트가 수행하는 작업과 대상 범위를 적습니다.

## 실행
필수 설정과 실행 명령을 적습니다.

## 검증
재현 가능한 테스트 명령과 기대 결과를 적습니다.''',
        "anatomy_clarity": '''# 실행 경로
- 트리거: 호출 조건과 입력 출처
- 엔진: 실행 함수 또는 모델
- 도구: 허용 도구와 권한
- 상태: 저장 위치와 갱신 규칙''',
        "config_structure": '''# launchd 설정 점검 항목
- Label, ProgramArguments, WorkingDirectory를 고정한다.
- 제한된 환경변수만 전달한다.
- stdout/stderr 로그 경로를 지정한다.
- 변경 후 `plutil -lint agent.plist`로 검증한다.''',
        "live_running": '''# 등록 및 상태 확인
plutil -lint /path/to/agent.plist
launchctl bootstrap gui/$(id -u) /path/to/agent.plist
launchctl print gui/$(id -u)/com.example.agent''',
        "log_freshness": '''# 최근 실행 확인
tail -n 100 /var/log/agent/agent.log
grep -n "run_id" /var/log/agent/agent.log | tail -n 5''',
        "file_commits": '''# 변경 이력 확인
git status --short
git log -5 --oneline -- path/to/agent
# 각 변경은 목적과 검증 결과를 커밋 메시지 또는 변경 기록에 남긴다.''',
        "activity": '''# 대표 시나리오를 실제 입력으로 실행하고 결과를 기록한다.
python -m agent --dry-run --input fixtures/representative.json
# 기록할 항목: 실행 시각, 입력 식별자, 종료 코드, 결과, 오류 요약.''',
    }
    return templates.get(check_id, f'''# {title}
def remediate_agent(payload: dict) -> dict:
    """Validate the request and return a stable result envelope."""
    if not isinstance(payload, dict):
        raise TypeError("payload must be a dict")
    return {{"status": "needs_integration", "check": {check_id!r}, "payload": payload}}''')


def _daemon_snippet(check_id: str, title: str) -> str:
    fragments = {
        "bounds_budget": (
            "<!-- 기존 ProgramArguments 배열 끝에 스캐너가 인식하는 예산/횟수 상한 플래그만 추가 (대상 스크립트 지원 여부 확인) -->\n"
            "<string>--budget</string>\n<string>2.0</string>\n"
            "<!-- 또는 <string>--max-posts</string><string>5</string> / Hermes 설정이면 tool_loop_guardrails.hard_stop_enabled: true -->"
        ),
        "sandbox_isolation": (
            "<!-- 기존 ProgramArguments에서 위험 플래그를 최소 권한 값으로 교체 -->\n"
            "<!-- 변경 전: <string>--sandbox</string><string>danger-full-access</string> -->\n"
            "<!-- 변경 후: <string>--sandbox</string><string>workspace-write</string> (또는 read-only) -->\n"
            "<!-- Hermes 데몬이면 group_sessions_per_user: true 설정 확인 -->"
        ),
        "secret_hygiene": (
            "# 1) plist/스크립트에서 하드코딩된 시크릿 삭제 및 키 재발급\n"
            "# 2) macOS Keychain 또는 권한 600 파일에서 런타임 로드\n"
            "chmod 600 ~/.config/agent/secrets.env"
        ),
        "log_health": (
            "<!-- 사전에 `mkdir -p ~/Library/Logs/<label>` 실행 후 plist 최상위 dict에 추가 -->\n"
            "<key>StandardOutPath</key>\n<string>/Users/<user>/Library/Logs/<label>/stdout.log</string>\n"
            "<key>StandardErrorPath</key>\n<string>/Users/<user>/Library/Logs/<label>/stderr.log</string>"
        ),
        "error_recovery": (
            "# 데몬이 호출하는 대상 스크립트 본문에 제한된 재시도와 예외 복구 경로 추가 (스케줄 데몬에 무조건 KeepAlive=true 금지)\n"
            "try:\n    run_job()\nexcept (TimeoutError, ConnectionError) as exc:\n    logger.exception('transient error: %s', exc)"
        ),
        "verification": (
            "# 데몬이 호출하는 대상 스크립트에 --dry-run 및 파일 락(flock) 사전 검증 경로 구현 (plist 상시 --dry-run 고정 금지)\n"
            "if args.dry_run:\n    logger.info('dry-run preflight passed')\n    return 0"
        ),
        "io_contract": (
            "# 대상 스크립트에 상태 파일(state.json) 또는 TypedDict 입출력 스키마 계약 명시\n"
            "class DaemonState(TypedDict):\n    last_run: str\n    status: str"
        ),
        "anatomy_clarity": (
            "# 데몬 실행 경로 문서화: 트리거(StartCalendarInterval/KeepAlive) · 실행 스크립트 · 허용 도구 · 상태 파일 경로"
        ),
        "config_structure": (
            "# launchd plist 점검: Label, ProgramArguments, WorkingDirectory, StandardOutPath/ErrorPath 분리 후 `plutil -lint` 확인"
        ),
        "live_running": (
            "plutil -lint ~/Library/LaunchAgents/<label>.plist\n"
            "launchctl bootstrap gui/$(id -u) ~/Library/LaunchAgents/<label>.plist\n"
            "launchctl print gui/$(id -u)/<label>"
        ),
        "log_freshness": (
            "tail -n 100 ~/Library/Logs/<label>/stdout.log"
        ),
    }
    return fragments.get(check_id, f"# {title}: 대상 데몬 스크립트와 plist 설정을 점검하고 `plutil -lint`로 검증하세요.")


def _prescription(check: dict[str, Any], axis: str, kind: str, gain: float,
                  agent_name: str, repo_name: str, rel_path: str) -> dict[str, Any]:
    check_id = str(check.get("id", "unknown"))
    label = str(check.get("label", check_id))
    title, instruction = CHECK_ACTIONS.get(
        check_id,
        (f"{label} 점검 및 보강", f"{label} 항목을 확인하고 명시적인 기준과 검증 방법을 추가하세요."),
    )
    if kind == "active-subagent":
        snippet = _subagent_snippet(check_id, title, rel_path)
    elif kind == "daemon-agent":
        snippet = _daemon_snippet(check_id, title)
    else:
        snippet = _loop_snippet(check_id, title)
    repair_prompt = (
        f"저장소 '{repo_name}'의 {kind} 에이전트 '{agent_name}'을 수리하세요. 대상 경로: {rel_path}. "
        f"진단 항목 '{label}' ({check_id}), 상태 {_status(check)}: {check.get('detail', '세부 정보 없음')}. "
        f"{instruction} 패치 초안을 실제 구조에 맞춰 적용하고 변경 파일과 검증 결과를 보고하세요."
    )
    return {
        "check_id": check_id, "axis": axis, "label": label, "status": _status(check),
        "detail": str(check.get("detail", "")), "estimated_gain_points": gain,
        "action_title": title, "patch_snippet": snippet, "repair_prompt": repair_prompt,
    }


def _number(value: Any, default: float = 0.0) -> float:
    try:
        result = float(value)
        return result if result == result and abs(result) != float("inf") else default
    except (TypeError, ValueError, OverflowError):
        return default


def prescribe_agent(agent: dict[str, Any], *, include_warn: bool = False) -> dict[str, Any]:
    """Calculate recoverable points and actionable prescriptions for one live agent."""
    if not isinstance(agent, dict):
        agent = {}
    score = agent.get("score") or {}
    if not isinstance(score, dict):
        score = {}
    checks = score.get("checks") or []
    if not isinstance(checks, list):
        checks = []
    checks = [check for check in checks if isinstance(check, dict)]
    denominators = {axis: 0.0 for axis in AXES}
    for check in checks:
        check_id = str(check.get("id", ""))
        if _status(check) != "N/A" and check_id in CHECK_AXES:
            axis = _axis_for(check_id, str(agent.get("kind", "loop-agent")))
            denominators[axis] += max(0.0, _number(check.get("weight")))

    prescriptions = []
    for check in checks:
        status = _status(check)
        if status != "FAIL" and not (include_warn and status == "WARN"):
            continue
        axis = _axis_for(str(check.get("id", "")), str(agent.get("kind", "loop-agent")))
        weight = max(0.0, _number(check.get("weight")))
        denominator = denominators[axis]
        known_id = str(check.get("id", "")) in CHECK_AXES
        gain = round(((0.5 if status == "WARN" else 1.0) * weight / denominator) * 20.0, 1) if denominator > 0 and known_id else 0.0
        prescriptions.append(_prescription(
            check, axis, str(agent.get("kind", "loop-agent")), gain,
            str(agent.get("agent_name", agent.get("name", "이름 없는 에이전트"))),
            str(agent.get("repo_name", "")), str(agent.get("rel_path", "")),
        ))
    prescriptions.sort(key=lambda item: (-item["estimated_gain_points"], item["check_id"]))
    current = _number(score.get("total", agent.get("current_score", 0.0)))
    gain_total = round(sum(item["estimated_gain_points"] for item in prescriptions), 1)
    projected = min(100.0, round(current + gain_total, 1))
    return {
        "candidate_id": agent.get("candidate_id", ""),
        "agent_name": agent.get("agent_name", agent.get("name", "이름 없는 에이전트")),
        "repo_name": agent.get("repo_name", ""),
        "rel_path": agent.get("rel_path", ""),
        "kind": agent.get("kind", ""),
        "current_score": current,
        "current_tier": score.get("tier", agent.get("current_tier", _tier(current))),
        "total_recoverable_points": gain_total,
        "projected_score": projected,
        "projected_tier": _tier(projected),
        "prescriptions": prescriptions,
    }


def prescribe_audit(
    audit: dict[str, Any],
    *,
    include_warn: bool = False,
    agent_filter: Optional[str] = None,
    top_n: Optional[int] = None,
) -> dict[str, Any]:
    """Prescribe fixes for selected live agents and summarize the resulting report."""
    if not isinstance(audit, dict):
        audit = {}
    live_agents = audit.get("live_agents")
    selected = list(live_agents) if isinstance(live_agents, list) else []
    selected = [agent for agent in selected if isinstance(agent, dict)]
    if agent_filter:
        needle = agent_filter.casefold()
        selected = [a for a in selected if any(needle in str(a.get(k, "")).casefold() for k in ("agent_name", "candidate_id", "repo_name", "rel_path"))]
    results = [prescribe_agent(agent, include_warn=include_warn) for agent in selected]
    results.sort(key=lambda item: (-item["total_recoverable_points"], str(item["agent_name"]).casefold(), str(item["candidate_id"])))
    if top_n is not None:
        results = results[:max(0, top_n)]
    summary = audit.get("summary") or {}
    if not isinstance(summary, dict):
        summary = {}
    current = _number(summary.get("overall_score", 0.0))
    archived = audit.get("archived_drafts")
    archived_len = len(archived) if isinstance(archived, list) else 0
    archived_count = int(_number(summary.get("archived_drafts_count", archived_len)))
    return {
        "schema_version": "5.0",
        "summary": {
            "agents_evaluated": len(results),
            "agents_needing_fixes": sum(bool(item["prescriptions"]) for item in results),
            "total_prescriptions": sum(len(item["prescriptions"]) for item in results),
            "current_overall_score": current,
            "archived_drafts_count": archived_count,
        },
        "agent_prescriptions": results,
        "archived_cleanup_hint": "비활성 또는 미사용 초안은 실행 필요성을 확인한 뒤 보관하거나 제거하세요." if archived_count else "정리 대상 보관 초안이 없습니다.",
    }


def render_prescriptions_md(report: dict[str, Any]) -> str:
    """Render a Korean Markdown repair report."""
    summary = report.get("summary", {})
    lines = ["# 에이전트 수리 처방 리포트", "", "## 요약", "",
             f"- 평가 에이전트: {summary.get('agents_evaluated', 0)}개",
             f"- 수정 필요 에이전트: {summary.get('agents_needing_fixes', 0)}개",
             f"- 처방 항목: {summary.get('total_prescriptions', 0)}개",
             f"- 현재 종합 점수: {summary.get('current_overall_score', 0)}점",
             f"- 보관 초안: {summary.get('archived_drafts_count', 0)}개", ""]
    for agent in report.get("agent_prescriptions", []):
        lines.extend([f"## {agent.get('agent_name', '이름 없는 에이전트')}", "",
                      f"저장소: {agent.get('repo_name', '')} · 경로: {agent.get('rel_path', '')} · 유형: {agent.get('kind', '')}",
                      f"현재 {agent.get('current_score', 0)}점 ({agent.get('current_tier', '-')}) → 예상 {agent.get('projected_score', 0)}점 ({agent.get('projected_tier', '-')}); 회복 가능 {agent.get('total_recoverable_points', 0)}점", ""])
        prescriptions = agent.get("prescriptions", [])
        if not prescriptions:
            lines.extend(["수리 처방이 없습니다.", ""])
        for item in prescriptions:
            lines.extend([f"### {item.get('action_title', item.get('label', item.get('check_id', '점검')))}", "",
                          f"축: {AXIS_LABELS.get(item.get('axis'), item.get('axis', '미분류'))} · 상태: {item.get('status', '')} · 예상 회복: {item.get('estimated_gain_points', 0)}점",
                          f"진단: {item.get('detail', '')}", "", "패치 초안:", "```text", str(item.get("patch_snippet", "")).rstrip(), "```", "",
                          "수리 프롬프트:", "", str(item.get("repair_prompt", "")), ""])
    lines.extend(["## 보관 초안 정리", "", str(report.get("archived_cleanup_hint", "")), ""])
    return "\n".join(lines)
