"""Lexer for Crust source. Produces tokens with 1-based line/col."""
from dataclasses import dataclass

from .errors import CompileError

KEYWORDS = {"policy", "fn", "let", "return", "if", "else", "match", "true", "false"}

# Reserved words from the P0 grammar (crust.KEYWORDS): a policy may not
# be named with any of these.
P0_RESERVED = {"policy", "chain", "asset", "amount", "recipient", "finality", "bind",
               "solana", "edgenet", "sol", "lamports", "quote", "finalized", "request",
               "pq_signature", "encryption", "boundary", "none", "pq_required",
               "aead_required", "pq_aead_required", "public_fixture", "isolated"}

_TWO = {"->", "=>", "==", "!=", "<=", ">=", "&&", "||"}
_ONE = set("{}[]();:,.+-*/%<>=!&|^~")


@dataclass(frozen=True)
class Token:
    kind: str          # IDENT, INT, STRING, PUNCT, EOF
    text: str          # raw text (for INT: the literal as written)
    line: int
    col: int
    value: object = None  # decoded value for STRING


def tokenize(source: str) -> list:
    tokens = []
    i, line, col = 0, 1, 1
    n = len(source)

    def err(msg, ln, cl):
        raise CompileError(msg, ln, cl)

    while i < n:
        ch = source[i]
        if ch in " \t\r":
            i += 1
            col += 1
            continue
        if ch == "\n":
            i += 1
            line += 1
            col = 1
            continue
        if source.startswith("//", i):
            while i < n and source[i] != "\n":
                i += 1
                col += 1
            continue
        start_line, start_col = line, col
        if ch.isalpha() or ch == "_":
            j = i
            while j < n and (source[j].isalnum() or source[j] == "_"):
                j += 1
            tokens.append(Token("IDENT", source[i:j], start_line, start_col))
            col += j - i
            i = j
            continue
        if ch.isdigit():
            j = i
            while j < n and source[j].isdigit():
                j += 1
            tokens.append(Token("INT", source[i:j], start_line, start_col))
            col += j - i
            i = j
            continue
        if ch == '"':
            j = i + 1
            out = []
            while True:
                if j >= n or source[j] == "\n":
                    err("unterminated string literal", start_line, start_col)
                if source[j] == '"':
                    break
                if source[j] == "\\":
                    if j + 1 >= n:
                        err("unterminated string escape", start_line, start_col)
                    esc = source[j + 1]
                    mapping = {"n": "\n", "t": "\t", '"': '"', "\\": "\\", "0": "\0"}
                    if esc not in mapping:
                        err(f"unknown string escape \\{esc}", line, col + (j - i))
                    out.append(mapping[esc])
                    j += 2
                    continue
                out.append(source[j])
                j += 1
            tokens.append(Token("STRING", source[i:j + 1], start_line, start_col,
                                "".join(out)))
            col += (j + 1) - i
            i = j + 1
            continue
        two = source[i:i + 2]
        if two in _TWO:
            tokens.append(Token("PUNCT", two, start_line, start_col))
            i += 2
            col += 2
            continue
        if ch in _ONE:
            tokens.append(Token("PUNCT", ch, start_line, start_col))
            i += 1
            col += 1
            continue
        err(f"unexpected character {ch!r}", start_line, start_col)
    tokens.append(Token("EOF", "", line, col))
    return tokens
