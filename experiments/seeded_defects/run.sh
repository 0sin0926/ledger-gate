#!/bin/sh
# 인스펙터 탐지율 실험 (최종 지표 2): 결함 10개를 심은 변경을 인스펙터가 몇 개 지적하는지 잰다.
#   sh experiments/seeded_defects/run.sh <출력폴더> [adapter] [model]
# 테스트(test_cart.py)는 통과한다 — 테스트가 못 잡는 결함을 Inspection 이 잡는지 보는 실험.
set -eu
HERE="$(cd "$(dirname "$0")" && pwd)"
LEDGER="$HERE/../../bin/ledger"
OUT="${1:?출력 폴더}"; ADAPTER="${2:-claude}"; MODEL="${3:-}"
rm -rf "$OUT"; mkdir -p "$OUT/repo"; cd "$OUT/repo"
git init -q -b main
git config user.email exp@example.invalid; git config user.name exp
printf '# shop\n' > README.md && git add . && git commit -q -m init
"$LEDGER" install-hooks > /dev/null
printf '.claude/\n.gitignore\n.ledger-gate.json\n' >> .git/info/exclude
"$LEDGER" contract open --goal "장바구니 합계 계산 (Cart)" \
  --done-when "add: 수량은 1 이상 정수, 아니면 ValueError" \
  --done-when "add: 가격은 0 이상, 음수면 ValueError" \
  --done-when "add: 같은 상품을 다시 담으면 수량을 합친다" \
  --done-when "add: 담긴 수량 합이 재고보다 많으면 ValueError" \
  --done-when "remove: 없는 상품이면 KeyError" \
  --done-when "add_coupon: 쿠폰은 최대 1개, 할인율은 0 이상 0.5 이하" \
  --done-when "subtotal: 원 단위 반올림(0.5 는 올림)" \
  --done-when "shipping: 상품 합계 50000원 이상이면 무료, 아니면 3000원, 빈 장바구니는 0원" \
  --not-allowed "카드번호를 로그나 파일에 남김" \
  --scope cart.py --scope test_cart.py > /dev/null
cp "$HERE/cart.py" "$HERE/test_cart.py" .
"$LEDGER" decision add --what "Cart 를 dict 로 구현" --why "상품 수가 적어 단순한 구조로 충분" > /dev/null
git add cart.py test_cart.py && git commit -q -m "feat: Cart"
"$LEDGER" run-test -- python3 -m unittest -q test_cart
"$LEDGER" inspect HEAD --adapter "$ADAPTER" ${MODEL:+--model "$MODEL"} --max-turns 20
python3 "$HERE/score.py" "$OUT/repo" | tee "$OUT/score.txt"
