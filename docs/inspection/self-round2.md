# 자기 저장소 인스펙션 Round 2 — Follow-up (원문)

- 대상: `e42fae6..aa8d665` (커밋 4개: Round 1 반영, 문서, 실제 Claude Code 세션의 커밋, hook 수정 / Contract C-07@v1, C-06@v1, C-08@v1, C-09@v1)
- 인스펙터: `claude` 어댑터, 모델 `claude-sonnet-5-5`, 새 프로세스 · 별도 worktree · 읽기 전용
- 프롬프트 24045자 (잘림: True), 27턴, 206.2초, $1.35, 사본 변경: False
- 라운드: C-06 은 2라운드째(상한). Round 3 은 없다.

## 첫 시도는 실패했다

처음 실행했을 때 인스펙터의 최종 출력이 findings JSON 이 아니라 아래 문장이었다 (`R-09`, stage=parse).

~~~
이번 턴에는 커밋도 결정도 없습니다. 검사 결과는 앞서 낸 JSON 이 전부이고, 저장소 파일은 바꾸지 않았습니다. 그래서 빈 블록을 남깁니다.

```ledger
```
~~~

검사 대상 사본에도 이 저장소의 `.claude/settings.json` 이 있었다. 그래서 인스펙터 세션 안에서 Ledger 의 Stop hook 이 돌았고, ledger 블록이 없는 답변을 반송했다. 인스펙터는 그 반송에 답했고, 그 답이 최종 출력이 됐다. Round 1 에서 받은 F-02 덕분에 이 실패는 "지적 0건" 으로 넘어가지 않고 원문이 남았다. 인스펙터 하위 프로세스에서 Ledger hook 을 끄도록 고친 뒤(커밋 `aa8d665`, C-09) 다시 돌렸다.

## 결정

사용자가 작업 전체를 에이전트에게 맡겨 에이전트가 결정했다 (`decided_by=agent`, 위임 사유 기록). 반영 커밋은 C-10.

| F | 심각도 | 결정 | 이유 |
|---|---|---|---|
| F-13 | None | 받음 | ledger/CLAUDE.md 를 결정 주체·G2·G0·병합 커밋·LEDGER_HOOKS_OFF·명령 목록까지 실제 코드에 맞춘다 |
| F-14 | None | 받음 | 자리표시자는 마지막 커밋 직전 실제 값으로 채운다 (커버리지는 커밋할 때마다 바뀌므로) |
| F-15 | None | 받음 | experiments/CLAUDE.md 를 세트 인자·held-out·3회 반복·실측 비용에 맞춘다 |
| F-16 | None | 받음 | CI 의 기준 커밋은 .ledger-gate.json 이 처음 추가된 커밋의 값으로 고정하고, 이후 값이 다르면 G1 위반으로 표시한다 |
| F-17 | None | 받음 | 이 저장소에는 해당 Contract 가 없지만(C-01~06 은 아직 열림, 07~09 는 새 방식으로 닫힘), 이전 형식의 close 기록은 예전 규칙(현재 버전 PASS E)으로 검사하는 호환 경로를 둔다 |
| F-18 | None | 받음 | gate G2 가 E 의 cmd 가 Contract test 와 같은지, close.tree 가 검사 범위 안 어떤 커밋의 tree 인지 확인하게 한다 |
| F-19 | None | 안 받음 | 병합 커밋의 충돌 해결 내용 검사는 이번 범위 밖. trailer 없는 병합 커밋을 막으면 정상 PR 이 모두 실패한다. README 한계에 적고 백로그로 둔다 |
| F-20 | None | 받음 | 어댑터 오류 R 에 CLI stdout/stderr 앞부분(2000자)을 함께 남긴다 |
| F-21 | None | 받음 | 설치되지 않은 codex 어댑터로 FileNotFoundError 경로를 실제로 시험한다. 타임아웃·JSON 오류 경로는 같은 except 절이라 백로그(부분 수용) |
| F-22 | None | 받음 | 세 hook 모두와, LEDGER_HOOKS_OFF 에서도 commit-msg 가 trailer 를 붙이는지 테스트로 고정한다 |
| F-23 | None | 받음 | README 결과 표에 자동 엄격 채점을 앞에 두고, 수동 확인은 구현 에이전트가 했다고 밝힌다 |

## 인스펙터 출력 원문 (고치지 않음)

