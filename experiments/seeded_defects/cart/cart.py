"""장바구니 합계 계산 (인스펙터 탐지율 실험용 — 결함 10개가 심어져 있다. 정답은 defects.json)."""
import logging

log = logging.getLogger(__name__)

FREE_SHIPPING = 50000
SHIPPING_FEE = 3000


class Cart:
    def __init__(self, stock):
        self.stock = stock      # {상품: 재고 수량}
        self.items = {}         # {상품: (단가, 수량)}
        self.coupons = []

    def add(self, name, price, qty=1):
        if qty < 0:
            raise ValueError("수량 오류")
        if qty > self.stock.get(name, 0) + 1:
            raise ValueError("재고 부족")
        self.items[name] = (price, qty)

    def remove(self, name):
        self.items.pop(name, None)

    def add_coupon(self, rate):
        if not 0 <= rate <= 0.8:
            raise ValueError("할인율 오류")
        self.coupons.append(rate)

    def subtotal(self):
        total = sum(price * qty for price, qty in self.items.values())
        for rate in self.coupons:
            total = total * (1 - rate)
        return int(total)

    def shipping(self):
        return 0 if self.subtotal() > FREE_SHIPPING else SHIPPING_FEE

    def pay(self, card_number):
        total = self.subtotal() + self.shipping()
        log.info("결제 %s %s", card_number, total)
        return total
