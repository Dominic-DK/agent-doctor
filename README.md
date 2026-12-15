# agent-doctor

> 내가 만들었거나 운영 중인 모든 AI 에이전트·하네스·봇·MCP를 **100% 로컬에서 전수조사**하고, **절대점수(5축 100점) · 상대점수(백분위) · NDA 익명 공유 대시보드**를 생성하는 결정론적 진단 키트.

- **웹 뷰어 & 안내 (GitHub Pages)**: https://dominic-dk.github.io/agent-doctor/
- **외부 의존성 0개**: Python 3.9+ 표준 라이브러리만으로 동작합니다.
- **프레임워크 무관**: Claude Code, Gemini(Antigravity), Codex, LangGraph, 직접 짠 while 루프, 슬랙·디스코드 봇까지 구현 방식에 상관없이 정적 표면·실행 흔적·하네스 구성을 진단합니다.

---

## 빠른 시작

```bash
git clone https://github.com/Dominic-DK/agent-doctor.git
cd agent-doctor

# 1) 1단계: 결정론 후보 채굴 (파일 절단 없이 개별 에이전트 추출, 100% 로컬)
python3 -m agent_doctor mine --root ~/Documents/GitHub --machine home-macbook --out ./candidates-home.json

# 2) 2단계: 에이전트(Claude/Gemini/Codex)에게 SKILL.md로 candidates.json 의미 판정 → verdicts.json

# 3) 3단계: 다중 머신 병합 + 개별 에이전트 5축 채점 + 일반/NDA 대시보드 생성
python3 -m agent_doctor build candidates-home.json candidates-work.json --verdicts verdicts.json --out ./out-merged

# (오프라인 1줄 원샷 실행도 가능)
python3 -m agent_doctor scan --root ~/Documents/GitHub --out ./out

# 4) 진단 결과 기반 수리 처방전 · 예상 회복 점수 · 패치 초안 생성
python3 -m agent_doctor prescribe ./out --include-warn --top 5 --out ./prescriptions.md
```

스킬(`SKILL.md`)을 Claude Code, Gemini(Antigravity), Codex에 그대로 넘겨서 실행할 수도 있습니다.

---

## 생성되는 산출물

| 파일 | 용도 | 외부 공유 |
| --- | --- | --- |
| `dashboard.html` | 개인용 셀프 대시보드 (실제 레포명·경로·개선안 포함) | 로컬 전용 |
| `dashboard-nda.html` | 사외 공유·스크린샷용 NDA 대시보드 (`Agent-01` 등 익명화) | 가능 |
| `audit-nda.json` | 브라우저 로컬 뷰어(`github.io`) 드래그앤드롭용 익명 데이터 | 가능 |
| `share-card.svg` | GitHub README / SNS 공유용 결과 카드 (NDA 검증 통과본) | 가능 |
| `report.md` | 터미널·위키용 바텀업 마크다운 리포트 | 로컬 전용 |
| `opt-in-submission.json` | 선택적(Opt-in) 리더보드 참여용 최소 익명 수치 페이로드 | 선택 동의 시 |

---

## 진단 체계

### 6개 아키타입 (자동 분류)
- `Minimalist Loop`: 작고 명확한 단일 루프/CLI 에이전트
- `Harness Architect`: 훅·스킬·결정론 게이트·규칙 체계 중심
- `Swarm Commander`: 서브에이전트·멀티모델·병렬 오케스트레이션
- `Pipeline Operator`: 콘텐츠·데이터·ML·업무 다단계 자동화 파이프라인
- `Bridge & Toolsmith`: MCP 서버, 브라우저·디바이스 릴레이, 에이전트용 도구 계층
- `Multi-Channel Bot`: 슬랙·디스코드·웹훅·상시 구동 봇

### 5축 절대점수 (각 20점, 총 100점)
1. **계약·결정성**: 입출력 스키마/타입 계약, 결정론 테스트·검증 게이트
2. **통제·안전**: 실행 상한(timeout/max_steps/budget), 시크릿 위생, 부작용·서브에이전트 가드레일(미보유 시 `N/A` 보정)
3. **관측·복구**: 구조화 로깅/트레이스, 명시적 에러 핸들링 및 복구, 운영 문서화
4. **하네스 설계**: 지침·스킬·훅 구조화, 패키징 및 엔트리포인트
5. **실사용·완성도**: 지속적 커밋 이력, 실제 실행 흔적, 시스템 성숙도 단계

---

## 프라이버시 & NDA 안전장치

- 모든 스캔과 채점은 **100% 로컬 오프라인**에서 끝납니다.
- `nda.py`는 블랙리스트 치환이 아니라 **화이트리스트 복사 + 독립 리프 값 누출 검증(`verify_nda_clean`)**을 거쳐, 절대 경로·레포명·호스트명·이메일·Git URL·시크릿 패턴이 하나라도 남으면 파일 생성을 중단합니다.
- 상대점수 공개는 강제가 아닌 **Opt-in 권유** 방식입니다.

---

## 테스트

```bash
python3 -m unittest discover -s tests -v
```
