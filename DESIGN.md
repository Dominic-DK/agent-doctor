# agent-doctor 설계서 (v1)

> 로컬 CLI/하네스 기반 에이전트부터 상시 구동 다중 채널 봇까지, 사용자가 만들었거나 운영 중인 모든 에이전트를 전수조사·진단하고 바텀업으로 집계하는 결정론적 진단 키트.

---

## 1. 핵심 목표와 설계 원칙

1. **구현 무관(Framework-Agnostic) 3-표면 진단**
   - 프레임워크 내부 구조를 가정하지 않고, **정적 표면(코드·설정·매니페스트)**, **실행 이력(세션·로그·트레이스·커밋)**, **선택적 블랙박스 계약**만 관찰한다.
2. **결정론 채점 + LLM 해석 분리**
   - 점수 계산(`score.py`)은 표준 라이브러리 기반 결정론 스크립트가 수행한다. 어떤 모델(Claude, Gemini, Codex)이 스킬을 실행해도 같은 환경이면 같은 점수가 나온다.
   - LLM은 결정론 스캐너가 추출한 증거를 바탕으로 목적 추론 보강, 아키텍처 코멘트, 개선 액션 작성만 담당한다.
3. **바텀업(Bottom-Up) 전수조사 및 멀티 머신 병합**
   - 최상위 루트(`~/Documents/GitHub` 등)와 홈 에이전트 설정(`~/.claude`, `~/.agents`, `~/.gemini`, `~/.codex`)을 모두 스캔해 개별 에이전트 단위를 먼저 식별·채점한 뒤, 유형(Archetype)과 전체 프로필로 바텀업 집계한다.
   - 집 맥북 / 회사 맥북 등 여러 장비의 `audit.json`을 `merge` 커맨드로 합쳐 통합 대시보드를 생성할 수 있다.
4. **프라이버시 & NDA 기본 내장**
   - 모든 스캔·채점·대시보드 렌더링은 100% 로컬 오프라인으로 수행한다.
   - 기본 출력 시 **일반 버전(`dashboard.html`)**과 **NDA 익명 버전(`dashboard-nda.html`, `audit-nda.json`)**을 동시에 생성한다.
   - 점수 공개(Opt-in)는 익명 숫자·태그 페이로드만 수동 동의 하에 제출한다.

---

## 2. 디렉토리 구조

```text
agent-doctor/
├── DESIGN.md                  # 본 설계서
├── SKILL.md                   # Claude / Gemini / Codex 공용 검증 스킬
├── agent_doctor/
│   ├── __init__.py
│   ├── cli.py                 # scan / score / merge / render 통합 CLI
│   ├── discover.py            # 전수조사: 레포 + 홈 에이전트 설정 + 사용 흔적 탐색
│   ├── analyzer.py            # 에이전트 단위 분류(유형·표면·목적 추정·사용량)
│   ├── scorer.py              # 5축 절대점수 + 유형별 가중치 + 상대점수(백분위)
│   ├── nda.py                 # NDA 마스킹 및 시크릿/경로/고유명사 제거
│   ├── merger.py              # 다중 머신(집/회사 맥북) 결과 바텀업 병합
│   └── renderer.py            # dashboard.html, dashboard-nda.html, report.md, share-card.svg
├── docs/                      # GitHub Pages (*.github.io) 정적 배포 루트
│   ├── index.html             # 소개 + 설치 가이드 + 로컬 JSON 드래그앤드롭 뷰어 + Opt-in 공유
│   └── benchmarks.json        # 시드/집계 상대점수 분포표
└── tests/
    └── test_agent_doctor.py   # 단위 테스트 및 NDA 누출 검증 테스트
```

---

## 3. 전수조사 대상 (Discovery Surface)

스캐너는 다음 2가지 루트를 탐색한다.

