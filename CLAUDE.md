# Ledger Gate

에이전틱 코딩의 Contract(C) → Decision(D) → Evidence(E) 를 커밋 단위로 잇는 추적성 도구 (MVP: 첫 마일스톤 C-M1).
Python 표준 라이브러리만 사용한다. 패키지 설치 없이 `bin/ledger` 로 실행.

| 폴더 | 역할 | 세부 |
|---|---|---|
| `ledger/` | 저장소·hooks·CLI 본체 | [ledger/CLAUDE.md](ledger/CLAUDE.md) |
| `tests/` | 첫 마일스톤 재현 시나리오와 판정 | [tests/CLAUDE.md](tests/CLAUDE.md) |

공통 커맨드
- `sh tests/m1_scenario.sh /tmp/m1 && python3 tests/check_m1.py /tmp/m1` — 마일스톤 판정
- `bin/ledger trace <commit>` — 추적 매트릭스
