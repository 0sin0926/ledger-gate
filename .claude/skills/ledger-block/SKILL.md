---
name: ledger-block
description: Ledger Gate 가 설치된 저장소에서 답변을 끝낼 때 결정을 ```ledger 블록으로 남기는 방법. 커밋을 만들었거나 설계·구현 결정을 내린 턴의 마지막에 사용한다. Stop hook 이 블록 누락·형식 오류로 답변을 반송했을 때도 사용한다.
---

# ledger 블록 남기기

이 저장소는 Ledger Gate 로 자기 개발을 기록한다. Stop hook 이 답변 마지막의 ```ledger 블록을 읽어 D(Decision) 레코드로 남긴다.

## 형식

답변 맨 끝에, 한 줄에 JSON 하나:

````
```ledger
{"type":"D","what":"무엇을 정했나","why":"왜 그렇게 정했나","alternatives":["검토했지만 안 고른 대안"]}
```
````

- 이번 턴에 커밋을 만들었다면 D 가 **1개 이상** 있어야 한다. 없으면 1회 반송된다.
- 커밋도 결정도 없었다면 빈 블록(```ledger 다음 줄에 바로 ```)을 남긴다.
- `decided_by`·`refs` 는 쓰지 않는다. hook 이 채운다(에이전트가 쓴 값은 무시된다).
- E(테스트 결과)나 PASS 판정을 블록에 쓰지 않는다. 증빙은 `bin/ledger run-test -- sh tests/run_all.sh` 로만 생긴다.

## 하지 말 것

- Contract 를 스스로 열거나(`ledger contract open`) 닫지 않는다. 사람이 정한다.
- 인스펙터 지적을 대신 결정하지 않는다(`ledger finding decide` 는 사람 몫).
- `git commit --no-verify` 로 commit-msg hook 을 건너뛰지 않는다. CI 의 Gate G1 이 잡는다.
