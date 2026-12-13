"""Arithmetic expression evaluator."""
import re

_TOKEN = re.compile(r"[ \t]*(?:([0-9]+\.[0-9]+|\.[0-9]+|[0-9]+)|(.))", re.S)


def _tokenize(text):
    tokens = []
    pos = 0
    text = text.rstrip(" \t")
    while pos < len(text):
        m = _TOKEN.match(text, pos)
        if m.group(1) is not None:
            raw = m.group(1)
            tokens.append(("num", float(raw) if "." in raw else int(raw)))
        else:
            ch = m.group(2)
            if ch not in "+-*/%^()":
                raise ValueError("unexpected character %r" % ch)
            tokens.append(("op", ch))
        pos = m.end()
    return tokens


def _apply(op, a, b):
    if op == "+":
        return a + b
    if op == "-":
        return a - b
    if op == "*":
        return a * b
    if op == "/":
        return a / b
    if op == "%":
        return a % b
    r = a ** b
    if isinstance(r, complex):
        raise ValueError("result is not a real number")
    return r


def _run(program):
    """Evaluate the postfix program built by _Parser with an explicit stack."""
    stack = []
    for kind, val in program:
        if kind == "num":
            stack.append(val)
        elif kind == "neg":
            stack.append(-stack.pop())
        else:
            b = stack.pop()
            a = stack.pop()
            stack.append(_apply(val, a, b))
    return stack.pop()


class _Parser:
    """Checks the syntax and emits a postfix program; nothing is evaluated here.

    Every chain is a loop: left-associative chains emit as they go, a ^ chain collects
    its operands and is folded from the right, and runs of unary signs are counted.
    Recursion depth grows only with parentheses.
    """

    def __init__(self, tokens):
        self.t = tokens
        self.i = 0
        self.out = []

    def peek(self):
        return self.t[self.i] if self.i < len(self.t) else (None, None)

    def take(self):
        tok = self.peek()
        self.i += 1
        return tok

    def accept(self, *ops):
        kind, val = self.peek()
        if kind == "op" and val in ops:
            self.i += 1
            return val
        return None

    def expr(self):
        self.term()
        while True:
            op = self.accept("+", "-")
            if not op:
                return
            self.term()
            self.out.append(("bin", op))

    def term(self):
        self.unary()
        while True:
            op = self.accept("*", "/", "%")
            if not op:
                return
            self.unary()
            self.out.append(("bin", op))

    def signs(self):
        """Consume a run of unary signs; return how many of them are '-'."""
        negs = 0
        while True:
            op = self.accept("+", "-")
            if not op:
                return negs
            negs += op == "-"

    def unary(self):
        negs = self.signs()
        self.power()
        self.out.extend([("neg", None)] * negs)

    def power(self):
        # a1 ^ s2 a2 ^ ... ^ sn an, where each s is a run of unary signs, is
        # a1 ^ (s2 (a2 ^ (... (sn an)))): emit every operand, then fold from the right.
        self.atom()
        negs = []
        while self.accept("^"):
            negs.append(self.signs())
            self.atom()
        for n in reversed(negs):
            self.out.extend([("neg", None)] * n)
            self.out.append(("bin", "^"))

    def atom(self):
        kind, val = self.take()
        if kind == "num":
            self.out.append(("num", val))
            return
        if kind == "op" and val == "(":
            self.expr()
            if not self.accept(")"):
                raise ValueError("missing )")
            return
        raise ValueError("unexpected %r" % (val,))


def evaluate(text):
    tokens = _tokenize(text)
    if not tokens:
        raise ValueError("empty expression")
    p = _Parser(tokens)
    p.expr()
    if p.i != len(tokens):
        raise ValueError("trailing input")
    value = _run(p.out)
    if isinstance(value, float) and value.is_integer():
        return int(value)
    return value
