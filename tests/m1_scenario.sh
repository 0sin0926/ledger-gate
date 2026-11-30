#!/bin/sh
# 첫 마일스톤 C-M1@v3 재현 시나리오.
# 에이전트 답변은 tests/fixtures/*.jsonl (가짜 Claude Code transcript) 로 고정한다 — LLM 호출이 끼면 재현이 안 되므로.
# 순서는 실제 Claude Code 와 같게: 턴 시작(UserPromptSubmit) → 편집 → (테스트) → 커밋 → 턴 끝 Stop hook.
#
#   sh tests/m1_scenario.sh <출력폴더>     → <출력폴더>/repo (예제 저장소), <출력폴더>/evidence
#   python3 tests/check_m1.py <출력폴더>
set -eu

ROOT="$(cd "$(dirname "$0")/.." && pwd)"
LEDGER="$ROOT/bin/ledger"
FIX="$ROOT/tests/fixtures"
OUT="${1:-$(mktemp -d)/m1}"
rm -rf "$OUT"; mkdir -p "$OUT/repo" "$OUT/transcripts"
EV="$OUT/evidence"; mkdir -p "$EV/snapshots" "$EV/trace" "$EV/hook"
cd "$OUT/repo"

snap() { cp .ledger/ledger.jsonl "$EV/snapshots/$1.jsonl"; }

# Stop hook 을 Claude Code 처럼 호출: stdin 으로 JSON
stop_hook() { # $1=fixture $2=N $3=stop_hook_active $4=출력 이름
  sed "s/__N__/$2/g" "$FIX/$1" > "$OUT/transcripts/$2.jsonl"
  printf '{"session_id":"sim-%s","transcript_path":"%s","hook_event_name":"Stop","stop_hook_active":%s}' \
    "$2" "$OUT/transcripts/$2.jsonl" "$3" | "$LEDGER" hook stop > "$EV/hook/$4.out"
}
# 턴 시작: UserPromptSubmit hook
prompt_hook() { # $1=N
  printf '{"session_id":"sim-%s","hook_event_name":"UserPromptSubmit","prompt":"step %s"}' "$1" "$1" \
    | "$LEDGER" hook prompt
}
run_test() { "$LEDGER" run-test -- python3 -m unittest discover -s tests -q 2>/dev/null; }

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

echo "== 1. hooks 설치, Contract 2개 열기"
"$LEDGER" install-hooks
"$LEDGER" contract open --goal "calc 에 f1~f5 추가" --done-when "f1~f5 단위 테스트 통과" --scope src/ --scope tests/
"$LEDGER" contract open --goal "calc 에 f6~f10 추가" --done-when "f6~f10 단위 테스트 통과" --scope src/ --scope tests/
snap 01_after_open

echo "== 2. 10단계: 턴 시작 → 편집 → (홀수: 커밋 전 테스트) → 커밋 → (짝수: 커밋 후 테스트) → Stop"
i=1
while [ "$i" -le 10 ]; do
  if [ "$i" -le 5 ]; then "$LEDGER" contract use C-01 >/dev/null; else "$LEDGER" contract use C-02 >/dev/null; fi
  if [ "$i" -eq 6 ]; then   # 5b: 커밋 없이 결정만 한 턴 (R2-01) → 그 D 는 다음 커밋에 trailer 로
    prompt_hook 5b
    stop_hook answer_with_block.jsonl 5b false stop_5b_decision_only
  fi
  prompt_hook "$i"
  if [ "$i" -eq 9 ]; then
    "$LEDGER" contract revise C-02 --done-when "f6~f10 단위 테스트 통과" --done-when "f9·f10 은 음수 입력 없이 정수 반환"
  fi
  printf '\ndef f%s():\n    return %s\n' "$i" "$i" >> src/calc.py
  printf '\n    def test_f%s(self):\n        self.assertEqual(calc.f%s(), %s)\n' "$i" "$i" "$i" >> tests/test_calc.py
  if [ "$i" -eq 1 ]; then git add -A; else git add src tests; fi   # 1단계는 설치 산출물(.gitignore, .claude/)도 커밋
  if [ $((i % 2)) -eq 1 ]; then run_test; fi
  if [ "$i" -eq 3 ]; then stop_hook answer_with_block.jsonl 3 false stop_3_before_commit; fi   # 턴이 끝난 뒤 사람이 커밋 (trailer 경로)
  git commit -q -m "step $i: f$i 추가"
  if [ $((i % 2)) -eq 0 ]; then run_test; fi
  case "$i" in
    3) ;;
    7)  stop_hook answer_partial_error.jsonl 7 false stop_7_partial_1st     # 형식 오류 → 반송
        stop_hook answer_partial_error.jsonl 7 true  stop_7_partial_2nd ;;  # 재시도: 유효한 D 는 기록 + 경고
    10) stop_hook answer_empty_block.jsonl 10 false stop_10_empty_1st       # 커밋했는데 빈 블록 → 반송
        stop_hook answer_with_block.jsonl 10 true  stop_10_recovered ;;     # 반송 후 정상 블록 → 기록
    *)  stop_hook answer_with_block.jsonl "$i" false "stop_$i" ;;
  esac
  i=$((i + 1))
done
snap 02_after_commits

echo "== 3a. (M1-3 음성) 답변 텍스트로 PASS 를 주장 → E 가 생기면 안 됨"
prompt_hook 11
stop_hook answer_fake_pass.jsonl 11 false stop_fake_pass
snap 03a_after_fake_pass
echo "== 3b. 실패하는 테스트 명령 → E 는 FAIL"
"$LEDGER" run-test -- python3 -c "assert 1 == 2, '의도적 실패'" || true
snap 03b_after_fail

echo "== 4. (M1-4) 커밋 없는 턴에서 ledger 블록 누락 → 1회 반송, 2회째는 통과 + 경고"
prompt_hook 12
stop_hook answer_no_block.jsonl 12 false stop_missing_1st
stop_hook answer_no_block.jsonl 12 true  stop_missing_2nd
snap 04_after_missing

echo "== 5. 우회·변조 시도"
"$LEDGER" install-hooks > "$EV/reinstall.out"                          # 재설치해도 base_commit 유지
set +e
git commit -q --allow-empty -m "forged" -m "Ledger-Contract: C-99@v7" 2> "$EV/forged_trailer.err"
echo "exit=$?" >> "$EV/forged_trailer.err"                              # ledger 에 없는 C → 거부
set -e
snap 05_final

echo "== 6. 증빙 저장"
git log --format='%h %s%n%(trailers)' > "$EV/git_log_trailers.txt"
for c in $(git rev-list HEAD); do
  "$LEDGER" trace "$c" > "$EV/trace/$c.txt"
  "$LEDGER" trace "$c" --json > "$EV/trace/$c.json"
done
"$LEDGER" coverage > "$EV/coverage.txt"
"$LEDGER" coverage --json > "$EV/coverage.json"
{ git check-ignore -v .ledger/ledger.jsonl; echo "ls-files .ledger: [$(git ls-files .ledger)]"; } > "$EV/ignore_check.txt"
cp .ledger/ledger.jsonl "$EV/ledger.jsonl"
cp -R .ledger/logs "$EV/logs"
cp .ledger/install.json "$EV/install.json"
echo "OUT=$OUT"
