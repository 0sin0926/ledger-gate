# ledger/ — 본체

- `store.py`: `.ledger/ledger.jsonl` append-only 쓰기(fcntl 잠금 안에서 읽기→ID 할당→추가), Contract 상태 계산, 활성 Contract(`.ledger/active`).
- `hooks.py`: Claude Code UserPromptSubmit hook(턴 시작 HEAD 기록), Stop hook(답변의 ```ledger 블록 → D, 누락 시 1회 반송), git commit-msg(Ledger-Contract/Decision trailer), `install`.
- `cli.py`: `contract`, `run-test`(E 생성은 여기서만), `trace`, `hook`, `install-hooks`.
- `gitutil.py`: git subprocess 래퍼.

지켜야 할 것
- 기존 줄 수정 금지. 정정·개정·종료도 새 레코드(C 는 같은 ID + action revise/close).
- 에이전트 블록에서는 D 만 받는다. E/PASS 는 거부하고 R.rejected 에 남긴다.
- Stop hook 은 `stop_hook_active=true` 이면 다시 반송하지 않는다 (무한 반송 방지). 재시도 때도 유효한 D 는 기록한다.
- 이번 턴 커밋 = 같은 세션의 마지막 R(kind=prompt).head 이후 커밋. prompt 기록이 없으면 직전 Stop R 의 head, 그것도 없으면 install base. 반송 R 은 head 를 남기지 않는다.
- D 의 decided_by·refs 는 에이전트 값을 무시하고 hook 이 채운다.
- commit-msg 는 commits 가 비어 있고 아직 어떤 커밋에도 안 붙은 D 만 trailer 로 붙인다. 기존 trailer 는 ledger 에 있는 C@v 인지 검사한다.
- E 는 `worktree_tree()`(임시 인덱스) 로 계산한 tree 로 커밋과 연결된다. 실제 인덱스는 건드리지 않는다.
- 재설치해도 install.json 의 base_commit 은 바꾸지 않는다(커버리지 분모).
- 네트워크·비표준 모듈 import 금지 (tests/check_m1.py 의 NA 검사가 확인).

의존: tests/ 가 이 패키지를 `bin/ledger` 로 호출한다.
