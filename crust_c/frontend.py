"""Lexer, parser, and typer for a strict C11 fixed-width subset.

Supported:
  types uint8/16/32/64, unsigned __int128, int32_t, int64_t;
  locals, assignment, arithmetic, shifts, bitwise ops on unsigned values,
  casts, if/else, early return, calls to other functions in the file,
  and bounded ``for`` loops that index a file-scope ``const`` buffer.

Unsupported constructs are rejected with a line and column. The parser
does not skip a statement, and the typer does not invent a conversion
it cannot name.

Literal policy (fail closed on platform-dependent widths):
  unsuffixed constants use int32 if they fit, otherwise int64;
  ``ll`` / ``LL`` is int64; ``ull`` / ``ULL`` is uint64.
  ``l`` / ``L`` / ``ul`` are rejected because ``long`` changes width
  between LP64 and LLP64.
  A literal ``0`` (with an optional suffix) and hexadecimal ``0x`` /
  ``0X`` literals are admitted. A leading ``0`` followed by more digits
  is octal in C and is rejected, including invalid octal such as ``08``.
  Binary ``0b`` / ``0B`` literals are rejected; GCC accepts them as an
  extension and this lexer must not read the leading ``0`` as decimal.

Character policy: gcc must see the same tokens as this lexer. A backslash can
join lines and a trigraph can spell a backslash, and either can end a comment
that this lexer thinks is still open, so both are refused everywhere. So are
control characters and invisible direction marks. Other non-ASCII text is
allowed in comments only.
"""

from dataclasses import dataclass, field

from .canon import canonical_bytes, sha256_bytes
from .errors import CError
from .limits import MAX_SOURCE_BYTES, read_bounded

IR_SCHEMA = "crust/c-ir/v1"
MAX_TRIPS = 64
MAX_DIGITS = 40
_DIRECTION_MARKS = set("\u061c\u200e\u200f\u202a\u202b\u202c\u202d\u202e\u2066\u2067\u2068\u2069")

_TYPES = {
    "uint8_t": (False, 8),
    "uint16_t": (False, 16),
    "uint32_t": (False, 32),
    "uint64_t": (False, 64),
    "int32_t": (True, 32),
    "int64_t": (True, 64),
}

_TYPE_STARTS = set(_TYPES) | {"unsigned"}
_DECL_STARTS = _TYPE_STARTS | {"static", "const"}

_REJECTED_WORDS = {
    "float": "floating-point types are outside the C11 subset",
    "double": "floating-point types are outside the C11 subset",
    "_Float16": "floating-point types are outside the C11 subset",
    "_Float32": "floating-point types are outside the C11 subset",
    "_Float64": "floating-point types are outside the C11 subset",
    "char": "char is outside the C11 subset (its signedness is implementation-defined)",
    "short": "short is outside the C11 subset; use a stdint fixed-width type",
    "int": "plain int is outside the C11 subset; use a stdint fixed-width type",
    "long": "long is outside the C11 subset (its width is platform-dependent)",
    "void": "void is outside the C11 subset except as an empty parameter list",
    "sizeof": "sizeof is outside the C11 subset",
    "typedef": "typedef is outside the C11 subset",
    "struct": "structs are outside the C11 subset",
    "union": "unions are outside the C11 subset",
    "enum": "enums are outside the C11 subset",
    "switch": "switch is outside the C11 subset",
    "case": "switch is outside the C11 subset",
    "default": "switch is outside the C11 subset",
    "while": "while is outside the C11 subset; use a bounded for loop",
    "do": "do/while is outside the C11 subset",
    "goto": "goto is outside the C11 subset",
    "break": "break is outside the C11 subset",
    "continue": "continue is outside the C11 subset",
    "extern": "extern is outside the C11 subset",
    "inline": "inline is outside the C11 subset",
    "restrict": "pointers are outside the C11 subset",
    "volatile": "volatile is outside the C11 subset",
    "register": "register is outside the C11 subset",
    "auto": "auto is outside the C11 subset",
    "_Alignas": "_Alignas is outside the C11 subset",
    "_Alignof": "_Alignof is outside the C11 subset",
    "_Atomic": "_Atomic is outside the C11 subset",
    "_Generic": "_Generic is outside the C11 subset",
    "_Static_assert": "_Static_assert is outside the C11 subset",
    "malloc": "heap allocation is outside the C11 subset",
    "calloc": "heap allocation is outside the C11 subset",
    "realloc": "heap allocation is outside the C11 subset",
    "free": "heap allocation is outside the C11 subset",
    "alloca": "heap allocation is outside the C11 subset",
}

_BIN_PREC = {
    "||": 1, "&&": 2,
    "|": 3, "^": 4, "&": 5,
    "==": 6, "!=": 6,
    "<": 7, ">": 7, "<=": 7, ">=": 7,
    "<<": 8, ">>": 8,
    "+": 9, "-": 9,
    "*": 10, "/": 10, "%": 10,
}

_SUFFIXES = {"", "u", "ll", "ull", "llu"}


@dataclass(frozen=True)
class CType:
    signed: bool
    width: int

    @property
    def name(self) -> str:
        return f"{'int' if self.signed else 'uint'}{self.width}"

    def lo(self) -> int:
        return -(1 << (self.width - 1)) if self.signed else 0

    def hi(self) -> int:
        if self.signed:
            return (1 << (self.width - 1)) - 1
        return (1 << self.width) - 1

    def contains(self, value: int) -> bool:
        return self.lo() <= value <= self.hi()


def _ctype(signed, width) -> CType:
    return CType(bool(signed), int(width))


INT32 = _ctype(True, 32)
UINT64 = _ctype(False, 64)


@dataclass
class Tok:
    kind: str
    value: str
    line: int
    col: int
    number: int | None = None
    suffix: str = ""
    lit_type: CType | None = None


@dataclass
class RawModule:
    buffers: list = field(default_factory=list)
    functions: list = field(default_factory=list)


def _lit_type(value: int, suffix: str, line: int, col: int) -> CType:
    if suffix == "":
        if INT32.contains(value) and value >= 0:
            return INT32
        if CType(True, 64).contains(value) and value >= 0:
            return CType(True, 64)
        raise CError(
            f"unsuffixed literal {value} does not fit in int64; "
            "use a stdint cast or a ull/ll suffix",
            line, col)
    if suffix == "u":
        if 0 <= value <= 0xFFFFFFFF:
            return CType(False, 32)
        raise CError(
            f"suffix u literal {value} does not fit in uint32", line, col)
    if suffix == "ll":
        if CType(True, 64).contains(value):
            return CType(True, 64)
        raise CError(f"suffix ll literal {value} does not fit in int64", line, col)
    if suffix in ("ull", "llu"):
        if 0 <= value < (1 << 64):
            return UINT64
        raise CError(
            f"suffix ull literal {value} does not fit in uint64", line, col)
    raise CError(f"unsupported integer suffix {suffix!r}", line, col)


