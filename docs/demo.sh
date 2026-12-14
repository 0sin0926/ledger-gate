#!/bin/sh
# Ledger Gate 5분 데모: 임시 저장소에서 C → D → 커밋 → E → trace, 그리고 우회 커밋을 Gate 가 막는 것까지.
#   sh docs/demo.sh
set -e
LEDGER="$(cd "$(dirname "$0")/.." && pwd)/bin/ledger"
DIR="$(mktemp -d)/demo"; mkdir -p "$DIR"; cd "$DIR"
say() { printf '\n\033[1m$ %s\033[0m\n' "$*"; }
git init -q -b main && git config user.email demo@example.invalid && git config user.name demo
printf 'def add(a, b):\n    return a + b\n' > calc.py && git add . && git commit -q -m init

say "ledger install-hooks"; "$LEDGER" install-hooks
printf '.claude/\n.gitignore\n.ledger-gate.json\n' >> .git/info/exclude
say 'ledger contract open --goal "음수 입력 거부" --done-when "add(-1, 1) 은 ValueError" --test "python3 -m unittest -q"'
"$LEDGER" contract open --goal "음수 입력 거부" --done-when "add(-1, 1) 은 ValueError" --test "python3 -m unittest -q"
say 'ledger decision add --what "음수면 ValueError" --why "요구사항: 음수는 잘못된 입력"'
"$LEDGER" decision add --what "음수면 ValueError" --why "요구사항: 음수는 잘못된 입력"
cat > calc.py <<'PY'
def add(a, b):
    if a < 0 or b < 0:
        raise ValueError("음수")
    return a + b
PY
cat > test_calc.py <<'PY'
import unittest
from calc import add
class T(unittest.TestCase):
    def test_neg(self):
        self.assertRaises(ValueError, add, -1, 1)
PY
say "git commit -m 'feat: 음수 거부'   # commit-msg hook 이 trailer 를 붙인다"
git add . && git commit -q -m "feat: 음수 거부" && git log -1 --format='%(trailers)'
say "ledger run-test -- python3 -m unittest -q   # PASS/FAIL 은 exit code 로만"
"$LEDGER" run-test -- python3 -m unittest -q 2>/dev/null
say "ledger trace HEAD"; "$LEDGER" trace HEAD
say "ledger contract close C-01"; "$LEDGER" contract close C-01
say "git commit --no-verify -m '몰래 고침'   # hook 우회"
printf '# 몰래\n' >> calc.py && git commit -q -a --no-verify -m "몰래 고침"
say "ledger gate --ci   # CI 와 같은 검사"
"$LEDGER" gate --ci || echo "→ exit $? (CI 실패, push 차단)"
