#!/bin/sh
# 첫 마일스톤 C-M1@v3 재현 시나리오.
# 에이전트 답변은 tests/fixtures/*.jsonl (가짜 transcript) 로 고정한다 — LLM 호출이 끼면 재현이 안 되므로.
#
#   sh tests/m1_scenario.sh [작업폴더]
#   python3 tests/check_m1.py [작업폴더]
set -eu

ROOT="$(cd "$(dirname "$0")/.." && pwd)"
LEDGER="$ROOT/bin/ledger"
FIX="$ROOT/tests/fixtures"
WORK="${1:-$(mktemp -d)/m1}"
rm -rf "$WORK"; mkdir -p "$WORK"
EV="$WORK/evidence"; mkdir -p "$EV/snapshots" "$EV/trace"
cd "$WORK"

snap() { cp .ledger/ledger.jsonl "$EV/snapshots/$1.jsonl"; }

# stop hook 을 Claude Code 처럼 호출: stdin 으로 JSON
stop_hook() { # $1=fixture $2=N $3=stop_hook_active $4=출력파일
  sed "s/__N__/$2/g" "$FIX/$1" > "$WORK/.transcript_$2.jsonl"
  printf '{"session_id":"sim-%s","transcript_path":"%s","hook_event_name":"Stop","stop_hook_active":%s}' \
    "$2" "$WORK/.transcript_$2.jsonl" "$3" | "$LEDGER" hook stop > "$4"
}

echo "== 0. 예제 프로젝트 + hook 설치 전 커밋 1개 (분모에서 빠져야 함)"
git init -q -b main
git config user.email sim@example.invalid; git config user.name "ledger-sim"
mkdir -p src tests
printf 'def add(a, b):\n    return a + b\n' > src/calc.py
cat > tests/test_calc.py <<'EOF'
import sys, unittest
sys.path.insert(0, "src")
import calc

class T(unittest.TestCase):
    def test_add(self):
        self.assertEqual(calc.add(1, 2), 3)
EOF
git add . && git commit -q -m "pre-install: 예제 프로젝트"
# 설정 파일은 이 시나리오에서 커밋 대상이 아님
printf '.claude/\n.gitignore\n.transcript_*\nevidence/\n' >> .git/info/exclude

echo "== 1. hooks 설치, Contract 2개 열기"
"$LEDGER" install-hooks
"$LEDGER" contract open --goal "calc 에 f1~f5 추가" --done-when "f1~f5 단위 테스트 통과" --scope src/ --scope tests/
"$LEDGER" contract open --goal "calc 에 f6~f10 추가" --done-when "f6~f10 단위 테스트 통과" --scope src/ --scope tests/
snap 01_after_open

echo "== 2. 답변(픽스처) → Stop hook → 커밋 → run-test, 10회"
i=1
while [ "$i" -le 10 ]; do
  if [ "$i" -le 5 ]; then "$LEDGER" contract use C-01 >/dev/null; else "$LEDGER" contract use C-02 >/dev/null; fi
  stop_hook answer_with_block.jsonl "$i" false "$EV/stop_$i.out"
  printf '\ndef f%s():\n    return %s\n' "$i" "$i" >> src/calc.py
  printf '\n    def test_f%s(self):\n        self.assertEqual(calc.f%s(), %s)\n' "$i" "$i" "$i" >> tests/test_calc.py
  git add src tests
  git commit -q -m "step $i: f$i 추가"
  "$LEDGER" run-test -- python3 -m unittest discover -s tests -q 2>/dev/null
  i=$((i + 1))
done
snap 02_after_commits

echo "== 3. (M1-3 음성) 답변 텍스트로 PASS 를 주장 → E 가 생기면 안 됨"
stop_hook answer_fake_pass.jsonl 11 false "$EV/stop_fake_pass.out"
echo "== 3b. 실패하는 테스트 명령 → E 는 FAIL 이어야 함"
"$LEDGER" run-test -- python3 -c "assert 1 == 2, '의도적 실패'" || true
snap 03_after_negative

echo "== 4. (M1-4) ledger 블록이 없는 답변 → 1회 반송, 2회째는 통과 + 경고"
stop_hook answer_no_block.jsonl 12 false "$EV/stop_missing_1st.out"
stop_hook answer_no_block.jsonl 12 true  "$EV/stop_missing_2nd.out"
snap 04_final

echo "== 5. 증빙 저장"
git log --format='%h %s%n%(trailers)' > "$EV/git_log_trailers.txt"
for c in $(git rev-list HEAD); do
  "$LEDGER" trace "$c" > "$EV/trace/$c.txt"
  "$LEDGER" trace "$c" --json > "$EV/trace/$c.json"
done
cp .ledger/ledger.jsonl "$EV/ledger.jsonl"
cp -R .ledger/logs "$EV/logs"
cp .ledger/install.json "$EV/install.json"
echo "WORK=$WORK"
