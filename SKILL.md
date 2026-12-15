---
name: agent-doctor
description: 최상위 루트와 로컬 에이전트 생태계를 전수조사해 내가 만든 에이전트들의 유형·표면·완성도·추정 목적을 바텀업으로 집계하고, 절대점수·상대점수·셀프 대시보드(일반/NDA 버전)를 생성한다. Claude Code, Gemini/Antigravity, Codex 어디서나 동일하게 실행된다.
---

# agent-doctor 실행 절차

이 스킬은 **결정론적 스캐너(`agent_doctor`)로 객관적 증거와 점수를 산출**한 뒤, 에이전트(LLM)가 추정 목적과 개선 코멘트를 보강해 사용자에게 바텀업 리포트를 전달한다.

## 1. 스캔 실행 (100% 로컬, 외부 전송 없음)

사용자가 지정한 루트(지정하지 않으면 `~/Documents/GitHub` 또는 현재 작업 루트)를 대상으로 결정론 스캐너를 실행한다.

```bash
python3 -m agent_doctor scan --root ~/Documents/GitHub --machine my-macbook --out ./agent-doctor-out
```

여러 장비(예: 집 맥북 + 회사 맥북)를 합산하려면 각 장비에서 `audit.json`을 생성한 뒤 하나로 병합한다.

```bash
python3 -m agent_doctor merge home/audit.json work/audit.json --out ./agent-doctor-merged
```

## 2. 결과 검토 및 LLM 보강 해석

생성된 `report.md`와 `audit.json`을 읽고 다음을 보강해 사용자에게 요약한다:
- 스캐너가 추출한 개별 에이전트의 **유형(Archetype), 실제 사용 여부, 완성도, 추정 목적**이 실제 코드/문서와 맞는지 1차 확인.
- 바텀업 집계 결과: 내가 만든 에이전트 유형 분포, 강점 축, 가장 취약한 축, 우선 개선할 상위 3개 액션.
- 절대점수(0-100)와 상대점수(전체 상위 %, 주력 유형 내 상위 %).

## 3. 프라이버시 및 공개 안내 (Opt-in)

- 기본적으로 어떤 데이터도 외부로 전송하지 않는다.
- 사외 공유나 스크린샷이 필요하면 반드시 NDA 마스킹 검증을 통과한 `dashboard-nda.html`, `audit-nda.json`, `share-card.svg`를 사용한다.
- 상대점수 공개에 참여하고 싶은 경우에만 사용자가 직접 `opt-in-submission.json`을 확인한 뒤 공개 페이지(`github.io`)에 제출하도록 안내한다.
