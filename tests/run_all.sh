#!/bin/sh
# 전체 확인: 단위·기능 테스트 + 첫 마일스톤(C-M1) 시나리오 판정. `ledger run-test -- sh tests/run_all.sh` 로 E 를 남긴다.
set -e
ROOT="$(cd "$(dirname "$0")/.." && pwd)"
cd "$ROOT"
python3 -m unittest discover -s tests -q || [ $? -eq 5 ]   # 5 = 테스트 없음
OUT="$(mktemp -d)/m1"
sh tests/m1_scenario.sh "$OUT" > /dev/null
python3 tests/check_m1.py "$OUT"