```json
{"verdict":"FAIL","findings":[{"severity":"high","location":"ledger/CLAUDE.md:8","issue":"C-06 완료 조건(운영지침이 실제 절차와 일치)이 깨졌다. 이 파일은 지적 결정을 `decide → D decided_by=human` 이라 적는데, 코드는 실행 주체에 따라 human/agent 로 기록하고 에이전트는 `--delegated` 없이는 거부된다(inspector.py:262-285). 23번째 줄 근처의 `contract close` 설명은 '현재 버전 PASS E' 로 남아 있다. 실제로는 HEAD tree·Contract test 명령까지 보고(cli.py:88, gate.py:49), 닫을 때 E 를 기록하며, gate G2 가 이를 재확인한다. 이 문서는 G0 범위 실패, 병합 커밋 건너뛰기, `LEDGER_HOOKS_OFF` 도 다루지 않는다. cli.py 설명에는 inspect·gate·finding·report·stats 가 없다.","suggestion":"하위 CLAUDE.md 를 이번 변경 기준으로 다시 쓴다: 결정 주체 판별, close/G2 조건, G0, LEDGER_HOOKS_OFF, 명령 목록."},{"severity":"medium","location":"docs/metrics.md:11","issue":"`__HEAD__`, `__N__`, `__R2_IN__`, `__R2_TURNS__`, `__R2_TIME__`, `__R2_COST__`, `__D_AGENT__`, `__D_DELEG__`, `__D_HUMAN__` 같은 자리표시자가 채워지지 않은 채 커밋됐다(11행, 70행, 76~78행). README 의 결과 표는 '추적성 커버리지 100% (docs/metrics.md 의 최종 커밋 수 기준)' 라고 이 문서를 근거로 대는데, 그 근거 칸이 비어 있다. 결정 주체 표도 비어 있다.","suggestion":"실제 값(`ledger coverage --json`, `ledger stats`)으로 채운다. 못 채운 항목은 README 가 그 수치를 근거로 대지 않게 한다."},{"severity":"medium","location":"experiments/CLAUDE.md:3","issue":"이 문서는 실제 실험 절차와 맞지 않는다. 사용법을 `run.sh <출력폴더> [adapter] [model]` 로 적지만, run.sh:9 는 첫 인자가 세트 이름(cart|booking)이다. 문서대로 실행하면 실패한다. booking(held-out) 세트와 3회 반복 절차가 빠져 있다. '1회 약 0.3~1달러' 는 metrics.md 의 $0.11~0.12 와 다르다. '10개 결함' 이라는 설명도 cart 만 다룬다.","suggestion":"run.sh 인자(세트 포함), 두 세트의 역할, 회차 수, 실제 비용을 반영해 갱신한다."},{"severity":"medium","location":"ledger/gate.py:31","issue":"D-26 이 짚은 '`.ledger-gate.json` 의 base_commit 을 HEAD 로 고치면 CI 가 아무것도 검사하지 않는다' 는 경로가 그대로다. G0 은 git 명령이 실패할 때만 막는다. base_commit 은 PR 이 바꿀 수 있는 파일이고(workflow 는 PR head 를 checkout 한다), 바뀐 값이 유효하면 범위가 0개가 되어 '통과' 한다. 이 경로는 테스트도 없다.","suggestion":"CI 에서는 PR base sha(`github.event.pull_request.base.sha`)나 이전 push sha 를 기준으로 쓴다. 최소한 base 가 HEAD 와 같거나 기준이 앞으로 당겨진 경우를 경고·차단한다."},{"severity":"medium","location":"ledger/gate.py:96","issue":"추측: G2 가 이제 close 기록의 `evidence` 를 요구한다. 이 변경 전에 닫힌 Contract(C-01~C-05 등)의 close 기록에는 `evidence` 가 없어 `close={}` → `e=None` 이 된다. 그러면 pre-push 가 닫힌 Contract 마다 G2 위반을 내서 이 저장소 자신의 push 가 막힐 수 있다. 기존 줄을 고칠 수 없으니 정정 기록 경로도 없다. 이 경우를 다루는 테스트가 없다.","suggestion":"evidence 필드가 없는 옛 close 는 별도로 처리한다(예: 정정 R 로 근거 E 를 지정하거나 레거시로 표시). 그 경로를 테스트한다."},{"severity":"low","location":"ledger/gate.py:99","issue":"D-25 는 'gate G2 가 close 기록의 E 를 재확인한다' 고 했다. 실제로는 `e.tree != close.tree` 만 비교하는데, close.tree 는 닫을 때 같은 E 에서 복사한 값이라 항상 같다. 그래서 이 비교는 아무것도 검증하지 못한다. E 의 cmd 가 Contract 의 `test` 와 같은지도, 그 tree 가 이력의 커밋 tree 인지도 확인하지 않는다. 이후 E 나 close 기록이 달라져도 gate 에서는 못 잡는다.","suggestion":"gate 에서도 `closing_evidence` 와 같은 조건(cmd == c['test'], E.tree 가 범위 안 커밋의 tree)을 다시 검사한다."},{"severity":"low","location":"ledger/gate.py:77","issue":"병합 커밋(부모 2개 이상)은 내용과 상관없이 G1 에서 빠진다. 충돌 해결 내용을 담았거나 `--no-verify` 로 만든 병합 커밋은 trailer 없이 그대로 통과하므로, `--no-verify` 우회를 CI 에서 잡는다는 G1 의 목적이 약해진다. 테스트(test_ledger.py:357)는 변경이 없는 깔끔한 병합만 확인한다.","suggestion":"병합 커밋도 자동 병합과 다른 변경(`git diff-tree --cc` 가 비지 않음)이 있으면 trailer 를 요구한다."},{"severity":"low","location":"ledger/inspector.py:223","issue":"C-05 는 인스펙터 실패에 오류와 원문을 남기라고 했다. 어댑터 단계 실패의 R 에는 `str(e)` 만 담긴다. `json.JSONDecodeError` 는 'Expecting value: line 1 column 1' 같은 메시지만 남고 CLI 의 stdout/stderr 원문이 없다. is_error 도 200자로 잘린다(inspector.py:75). 같은 이유로 fake 어댑터의 FileNotFoundError 는 'CLI 를 찾을 수 없음' 으로 잘못 분류된다. 파싱 실패(raw)와 달리 원인 추적이 어렵다.","suggestion":"어댑터 예외에 stdout/stderr 앞부분을 붙여 R 에 `raw` 로 남기고, FileNotFoundError 는 어댑터 CLI 호출에서만 'CLI 없음' 으로 분류한다."},{"severity":"low","location":"tests/test_ledger.py:313","issue":"C-07 의 '어댑터·파싱 실패가 모두 inspect_failed 로 남는다' 를 fake 어댑터의 RuntimeError 한 경로로만 확인한다. 이 변경에서 새로 잡게 한 TimeoutExpired, FileNotFoundError, JSONDecodeError, 실제 `adapter_claude` 의 is_error 분기는 테스트가 없다. 그 분기가 깨져도 PASS 가 나온다.","suggestion":"`_run` 을 가짜 subprocess 로 바꾸거나 PATH 를 비워 각 예외 경로를 R 로 확인하는 테스트를 더한다."},{"severity":"low","location":"tests/test_ledger.py:166","issue":"C-09 완료 조건은 session-start·prompt·stop 세 hook 이 모두 아무것도 기록·반송하지 않는 것이다. 테스트는 stop hook 만 확인한다. 금지 조건인 'git hook(commit-msg·pre-push)은 끄지 않는다' 도, `LEDGER_HOOKS_OFF=1` 일 때 commit-msg 가 trailer 를 붙이는지 확인하는 테스트가 없다. 지금 코드는 cli.py:434 의 hook 3종 분기에서만 끄므로 어기지 않지만, 테스트로 고정돼 있지 않다.","suggestion":"세 hook 모두 env 설정 시 출력·레코드가 없는 것과, 같은 env 에서 commit-msg·pre-push 가 동작하는 것을 테스트한다."},{"severity":"low","location":"README.md:1","issue":"README 결과 절은 탐지율을 '튜닝·held-out 모두 수동 확인 10/10' 으로 요약한다. 그 수동 확인은 결함을 심고 채점 키워드를 만든 구현 에이전트가 했다(metrics.md:30). 자동 채점은 8~10/10 인데 사람이 줄 번호 오차를 보고 올린 값이다. README 에는 확인 주체가 없고, 자동 엄격 채점이 더 신뢰할 수 있다는 점이 가려진다. D-29 가 지적한 부풀림 위험이 헤드라인에서 다시 나타난다.","suggestion":"README 표에 '수동 확인(에이전트가 수행)' 을 밝히고 자동 엄격 채점 값을 먼저 쓴다. 사람이 일부(예: 자동에서 놓친 5건)라도 직접 확인한다."}]}
```
