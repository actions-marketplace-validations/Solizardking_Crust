"""Recursive-descent parser for Crust.

Two item kinds:
  * policy declarations — exactly the P0 fixed-order grammar of crust.py
  * fn declarations — the additive core-language layer (stdlib, SDK)

Every failure raises CompileError with the offending token's position.
"""
from . import ast_nodes as A
from .errors import CompileError
from .lexer import KEYWORDS, tokenize

TYPES = {"u64", "bool", "str"}
POLICY_FIELDS = ["chain", "asset", "amount", "recipient", "finality",
                 "pq_signature", "encryption", "boundary", "bind"]


class Parser:
    fixed_bytes = True
    bare_if = False  # program files may write `if … { … }` as a statement without a semicolon

    def __init__(self, tokens):
        self.toks = tokens
        self.pos = 0

    # -- token helpers ------------------------------------------------------
    def peek(self):
        return self.toks[self.pos]

    def next(self):
        tok = self.toks[self.pos]
        self.pos += 1
        return tok

    def at_punct(self, text):
        t = self.peek()
        return t.kind == "PUNCT" and t.text == text

    def at_ident(self, text=None):
        t = self.peek()
        return t.kind == "IDENT" and (text is None or t.text == text)

    def expect_punct(self, text):
        t = self.peek()
        if t.kind != "PUNCT" or t.text != text:
            raise CompileError(f"expected '{text}', found {t.text!r}", t.line, t.col)
        return self.next()

    def expect_ident(self, text=None):
        t = self.peek()
        if t.kind != "IDENT" or (text is not None and t.text != text):
            want = f"'{text}'" if text else "an identifier"
            raise CompileError(f"expected {want}, found {t.text!r}", t.line, t.col)
        return self.next()

    # -- top level ----------------------------------------------------------
    def parse_module(self):
        items = []
        while self.peek().kind != "EOF":
            if self.at_ident("policy"):
                items.append(self.parse_policy())
            elif self.at_ident("fn"):
                items.append(self.parse_fn())
            else:
                t = self.peek()
                raise CompileError(
                    f"expected 'policy' or 'fn' declaration, found {t.text!r}",
                    t.line, t.col)
        return A.Module(items=items, line=1, col=1)

    # -- policy declarations (P0 grammar, fixed order) ----------------------
    def parse_policy(self):
        kw = self.expect_ident("policy")
        name_tok = self.expect_ident()
        if name_tok.text in KEYWORDS:
            raise CompileError(f"policy name {name_tok.text!r} is a reserved word",
                               name_tok.line, name_tok.col)
        decl = A.PolicyDecl(name=name_tok.text, line=kw.line, col=kw.col)
        self.expect_punct("{")
        for field in POLICY_FIELDS:
            self._policy_field(decl, field)
        self.expect_punct("}")
        return decl

    def _policy_field(self, decl, field):
        ftok = self.expect_ident(field)
        if field == "chain":
            a = self.expect_ident()
            self.expect_punct(".")
            b = self.expect_ident()
            decl.chain = f"{a.text}.{b.text}"
        elif field == "asset":
            decl.asset = self.expect_ident().text
        elif field == "amount":
            num = self.peek()
            if num.kind != "INT":
                raise CompileError("expected an integer amount", num.line, num.col)
            self.next()
            decl.amount_raw = num.text
            try:
                decl.amount = int(num.text)
            except ValueError:
                raise CompileError("invalid amount literal", num.line, num.col)
            self.expect_ident("lamports")
        elif field == "recipient":
            decl.recipient = self.expect_ident().text
        elif field == "finality":
            decl.finality = self.expect_ident().text
        elif field == "pq_signature":
            decl.pq_signature = self.expect_ident().text
        elif field == "encryption":
            decl.encryption = self.expect_ident().text
        elif field == "boundary":
            decl.boundary = self.expect_ident().text
        elif field == "bind":
            decl.bind = self.expect_ident().text
        decl.line = decl.line or ftok.line
        self.expect_punct(";")

    # -- function declarations ----------------------------------------------
    def parse_fn(self):
        kw = self.expect_ident("fn")
        name_tok = self.expect_ident()
        if name_tok.text in KEYWORDS:
            raise CompileError(f"function name {name_tok.text!r} is a reserved word",
                               name_tok.line, name_tok.col)
        fn = A.FnDecl(name=name_tok.text, line=kw.line, col=kw.col)
        self.expect_punct("(")
        if not self.at_punct(")"):
            while True:
                p = self.expect_ident()
                if p.text in KEYWORDS:
                    raise CompileError(f"parameter name {p.text!r} is a reserved word",
                                       p.line, p.col)
                self.expect_punct(":")
                fn.params.append((p.text, self._type_name()))
                if self.at_punct(","):
                    self.next()
                    continue
                break
        self.expect_punct(")")
        self.expect_punct("->")
        fn.ret_type = self._type_name()
        fn.body = self.parse_block()
        return fn

    def _type_name(self):
        if self.fixed_bytes and self.at_punct("["):
            start = self.next()
            self.expect_ident("u8")
            self.expect_punct(";")
            n = self.peek()
            if n.kind != "INT" or len(n.text) > 3 or not 1 <= int(n.text) <= 64:
                raise CompileError("fixed byte array size must be 1..64", n.line, n.col)
            self.next()
            self.expect_punct("]")
            return f"[u8;{int(n.text)}]"
        t = self.expect_ident()
        if t.text not in TYPES:
            raise CompileError(
                f"unknown type {t.text!r} (expected one of {sorted(TYPES)})",
                t.line, t.col)
        return t.text

    def parse_block(self):
        open_tok = self.expect_punct("{")
        block = A.Block(line=open_tok.line, col=open_tok.col)
        while not self.at_punct("}"):
            if self.peek().kind == "EOF":
                t = self.peek()
                raise CompileError("unterminated block", t.line, t.col)
            if self.at_ident("let"):
                self.next()
                name = self.expect_ident()
                if name.text in KEYWORDS:
                    raise CompileError(f"binding name {name.text!r} is a reserved word",
                                       name.line, name.col)
                ann = None
                if self.at_punct(":"):
                    self.next()
                    ann = self._type_name()
                self.expect_punct("=")
                expr = self.parse_expr()
                self.expect_punct(";")
                block.stmts.append(A.Let(name=name.text, type_ann=ann, expr=expr,
                                         line=name.line, col=name.col))
            elif self.at_ident("return"):
                tok = self.next()
                expr = self.parse_expr()
                self.expect_punct(";")
                block.stmts.append(A.Return(expr=expr, line=tok.line, col=tok.col))
            else:
                expr = self.parse_expr()
                bare = self.bare_if and isinstance(expr, A.If) and not self.at_punct("}")
                if bare or self.at_punct(";"):
                    if self.at_punct(";"):
                        self.next()
                    block.stmts.append(A.ExprStmt(expr=expr, line=expr.line,
                                                  col=expr.col))
                else:
                    block.tail = expr
                    break
        self.expect_punct("}")
        return block

    # -- expressions (precedence climbing) ------------------------------------
    def parse_expr(self):
        return self._parse_or()

    def _parse_or(self):
        left = self._parse_and()
        while self.at_punct("||"):
            op = self.next()
            right = self._parse_and()
            left = A.BinOp(op="||", left=left, right=right, line=op.line, col=op.col)
        return left

    def _parse_and(self):
        left = self._parse_compare()
        while self.at_punct("&&"):
            op = self.next()
            right = self._parse_compare()
            left = A.BinOp(op="&&", left=left, right=right, line=op.line, col=op.col)
        return left

    def _parse_compare(self):
        first = self._parse_bitor()
        ops = []
        while self.peek().kind == "PUNCT" and self.peek().text in (
                "==", "!=", "<", "<=", ">", ">="):
            op = self.next()
            rhs = self._parse_bitor()
            ops.append((op.text, rhs))
        if not ops:
            return first
        return A.Compare(first=first, ops=ops, line=first.line, col=first.col)

    def _parse_bitor(self):
        left = self._parse_bitxor()
        while self.at_punct("|"):
            op = self.next()
            right = self._parse_bitxor()
            left = A.BinOp(op="|", left=left, right=right, line=op.line, col=op.col)
        return left

    def _parse_bitxor(self):
        left = self._parse_bitand()
        while self.at_punct("^"):
            op = self.next()
            right = self._parse_bitand()
            left = A.BinOp(op="^", left=left, right=right, line=op.line, col=op.col)
        return left

    def _parse_bitand(self):
        left = self._parse_add()
        while self.at_punct("&"):
            op = self.next()
            right = self._parse_add()
            left = A.BinOp(op="&", left=left, right=right, line=op.line, col=op.col)
        return left

    def _parse_add(self):
        left = self._parse_mul()
        while self.peek().kind == "PUNCT" and self.peek().text in ("+", "-"):
            op = self.next()
            right = self._parse_mul()
            left = A.BinOp(op=op.text, left=left, right=right,
                           line=op.line, col=op.col)
        return left

    def _parse_mul(self):
        left = self._parse_unary()
        while self.peek().kind == "PUNCT" and self.peek().text in ("*", "/", "%"):
            op = self.next()
            right = self._parse_unary()
            left = A.BinOp(op=op.text, left=left, right=right,
                           line=op.line, col=op.col)
        return left

    def _parse_unary(self):
        t = self.peek()
        if t.kind == "PUNCT" and t.text == "~":
            self.next()
            return A.Unary(op="~", expr=self._parse_unary(), line=t.line, col=t.col)
        if t.kind == "PUNCT" and t.text == "!":
            self.next()
            return A.Unary(op="!", expr=self._parse_unary(), line=t.line, col=t.col)
        node = self._parse_primary()
        while self.fixed_bytes and self.at_punct("["):
            t = self.next()
            index = self.parse_expr()
            self.expect_punct("]")
            node = A.ByteIndex(array=node, index=index, line=t.line, col=t.col)
        return node

    def _parse_primary(self):
        t = self.peek()
        if self.fixed_bytes and self.at_punct("["):
            self.next()
            items = []
            while not self.at_punct("]"):
                items.append(self.parse_expr())
                if len(items) > 64:
                    raise CompileError("fixed byte array size must be 1..64", t.line, t.col)
                if not self.at_punct(","):
                    break
                self.next()
            self.expect_punct("]")
            if not items:
                raise CompileError("fixed byte array cannot be empty", t.line, t.col)
            return A.ByteArray(items=items, line=t.line, col=t.col)
        if t.kind == "INT":
            self.next()
            return A.IntLit(value=int(t.text), raw=t.text, line=t.line, col=t.col)
        if t.kind == "STRING":
            self.next()
            return A.StrLit(value=t.value, line=t.line, col=t.col)
        if t.kind == "IDENT":
            if t.text == "true":
                self.next()
                return A.BoolLit(value=True, line=t.line, col=t.col)
            if t.text == "false":
                self.next()
                return A.BoolLit(value=False, line=t.line, col=t.col)
            if t.text == "if":
                return self._parse_if()
            if t.text == "match":
                return self._parse_match()
            self.next()
            if self.at_punct("("):
                self.next()
                args = []
                if not self.at_punct(")"):
                    while True:
                        args.append(self.parse_expr())
                        if self.at_punct(","):
                            self.next()
                            continue
                        break
                self.expect_punct(")")
                return A.Call(name=t.text, args=args, line=t.line, col=t.col)
            return A.Ident(name=t.text, line=t.line, col=t.col)
        if t.kind == "PUNCT" and t.text == "(":
            self.next()
            expr = self.parse_expr()
            self.expect_punct(")")
            return expr
        raise CompileError(f"expected an expression, found {t.text!r}", t.line, t.col)

    def _parse_if(self):
        kw = self.expect_ident("if")
        cond = self.parse_expr()
        then = self.parse_block()
        otherwise = None
        if self.at_ident("else"):
            self.next()
            if self.at_ident("if"):
                otherwise = self._parse_if()
            else:
                otherwise = self.parse_block()
        return A.If(cond=cond, then=then, otherwise=otherwise,
                    line=kw.line, col=kw.col)

    def _parse_match(self):
        kw = self.expect_ident("match")
        scrut = self.parse_expr()
        self.expect_punct("{")
        arms = []
        while not self.at_punct("}"):
            pat = self._parse_pattern()
            self.expect_punct("=>")
            expr = self.parse_expr()
            if self.at_punct(","):
                self.next()
            elif not self.at_punct("}"):
                t = self.peek()
                raise CompileError("expected ',' or '}' after match arm",
                                   t.line, t.col)
            arms.append((pat, expr))
            if self.peek().kind == "EOF":
                t = self.peek()
                raise CompileError("unterminated match", t.line, t.col)
        self.expect_punct("}")
        if not arms:
            raise CompileError("match must have at least one arm", kw.line, kw.col)
        return A.Match(scrut=scrut, arms=arms, line=kw.line, col=kw.col)

    def _parse_pattern(self):
        t = self.peek()
        if t.kind == "INT":
            self.next()
            return A.Pattern(kind="lit", value=int(t.text), line=t.line, col=t.col)
        if t.kind == "STRING":
            self.next()
            return A.Pattern(kind="lit", value=t.value, line=t.line, col=t.col)
        if t.kind == "IDENT":
            self.next()
            if t.text == "_":
                return A.Pattern(kind="wildcard", line=t.line, col=t.col)
            if t.text == "true":
                return A.Pattern(kind="lit", value=True, line=t.line, col=t.col)
            if t.text == "false":
                return A.Pattern(kind="lit", value=False, line=t.line, col=t.col)
            if t.text in KEYWORDS:
                raise CompileError(f"invalid match pattern {t.text!r}", t.line, t.col)
            return A.Pattern(kind="binding", name=t.text, line=t.line, col=t.col)
        raise CompileError(f"invalid match pattern {t.text!r}", t.line, t.col)


def parse_source(source: str) -> A.Module:
    return Parser(tokenize(source)).parse_module()