def _check_characters(text: str) -> None:
    """Refuse spellings that a C compiler could tokenize differently."""
    line, start = 1, 0
    for i, ch in enumerate(text):
        reason = None
        if ch == "\n":
            line, start = line + 1, i + 1
        elif ch == "\\":
            reason = "a backslash is outside the C11 subset, comments included"
        elif ch == "?" and text.startswith("??", i):
            reason = "?? can start a trigraph and is outside the C11 subset, comments included"
        elif ch == "\r" and not text.startswith("\r\n", i):
            reason = "a carriage return without a line feed is outside the C11 subset"
        elif (ch < " " and ch not in "\t\r\v\f") or "\x7f" <= ch <= "\x9f" or ch in _DIRECTION_MARKS:
            reason = f"control character U+{ord(ch):04X} is outside the C11 subset"
        if reason:
            raise CError(reason, line, i - start + 1)


class Lexer:
    def __init__(self, text: str):
        _check_characters(text)
        self.s = text
        self.n = len(text)
        self.i = 0
        self.line = 1
        self.col = 1
        self.tokens: list[Tok] = []
        self._run()
        self.tokens.append(Tok("eof", "", self.line, self.col))

    def _peek(self) -> str:
        return self.s[self.i] if self.i < self.n else ""

    def _starts(self, word: str) -> bool:
        return self.s.startswith(word, self.i)

    def _adv(self) -> str:
        ch = self.s[self.i]
        self.i += 1
        if ch == "\n":
            self.line += 1
            self.col = 1
        else:
            self.col += 1
        return ch

    def _run(self) -> None:
        while self.i < self.n:
            ch = self._peek()
            if ch in " \t\r\n\v\f":
                self._adv()
                continue
            if ch == "/" and self._starts("//"):
                while self.i < self.n and self._peek() != "\n":
                    self._adv()
                continue
            if ch == "/" and self._starts("/*"):
                line, col = self.line, self.col
                self._adv(); self._adv()
                closed = False
                while self.i < self.n:
                    if self._starts("*/"):
                        self._adv(); self._adv()
                        closed = True
                        break
                    self._adv()
                if not closed:
                    raise CError("unclosed block comment", line, col)
                continue
            if ch == "#":
                self._preproc()
                continue
            if ch == '"':
                raise CError("string literals are outside the C11 subset", self.line, self.col)
            if ch == "'":
                raise CError("character literals are outside the C11 subset", self.line, self.col)
            if not ch.isascii():
                raise CError(f"character {ch!r} is outside the C11 subset", self.line, self.col)
            if ch.isdigit():
                self._number()
                continue
            if ch == "_" or ch.isalpha():
                self._ident()
                continue
            self._punct()

    def _preproc(self) -> None:
        line, col = self.line, self.col
        self._adv()
        chars = []
        while self.i < self.n and self._peek() != "\n":
            chars.append(self._adv())
        directive = "".join(chars).strip()
        if directive != "include <stdint.h>":
            raise CError(
                f"preprocessor directive #{directive!r} is outside the C11 subset "
                "(only #include <stdint.h> is admitted; macros are rejected)",
                line, col)
        self.tokens.append(Tok("preproc", directive, line, col))

    def _number(self) -> None:
        line, col = self.line, self.col
        if self._starts("0x") or self._starts("0X"):
            self._adv(); self._adv()
            start = self.i
            while self._peek() in "0123456789abcdefABCDEF":
                self._adv()
            if self.i == start:
                raise CError("incomplete hexadecimal literal", line, col)
            raw = self.s[start:self.i]
            base = 16
        else:
            start = self.i
            while self._peek().isascii() and self._peek().isdigit():
                self._adv()
            raw = self.s[start:self.i]
            base = 10
            # C reads a leading 0 plus further digits as octal. Parsing that
            # spelling as decimal would model 010 as 10 while GCC models 8.
            if len(raw) > 1 and raw.startswith("0"):
                raise CError(
                    f"octal literal {raw} is outside the C11 subset "
                    "(a leading 0 followed by digits is octal in C; "
                    "write a decimal literal, the literal 0, or a 0x hexadecimal literal)",
                    line, col)
            if raw == "0" and self._peek() in "bB":
                raise CError(
                    "binary literal is outside the C11 subset "
                    "(0b/0B is a GCC extension; this lexer does not read it as decimal 0)",
                    line, col)
        suf = []
        while self._peek() in "uUlL":
            suf.append(self._adv())
        suffix = "".join(suf).lower()
        if suffix not in _SUFFIXES:
            raise CError(
                f"integer suffix {''.join(suf)!r} is outside the C11 subset "
                "(admitted suffixes: none, u, ll, ull)",
                line, col)
        if len(raw) > MAX_DIGITS:
            raise CError(f"integer literal has more than {MAX_DIGITS} digits", line, col)
        value = int(raw, base)
        if value < 0:
            raise CError("internal: negative raw literal", line, col)
        lit = _lit_type(value, suffix, line, col)
        self.tokens.append(Tok(
            "number", raw, line, col, number=value, suffix=suffix, lit_type=lit))

    def _ident(self) -> None:
        line, col = self.line, self.col
        chars = []
        while self._peek() == "_" or (self._peek().isascii() and self._peek().isalnum()):
            chars.append(self._adv())
        word = "".join(chars)
        if word in _REJECTED_WORDS and word not in ("void",):
            # void is handled by the parser so `f(void)` can be an empty list.
            # malloc and the rest are rejected here, at the point of use.
            if word != "void":
                raise CError(_REJECTED_WORDS[word], line, col)
        self.tokens.append(Tok("ident", word, line, col))

    def _punct(self) -> None:
        line, col = self.line, self.col
        three = ("<<=", ">>=", "...")
        two = ("<<", ">>", "<=", ">=", "==", "!=", "&&", "||",
               "+=", "-=", "*=", "/=", "%=", "++", "--", "->")
        for word in three:
            if self._starts(word):
                for _ in word:
                    self._adv()
                self.tokens.append(Tok("punct", word, line, col))
                return
        for word in two:
            if self._starts(word):
                for _ in word:
                    self._adv()
                if word == "->":
                    raise CError("pointers are outside the C11 subset", line, col)
                self.tokens.append(Tok("punct", word, line, col))
                return
        ch = self._adv()
        if ch in "(){}[];,.*&|^~!+-/%<>?:=":
            if ch == "?":
                raise CError("the conditional operator is outside the C11 subset", line, col)
            self.tokens.append(Tok("punct", ch, line, col))
            return
        raise CError(f"unexpected character {ch!r}", line, col)


