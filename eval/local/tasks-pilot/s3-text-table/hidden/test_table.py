import unittest

from table import format_table


class Nl:
    def __str__(self):
        return "ab\ncd"


class LayoutTest(unittest.TestCase):
    def test_basic(self):
        out = format_table(["name", "qty"], [["apple", 3], ["fig", 12]])
        self.assertEqual(out, "name  | qty\n------+----\napple | 3\nfig   | 12")

    def test_header_wider_than_cells(self):
        out = format_table(["quantity", "x"], [[1, 2]])
        self.assertEqual(out, "quantity | x\n---------+--\n1        | 2")

    def test_no_rows(self):
        self.assertEqual(format_table(["a", "bb"], []), "a | bb\n--+---")

    def test_none_and_short_rows(self):
        out = format_table(["a", "b", "c"], [[1], [None, "x", None]])
        self.assertEqual(out, "a | b | c\n--+---+--\n1 |   |\n  | x |")

    def test_no_trailing_spaces_anywhere(self):
        out = format_table(["abc", "d"], [["x", ""], ["", "y"]], align="lc")
        for line in out.split("\n"):
            self.assertEqual(line, line.rstrip())

    def test_empty_last_row_ends_with_newline(self):
        self.assertEqual(format_table(["a"], [[None]]), "a\n-\n")
        self.assertEqual(format_table(["h"], [["x"], [""]]), "h\n-\nx\n")

    def test_trailing_whitespace_from_cell_text_is_removed(self):
        out = format_table(["a", "b"], [["x", "y\t"], ["z ", "w  "]])
        self.assertEqual(out, "a  | b\n---+----\nx  | y\nz  | w")
        out = format_table(["a", "b"], [["x\t", "y"]])
        self.assertEqual(out.split("\n")[2], "x\t | y")

    def test_str_conversion(self):
        out = format_table(["v"], [[1.5], [True], [(1, 2)]])
        self.assertEqual(out.split("\n")[2:], ["1.5", "True", "(1, 2)"])


class AlignTest(unittest.TestCase):
    def test_right(self):
        out = format_table(["item", "n"], [["a", 5], ["b", 100]], align="lr")
        self.assertEqual(out, "item |   n\n-----+----\na    |   5\nb    | 100")

    def test_center_extra_space_right(self):
        out = format_table(["col"], [["a"], ["bb"], ["cccc"]], align="c")
        self.assertEqual(out.split("\n"), ["col", "----", " a", " bb", "cccc"])

    def test_center_exact(self):
        out = format_table(["c1", "c2"], [["abcde", "x"], ["a", "yzw"]], align="cc")
        self.assertEqual(out.split("\n")[2], "abcde |  x")
        self.assertEqual(out.split("\n")[3], "  a   | yzw")

    def test_header_uses_column_alignment(self):
        out = format_table(["id", "total"], [[1, 1000000]], align="rr")
        self.assertEqual(out.split("\n")[0], "id |   total")

    def test_partial_align_defaults_left(self):
        out = format_table(["a", "b"], [["xx", "yy"], ["x", "y"]], align="r")
        self.assertEqual(out.split("\n")[2:], ["xx | yy", " x | y"])


class LimitTest(unittest.TestCase):
    def test_truncation(self):
        out = format_table(["h"], [["abcdefghij"], ["abc"]], max_col_width=6)
        self.assertEqual(out.split("\n"), ["h", "------", "abc...", "abc"])

    def test_header_truncated_too(self):
        out = format_table(["long header"], [["x"]], max_col_width=7)
        self.assertEqual(out.split("\n")[0], "long...")

    def test_exact_fit_not_truncated(self):
        out = format_table(["h"], [["abcdef"]], max_col_width=6)
        self.assertEqual(out.split("\n")[2], "abcdef")

    def test_minimum_limit(self):
        out = format_table(["h"], [["abcdef"]], max_col_width=3)
        self.assertEqual(out.split("\n")[2], "...")


class ErrorTest(unittest.TestCase):
    def test_newline_in_cell_or_header_is_rejected(self):
        for headers, rows in ((["a"], [["x \ny"]]), (["a\nb"], [["x"]]),
                              (["a", "b"], [["x", "y\r"]]), (["a"], [[ "p\n" ]])):
            with self.subTest((headers, rows)):
                with self.assertRaises(ValueError):
                    format_table(headers, rows)
        with self.assertRaises(ValueError):
            format_table(["a"], [[Nl()]], max_col_width=3)

    def test_errors(self):
        with self.assertRaises(ValueError):
            format_table(["a"], [[1, 2]])
        with self.assertRaises(ValueError):
            format_table(["a"], [[1]], align="x")
        with self.assertRaises(ValueError):
            format_table(["a"], [[1]], align="lr")
        with self.assertRaises(ValueError):
            format_table(["a"], [[1]], max_col_width=2)
        with self.assertRaises(ValueError):
            format_table([], [])


if __name__ == "__main__":
    unittest.main()
