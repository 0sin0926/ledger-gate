# Ledger Gate (MVP)

에이전틱 코딩에서 **무엇을 하기로 했고(Contract) → 왜 그렇게 했으며(Decision) → 무엇으로 확인했는가(Evidence)** 를
커밋 단위로 잇는 추적성 도구. 소프트웨어 공학 실습 과제의 1인 프로젝트이며, 현재는 첫 마일스톤(C-M1: 기록 F1 + 커밋 연결 F2)까지 구현되어 있다.

## 레코드 (`.ledger/ledger.jsonl`, append-only)

| 종류 | 만드는 주체 | 내용 |
|---|---|---|
| C Contract | 사람 (`ledger contract open`) | goal · done_when · not_allowed · scope · version |
| D Decision | 에이전트 답변 마지막 ```` ```ledger ```` 블록 → Stop hook | what · why · alternatives · refs(C@v, hook 이 채움) · commits(이번 턴 커밋) |
| E Evidence | `ledger run-test` 만 | cmd · exit_code · PASS/FAIL · 로그 sha256 · tree · commit · dirty |
| R Round | UserPromptSubmit·Stop hook / install | 턴 시작 HEAD, 답변 1회의 기록 결과 (반송/경고 포함), 설치 이력 |
| F Finding | (W3 인스펙터, 미구현) | |

E 의 PASS/FAIL 은 테스트 exit code 로만 정해진다. 에이전트가 답변에 "PASS" 라고 써도 E 는 생기지 않는다.

연결 규칙
- C → 커밋: commit-msg hook 이 활성 Contract 를 `Ledger-Contract: C-01@v2` trailer 로 붙인다. 이미 있으면 ledger 에 있는 C@v 인지 검사한다.
- D → 커밋: 보통의 Claude Code 흐름(턴 안에서 커밋 → 턴 끝 Stop)에서는 Stop hook 이 그 턴(UserPromptSubmit 이후)의 커밋을 D.commits 에 적는다. 커밋 없이 결정만 한 턴의 D 나, 턴이 끝난 뒤 사람이 만든 커밋은 `Ledger-Decision` trailer 로 다음 커밋에 붙는다.
- E → 커밋: 테스트가 돈 내용의 git tree 해시가 커밋의 tree 와 같으면 그 커밋의 증빙이다. 커밋 전에 테스트해도 그대로 커밋하면 연결된다.

## 사용법

```sh
# 대상 저장소에서
/path/to/ledger-gate/bin/ledger install-hooks          # git commit-msg + Claude Code UserPromptSubmit·Stop hook 설치
ledger contract open --goal "..." --done-when "..."    # C-01@v1 열림 (활성)
# ... Claude Code 로 작업 (답변 마지막에 ledger 블록) → git commit (trailer 자동)
ledger run-test -- python3 -m unittest                 # E 기록 (테스트한 내용의 tree 로 커밋과 연결)
ledger trace HEAD                                      # C → D → 변경 파일 → E
ledger coverage                                        # 설치 이후 커밋 중 C·D·PASS E 가 모두 연결된 비율
```

에이전트 답변 마지막 블록 형식 (한 줄에 JSON 하나, 커밋도 결정도 없으면 빈 블록):

````
```ledger
{"type":"D","what":"...","why":"...","alternatives":["..."]}
```
````

블록이 없거나, 형식이 틀리거나, 그 턴에 커밋을 만들었는데 D 가 없으면 Stop hook 이 1회 반송한다.
반송 뒤에도 해결되지 않으면 통과시키되(유효한 D 는 기록) 경고 R 레코드를 남긴다.

## 첫 마일스톤 확인

```sh
sh tests/m1_scenario.sh /tmp/m1      # 픽스처 답변으로 C 2개 · 커밋 10개 · 테스트 · 음성 케이스 재현
python3 tests/check_m1.py /tmp/m1    # 기준별 PASS/FAIL (모두 PASS 면 exit 0)
```

## 구조

```
ledger/   store.py (JSONL·잠금·Contract 상태) · hooks.py (Stop/commit-msg/설치) · cli.py · gitutil.py
tests/    m1_scenario.sh · check_m1.py · fixtures/ (가짜 Claude Code transcript)
```

Python 3.10+ 표준 라이브러리만 사용, macOS/Linux (fcntl).

## 알려진 한계 (MVP)

- C 를 사람이 승인했는지는 강제하지 않는다. `opened_via`(tty/non-tty)만 기록한다.
- `run-test` 는 어떤 명령이든 받는다. 무엇을 "테스트"로 인정할지는 Gate(W4)에서 Contract 와 대조한다.
- `.ledger/` 는 git 에 커밋하지 않는다(.gitignore). 저장소를 새로 받으면 ledger 는 따라오지 않는다.
- `contract revise` 로 필드를 빈 값으로 되돌릴 수는 없다.
- 커밋 전 테스트는 git 에 add 되지 않은 새 파일을 tree 에 넣지 않는다 → 그런 경우 E 가 커밋에 연결되지 않는다(보수적으로 실패).
- D.commits 는 커밋 해시로 저장한다. amend/rebase 로 해시가 바뀌면 그 D 는 trace 에서 빠진다(trailer 로 붙은 D 는 유지).
- 첫 마일스톤 판정의 금지 조건(NA) 검사는 정적 검사(import 이름·문자열)다. subprocess 로 외부를 부르는 경우는 코드 리뷰로만 확인했다.
- macOS/Linux(fcntl) 에서만 확인했다.

## 범위 밖 (이후 주차)

brief 재주입(W3), 인스펙터 어댑터 F3(W3), Gate G1·G2 pre-push + GitHub Actions(W4), 뷰어·G3·G4(확장).
