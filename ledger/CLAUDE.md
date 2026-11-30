# ledger/ — 본체

- `store.py`: `.ledger/ledger.jsonl` append-only 쓰기(fcntl 잠금 안에서 읽기→ID 할당→추가), Contract 상태 계산, 활성 Contract(`.ledger/active`).
- `hooks.py`: Claude Code Stop hook(답변의 ```ledger 블록 → D, 누락 시 1회 반송), git commit-msg(Ledger-Contract/Decision trailer), `install`.
- `cli.py`: `contract`, `run-test`(E 생성은 여기서만), `trace`, `hook`, `install-hooks`.
- `gitutil.py`: git subprocess 래퍼.

지켜야 할 것
- 기존 줄 수정 금지. 정정·개정·종료도 새 레코드(C 는 같은 ID + action revise/close).
- 에이전트 블록에서는 D 만 받는다. E/PASS 는 거부하고 R.rejected 에 남긴다.
- Stop hook 은 `stop_hook_active=true` 이면 다시 반송하지 않는다 (무한 반송 방지).
- commit-msg 는 아직 어떤 커밋에도 안 붙은 D 만 trailer 로 붙인다 (git log trailer 로 계산, 별도 상태 없음).
- 네트워크·비표준 모듈 import 금지 (tests/check_m1.py 의 NA 검사가 확인).

의존: tests/ 가 이 패키지를 `bin/ledger` 로 호출한다.
