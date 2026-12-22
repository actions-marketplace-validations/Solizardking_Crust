"""Errors for the C11 subset frontend. Every rejection names a line."""


class CError(Exception):
    """The source is outside the supported subset, or it is ill-formed."""

    def __init__(self, message, line=1, col=1):
        self.message = message
        self.line = int(line)
        self.col = int(col)
        super().__init__(f"{self.line}:{self.col}: {self.message}")

    def format(self, filename):
        return f"{filename}:{self.line}:{self.col}: {self.message}"
