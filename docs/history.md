# 개발 흐름: 계획 → 첫 마일스톤 → 고도화

## 1. 계획 (제안 단계)

**문제.** 에이전트와 함께 만든 코드에서 "왜 그렇게 했나" 와 "무엇으로 확인했나" 가 사라진다. 실제 사례로, 데이터 분석 프로젝트의 모델이 LightGBM 에서 HistGradientBoosting 으로 바뀐 이유를 나중에 아무도 설명하지 못했다.

**해결.** 모든 커밋을 C(Contract) · D(Decision) · E(Evidence) 에 잇고, 연결이 끊기면 Gate 로 막는다.

| 기능 | 계획 | 우선순위 |
|---|---|---|
| F1 Capture | Stop hook 이 답변의 ledger 블록을 D 로 기록, 누락 시 반송 | 핵심 |
| F2 Link | commit trailer 로 C·D 를 커밋에, E 는 exit code + 로그 해시 | 핵심 |
| F3 Inspect | 다른 모델의 읽기 전용 인스펙터가 C 와 변경을 맞대어 지적 | 핵심 |
| F4 Gate | G1 trailer · G2 닫힌 C 의 PASS E (핵심), G3 지적 결정 · G4 scope (확장) | 핵심/확장 |
| F5 Review | 리뷰 화면에서 지적 받음/안 받음 | 확장 |

설계 결정: D-01 저장은 JSONL 한 파일, D-02 인스펙터는 다른 벤더·읽기 전용, D-03 subprocess 로 격리, D-04 로컬 + CI 두 겹, D-05 어댑터로 벤더 교체.

6주 계획: W1 스키마·CLI·Stop hook → W2 trailer·trace·E (**첫 마일스톤 C-M1**) → W3 brief 재주입·인스펙터 어댑터 → W4 Gate G1·G2 (pre-push + GitHub Actions, `--no-verify` 탐지) → W5 사례 적용 → W6 지표 (커버리지 ≥ 95%, 심은 결함 10개 탐지율, 오버헤드).

## 2. 첫 마일스톤 (C-M1)

기준 "기록(F1)과 커밋 연결(F2)이 끊김 없이 동작한다" 를 판정할 수 있는 문장으로 고쳐(v2 → v3) 구현했다.

| # | 기준 (v3) | 결과 |
|---|---|---|
| M1-1 | 고정 픽스처로 재현한 시나리오에서 설치 이후 커밋 10/10 에 실재하는 `C-xx@vN` trailer | PASS |
| M1-2 | trace 에 C@v · D-id · 변경 파일 · E(exit code + sha256) | PASS |
| M1-3 | 답변에 "PASS" 를 써도 E 가 생기지 않고, E 는 run-test 로만, sha256 = 로그 파일 | PASS |
| M1-4 | 블록 누락·형식 오류·커밋한 턴의 D 0개 → 1회 반송, 두 번째는 통과 + 경고 | PASS |
| NA | 기존 줄 불변 · 외부 전송 없음 · 무승인 설치 없음 | PASS |

`sh tests/m1_scenario.sh OUT && python3 tests/check_m1.py OUT` 으로 지금도 재현된다 (`tests/run_all.sh` 에 포함).

당시 Inspection(Sonnet 리뷰어 3명이 읽는 순서를 달리해 읽고 Coordinator 가 합침, 2라운드)에서 14건을 받았다. 가장 큰 지적은 **판정이 5/5 PASS 인데 시나리오가 실제 Claude Code 순서(턴 안에서 커밋 → 그 뒤 Stop)와 달라 D 가 한 커밋씩 밀리는 결함을 가리고 있었다**는 것이다. 테스트가 아니라 정한 것과 만든 것을 맞대어 읽어야 나오는 결함이었다.

**달라진 것.** 계획에 있던 Ledger server(127.0.0.1 HTTP)를 빼고, hook·CLI 가 파일 잠금(`fcntl`)으로 JSONL 에 직접 쓰게 했다. 첫 마일스톤에서 서버가 하는 일은 쓰기와 ID 부여뿐이었고, 서버를 두면 상주 프로세스와 실행 순서만 늘어난다.

**커밋 해시 변경.** 공개 전에 커밋 작성자 이메일을 GitHub noreply 주소로 바꾸면서 해시가 바뀌었다. 내용은 같다.

| 당시 보고서의 해시 | 현재 해시 | 내용 |
|---|---|---|
| `4af9f8e` | `5f22ffd` | 첫 마일스톤 구현 |
| `128222a` | `d8c47b1` | Inspection Round 1 반영 |
| `cb97a2b` | `8711cb6` | Round 2 반영 (= 이번 고도화의 기준 커밋) |

## 3. 고도화 (W3 ~ W6)

`8711cb6` 에 Ledger Gate 자신을 설치하고(dogfooding), 이후 모든 작업을 Contract 단위로 열고 닫았다.

