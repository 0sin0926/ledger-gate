# Ledger Gate

에이전틱 코딩의 Contract(C) → Decision(D) → Evidence(E) 를 커밋 단위로 잇고, 끊긴 변경은 push·CI 에서 막는 추적성 도구.
Python 3.10+ 표준 라이브러리만 사용한다. `bin/ledger` 로 바로 실행하거나 `pip install .` 후 `ledger`.
이 저장소는 Ledger Gate 자신으로 개발 과정을 기록한다(dogfooding) — `.claude/settings.json` 의 hook 이 켜져 있다.

| 폴더 | 역할 | 세부 |
|---|---|---|
| `ledger/` | 저장소·hooks·brief·인스펙터·Gate·리포트·CLI 본체 | [ledger/CLAUDE.md](ledger/CLAUDE.md) |
| `tests/` | 기능 테스트, 첫 마일스톤 재현 시나리오와 판정 | [tests/CLAUDE.md](tests/CLAUDE.md) |
| `experiments/` | 최종 지표 실험 (인스펙터 탐지율) | [experiments/CLAUDE.md](experiments/CLAUDE.md) |
| `.claude/skills/` | 에이전트용 절차: ledger 블록 쓰기, Inspection | `ledger-block`, `ledger-inspect` |

작업 규칙
- 답변 마지막에 ```ledger 블록(D)을 남긴다 → `.claude/skills/ledger-block/SKILL.md`.
- Contract 를 열고 닫는 것, 인스펙터 지적을 받을지 정하는 것은 사람이 한다.
- 커밋 후 `bin/ledger run-test -- sh tests/run_all.sh` 로 E 를 남긴다. 다른 미커밋 변경이 있으면 치워 두고 돌린다(E 는 tree 해시로 커밋에 연결).
- `--no-verify` 금지. 개인 경로·이메일·API Key 를 커밋하지 않는다.

공통 커맨드
- `sh tests/run_all.sh` — 전체 테스트 + 첫 마일스톤 판정
- `bin/ledger trace <commit>` · `bin/ledger coverage` · `bin/ledger gate` · `bin/ledger report`