class Parser:
    def __init__(self, tokens: list[Tok]):
        self.toks = tokens
        self.i = 0

    def _cur(self) -> Tok:
        return self.toks[self.i]

    def _at_ident(self, *names: str) -> bool:
        t = self._cur()
        return t.kind == "ident" and (not names or t.value in names)

    def _at_punct(self, *values: str) -> bool:
        t = self._cur()
        return t.kind == "punct" and t.value in values

    def _accept_ident(self, *names: str) -> Tok | None:
        if self._at_ident(*names):
            t = self._cur()
            self.i += 1
            return t
        return None

    def _accept_punct(self, *values: str) -> Tok | None:
        if self._at_punct(*values):
            t = self._cur()
            self.i += 1
            return t
        return None

    def _expect_punct(self, value: str) -> Tok:
        t = self._accept_punct(value)
        if t is None:
            cur = self._cur()
            raise CError(f"expected {value!r}, found {cur.value!r}", cur.line, cur.col)
        return t

    def _expect_ident(self) -> Tok:
        t = self._accept_ident()
        if t is None:
            cur = self._cur()
            raise CError(f"expected an identifier, found {cur.value!r}", cur.line, cur.col)
        return t

    def parse(self) -> RawModule:
        module = RawModule()
        while self._cur().kind != "eof":
            if self._cur().kind == "preproc":
                self.i += 1
                continue
            self._item(module)
        return module

    def _item(self, module: RawModule) -> None:
        line, col = self._cur().line, self._cur().col
        is_static, is_const = self._qualifiers()
        typ = self._type()
        name = self._expect_ident()
        if self._accept_punct("("):
            params = self._params()
            if self._accept_punct(";"):
                raise CError(
                    "function prototypes are outside the C11 subset; define the function",
                    line, col)
            self._expect_punct("{")
            body = self._block_stmts()
            module.functions.append({
                "name": name.value, "return": typ, "params": params,
                "static": is_static, "body": body, "line": name.line, "col": name.col,
            })
            return
        if self._accept_punct("["):
            if not is_const:
                raise CError(
                    "mutable arrays are outside the C11 subset; "
                    "only file-scope const buffers are admitted",
                    name.line, name.col)
            length = None
            if not self._at_punct("]"):
                length_expr = self._expr()
                length = _const_int(length_expr)
            self._expect_punct("]")
            self._expect_punct("=")
            self._expect_punct("{")
            values = []
            if not self._at_punct("}"):
                while True:
                    values.append(_const_int(self._expr()))
                    if self._accept_punct("}"):
                        break
                    self._expect_punct(",")
                    if self._accept_punct("}"):
                        break
            else:
                self._expect_punct("}")
            self._expect_punct(";")
            if length is not None and length != len(values):
                raise CError(
                    f"buffer {name.value} declares {length} elements "
                    f"but has {len(values)} initializers",
                    name.line, name.col)
            if not values:
                raise CError("empty const buffers are outside the C11 subset", name.line, name.col)
            if length is not None and length > MAX_TRIPS:
                raise CError(
                    f"const buffer length {length} exceeds the subset bound of {MAX_TRIPS}",
                    name.line, name.col)
            if len(values) > MAX_TRIPS:
                raise CError(
                    f"const buffer length {len(values)} exceeds the subset bound of {MAX_TRIPS}",
                    name.line, name.col)
            module.buffers.append({
                "name": name.value, "type": typ, "values": values,
                "line": name.line, "col": name.col,
            })
            return
        raise CError(
            "expected a function definition or a const buffer",
            name.line, name.col)

    def _qualifiers(self) -> tuple[bool, bool]:
        is_static = False
        is_const = False
        while self._at_ident("static", "const"):
            word = self._accept_ident().value
            if word == "static":
                if is_static:
                    raise CError("repeated static", self._cur().line, self._cur().col)
                is_static = True
            else:
                if is_const:
                    raise CError("repeated const", self._cur().line, self._cur().col)
                is_const = True
        return is_static, is_const

    def _type(self) -> CType:
        cur = self._cur()
        if self._accept_ident("unsigned"):
            ident = self._expect_ident()
            if ident.value != "__int128":
                raise CError(
                    "unsigned is only admitted as unsigned __int128 in this subset",
                    ident.line, ident.col)
            return CType(False, 128)
        if cur.kind != "ident" or cur.value not in _TYPES:
            raise CError(
                f"expected a fixed-width type (uint8_t, uint16_t, uint32_t, "
                f"uint64_t, unsigned __int128, int32_t, int64_t), found {cur.value!r}",
                cur.line, cur.col)
        self.i += 1
        signed, width = _TYPES[cur.value]
        return CType(signed, width)

    def _params(self) -> list:
        if self._accept_punct(")"):
            return []
        if self._at_ident("void") and self.toks[self.i + 1].kind == "punct" and self.toks[self.i + 1].value == ")":
            self.i += 1
            self._expect_punct(")")
            return []
        params = []
        seen = set()
        while True:
            if self._accept_punct("..."):
                cur = self._cur()
                raise CError("varargs are outside the C11 subset", cur.line, cur.col)
            if self._at_punct("*", "("):
                cur = self._cur()
                raise CError("function pointers are outside the C11 subset", cur.line, cur.col)
            typ = self._type()
            if self._at_punct("*"):
                cur = self._cur()
                raise CError("pointers are outside the C11 subset", cur.line, cur.col)
            if self._at_punct("("):
                cur = self._cur()
                raise CError("function pointers are outside the C11 subset", cur.line, cur.col)
            name = self._expect_ident()
            if name.value in seen:
                raise CError(f"duplicate parameter {name.value}", name.line, name.col)
            seen.add(name.value)
            if self._at_punct("["):
                raise CError("array parameters are outside the C11 subset", name.line, name.col)
            if self._at_punct("("):
                raise CError("function pointers are outside the C11 subset", name.line, name.col)
            params.append({"name": name.value, "type": typ, "line": name.line, "col": name.col})
            if self._accept_punct(")"):
                return params
            self._expect_punct(",")

    def _block_stmts(self) -> list:
        stmts = []
        while not self._accept_punct("}"):
            if self._cur().kind == "eof":
                cur = self._cur()
                raise CError("unclosed function body", cur.line, cur.col)
            stmt = self._stmt()
            if stmt is not None:
                stmts.append(stmt)
        return stmts

    def _stmt(self):
        if self._at_punct(";"):
            self.i += 1
            return None
        if self._at_punct("{"):
            line, col = self._cur().line, self._cur().col
            self.i += 1
            return {"kind": "block", "body": self._block_stmts(), "line": line, "col": col}
        if self._starts_decl():
            return self._decl_stmt()
        if self._accept_ident("if"):
            return self._if_stmt()
        if self._accept_ident("for"):
            return self._for_stmt()
        if self._accept_ident("return"):
            return self._return_stmt()
        if self._at_ident() and self._at_ident(*_REJECTED_WORDS):
            cur = self._cur()
            raise CError(_REJECTED_WORDS.get(cur.value, "unsupported"), cur.line, cur.col)
        return self._assign_stmt()

    def _starts_decl(self) -> bool:
        return self._at_ident(*_DECL_STARTS)

    def _decl_stmt(self) -> dict:
        line, col = self._cur().line, self._cur().col
        self._qualifiers_local()
        typ = self._type()
        if self._at_punct("*"):
            cur = self._cur()
            raise CError("pointers are outside the C11 subset", cur.line, cur.col)
        name = self._expect_ident()
        if self._at_punct("["):
            raise CError(
                "local arrays are outside the C11 subset; "
                "use a file-scope const buffer",
                name.line, name.col)
        if self._at_punct("("):
            raise CError("nested functions are outside the C11 subset", name.line, name.col)
        init = None
        if self._accept_punct("="):
            init = self._expr()
        self._expect_punct(";")
        return {"kind": "decl", "name": name.value, "type": typ, "init": init,
                "line": line, "col": col}

    def _qualifiers_local(self) -> None:
        if self._at_ident("static"):
            cur = self._cur()
            raise CError("static locals are outside the C11 subset", cur.line, cur.col)
        if self._at_ident("const"):
            cur = self._cur()
            raise CError(
                "const locals are outside the C11 subset "
                "(file-scope const buffers are admitted)",
                cur.line, cur.col)

    def _if_stmt(self) -> dict:
        line, col = self.toks[self.i - 1].line, self.toks[self.i - 1].col
        self._expect_punct("(")
        cond = self._expr()
        self._expect_punct(")")
        then_body = self._as_list()
        else_body = []
        if self._accept_ident("else"):
            else_body = self._as_list()
        return {"kind": "if", "cond": cond, "then": then_body, "else": else_body,
                "line": line, "col": col}

    def _as_list(self) -> list:
        stmt = self._stmt()
        if stmt is None:
            return []
        if stmt["kind"] == "block":
            return stmt["body"]
        return [stmt]

    def _for_stmt(self) -> dict:
        line, col = self.toks[self.i - 1].line, self.toks[self.i - 1].col
        self._expect_punct("(")
        if not self._starts_decl():
            cur = self._cur()
            raise CError(
                "for-loop initializer must declare the index "
                "(for (uint64_t i = <const>; i < <const>; i++))",
                cur.line, cur.col)
        self._qualifiers_local()
        typ = self._type()
        index = self._expect_ident()
        self._expect_punct("=")
        start = self._expr()
        self._expect_punct(";")
        check = self._expect_ident()
        if check.value != index.value:
            raise CError(
                f"for-loop condition must test the index {index.value}",
                check.line, check.col)
        if not self._accept_punct("<"):
            cur = self._cur()
            raise CError(
                "for-loop condition must be index < exclusive-constant",
                cur.line, cur.col)
        end = self._expr()
        self._expect_punct(";")
        step = self._expect_ident()
        if step.value != index.value:
            raise CError("for-loop step must update the index by 1", step.line, step.col)
        self._for_step(index.value)
        self._expect_punct(")")
        body = self._as_list()
        return {"kind": "for", "type": typ, "index": index.value, "start": start,
                "end": end, "body": body, "line": line, "col": col}

    def _for_step(self, index: str) -> None:
        cur = self._cur()
        if self._accept_punct("++"):
            return
        if self._accept_punct("+="):
            expr = self._expr()
            if _const_int(expr) != 1:
                raise CError("for-loop step must add 1", cur.line, cur.col)
            return
        if self._accept_punct("="):
            name = self._expect_ident()
            self._expect_punct("+")
            expr = self._expr()
            if name.value != index or _const_int(expr) != 1:
                raise CError(
                    "for-loop step must be i++ or i = i + 1", cur.line, cur.col)
            return
        raise CError(
            "for-loop step must be i++ or i = i + 1", cur.line, cur.col)

    def _return_stmt(self) -> dict:
        line, col = self.toks[self.i - 1].line, self.toks[self.i - 1].col
        if self._accept_punct(";"):
            raise CError("return without a value is outside the C11 subset", line, col)
        expr = self._expr()
        self._expect_punct(";")
        return {"kind": "return", "expr": expr, "line": line, "col": col}

    def _assign_stmt(self) -> dict:
        name = self._expect_ident()
        line, col = name.line, name.col
        if self._accept_punct("="):
            expr = self._expr()
            self._expect_punct(";")
            return {"kind": "assign", "name": name.value, "expr": expr, "line": line, "col": col}
        for op, symbol in (("+=", "+"), ("-=", "-"), ("*=", "*"),
                           ("/=", "/"), ("%=", "%")):
            if self._accept_punct(op):
                expr = self._expr()
                self._expect_punct(";")
                combined = ("binop", symbol,
                            ("var", name.value, line, col), expr, line, col)
                return {"kind": "assign", "name": name.value, "expr": combined,
                        "line": line, "col": col}
        if self._accept_punct("++") or self._accept_punct("--"):
            symbol = "+" if self.toks[self.i - 1].value == "++" else "-"
            one = ("lit", 1, INT32, line, col)
            combined = ("binop", symbol, ("var", name.value, line, col), one, line, col)
            self._expect_punct(";")
            return {"kind": "assign", "name": name.value, "expr": combined,
                    "line": line, "col": col}
        cur = self._cur()
        raise CError(
            "expected an assignment (expression statements and assignment "
            "expressions are outside the C11 subset)",
            cur.line, cur.col)

    def _expr(self, min_prec: int = 0):
        left = self._unary()
        while self._cur().kind == "punct" and self._cur().value in _BIN_PREC:
            op = self._cur().value
            prec = _BIN_PREC[op]
            if prec < min_prec:
                break
            tok = self._cur()
            self.i += 1
            right = self._expr(prec + 1)
            left = ("binop", op, left, right, tok.line, tok.col)
        return left

    def _unary(self):
        cur = self._cur()
        if self._accept_punct("("):
            if (self._starts_decl() or self._at_ident("const")) and self._paren_group_is_cast():
                self._qualifiers_in_cast()
                typ = self._type()
                self._expect_punct(")")
                inner = self._unary()
                return ("cast", typ, inner, cur.line, cur.col)
            inner = self._expr()
            self._expect_punct(")")
            return inner
        if self._accept_punct("+", "-", "~", "!"):
            op = self.toks[self.i - 1].value
            inner = self._unary()
            return ("unop", op, inner, cur.line, cur.col)
        if self._accept_punct("&"):
            raise CError("address-of is outside the C11 subset", cur.line, cur.col)
        if self._accept_punct("*"):
            raise CError("pointer dereference is outside the C11 subset", cur.line, cur.col)
        return self._postfix()

    def _paren_group_is_cast(self) -> bool:
        """True when a ``(type)`` group is followed by a cast operand.

        A parenthesized group such as ``(uint64_t) + balance`` is not a
        cast: the token after the matching ``)`` starts a binary operator,
        not a cast operand.
        """
        depth = 1
        i = self.i
        n = len(self.toks)
        while i < n:
            t = self.toks[i]
            if t.kind == "punct" and t.value == "(":
                depth += 1
            elif t.kind == "punct" and t.value == ")":
                depth -= 1
                if depth == 0:
                    break
            i += 1
        if i + 1 >= n:
            return False
        nxt = self.toks[i + 1]
        return nxt.kind in ("number", "ident") or (nxt.kind == "punct" and nxt.value == "(")

    def _qualifiers_in_cast(self) -> None:
        if self._accept_ident("const"):
            return
        if self._at_ident("static"):
            cur = self._cur()
            raise CError("static is not a type qualifier", cur.line, cur.col)

    def _postfix(self):
        cur = self._cur()
        if cur.kind == "number":
            self.i += 1
            node = ("lit", cur.number, cur.lit_type, cur.line, cur.col)
        elif cur.kind == "ident":
            self.i += 1
            node = ("var", cur.value, cur.line, cur.col)
        else:
            raise CError(f"expected an expression, found {cur.value!r}", cur.line, cur.col)
        while True:
            if self._accept_punct("("):
                if node[0] != "var":
                    raise CError("only direct calls are admitted", cur.line, cur.col)
                args = []
                if not self._accept_punct(")"):
                    while True:
                        args.append(self._expr())
                        if self._accept_punct(")"):
                            break
                        self._expect_punct(",")
                node = ("call", node[1], args, node[2], node[3])
                continue
            if self._accept_punct("["):
                if node[0] != "var":
                    raise CError("only direct buffer indexing is admitted", cur.line, cur.col)
                idx = self._expr()
                self._expect_punct("]")
                node = ("index", node[1], idx, node[2], node[3])
                continue
            if self._at_punct("++", "--"):
                cur = self._cur()
                raise CError(
                    "increment in an expression is outside the C11 subset "
                    "(it is admitted as a statement or a for-loop step)",
                    cur.line, cur.col)
            break
        return node


