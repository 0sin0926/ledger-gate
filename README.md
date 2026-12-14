# Ledger Gate

**AI 에이전트와 함께 코딩할 때, "무엇을 하기로 했고 → 왜 그렇게 했으며 → 무엇으로 확인했는가" 를 커밋마다 잇고, 끊긴 변경은 push 와 CI 에서 막는 도구.**

```
Contract(C, 사람이 정한 목표·완료 조건)  →  Decision(D, 왜 그렇게 했나)  →  커밋  →  Evidence(E, 테스트 exit code)
                                                       ↑ 다른 세션의 읽기 전용 인스펙터가 C 와 변경을 맞대어 지적(F) → 사람이 결정
```

![데모: C → D → 커밋 → E → trace, 그리고 hook 을 우회한 커밋을 Gate 가 막는다](docs/images/demo.png)

---

## Why — 왜 만들었나

Claude Code 같은 에이전트와 작업하면 **코드와 커밋은 남지만 "왜" 와 "무엇으로 확인했나" 는 대화와 함께 사라진다.**

- 데이터 분석 프로젝트에서 모델이 LightGBM 에서 HistGradientBoosting 으로 바뀌었는데, 몇 주 뒤에는 이유를 아무도 설명하지 못했다. 이유는 compaction 으로 잘린 대화 안에만 있었다.
- 에이전트는 "테스트 통과했습니다" 라고 **말할 수 있지만**, 실제로 돌렸는지는 답변만 봐서는 모른다.
- 같은 세션의 에이전트가 자기 코드를 검토하면 자기 가정을 그대로 믿는다. 테스트가 통과해도 **요구와 구현이 어긋난 곳**은 남는다.

그래서 세 가지를 원했다.

1. 모든 커밋이 *어떤 약속(C)* 의 *어떤 결정(D)* 으로 만들어졌고 *무엇(E)* 으로 확인됐는지 **나중에 한 명령으로 되짚을 수 있을 것**
2. 증빙은 에이전트의 말이 아니라 **exit code 와 로그 해시**일 것
3. 연결이 끊긴 변경(hook 우회, 증빙 없는 완료, 결정 안 된 지적)은 **push·CI 에서 기계적으로 막힐 것**

## What — 무엇을 하나

