---
name: agent-doctor
description: 최상위 루트와 로컬 에이전트 생태계에서 개별 에이전트(코드 에이전트 · 선언형 .md/.toml 에이전트 · MCP 서버 · 실행형 훅)를 파일 절단 없이 전수 채굴하고, 경량 판정 단계(고정 JSON 계약)로 오탐·외부 포크를 걸러낸 뒤 결정론 5축 채점과 바텀업 대시보드(일반/NDA)를 생성한다.
---

# agent-doctor v4.0 실행 절차 (하이브리드 3단계)

## 1단계: 결정론 후보 채굴 (`mine`)

파일 수 절단 없이 지정한 루트에서 개별 에이전트 후보(`candidates.json`)를 전수 추출한다.

```bash
python3 -m agent_doctor mine --root ~/Documents/GitHub --machine my-macbook --out ./candidates.json
```

## 2단계: 고정 I/O 의미 판정 (`verdicts = judgeAgent(candidates)`)

추출된 `candidates.json`의 각 후보(`candidate_id`, `repo_name`, `rel_path`, `kind`, `snippet`, `repo_is_fork_hint`)를 검토해 아래 고정 스키마로 `verdicts.json`을 작성한다.

```json
[
  {
    "candidate_id": "reelforge-dealer::poc/shorts-factory/dealer_agent.py",
    "is_real_agent": true,
    "ownership": "self",
    "archetype": "pipeline-operator",
    "role_summary": "딜러 차량 영상 제작 파이프라인을 조율하는 실행 에이전트"
  }
]
```

판정 기준:
- `ownership`: `"self"` (내가 만든 에이전트) | `"fork"` (외부 오픈소스 포크/번역본 → 점수 제외) | `"not-agent"` (일반 유틸/배치/오탐 → 점수 제외)
- `archetype`: `minimalist-loop` | `harness-architect` | `swarm-commander` | `pipeline-operator` | `bridge-toolsmith` | `multi-channel-bot`

## 3단계: 결정론 채점 · 다중 머신 병합 · 대시보드 렌더 (`build`)

```bash
python3 -m agent_doctor build candidates-home.json candidates-work.json --verdicts verdicts.json --out ./agent-doctor-out
```

- 일반 버전(`dashboard.html`)과 NDA 익명 버전(`dashboard-nda.html`, `audit-nda.json`, `share-card.svg`)이 동시에 생성되며, 모든 NDA 산출물은 리프 값 독립 누출 검증을 통과해야만 기록된다.
- 대시보드 UI/UX를 수정하거나 새로 렌더링할 때는 반드시 `UI_DESIGN.md`의 규칙(3초 요약, 기본 접힘, 날것의 코드 첫 줄 금지, 클린 라이트 기본 + 다크 토글, 검색·필터·3-뷰 전환)을 따른다.

## 4단계: 진단 결과 기반 수리 처방 (`prescribe`)

```bash
python3 -m agent_doctor prescribe ./agent-doctor-out --include-warn --top 5 --out ./prescriptions.md
```

- `audit.json`의 `FAIL`(옵션 시 `WARN`) 체크를 축별 가중치 기준으로 역산해 예상 회복 점수, 유형별 패치 초안, 수리 프롬프트를 생성한다.
