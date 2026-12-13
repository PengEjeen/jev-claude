import unittest

from calc import evaluate


class ValueTest(unittest.TestCase):
    def test_literals(self):
        self.assertEqual(evaluate("7"), 7)
        self.assertEqual(evaluate(" 3.25 "), 3.25)
        self.assertEqual(evaluate(".5"), 0.5)

    def test_precedence(self):
        self.assertEqual(evaluate("2+3*4"), 14)
        self.assertEqual(evaluate("(2+3)*4"), 20)
        self.assertEqual(evaluate("2*3+4*5"), 26)

    def test_left_associativity(self):
        self.assertEqual(evaluate("10-4-3"), 3)
        self.assertEqual(evaluate("8/2/2"), 2)
        self.assertEqual(evaluate("7%4*2"), 6)
        self.assertEqual(evaluate("2*7%4"), 2)

    def test_power(self):
        self.assertEqual(evaluate("2^3^2"), 512)
        self.assertEqual(evaluate("2^10"), 1024)
        self.assertEqual(evaluate("2*3^2"), 18)

    def test_unary(self):
        self.assertEqual(evaluate("-2^2"), -4)
        self.assertEqual(evaluate("(-2)^2"), 4)
        self.assertEqual(evaluate("2^-2"), 0.25)
        self.assertEqual(evaluate("--3"), 3)
        self.assertEqual(evaluate("2*-3"), -6)
        self.assertEqual(evaluate("+4"), 4)
        self.assertEqual(evaluate("-(1+2)*3"), -9)
        self.assertEqual(evaluate("-7%3"), 2)

    def test_division_and_result_types(self):
        self.assertEqual(evaluate("7/2"), 3.5)
        r = evaluate("6/3")
        self.assertEqual(r, 2)
        self.assertIsInstance(r, int)
        r = evaluate("2^-1")
        self.assertEqual(r, 0.5)
        self.assertIsInstance(r, float)
        r = evaluate("1.5*2")
        self.assertEqual(r, 3)
        self.assertIsInstance(r, int)

    def test_whitespace(self):
        self.assertEqual(evaluate("\t1 +\t 2 *   3 "), 7)

    def test_other_whitespace_is_rejected(self):
        for bad in ("1\n+2", "1+2\n", "\n1", "1\r+2", "1\x0b+2", "1\x0c+2", "1\u00a0+2"):
            with self.subTest(bad):
                with self.assertRaises(ValueError):
                    evaluate(bad)

    def test_long_flat_chain(self):
        self.assertEqual(evaluate("+".join(["1"] * 5000)), 5000)
        self.assertEqual(evaluate(" - ".join(["1"] * 5000)), -4998)

    def test_long_flat_chain_of_every_binary_operator(self):
        self.assertEqual(evaluate("^".join(["1"] * 5000)), 1)
        self.assertEqual(evaluate("*".join(["1"] * 5000)), 1)
        self.assertEqual(evaluate("/".join(["1"] * 5000)), 1)
        self.assertEqual(evaluate("%".join(["7"] * 5000)), 0)
        self.assertEqual(evaluate("2^3^2"), 512)

    def test_nested(self):
        self.assertEqual(evaluate("((1+2)*(3+4))-((5))"), 16)
        self.assertEqual(evaluate("(" * 50 + "1+2" + ")" * 50), 3)
        self.assertEqual(evaluate("-(" * 50 + "2" + ")" * 50), 2)


class ErrorTest(unittest.TestCase):
    def test_zero_division(self):
        for bad in ("1/0", "5%0", "1/(2-2)", "0^-1"):
            with self.subTest(bad):
                with self.assertRaises(ZeroDivisionError):
                    evaluate(bad)

    def test_syntax_is_checked_before_evaluation(self):
        for bad in ("1/0)", "(1/0", "1/0 +", "5%0 2", "1/(2-2) )", "0^-1 3"):
            with self.subTest(bad):
                with self.assertRaises(ValueError):
                    evaluate(bad)

    def test_non_real_result_is_value_error(self):
        # ^ is Python's ** on the operand values; (1/3) is the float 0.333...
        for bad in ("(-1)^.5", "(-8)^(1/3)", "(-2)^0.5 + 1"):
            with self.subTest(bad):
                with self.assertRaises(ValueError):
                    evaluate(bad)
        self.assertEqual(evaluate("(-8)^2"), 64)
        self.assertEqual(evaluate("(-2)^3"), -8)
        self.assertEqual(evaluate("(-8)^3.0"), -512)

    def test_malformed(self):
        for bad in ("", "   ", "1+", "*2", "(1+2", "1+2)", "()", "2 3", "1 + a",
                    "1..2", "1.", "1.2.3", "2**3", "1+*2", "3 $ 4", "(", "-", "1 (2)"):
            with self.subTest(bad):
                with self.assertRaises(ValueError):
                    evaluate(bad)


if __name__ == "__main__":
    unittest.main()
