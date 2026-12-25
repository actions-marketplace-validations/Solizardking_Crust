"""Exact token matching for small, preselected functions in the pinned source.

The subset excludes comments, strings, macros, and non-decimal literals.
A rejected token blocks the body instead of attempting to skip a statement.
"""
import re
from collections import deque

TOKENS = re.compile(r"[A-Za-z_][A-Za-z_0-9]*|[0-9]+|::|\.\.|->|=>|<=|>=|==|!=|\S")


class Tokens:
    def __init__(self, source):
        self.tokens = deque(TOKENS.findall(source))

    def peek(self):
        return self.tokens[0] if self.tokens else None

    def take(self, *choices):
        token = self.peek()
        if token is None or (choices and token not in choices):
            raise ValueError(f"unsupported syntax at {token!r}, expected {choices}")
        return self.tokens.popleft()

    def expect(self, fragment):
        for token in TOKENS.findall(fragment):
            self.take(token)

    def number(self, maximum):
        token = self.take()
        if not token.isdecimal() or not 0 <= int(token) <= maximum:
            raise ValueError(f"expected an integer in 0..={maximum}")
        return int(token)

    def identifier(self):
        token = self.take()
        if not token.isidentifier() or token == "_":
            raise ValueError("expected a binding")
        return token