1. **프로젝트 루트 (예: `~/Documents/GitHub/*`)**
   - 각 레포를 하나의 단위로 보되, 내부에 독립적인 에이전트/봇/파이프라인/MCP 서버/하네스 서브프로젝트가 있으면 개별 엔티티로 식별한다.
   - 탐지 신호:
     - **LLM/에이전트 SDK 및 호출**: `anthropic`, `openai`, `google-genai`, `claude`, `codex`, `langchain`, `langgraph`, `crewai`, `autogen`, `pydantic_ai`, `mcp`, `@modelcontextprotocol`
     - **에이전트 루프/오케스트레이션**: 도구 호출 루프, 서브에이전트 스폰(`invoke_subagent`, `subagent`, `worker`, `orchestrator`), 파이프라인/DAG, 워크플로우 스크립트
     - **하네스/설정 표면**: `CLAUDE.md`, `AGENTS.md`, `.claude/`, `.gemini/`, `.codex/`, `skills/`, `hooks/`, `mcp.json`, `settings.json`
     - **인그레스/트리거 표면**: Slack, Discord, Telegram, Webhook, HTTP server, Cron/Schedule, CLI entrypoint, iOS Shortcut/Relay
     - **사용 흔적(실제 활용도)**: 최근 git 커밋 수/최근 커밋 시점, 로컬 로그/트레이스/세션 파일(`transcript.jsonl`, `runs/`, `logs/`, `.bench/`), 실행 산출물 유무
2. **사용자 전역 에이전트 생태계 (옵션 `--include-home`, 기본 활성)**
   - `~/.claude`, `~/.agents`, `~/.gemini`, `~/.codex` 의 스킬 수, 훅 수, 플러그인, MCP 서버 설정, 세션 로그 카운트(내용은 읽지 않고 메타데이터/카운트만 집계).

---

## 4. 에이전트 유형(Archetype) 및 특성(Capability) 태깅

### 특성 태그 (Capabilities)
- `single-loop`: 단일 루프 또는 CLI 실행형
- `has-tools`: 외부 도구/MCP/파일시스템 호출
- `has-side-effects`: 쓰기, 외부 발행, 결제/전송 등 부작용 포함
- `spawns-subagents`: 멀티 에이전트, 서브에이전트, 워커 풀 스폰
- `multi-ingress`: Slack, Discord, Telegram, 웹훅, API 서버 등 다중/외부 입력
- `harness-governed`: `CLAUDE.md`/`AGENTS.md`/스킬/훅/검증 게이트 등 하네스 규율 포함
- `pipeline-workflow`: 단계별 파이프라인/배치/미디어·데이터 처리 자동화
- `mcp-bridge`: MCP 서버 또는 외부 장치·앱 브리지

### 아키타입 (6종)
1. **Minimalist Loop (`minimalist-loop`)**: 작고 명확한 단일 루프/CLI 에이전트
2. **Harness Architect (`harness-architect`)**: 훅·스킬·결정론 게이트·규칙 체계 중심
3. **Swarm Commander (`swarm-commander`)**: 서브에이전트·멀티모델·병렬 오케스트레이션
4. **Pipeline Operator (`pipeline-operator`)**: 콘텐츠·데이터·자동화 다단계 파이프라인
5. **Bridge & Toolsmith (`bridge-toolsmith`)**: MCP 서버, 브라우저/앱 릴레이, 에이전트용 도구 계층
6. **Multi-Channel Bot (`multi-channel-bot`)**: 슬랙·디스코드·웹훅·상시 구동 봇

---

## 5. 5축 절대점수 루브릭 (0-100) + 상대점수

### 5축 절대점수 (각 0-20점)
1. **계약과 결정성 (Contract & Determinism, 0-20)**
   - 입출력 스키마/타입 정의(Pydantic, Zod, JSON Schema, TypeScript interface, dataclass)
   - 구조화 출력 또는 결정론 검증 스크립트/게이트 존재
   - 명시적 에러 핸들링 및 결과 래퍼 패턴
2. **통제와 안전 (Control & Safety, 0-20)**
   - 실행 상한(timeout, max_steps, max_retries, rate limit, budget/token cap)
   - 환경변수/시크릿 분리(`.env.example`, 하드코딩 시크릿 부재)
   - 부작용 가드레일(dry-run, 승인 게이트, 멱등성 키 — 해당 Capability 활성 시)
