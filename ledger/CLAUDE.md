# ledger/ — 본체

| 파일 | 역할 |
|---|---|
| `store.py` | `.ledger/ledger.jsonl` append-only 쓰기(fcntl 잠금 안에서 읽기→ID 할당→추가). Contract·Finding 상태 계산, 활성 Contract(`.ledger/active`), 실행 주체 판별 `actor()`, 결정 주체 정정 R 을 읽을 때 반영 |
| `hooks.py` | Claude Code UserPromptSubmit(턴 시작 HEAD) · Stop(```ledger 블록 → D, 누락 시 1회 반송), git commit-msg(trailer), `install`(git hook 2개 + Claude Code hook 3개 + `.ledger-gate.json`) |
| `brief.py` | SessionStart hook: 활성 C(완료·금지 조건, scope)·최근 D·최신 E·미결 지적을 additionalContext 로 재주입 (3000자 상한) |
| `inspector.py` | 교차 검사. 어댑터(claude/gemini/codex/fake) → 별도 worktree·읽기 전용 실행 → 지적 F. 입력 상한 24000자, 라운드 상한 2, 사람 결정 `decide` |
| `gate.py` | G0~G4 검사, pre-push hook, CI 기준 커밋 고정, close 근거 E 찾기 |
| `report.py` | 읽기 전용 HTML 리포트 (외부 리소스 없음) |
| `cli.py` | `install-hooks` · `contract` · `decision` · `run-test`(E 는 여기서만) · `trace` · `coverage` · `brief` · `inspect` · `finding` · `gate` · `report` · `stats` · `hook` |
| `gitutil.py` | git subprocess 래퍼. 실패하면 예외 (빈 결과로 넘기지 않음) |

## 지켜야 할 것

기록
- 기존 줄 수정 금지. 정정·개정·종료도 새 레코드 (C 는 같은 ID + action revise/close, 결정 주체 정정은 R kind=attribution).
- 에이전트 블록에서는 D 만 받는다. E/PASS 는 거부하고 R.rejected 에 남긴다. D 의 decided_by·refs 는 hook 이 채운다.
- `decision add`·`finding decide` 의 decided_by 는 `store.actor()` 로 정한다: 에이전트 도구 환경(CLAUDECODE 등)이면 `agent`, 아니면 `human`.
  에이전트의 `finding decide` 는 `--delegated "사람이 맡긴 사유"` 가 없으면 거부한다. 에이전트는 결정 주체를 human 으로 정정할 수 없다.

턴과 커밋 연결
- Stop hook 은 `stop_hook_active=true` 이면 다시 반송하지 않는다 (무한 반송 방지). 재시도 때도 유효한 D 는 기록한다.
- 이번 턴 커밋 = 같은 세션의 마지막 R(kind=prompt).head 이후 커밋. 없으면 직전 Stop R 의 head, 그것도 없으면 install base.
- commit-msg 는 아직 어떤 커밋에도 안 붙은 D 중 (활성 Contract 의 D) 또는 (지적에 대한 결정 D)를 trailer 로 붙인다. 지적 반영은 보통 새 Contract 에서 하기 때문이다.
- 기존 trailer 는 ledger 에 있는 C@v 인지 검사한다. trace·coverage 도 ledger 에 없는 Contract trailer 는 연결로 세지 않는다.
- E 는 `worktree_tree()`(임시 인덱스)로 계산한 tree 로 커밋과 연결된다. 실제 인덱스는 건드리지 않는다.

Contract 종료와 Gate
- `contract close` 는 **현재 버전 + HEAD tree + (정해져 있으면) Contract 의 `--test` 명령**에 대한 PASS E 가 있어야 하고, 그 E 의 id·tree 를 close 기록에 남긴다.
- G0: 검사 범위를 계산하지 못하면 막는다 (fail closed).
- G1: trailer 존재·형식·ledger 에 실재. 부모가 둘 이상인 병합 커밋은 건너뛴다. `--ci` 는 형식만 보고, 기준 커밋은 `.ledger-gate.json` 이 처음 커밋된 버전의 값으로 고정한다 (나중에 바꾸면 G1 위반).
- G2: close 기록의 E 가 PASS·현재 버전·같은 tree·Contract 테스트 명령이고, 그 tree 가 어떤 커밋의 내용과 같아야 한다. 이전 형식 close(증빙 없음)는 예전 규칙(현재 버전 PASS E)으로 본다.
- G3: 결정 대기 지적 0. G4: scope 밖 파일은 그 커밋의 D 가 언급해야 한다.

설치와 인스펙터
- 재설치해도 install.json 의 base_commit 은 바꾸지 않는다 (커버리지 분모). CI 용으로 `.ledger-gate.json` 에도 기록.
- 도구 저장소 자신에 설치하면 hook 명령은 `$CLAUDE_PROJECT_DIR`·`git rev-parse` 기준 상대 경로 (개인 경로를 커밋하지 않기 위해).
- 인스펙터 하위 프로세스에는 `LEDGER_HOOKS_OFF=1` 을 넣는다. 이때 Claude Code hook 3개(session-start·prompt·stop)는 아무것도 하지 않는다. git hook 은 끄지 않는다.
  (사본에도 `.claude/settings.json` 이 있어 인스펙터 답변이 Stop hook 에 반송된 적이 있다.)
- 인스펙터 실패(어댑터 오류·is_error·타임아웃·CLI 없음·파싱 실패)는 예외로 올리고 R(kind=inspect_failed, stage=adapter|parse)에 오류와 CLI 출력 원문을 남긴다. 라운드로 세지 않는다. 실패를 지적 0건으로 취급하지 않는다.
- 네트워크·비표준 모듈 import 금지 (tests/check_m1.py 의 NA 검사가 확인).

의존: brief·inspector·gate·report 가 store·gitutil 을 쓰고, inspector·gate·report 는 `cli.build_trace` 를 함수 안에서 import(순환 회피). tests/·experiments/·docs/demo.sh 가 `bin/ledger` 로 호출한다.
단독 확인: `python3 -m unittest discover -s tests -v`
