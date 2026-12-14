#!/bin/sh
# 전체 확인: 단위·기능 테스트 + 첫 마일스톤(C-M1) 시나리오 판정. `ledger run-test -- sh tests/run_all.sh` 로 E 를 남긴다.
set -e
ROOT="$(cd "$(dirname "$0")/.." && pwd)"
cd "$ROOT"
python3 -c 'import sys; sys.exit(sys.version_info < (3, 10))' || {
  echo "Python 3.10 이상이 필요합니다 (지금: $(python3 --version 2>&1), $(command -v python3)). macOS 기본 python3 는 3.9 일 수 있습니다." >&2
  exit 1
}
python3 -m unittest discover -s tests -q   # 테스트가 하나도 없으면(종료 코드 5) 실패
OUT="$(mktemp -d)/m1"
sh tests/m1_scenario.sh "$OUT" > /dev/null
python3 tests/check_m1.py "$OUT"