3. **관측과 복구 (Observability & Recovery, 0-20)**
   - 구조화 로깅/트레이스/실행 기록(`logging`, `jsonl`, `trace`, `runs/`)
   - 상태 복구/재시도/폴백 경로
   - 문서화된 실행/장애 대응 가이드(`README.md`, `DESIGN.md` 등)
4. **하네스 설계 (Harness & Modularity, 0-20)**
   - 에이전트 지침/스킬/훅/모듈 분리(`SKILL.md`, `CLAUDE.md`, `AGENTS.md`, `hooks/`)
   - 테스트/벤치마크/평가 스위트(`tests/`, `eval`, `.bench/`)
   - 명확한 엔트리포인트 및 패키지 구성
5. **실사용과 완성도 (Maturity & Usage, 0-20)**
   - 실제 개발/운영 이력(커밋 수, 최근 활동성, 산출물/로그 존재)
   - 코드 구조 완성도(단발성 스크립트 vs 패키징된 실행체)
   - 프로토타입/실험 vs 프로덕션 성숙도

> **공정성 보정(Capability-Gated N/A)**: `multi-ingress`나 `spawns-subagents`가 없는 최소형 에이전트는 해당 가드레일 항목을 감점하지 않고 `N/A` 처리하여 적용 가능한 항목만으로 20점 만점으로 정규화한다.

### 상대점수 (Percentile)
- `benchmarks.json`의 시드 분포(전체 + 6개 아키타입별 평균·표준편차·구간 히스토그램)와 비교하여:
  - **전체 상위 백분위** (예: `Top 14%`)
  - **동일 아키타입 내 상위 백분위** (예: `Harness Architect 유형 내 Top 9%`)
- Opt-in 공개 제출이 쌓이면 `benchmarks.json`이 실측 분포로 업데이트된다.

---

## 6. NDA 마스킹 규격 (`nda.py`)

NDA 모드(`audit-nda.json`, `dashboard-nda.html`)는 다음 항목을 **완전 제거 또는 단방향 익명화**한다:
- 절대 경로(`/Users/...`, `/home/...`, `C:\...`) → 제거
- 레포명·폴더명·에이전트 고유명 → `Agent-01`, `Agent-02` (일관된 익명 ID)
- 추정 목적의 사내/특정 브랜드 고유명사 → 일반 도메인 카테고리(예: `Content Pipeline`, `DevOps Harness`, `Messaging Bridge`)로 치환
- 시크릿 패턴(`sk-...`, `ghp_...`, `xoxb-...`, `AIza...`, 토큰/키 형태) → 탐지 시 `[REDACTED]`
- 호스트명/유저명 → `Machine-A`, `Machine-B`

---

## 7. 산출물 및 `github.io` 흐름

1. 로컬 실행: `python3 -m agent_doctor scan --root ~/Documents/GitHub --out ./out`
2. 생성 파일:
   - `out/audit.json` (원본 전체 데이터, 로컬 전용)
   - `out/audit-nda.json` (NDA 익명 데이터, 공유/웹 뷰어용)
   - `out/dashboard.html` (개인용 셀프 대시보드 — 모든 실제 이름·경로·개선안 포함)
   - `out/dashboard-nda.html` (사외 공유/스크린샷용 NDA 대시보드)
   - `out/report.md` (바텀업 마크다운 리포트)
   - `out/share-card.svg` (GitHub README / SNS 공유용 결과 카드)
3. 다중 머신 병합:
   - `python3 -m agent_doctor merge out-home/audit.json out-work/audit.json --out ./out-merged`
4. GitHub Pages (`docs/index.html`):
   - `audit-nda.json` 드래그앤드롭 또는 URL 해시(`#data=<base64>`)로 서버 전송 없이 즉시 대시보드 렌더링 + 상대점수 계산 + `[익명 점수 공개하기]` Opt-in 버튼 제공.