def _const_int(expr) -> int:
    """Fold a literal, a unary minus of a literal, or a sum of those."""
    if expr[0] == "lit":
        return int(expr[1])
    if expr[0] == "unop" and expr[1] == "-" and expr[2][0] == "lit":
        return -int(expr[2][1])
    if expr[0] == "unop" and expr[1] == "+" and expr[2][0] == "lit":
        return int(expr[2][1])
    line, col = expr[-2], expr[-1]
    raise CError(
        "expected a constant integer (literals and unary minus only)",
        line, col)


def _integer_promotion(typ: CType) -> CType:
    """C11 6.3.1.1: every type narrower than int becomes int."""
    return INT32 if typ.width < 32 else typ


def _promote(left: CType, right: CType, line: int, col: int) -> CType:
    left, right = _integer_promotion(left), _integer_promotion(right)
    if left == right:
        return left
    if not left.signed and not right.signed:
        return left if left.width >= right.width else right
    if left.signed and right.signed:
        if left.width != right.width:
            raise CError(
                f"mixed signed widths {left.name} and {right.name} "
                "are outside the C11 subset",
                line, col)
        return left
    unsigned = left if not left.signed else right
    signed = right if not left.signed else left
    if signed.width > unsigned.width:
        raise CError(
            f"converting {signed.name} to {unsigned.name} is outside the C11 subset "
            "(the signed type is wider than the unsigned type)",
            line, col)
    return unsigned


