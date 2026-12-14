#!/bin/sh
# 인스펙터 탐지율 실험 (최종 지표 2): 결함 10개를 심은 변경을 인스펙터가 몇 개 지적하는지 잰다.
#   sh experiments/seeded_defects/run.sh <세트: cart|booking> <출력폴더> [adapter] [model]
# 세트의 테스트는 통과한다 — 테스트가 못 잡는 결함을 Inspection 이 잡는지 보는 실험.
# cart 는 프롬프트를 고칠 때 본 세트(튜닝용), booking 은 고친 뒤에만 쓴 세트(held-out)다.
set -eu
HERE="$(cd "$(dirname "$0")" && pwd)"
LEDGER="$HERE/../../bin/ledger"
SET="$HERE/${1:?세트 이름}"; OUT="${2:?출력 폴더}"; ADAPTER="${3:-claude}"; MODEL="${4:-}"
rm -rf "$OUT"; mkdir -p "$OUT/repo"; cd "$OUT/repo"
git init -q -b main
git config user.email exp@example.invalid; git config user.name exp
printf '# exp\n' > README.md && git add . && git commit -q -m init
"$LEDGER" install-hooks > /dev/null
printf '.claude/\n.gitignore\n.ledger-gate.json\n' >> .git/info/exclude
python3 - "$SET/contract.json" "$LEDGER" <<'PY'
import json, subprocess, sys
c = json.load(open(sys.argv[1]))
args = [sys.argv[2], "contract", "open", "--goal", c["goal"],
        "--scope", c["code"], "--scope", c["test"] + ".py", "--test", f"python3 -m unittest -q {c['test']}"]
for x in c["done_when"]:
    args += ["--done-when", x]
for x in c["not_allowed"]:
    args += ["--not-allowed", x]
subprocess.run(args, check=True, stdout=subprocess.DEVNULL)
PY
CODE=$(python3 -c "import json,sys;c=json.load(open(sys.argv[1]));print(c['code'], c['test']+'.py')" "$SET/contract.json")
for f in $CODE; do cp "$SET/$f" .; done
"$LEDGER" decision add --what "단순한 리스트/딕셔너리로 구현" --why "데이터가 적어 충분" > /dev/null
git add $CODE && git commit -q -m "feat: 구현"
TEST=$(python3 -c "import json,sys;print(json.load(open(sys.argv[1]))['test'])" "$SET/contract.json")
"$LEDGER" run-test -- python3 -m unittest -q "$TEST"
"$LEDGER" inspect HEAD --adapter "$ADAPTER" ${MODEL:+--model "$MODEL"} --max-turns 20
python3 "$HERE/score.py" "$SET" "$OUT/repo" | tee "$OUT/score.txt"
