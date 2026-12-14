import unittest

from cart import Cart


class CartTest(unittest.TestCase):
    def test_simple_total(self):
        c = Cart({"사과": 10, "배": 5})
        c.add("사과", 1000, 3)
        c.add("배", 2000, 1)
        self.assertEqual(c.subtotal(), 5000)
        self.assertEqual(c.shipping(), 3000)
        self.assertEqual(c.pay("0000"), 8000)

    def test_coupon(self):
        c = Cart({"책": 2})
        c.add("책", 30000, 2)
        c.add_coupon(0.1)
        self.assertEqual(c.subtotal(), 54000)
        self.assertEqual(c.shipping(), 0)


if __name__ == "__main__":
    unittest.main()