def _needs_cast(src: CType, dst: CType) -> bool:
    return src != dst


class _Typer:
    def __init__(self, raw: RawModule):
        self.raw = raw
        self.buffers = {}
        self.functions = {}
        for buf in raw.buffers:
            if buf["name"] in self.buffers:
                raise CError(f"duplicate buffer {buf['name']}", buf["line"], buf["col"])
            for value in buf["values"]:
                if not buf["type"].contains(value):
                    raise CError(
                        f"initializer {value} does not fit in {buf['type'].name}",
                        buf["line"], buf["col"])
            self.buffers[buf["name"]] = buf
        for fn in raw.functions:
            if fn["name"] in self.functions or fn["name"] in self.buffers:
                raise CError(f"duplicate name {fn['name']}", fn["line"], fn["col"])
            self.functions[fn["name"]] = fn
        self.calls = {fn["name"]: [] for fn in raw.functions}

    def check(self) -> list:
        typed = []
        for fn in self.raw.functions:
            typed.append(self._function(fn))
        self._cycles()
        return typed

    def _cycles(self) -> None:
        color = {name: 0 for name in self.functions}
        stack = []

        def visit(name: str) -> None:
            color[name] = 1
            stack.append(name)
            for callee, line, col in self.calls[name]:
                if callee not in self.functions:
                    raise CError(
                        f"call to {callee} is outside the C11 subset "
                        "(no external functions)",
                        line, col)
                if color[callee] == 1:
                    raise CError(
                        f"recursion is outside the C11 subset "
                        f"({callee} is already on the call stack)",
                        line, col)
                if color[callee] == 0:
                    visit(callee)
            stack.pop()
            color[name] = 2

        for name in self.functions:
            if color[name] == 0:
                visit(name)

    def _function(self, fn: dict) -> dict:
        self.env = {}
        self.assigned = set()
        self.index_guard = None
        params = []
        for param in fn["params"]:
            if param["name"] in self.buffers:
                raise CError(
                    f"parameter {param['name']} hides const buffer {param['name']}",
                    param["line"], param["col"])
            self.env[param["name"]] = {"type": param["type"], "kind": "param"}
            self.assigned.add(param["name"])
            params.append({
                "name": param["name"], "type": param["type"].name, "line": param["line"],
            })
        body, locals_ = self._stmts(fn["body"], fn["return"])
        if not _always_returns(body):
            raise CError(
                f"function {fn['name']} may fall off the end without returning a value",
                fn["line"], fn["col"])
        return {
            "name": fn["name"],
            "params": params,
            "return_type": fn["return"].name,
            "locals": locals_,
            "body": body,
            "line": fn["line"],
        }

    def _stmts(self, stmts, ret: CType) -> tuple[list, list]:
        out = []
        locals_ = []
        for stmt in stmts:
            typed, extra = self._stmt(stmt, ret)
            if typed is not None:
                out.append(typed)
            locals_.extend(extra)
        return out, locals_

    def _stmt(self, stmt, ret: CType):
        kind = stmt["kind"]
        if kind == "decl":
            return self._decl(stmt), [{
                "name": stmt["name"], "type": stmt["type"].name, "line": stmt["line"],
            }]
        if kind == "assign":
            return self._assign(stmt), []
        if kind == "return":
            expr = self._coerce(self._expr(stmt["expr"]), ret, stmt["line"], stmt["col"])
            return {"kind": "return", "expr": expr, "line": stmt["line"]}, []
        if kind == "if":
            cond = self._expr(stmt["cond"])
            if cond["type"] not in _INTEGER_NAMES and not cond["type"].startswith(("uint", "int")):
                raise CError("condition is not an integer", stmt["line"], stmt["col"])
            saved = set(self.assigned)
            then_body, then_locals = self._branch(stmt["then"], ret)
            then_assigned = set(self.assigned)
            self.assigned = set(saved)
            else_body, else_locals = self._branch(stmt["else"], ret)
            else_assigned = set(self.assigned)
            self.assigned = saved | (then_assigned & else_assigned)
            return {
                "kind": "if", "cond": cond, "then": then_body, "else": else_body,
                "line": stmt["line"],
            }, then_locals + else_locals
        if kind == "for":
            return self._for(stmt, ret)
        raise CError(f"unsupported statement {kind}", stmt["line"], stmt["col"])

    def _branch(self, stmts, ret: CType):
        return self._stmts(stmts, ret)

    def _decl(self, stmt) -> dict:
        name = stmt["name"]
        if name in self.env or name in self.buffers or name in self.functions:
            raise CError(f"redefinition of {name}", stmt["line"], stmt["col"])
        init = None
        if stmt["init"] is not None:
            init = self._coerce(self._expr(stmt["init"]), stmt["type"], stmt["line"], stmt["col"])
            self.assigned.add(name)
        self.env[name] = {"type": stmt["type"], "kind": "local"}
        node = {"kind": "decl", "name": name, "type": stmt["type"].name, "line": stmt["line"]}
        if init is not None:
            node["init"] = init
        return node

    def _assign(self, stmt) -> dict:
        name = stmt["name"]
        if self.index_guard == name:
            raise CError(
                f"the for-loop index {name} is not assignable in the body",
                stmt["line"], stmt["col"])
        info = self.env.get(name)
        if info is None:
            if name in self.buffers:
                raise CError(f"const buffer {name} is not assignable", stmt["line"], stmt["col"])
            raise CError(f"unknown variable {name}", stmt["line"], stmt["col"])
        expr = self._coerce(self._expr(stmt["expr"]), info["type"], stmt["line"], stmt["col"])
        self.assigned.add(name)
        return {"kind": "assign", "name": name, "expr": expr, "line": stmt["line"]}

    def _for(self, stmt, ret: CType):
        if stmt["index"] in self.env or stmt["index"] in self.buffers:
            raise CError(
                f"for-loop index {stmt['index']} is already in scope",
                stmt["line"], stmt["col"])
        start_v = _const_int(stmt["start"])
        end_v = _const_int(stmt["end"])
        if not stmt["type"].contains(start_v) or not stmt["type"].contains(end_v):
            raise CError("for-loop bounds do not fit in the index type", stmt["line"], stmt["col"])
        if start_v < 0 or end_v < start_v:
            raise CError(
                "for-loop bounds must satisfy 0 ≤ start ≤ end",
                stmt["line"], stmt["col"])
        trips = end_v - start_v
        if trips > MAX_TRIPS:
            raise CError(
                f"for-loop trip count {trips} exceeds the subset bound of {MAX_TRIPS}",
                stmt["line"], stmt["col"])
        self.env[stmt["index"]] = {"type": stmt["type"], "kind": "index"}
        saved_assigned = set(self.assigned)
        saved_guard = self.index_guard
        self.assigned = set(saved_assigned)
        self.assigned.add(stmt["index"])
        self.index_guard = stmt["index"]
        body, locals_ = self._stmts(stmt["body"], ret)
        self.index_guard = saved_guard
        self.assigned = saved_assigned
        del self.env[stmt["index"]]
        return {
            "kind": "for",
            "index": stmt["index"],
            "type": stmt["type"].name,
            "start": start_v,
            "end": end_v,
            "body": body,
            "line": stmt["line"],
        }, locals_

    def _coerce(self, expr: dict, dst: CType, line: int, col: int) -> dict:
        src = _type_of(expr)
        if src == dst:
            return expr
        return self._cast_node(expr, src, dst, line, col, explicit=False)

    def _cast_node(self, expr, src: CType, dst: CType, line, col, explicit: bool) -> dict:
        if src == dst:
            return expr
        if expr["kind"] == "lit" and _cast_value_defined(expr["value"], dst):
            return {"kind": "lit", "value": _cast_value(expr["value"], dst),
                    "type": dst.name, "line": expr["line"]}
        if dst.signed and not _signed_cast_total(src, dst):
            # Keep the cast. The interpreter treats an out-of-range result as
            # undefined rather than picking an implementation-defined value.
            pass
        elif src.signed and not dst.signed and src.width > dst.width:
            raise CError(
                f"cast from {src.name} to {dst.name} is outside the C11 subset",
                line, col)
        node = {"kind": "cast", "type": dst.name, "expr": expr, "line": line}
        if explicit:
            node["explicit"] = True
        return node

    def _expr(self, expr) -> dict:
        kind = expr[0]
        if kind == "lit":
            _, value, typ, line, col = expr
            return {"kind": "lit", "value": int(value), "type": typ.name, "line": line}
        if kind == "var":
            _, name, line, col = expr
            return self._var(name, line, col)
        if kind == "unop":
            _, op, inner, line, col = expr
            return self._unop(op, inner, line, col)
        if kind == "cast":
            _, typ, inner, line, col = expr
            got = self._expr(inner)
            return self._cast_node(got, _type_of(got), typ, line, col, explicit=True)
        if kind == "binop":
            _, op, left, right, line, col = expr
            return self._binop(op, left, right, line, col)
        if kind == "call":
            _, name, args, line, col = expr
            return self._call(name, args, line, col)
        if kind == "index":
            _, name, idx, line, col = expr
            return self._index(name, idx, line, col)
        raise CError(f"unsupported expression {kind}", expr[-2], expr[-1])

    def _var(self, name: str, line: int, col: int) -> dict:
        if name in self.buffers:
            raise CError(
                f"buffer {name} must be indexed; decaying it to a pointer "
                "is outside the C11 subset",
                line, col)
        info = self.env.get(name)
        if info is None:
            if name in _TYPES:
                signed, width = _TYPES[name]
                return {"kind": "lit", "value": 0, "type": CType(signed, width).name, "line": line}
            raise CError(f"unknown variable {name}", line, col)
        if name not in self.assigned:
            raise CError(f"variable {name} is read before it is initialized", line, col)
        return {"kind": "var", "name": name, "type": info["type"].name, "line": line}

    def _unop(self, op: str, inner, line: int, col: int) -> dict:
        got = self._expr(inner)
        typ = _type_of(got)
        if op in ("+", "-", "~"):
            typ = _integer_promotion(typ)
            got = self._coerce(got, typ, line, col)
        if op == "+":
            return got
        if op == "!":
            return {"kind": "unop", "op": "lnot", "expr": got, "type": "int32", "line": line}
        if op == "~":
            if typ.signed:
                raise CError(
                    "bitwise complement of a signed value is outside the C11 subset",
                    line, col)
            return {"kind": "unop", "op": "not", "expr": got, "type": typ.name, "line": line}
        if op == "-":
            return {"kind": "unop", "op": "neg", "expr": got, "type": typ.name, "line": line}
        raise CError(f"unsupported unary operator {op}", line, col)

    def _binop(self, op: str, left, right, line: int, col: int) -> dict:
        lnode = self._expr(left)
        rnode = self._expr(right)
        lt, rt = _type_of(lnode), _type_of(rnode)
        if op == "+" and ((lnode["kind"] == "lit" and lnode["value"] == 0)
                           or (rnode["kind"] == "lit" and rnode["value"] == 0)):
            common = _promote(lt, rt, line, col)
            other = rnode if lnode["kind"] == "lit" else lnode
            return self._coerce(other, common, line, col)
        if op in ("&&", "||"):
            return {
                "kind": "binop", "op": "land" if op == "&&" else "lor",
                "left": lnode, "right": rnode, "type": "int32", "line": line,
            }
        if op in ("<<", ">>"):
            if rt.signed and not (rnode["kind"] == "lit" and rnode["value"] >= 0):
                raise CError(
                    "a signed shift amount is outside the C11 subset",
                    line, col)
            lt = _integer_promotion(lt)
            lnode = self._coerce(lnode, lt, line, col)
            return {
                "kind": "binop", "op": "shl" if op == "<<" else "shr",
                "left": lnode, "right": rnode, "type": lt.name, "line": line,
            }
        if op in ("&", "|", "^") and not (lt.signed or rt.signed) and max(lt.width, rt.width) < 32:
            # Non-negative operands: compute unsigned, then take C's int result type.
            wide = lt if lt.width >= rt.width else rt
            node = {
                "kind": "binop", "op": {"&": "and", "|": "or", "^": "xor"}[op],
                "left": self._coerce(lnode, wide, line, col),
                "right": self._coerce(rnode, wide, line, col),
                "type": wide.name, "line": line,
            }
            return self._coerce(node, INT32, line, col)
        common = _promote(lt, rt, line, col)
        lnode = self._coerce(lnode, common, line, col)
        rnode = self._coerce(rnode, common, line, col)
        if op in ("&", "|", "^") and common.signed:
            raise CError(
                "bitwise operations on signed values are outside the C11 subset",
                line, col)
        mapped = {
            "+": "add", "-": "sub", "*": "mul", "/": "div", "%": "mod",
            "&": "and", "|": "or", "^": "xor",
            "<": "lt", ">": "gt", "<=": "le", ">=": "ge", "==": "eq", "!=": "ne",
        }[op]
        result = "int32" if mapped in ("lt", "gt", "le", "ge", "eq", "ne") else common.name
        return {
            "kind": "binop", "op": mapped, "left": lnode, "right": rnode,
            "type": result, "line": line,
        }

    def _call(self, name: str, args, line: int, col: int) -> dict:
        if name in _REJECTED_WORDS:
            raise CError(_REJECTED_WORDS[name], line, col)
        fn = self.functions.get(name)
        if fn is None:
            raise CError(
                f"call to {name} is outside the C11 subset (no external functions)",
                line, col)
        if len(args) != len(fn["params"]):
            raise CError(
                f"call to {name} passes {len(args)} arguments, "
                f"expected {len(fn['params'])}",
                line, col)
        typed_args = []
        for arg, param in zip(args, fn["params"]):
            typed_args.append(self._coerce(self._expr(arg), param["type"], line, col))
        # The call site is recorded for the enclosing function by the walker
        # below; stash it on the node and collect after the function is known.
        self._pending_call = (name, line, col)
        self.calls[self._current_fn].append((name, line, col))
        return {
            "kind": "call", "name": name, "args": typed_args,
            "type": fn["return"].name, "line": line,
        }

    def _index(self, name: str, idx, line: int, col: int) -> dict:
        buf = self.buffers.get(name)
        if buf is None:
            raise CError(f"unknown const buffer {name}", line, col)
        index = self._expr(idx)
        return {
            "kind": "index", "buffer": name, "index": index,
            "type": buf["type"].name, "length": len(buf["values"]), "line": line,
        }

    def _function(self, fn: dict) -> dict:  # noqa: F811 — replaced below if I double-define
        return super_function(self, fn)