| Contract | 내용 | 커밋 |
|---|---|---|
| C-01 | 자기 저장소 설치(상대 경로 hook), pip 패키징, pre-push·SessionStart | `5f279b0` |
| C-02 (W3) | SessionStart brief 재주입, 인스펙터 어댑터, Finding·결정 | `e81a8c9` |
| C-03 (W4) | Gate G1~G4, pre-push, GitHub Actions, close 시 G2 | `d5f3c6d` |
| C-04 (F5·W6) | CLI 연결, HTML 리포트, 통계, 기능 테스트 | `de2505d` |
| C-05 (W6) | 인스펙터 실패 감지, 심은 결함 실험, 프롬프트 개선, 오버헤드 측정 | `d76bd7a` `e42fae6` |
| C-06 | 운영지침(CLAUDE.md)·skills·README·문서 | `4a24568` 이후 |
| C-07 | 자기 인스펙션 Round 1 지적 12건 반영 | `f4d4aed` |

### 계획에서 바뀐 것

| 계획 | 실제 | 까닭 |
|---|---|---|
| 인스펙터는 다른 벤더 | 같은 벤더의 다른 모델·다른 프로세스(Claude Sonnet) | Gemini CLI 는 API Key 없는 로그인이 막혔고 Codex 는 설치되지 않았다. 개인 API Key 를 쓰지 않기로 했으므로 어댑터만 만들어 두었다 |
| 토큰 상한 | 입력 문자 수 상한(24000자) + 턴 상한 | CLI 마다 토큰 상한 옵션이 다르다 |
| CI 에서 G1·G2 | CI 는 G1(trailer)만, G2~G4 는 pre-push | `.ledger/` 를 커밋하지 않아 CI 에는 C·E 기록이 없다 |
| F5 리뷰 화면에서 결정 | 읽기 전용 HTML 리포트 + CLI 결정 | 결정을 저장하려면 서버가 필요한데 서버를 뺐다 |
| W5 다른 사례 프로젝트에 적용 | 이 저장소 자신에 적용 | 마감 안에 실제 개발 이력이 쌓이는 곳이 이 저장소뿐이었다 |
| 라운드 요약용 작은 모델(Haiku) | 쓰지 않음 | 요약을 hook 안에서 부르면 매 턴 지연·비용이 생긴다. brief 는 기록을 규칙으로 잘라 만든다 |
| 다른 벤더 에이전트의 hook | 구현하지 않음 | 범위 밖. 결정 주체 판별에만 환경 변수(`CODEX_SANDBOX`, `GEMINI_CLI`)를 넣었다 |

### 자기 인스펙션이 찾은 것

테스트가 모두 통과한 상태에서 Round 1 이 12건을 냈다 ([원문](inspection/self-round1.md)). 그중 세 가지:

- **F-03.** 탐지율을 올리려고 프롬프트에 "금지 조건을 하나씩 확인하라" 를 넣었다. 그런데 정작 금지 조건 자체가 프롬프트에 들어가지 않고 있었다. 탐지율 10/10 은 금지 조건을 읽어서 나온 값이 아니었다.
- **F-10.** CLI 가 `decided_by="human"` 을 하드코딩하고 있어서, 에이전트가 남긴 결정 20개가 모두 사람 결정으로 기록됐다. 기록은 고치지 않고(append-only) 정정 레코드를 덧붙였다. 이제 실행 주체를 판별하고, 에이전트의 지적 결정은 위임 사유가 있어야만 받는다.
- **F-06.** 범위 계산이 실패하면 Gate 가 "커밋 0개 검사: 통과" 로 끝났다. 이제는 막는다(G0).

반영하던 중에 한 가지를 더 발견했다. 지적에 대한 결정 D 가 반영 커밋의 trailer 에 붙지 않았다. 결정이 검사 대상 Contract 를 가리키는데, 반영은 새 Contract 에서 했기 때문이다 (D-35 로 수정).

### 실제 Claude Code 세션으로 한 번 더

픽스처가 아닌 실제 세션(`claude -p`, Haiku 5.5)에게 C-08(`ledger --version` 추가)을 맡겼다. 다음이 모두 실제 hook 으로 동작했다.

- SessionStart 가 brief(930자)를 넣었다.
- 에이전트가 커밋했고, commit-msg 가 `Ledger-Contract: C-08@v1` 을 붙였다.
- 에이전트가 직접 `run-test` 로 E-12 PASS 를 남겼다.
- Stop hook 이 답변 끝 블록을 D-38 로 기록해 그 턴의 커밋에 연결했다.

에이전트는 최종 답변에 "커밋 메시지에는 Ledger trailer 가 없습니다" 라고 썼다. 실제로는 Contract trailer 가 붙어 있었다. 에이전트의 자기 보고를 믿지 않고 기록으로 확인해야 하는 이유를 보여 주는 작은 예다.

### 자기 인스펙션 Round 2 (Follow-up)

첫 시도에서는 인스펙터 세션 안에서 이 저장소의 Stop hook 이 돌아 답변이 반송되는 바람에 실패했다. 원인을 고친 뒤 다시 돌려 11건(high 1)을 받았다 ([원문](inspection/self-round2.md)). 10건은 받고, 병합 커밋 검사(F-19)는 백로그로 두었다. 같은 Contract 의 라운드 상한(2)에 닿아 Round 3 은 하지 않았다.