| 기능 | 하는 일 | 명령 / 위치 |
|---|---|---|
| **F1 Capture** | 답변 마지막 ```` ```ledger ```` 블록을 Stop hook 이 D 로 기록. 빠지면 1회 반송 | Claude Code `Stop` hook |
| **F2 Link** | commit-msg hook 이 `Ledger-Contract` · `Ledger-Decision` trailer 를 붙임. E 는 테스트한 내용의 git tree 해시로 커밋에 연결 | `ledger trace <커밋>` |
| **Brief 재주입** | 세션 시작·compaction 뒤 활성 C·최근 D·최신 E·미결 지적을 컨텍스트에 다시 넣음 (3000자 상한) | Claude Code `SessionStart` hook |
| **F3 Inspect** | 새 프로세스 · 별도 git worktree · 읽기 전용 도구로 다른 세션의 인스펙터가 C 와 diff 를 맞대어 지적 → F 레코드. 라운드 상한 2, 입력 상한 24000자 | `ledger inspect` |
| **결정** | 지적마다 받음/안 받음을 사람이 정함 → D(`decided_by`) 로 남고 다음 커밋에 붙음. 에이전트가 실행하면 거부(위임 사유가 있을 때만 `agent` 로 기록) | `ledger finding decide` |
| **F4 Gate** | G1 trailer · G2 닫힌 C 의 PASS E · G3 결정 대기 지적 0 · G4 scope 밖 변경의 이유. 로컬 pre-push 는 G1~G4, CI 는 G1(`--no-verify` 우회 탐지) | `git push`, GitHub Actions |
| **F5 Review** | 추적 매트릭스·Contract·인스펙션·지적과 결정·Gate 결과를 HTML 한 파일로 (외부 리소스 없음) | `ledger report` |
| **지표** | 추적성 커버리지, 인스펙터 탐지율(심은 결함), hook·인스펙터 오버헤드 | `ledger coverage` · `ledger stats` · `experiments/` |

![자기 저장소에 적용한 리포트 (ledger report)](docs/images/report.png)

레코드는 `.ledger/ledger.jsonl` 한 파일에 append-only 로 쌓인다 (git 에는 올리지 않음).

| 레코드 | 만드는 주체 | 내용 |
|---|---|---|
| C Contract | 사람 (`contract open/revise/close`) | goal · done_when · not_allowed · scope · test · version |
| D Decision | 에이전트 블록(Stop hook) 또는 `decision add` / `finding decide` | what · why · alternatives · decided_by(human/agent) · refs · commits |
| E Evidence | `ledger run-test` 만 | cmd · exit code → PASS/FAIL · 로그 sha256 · tree |
| F Finding | `ledger inspect` | severity · location · issue · suggestion → 사람 결정 |
| R Round | hooks · inspect | 턴 시작 HEAD, 반송·경고, brief 길이, 인스펙터 비용·시간·원문, 결정 주체 정정 |

## How — 설치와 실행

### 요구 사항

- **Python 3.10 이상** (표준 라이브러리만 사용, 설치할 의존성 없음). `python3 --version` 으로 확인한다. macOS 기본 `/usr/bin/python3` 는 3.9 일 수 있으니 Homebrew·pyenv·conda 의 Python 을 PATH 앞에 둔다
- **git 2.30 이상**
- macOS 또는 Linux (`fcntl` 파일 잠금 사용, Windows 는 WSL)
- 선택: [Claude Code](https://docs.claude.com/en/docs/claude-code) — hook(F1·brief)과 `claude` 인스펙터 어댑터에 필요. 다른 인스펙터는 `gemini` / `codex` CLI 어댑터가 있다.
- **API Key 를 넣는 곳은 없다.** 인스펙터는 각 CLI 의 기존 로그인을 그대로 쓴다.

### 1) 받기

```sh
git clone https://github.com/0sin0926/ledger-gate.git
cd ledger-gate
sh tests/run_all.sh          # 기능 테스트 + 첫 마일스톤 판정 (네트워크·API 호출 없음)
sh docs/demo.sh              # 위 데모 화면을 임시 폴더에서 그대로 재현
```

`ledger` 명령으로 쓰려면 (선택):

```sh
pip install .                # 또는 bin/ledger 를 그대로 써도 된다
```

### 2) 내 프로젝트에 적용

```sh
cd ~/my-project
/path/to/ledger-gate/bin/ledger install-hooks
```

설치되는 것:

- git hooks: `commit-msg`(trailer), `pre-push`(Gate). 기존 hook 은 `*.ledger-backup` 으로 옮겨 함께 실행된다.
- `.claude/settings.json`: `SessionStart`(brief) · `UserPromptSubmit`(턴 시작 기록) · `Stop`(D 기록·반송)
- `.ledger-gate.json`: CI 가 검사를 시작할 기준 커밋 (커밋해서 올린다)
- `.gitignore` 에 `.ledger/`

CI 까지 쓰려면 이 저장소의 [`.github/workflows/ledger-gate.yml`](.github/workflows/ledger-gate.yml) 을 복사하고, `bin/ledger gate --ci` 가 동작하도록 ledger-gate 를 함께 받거나 `pip install` 하는 단계를 넣는다.

### 3) 하루의 흐름

```sh
# (사람) 무엇을 할지 정한다
ledger contract open --goal "로그인 실패 5회면 잠금" \
  --done-when "5회 실패 후 6번째는 423" --not-allowed "비밀번호를 로그에 남김" \
  --scope src/auth/ --test "python3 -m pytest -q tests/auth"

# (에이전트) Claude Code 로 작업 → 답변 끝에 ```ledger {"type":"D",...}``` → git commit (trailer 자동)
ledger run-test -- python3 -m pytest -q tests/auth     # E: exit code 와 로그 해시
ledger trace HEAD                                      # 이 커밋의 C → D → 파일 → E

# 다른 세션의 인스펙터로 교차 검사 → 사람이 지적마다 결정
ledger inspect main..HEAD --adapter claude             # 기본 모델 claude-sonnet-5-5, 읽기 전용
ledger finding list --open
ledger finding decide F-01 accept --why "맞는 지적, 고친다"
ledger finding decide F-02 reject --why "범위 밖, 다음 Contract 에서"