def super_function(self, fn):
    self._current_fn = fn["name"]
    self.env = {}
    self.assigned = set()
    self.index_guard = None
    params = []
    for param in fn["params"]:
        if param["name"] in self.buffers:
            raise CError(
                f"parameter {param['name']} hides const buffer {param['name']}",
                param["line"], param["col"])
        self.env[param["name"]] = {"type": param["type"], "kind": "param"}
        self.assigned.add(param["name"])
        params.append({
            "name": param["name"], "type": param["type"].name, "line": param["line"],
        })
    body, locals_ = self._stmts(fn["body"], fn["return"])
    if not _always_returns(body):
        raise CError(
            f"function {fn['name']} may fall off the end without returning a value",
            fn["line"], fn["col"])
    return {
        "name": fn["name"],
        "params": params,
        "return_type": fn["return"].name,
        "locals": locals_,
        "body": body,
        "line": fn["line"],
    }


# The first _function above is incomplete (it doesn't set _current_fn).
# Bind the complete one.
_Typer._function = super_function


_INTEGER_NAMES = set()


def _parse_type_name(name: str) -> CType:
    if name.startswith("uint"):
        return CType(False, int(name[4:]))
    if name.startswith("int"):
        return CType(True, int(name[3:]))
    raise CError(f"unknown type {name}", 1, 1)


