# Ledger Gate (MVP)

에이전틱 코딩에서 **무엇을 하기로 했고(Contract) → 왜 그렇게 했으며(Decision) → 무엇으로 확인했는가(Evidence)** 를
커밋 단위로 잇는 추적성 도구. 소프트웨어 공학 실습 과제의 1인 프로젝트이며, 현재는 첫 마일스톤(C-M1: 기록 F1 + 커밋 연결 F2)까지 구현되어 있다.

## 레코드 (`.ledger/ledger.jsonl`, append-only)

| 종류 | 만드는 주체 | 내용 |
|---|---|---|
| C Contract | 사람 (`ledger contract open`) | goal · done_when · not_allowed · scope · version |
| D Decision | 에이전트 답변 끝 ```` ```ledger ```` 블록 → Stop hook | what · why · alternatives · refs(C@v) |
| E Evidence | `ledger run-test` 만 | cmd · exit_code · PASS/FAIL · 로그 sha256 · commit |
| R Round | Stop hook | 답변 1회의 기록 결과 (반송/경고 포함) |
| F Finding | (W3 인스펙터, 미구현) | |

E 의 PASS/FAIL 은 테스트 exit code 로만 정해진다. 에이전트가 답변에 "PASS" 라고 써도 E 는 생기지 않는다.

## 사용법

```sh
# 대상 저장소에서
/path/to/ledger-gate/bin/ledger install-hooks          # git commit-msg + Claude Code Stop hook 설치
ledger contract open --goal "..." --done-when "..."    # C-01@v1 열림 (활성)
# ... Claude Code 로 작업 (답변 끝에 ledger 블록) → git commit (trailer 자동)
ledger run-test -- python3 -m unittest                 # E 기록 (HEAD 커밋 기준)
ledger trace HEAD                                      # C → D → 변경 파일 → E
```

에이전트 답변 끝 블록 형식 (한 줄에 JSON 하나, 결정이 없으면 빈 블록):

````
```ledger
{"type":"D","what":"...","why":"...","alternatives":["..."]}
```
````

블록이 없으면 Stop hook 이 1회 반송하고, 반송 뒤에도 없으면 통과시키되 경고 R 레코드를 남긴다.

## 첫 마일스톤 확인

```sh
sh tests/m1_scenario.sh /tmp/m1      # 픽스처 답변으로 C 2개 · 커밋 10개 · 테스트 재현
python3 tests/check_m1.py /tmp/m1    # 기준별 PASS/FAIL (모두 PASS 면 exit 0)
```

## 구조

```
ledger/   store.py (JSONL·잠금·Contract 상태) · hooks.py (Stop/commit-msg/설치) · cli.py · gitutil.py
tests/    m1_scenario.sh · check_m1.py · fixtures/ (가짜 Claude Code transcript)
```

Python 3.10+ 표준 라이브러리만 사용, macOS/Linux (fcntl).

## 범위 밖 (이후 주차)

brief 재주입(W3), 인스펙터 어댑터 F3(W3), Gate G1·G2 pre-push + GitHub Actions(W4), 뷰어·G3·G4(확장).