ledger contract close C-01   # HEAD 내용에 대한 --test 명령의 PASS E 가 없으면 거부 (G2)
git push                     # pre-push 가 G1~G4 검사, 위반이면 push 차단
ledger report -o report.html && ledger coverage && ledger stats
```

### 명령 요약

| 명령 | 설명 |
|---|---|
| `ledger install-hooks` | git·Claude Code hook 설치 (다시 실행해도 기준 커밋 유지) |
| `ledger contract open / use / revise / close / list` | Contract 관리. `--done-when` `--not-allowed` `--scope` `--test` 는 여러 번 줄 수 있음 |
| `ledger decision add --what --why [--alt] [--file] [--commit]` | 결정 기록 (실행 주체에 따라 `decided_by` 자동) |
| `ledger decision attribute D-01 ... --by agent --note` | 이미 남긴 D 의 결정 주체 정정 (원래 줄은 그대로, 정정 R 추가) |
| `ledger run-test -- <명령>` | 테스트 실행 → E |
| `ledger trace <커밋> [--json]` · `ledger coverage [--json]` | 추적과 커버리지 |
| `ledger brief` | SessionStart 로 주입되는 요약 보기 |
| `ledger inspect [A..B] [--adapter claude\|gemini\|codex\|fake] [--model] [--max-rounds]` | 교차 검사 |
| `ledger finding list [--open]` · `finding decide F-xx accept\|reject --why [--delegated]` | 지적과 결정 |
| `ledger gate [A..B] [--ci] [--json]` | G1~G4 (CI 는 G1). 위반이면 exit 1 |
| `ledger report [-o 파일]` · `ledger stats [--json]` | HTML 리포트, 오버헤드 통계 |

## Agent / Harness 설정 (이 저장소가 실제로 쓰는 것)

이 저장소는 **Ledger Gate 자신으로 개발 과정을 기록했다 (dogfooding).** 설치 이후의 모든 커밋에 C·D·E 가 연결돼 있다 (`ledger trace <커밋>`, 커밋 메시지의 trailer 로 확인 가능).

| 종류 | 파일 | 역할 |
|---|---|---|
| 운영지침 | [`CLAUDE.md`](CLAUDE.md), [`ledger/CLAUDE.md`](ledger/CLAUDE.md), [`tests/CLAUDE.md`](tests/CLAUDE.md), [`experiments/CLAUDE.md`](experiments/CLAUDE.md) | 최상위는 개요·작업 규칙·공통 명령, 폴더별 파일은 역할·순서 의존성·테스트 방법 |
| Hooks | [`.claude/settings.json`](.claude/settings.json) | `SessionStart` → `ledger hook session-start`, `UserPromptSubmit` → `hook prompt`, `Stop` → `hook stop`. 경로는 `$CLAUDE_PROJECT_DIR` 기준이라 개인 경로가 들어가지 않는다 |
| git hooks | `install-hooks` 가 생성 | `commit-msg`(trailer), `pre-push`(Gate G1~G4) |
| Skills | [`.claude/skills/ledger-block`](.claude/skills/ledger-block/SKILL.md), [`.claude/skills/ledger-inspect`](.claude/skills/ledger-inspect/SKILL.md) | 블록 형식과 금지 사항, Inspection 절차(진입 조건 → 실행 → 사람 결정 → 반영 → 라운드 상한) |
| 인스펙터 | [`ledger/inspector.py`](ledger/inspector.py) | `claude -p --model claude-sonnet-5-5 --permission-mode dontAsk --allowedTools Read Grep Glob --disallowedTools Bash Edit Write ...` 를 임시 worktree 에서 실행 |
| CI | [`.github/workflows/ledger-gate.yml`](.github/workflows/ledger-gate.yml) | 테스트 + `gate --ci` |
| MCP | 사용하지 않음 | hook 과 CLI 만으로 충분하고, 외부 서비스 연결은 키 노출 위험만 늘린다 (D-17) |

에이전트 역할 분담

| 역할 | 누가 | 권한 |
|---|---|---|
| 구현 세션 | Claude Code (Opus 5.5) | 코드 편집·커밋·`run-test`. Contract 를 열고 닫는 것과 지적 결정은 사람 몫 (위임받으면 `decided_by=agent` + 위임 사유로 기록) |
| 인스펙터 | 새 `claude -p` 프로세스 (Sonnet 5.5) | 읽기 전용(Read/Grep/Glob), 별도 worktree, 지적만 함. 끝나면 worktree 를 지우고 바뀐 파일이 있었는지 기록 |
| 사람 | 저장소 주인 | 목표·완료 조건·금지 조건 결정, 지적 받음/안 받음, push |

## 결과 (자세히는 [docs/metrics.md](docs/metrics.md))

| 지표 | 목표 | 결과 |
|---|---|---|
| 추적성 커버리지 (설치 이후 커밋 중 C·D·PASS E 모두 연결) | ≥ 95% | 이 저장소 **100%** (docs/metrics.md 의 최종 커밋 수 기준) |
| 인스펙터 탐지율 — 테스트는 통과하지만 Contract 를 어긴 심은 결함 10개 | — | 자동 엄격 채점 튜닝 세트 9·9·9/10, **held-out 세트 8·10·8/10**. 자동이 놓친 건 모두 줄 번호만 어긋난 경우였고, 구현 에이전트가 원문을 읽어 확인하면 6회 모두 10/10 (사람 재확인 전) |
| hook 지연 (프로세스 시작 포함, 중앙값) | 체감 없음 | SessionStart 157ms · UserPromptSubmit 117ms · Stop 197ms |
| 인스펙터 비용 | — | 결함 실험 1회 약 $0.11·18초, 이 저장소 W3~W6 전체 검사 $1.32·166초 |

자기 저장소 인스펙션은 **테스트가 모두 통과한 상태에서** Round 1 12건, Round 2 11건을 찾았다 ([Round 1 원문](docs/inspection/self-round1.md), [Round 2 원문](docs/inspection/self-round2.md)).

- 인스펙터 프롬프트에 금지 조건이 아예 들어가지 않는데 "금지 조건을 확인하라" 고만 지시하고 있었다 (F-03).
- 에이전트가 CLI 로 남긴 결정이 전부 `human` 으로 기록되고 있었다 (F-10).
- PR 이 `.ledger-gate.json` 의 기준 커밋을 옮기면 CI 검사 범위가 0개가 될 수 있었다 (F-16).

Round 2 의 첫 시도는 인스펙터 세션 안에서 이 저장소의 Stop hook 이 돌아 실패했다. 그 실패가 "지적 0건" 으로 넘어가지 않고 원문이 남은 덕분에 원인을 찾았다. 실제 Claude Code 세션(Haiku)으로도 기능 하나(`--version`)를 만들게 해서, hook 들이 픽스처가 아닌 실제 세션에서 도는 것을 확인했다 ([개발 흐름](docs/history.md)).

## 구조

```
ledger/        store.py (JSONL·잠금·Contract/Finding 상태·결정 주체) · hooks.py (Stop/commit-msg/설치)
               brief.py · inspector.py · gate.py · report.py · cli.py · gitutil.py