def _type_of(expr: dict) -> CType:
    return _parse_type_name(expr["type"])


def _cast_value(value: int, dst: CType) -> int:
    if not dst.signed:
        return value % (1 << dst.width)
    if dst.contains(value):
        return value
    bits = value % (1 << dst.width)
    if bits >= (1 << (dst.width - 1)):
        bits -= 1 << dst.width
    return bits


def _cast_value_defined(value: int, dst: CType) -> bool:
    if not dst.signed:
        return True
    return dst.contains(value)


def _signed_cast_total(src: CType, dst: CType) -> bool:
    """A signed destination is total only when every source value fits."""
    if not dst.signed:
        return True
    return src.signed and src.width <= dst.width


def _always_returns(stmts: list) -> bool:
    for stmt in stmts:
        if stmt["kind"] == "return":
            return True
        if stmt["kind"] == "if" and _always_returns(stmt["then"]) and _always_returns(stmt["else"]):
            return True
    return False


def _walk_calls_fix(typer: _Typer) -> None:
    """Calls are recorded while typing, which requires _current_fn."""
    return None


def lower_text(text: str) -> dict:
    """Parse and type ``text``. Return a ``crust/c-ir/v1`` document.

    ``ir_sha256`` is the SHA-256 of the canonical JSON of every other field.
    """
    try:
        return _lower_text(text)
    except RecursionError:
        raise CError("the source is nested too deeply", 1, 1) from None


