---
name: ledger-inspect
description: Ledger Gate 의 교차 검사(Inspection)를 돌리고 결과를 사람에게 넘기는 절차. 기능 하나(Contract)를 다 만들고 테스트 E 가 PASS 인 뒤, Contract 를 닫기 전에 사용한다.
---

# Inspection 절차

1. 진입 조건: 대상 커밋들이 Contract trailer 를 갖고, `bin/ledger trace <커밋>` 에 PASS E 가 있다.
2. 실행: `bin/ledger inspect <base>..<tip> --adapter claude` (다른 벤더 CLI 가 있으면 `--adapter codex|gemini`).
   - 인스펙터는 새 프로세스·별도 worktree·읽기 전용 도구(Read/Grep/Glob)로 돈다. 코드를 고치지 않는다.
   - 같은 Contract 는 2라운드까지. 넘기려면 사람이 `--max-rounds` 를 올린다.
3. 결과를 사람에게 보여 준다: `bin/ledger finding list --open`.
   **받음/안 받음은 사람이 정한다**: `bin/ledger finding decide F-xx accept|reject --why "..."`.
   에이전트는 판단 근거(코드 위치, 재현 방법)를 정리해 줄 수는 있지만 결정 명령을 실행하지 않는다.
4. 받은 지적만 고치고 커밋한다(결정 D 가 그 커밋에 trailer 로 붙는다). 테스트 E 를 다시 남긴다.
5. 필요하면 2라운드(Follow-up) 검사. 그 뒤 남은 low/medium 은 백로그로 둔다.
6. `bin/ledger gate` 가 통과하면(G3: 미결 지적 0) 사람이 Contract 를 닫는다.