tests/         test_ledger.py (기능 테스트) · m1_scenario.sh + check_m1.py (첫 마일스톤 재현·판정) · run_all.sh
experiments/   seeded_defects/{cart,booking}/ (심은 결함·Contract·정답) · run.sh · score.py · results/ · hook_overhead.py
docs/          demo.sh · metrics.md · history.md · images/
```

## 알려진 한계

- **결정 주체 구분은 규칙 수준이다.** 에이전트 도구 실행 환경(`CLAUDECODE` 등 환경 변수)으로 `agent` 를 판별한다. 에이전트가 환경 변수를 지우면 속일 수 있다. Contract 를 사람이 승인했는지도 강제하지 않는다(`opened_by`·`opened_via` 기록만).
- **CI 는 G1 만 본다.** `.ledger/` 를 git 에 올리지 않으므로 CI 에는 C·E·F 레코드가 없다. G2~G4 는 로컬 pre-push 에서만 검사되고, `git push --no-verify` 로 건너뛸 수 있다. 그래도 그렇게 올라간 커밋에 trailer 가 없으면 CI 의 G1 이 잡는다.
- **ledger 는 저장소를 따라가지 않는다.** 새로 clone 하면 trace 할 기록이 없다. 팀 공유는 범위 밖이다.
- **인스펙터 줄 번호는 틀릴 수 있다** (실험에서 3~20줄 어긋남). 지적의 내용으로 판단한다. 탐지율 실험은 결함 20개 · 6회 실행 규모이고, 결함을 심은 사람과 채점 키워드를 만든 사람이 같다.
- **병합 커밋은 G1 에서 건너뛴다.** `--no-verify` 로 만든 병합 커밋이나 충돌 해결 내용은 검사하지 않는다 (Round 2 F-19, 백로그).
- 인스펙터 어댑터 중 실제로 끝까지 돌려 본 것은 `claude` 뿐이다. `gemini` 는 API Key 없는 로그인 방식이 막혀 확인하지 못했고, `codex` 는 설치하지 않아 확인하지 못했다.
- D.commits 는 커밋 해시로 저장한다. amend/rebase 로 해시가 바뀌면 그 D 는 trace 에서 빠진다 (trailer 로 붙은 D 는 유지).
- `pip install .` 은 수동으로만 확인했다 (빌드 격리에 네트워크가 필요해 자동 테스트에서 뺐다).
- macOS 에서 확인했고, Linux 는 GitHub Actions(ubuntu)에서 테스트만 돈다.

## 개발 기록

- 계획 단계의 설계와 6주 계획, 첫 마일스톤(C-M1) 기준과 처음 구현, 이번 고도화까지의 흐름: [docs/history.md](docs/history.md)
- 이 저장소의 모든 결정과 증빙: 커밋 trailer + `ledger trace` (로컬 `.ledger/` 는 올리지 않으므로, 각 커밋의 결정 요약은 history.md 에 옮겨 두었다)

## License

MIT