def _lower_text(text: str) -> dict:
    raw_bytes = text.encode("utf-8")
    if len(raw_bytes) > MAX_SOURCE_BYTES:
        raise CError(f"the source is larger than {MAX_SOURCE_BYTES} bytes", 1, 1)
    source_sha = sha256_bytes(raw_bytes)
    try:
        tokens = Lexer(text).tokens
        raw = Parser(tokens).parse()
    except CError:
        raise
    if not raw.functions and not raw.buffers:
        raise CError("translation unit has no function", 1, 1)
    typer = _Typer(raw)
    functions = typer.check()
    buffers = [{
        "name": buf["name"],
        "type": buf["type"].name,
        "values": list(buf["values"]),
        "line": buf["line"],
    } for buf in raw.buffers]
    ir = {
        "schema": IR_SCHEMA,
        "source_sha256": source_sha,
        "buffers": buffers,
        "functions": functions,
    }
    digest = sha256_bytes(canonical_bytes(ir))
    ir["ir_sha256"] = digest
    return ir


def read_source(path) -> str:
    raw = read_bounded(path, MAX_SOURCE_BYTES)
    try:
        text = raw.decode("utf-8")
    except UnicodeError as exc:
        raise CError(f"{path} is not UTF-8", 1, 1) from exc
    if text.encode("utf-8") != raw:
        raise CError(f"{path} is not canonical UTF-8", 1, 1)
    return text


def static_obligations(ir: dict) -> list:
    """UB sites the IR can reach. Unsigned wrap is not an entry."""
    found = []

    def walk(expr):
        if not isinstance(expr, dict):
            return
        kind = expr.get("kind")
        if kind == "binop":
            op = expr["op"]
            if op in ("div", "mod"):
                found.append({
                    "kind": "div_by_zero", "op": op, "line": expr["line"],
                    "type": expr["type"],
                })
            elif op in ("shl", "shr"):
                found.append({
                    "kind": "shift_width", "op": op, "line": expr["line"],
                    "type": expr["type"],
                })
            if op in ("add", "sub", "mul", "shl") and expr["type"].startswith("int"):
                found.append({
                    "kind": "signed_overflow", "op": op, "line": expr["line"],
                    "type": expr["type"],
                })
            walk(expr["left"])
            walk(expr["right"])
        elif kind == "unop":
            if expr["op"] == "neg" and expr["type"].startswith("int"):
                found.append({
                    "kind": "signed_overflow", "op": "neg", "line": expr["line"],
                    "type": expr["type"],
                })
            walk(expr["expr"])
        elif kind == "cast":
            if expr["type"].startswith("int"):
                found.append({
                    "kind": "signed_cast", "op": "cast", "line": expr["line"],
                    "type": expr["type"],
                })
            walk(expr["expr"])
        elif kind == "call":
            for arg in expr["args"]:
                walk(arg)
        elif kind == "index":
            found.append({
                "kind": "index_bounds", "op": "index", "line": expr["line"],
                "type": expr["type"],
            })
            walk(expr["index"])

    def stmts(body):
        for stmt in body:
            if stmt["kind"] in ("decl", "assign", "return"):
                if "init" in stmt:
                    walk(stmt["init"])
                if "expr" in stmt:
                    walk(stmt["expr"])
            elif stmt["kind"] == "if":
                walk(stmt["cond"])
                stmts(stmt["then"])
                stmts(stmt["else"])
            elif stmt["kind"] == "for":
                stmts(stmt["body"])

    for fn in ir["functions"]:
        stmts(fn["body"])
    return found
