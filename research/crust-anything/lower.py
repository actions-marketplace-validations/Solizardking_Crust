"""CA-06 lower v2: token-based automatic lowering of pure scalar Rust bodies
from the pinned rust-lang/regex inventory into Crust source.

Scope (documented in receipt): top-level, non-generic, no-flag fns whose
parameters and return type are plain scalars (u8/u32/u64/usize -> u64,
bool -> bool, char -> u64 codepoint), bodies using only: integer/char/bool
literals, arithmetic (+, -, *, /, %), comparisons, ! && ||, if/else,
match (literal arms, `|` alternatives, `a..=b` ranges, trailing `_`),
`let` with optional annotation, calls to lowered fns, `return`, block tails.
No strings, no loops, no closures, no methods/fields, no generics, no unsafe.

Every lowered function is type-checked by Crust's own compiler and run by
compiler.interp; blocked functions carry an explicit reason and stay in the
denominator.
"""

import hashlib
import json
import re
import sys
from pathlib import Path


class Blocked(Exception):
    pass


# ------------------------------------------------------------------ lexer
def tokenize(src: str):
    toks = []
    i, n = 0, len(src)
    while i < n:
        c = src[i]
        if c in " \t\r\n":
            i += 1
            continue
        if c == "/" and i + 1 < n and src[i + 1] == "/":
            j = src.find("\n", i)
            i = n if j < 0 else j
            continue
        if c == "/" and i + 1 < n and src[i + 1] == "*":
            j = src.find("*/", i + 2)
            i = n if j < 0 else j + 2
            continue
        if c == '"':
            j = i + 1
            while j < n:
                if src[j] == "\\":
                    j += 2
                    continue
                if src[j] == '"':
                    j += 1
                    break
                j += 1
            toks.append(("str", src[i:j], i))
            i = j
            continue
        if c == "'":
            m = re.match(r"'(?:\\.|[^'\\])'", src[i:i + 8])
            if m:
                toks.append(("char", src[i:i + m.end()], i))
                i += m.end()
                continue
            # lifetime -> not supported in scalar subset
            toks.append(("punct", "'", i))
            i += 1
            continue
        if c == "b" and i + 1 < n and src[i + 1] == "'":
            m = re.match(r"b'(?:\\.|[^'\\])'", src[i:i + 9])
            if m:
                toks.append(("bchar", src[i:i + m.end()], i))
                i += m.end()
                continue
        if c in "b" and i + 1 < n and src[i + 1] == '"':
            j = i + 2
            while j < n:
                if src[j] == "\\":
                    j += 2
                    continue
                if src[j] == '"':
                    j += 1
                    break
                j += 1
            toks.append(("bstr", src[i:j], i))
            i = j
            continue
        if c.isdigit():
            j = i
            while j < n and (src[j].isalnum() or src[j] == "_"):
                j += 1
            toks.append(("int", src[i:j], i))
            i = j
            continue
        if c.isalpha() or c == "_":
            j = i
            while j < n and (src[j].isalnum() or src[j] == "_"):
                j += 1
            toks.append(("ident", src[i:j], i))
            i = j
            continue
        two = src[i:i + 2]
        if two in ("->", "=>", "==", "!=", "<=", ">=", "&&", "||", ".."):
            toks.append(("punct", two, i))
            i += 2
            continue
        toks.append(("punct", c, i))
        i += 1
    toks.append(("eof", "", n))
    return toks


def char_value(lit: str) -> int:
    """Return codepoint (or byte for b'x') of a Rust char/byte literal."""
    if lit.startswith("b'"):
        body = lit[2:-1]
    else:
        body = lit[1:-1]
    if body.startswith("\\"):
        m = body[1:]
        if m.startswith("x"):
            return int(m[1:], 16)
        if m.startswith("u{"):
            return int(m[2:-1], 16)
        simple = {"n": 10, "t": 9, "r": 13, "0": 0, "\\": 92, "'": 39, '"': 34}
        if m in simple:
            return simple[m]
        raise Blocked("unsupported escape " + lit)
    return ord(body)


def int_value(txt: str) -> int:
    t = txt.replace("_", "")
    low = t.lower()
    if low.startswith("0x"):
        return int(t[2:], 16)
    if low.startswith("0b"):
        return int(t[2:], 2)
    if low.startswith("0o"):
        return int(t[2:], 8)
    return int(t)


# ------------------------------------------------------------------ parser
class P:
    def __init__(self, toks):
        self.t = toks
        self.i = 0

    def peek(self, k=0):
        j = self.i + k
        return self.t[j] if j < len(self.t) else ("eof", "", -1)

    def next(self):
        tok = self.peek()
        if tok[1] == "" and tok[0] == "eof":
            raise Blocked("unexpected end of input")
        self.i += 1
        return tok

    def at(self, text):
        t = self.peek()
        return t[1] == text

    def expect(self, text):
        t = self.next()
        if t[1] != text:
            raise Blocked(f"expected {text!r}, found {t[1]!r}")
        return t


class Lower:
    PREC = [("||",), ("&&",), ("==", "!=", "<", "<=", ">", ">="), ("+", "-"), ("*", "/", "%")]

    def __init__(self, fn_names):
        self.fn_names = fn_names

    # ---- signature --------------------------------------------------
    def parse_sig(self, sig: str):
        m = re.match(
            r"^(?:pub(?:\([^)]*\))?\s+)?fn\s+([A-Za-z_][A-Za-z0-9_]*)\s*\((.*)\)\s*->\s*([A-Za-z0-9_:<> ]+?)\s*$",
            " ".join(sig.split()))
        if not m:
            raise Blocked("signature not in scalar subset")
        name = m.group(1)
        ret = self.scalar_type(m.group(3))
        if ret is None:
            raise Blocked("unsupported return type " + m.group(3))
        params = []
        raw = m.group(2).strip()
        if raw:
            for prm in split_top(raw, ","):
                pm = re.match(r"^\s*(?:mut\s+)?([A-Za-z_][A-Za-z0-9_]*)\s*:\s*(.+?)\s*$", prm)
                if not pm:
                    raise Blocked("unsupported parameter " + prm.strip())
                pt = self.scalar_type(pm.group(2))
                if pt is None:
                    raise Blocked("unsupported parameter type " + pm.group(2).strip())
                params.append((pm.group(1), pt))
        return name, params, ret

    def scalar_type(self, t: str):
        t = t.strip()
        if t in ("u8", "u32", "u64", "usize"):
            return "u64"
        if t == "bool":
            return "bool"
        if t == "char":
            return "u64"
        return None

    def lower(self, e):
        name, params, ret = self.parse_sig(e["sig"])
        body_txt = self._guard_rewrite(e["body"])
        if body_txt is not None:
            e = dict(e)
            e["body"] = body_txt
        if e["body"].strip() == "":
            raise Blocked("empty body")
        toks = tokenize(e["body"])
        p = P(toks)
        if not p.at("{"):
            raise Blocked("body does not start with a block")
        stmts, tail = self.block_body(p)
        if tail is None:
            # a block may end in a statement whose if-branches all return
            if not any(s[0] == "return" for s in stmts):
                raise Blocked("no tail expression and no divergent return statement")
        if p.peek()[0] != "eof":
            raise Blocked("trailing tokens after body: " + p.peek()[1])
        reserved = {"fn", "let", "return", "if", "else", "match", "true", "false",
                    "U64_MAX", "trap", "assert", "muldiv", "ceildiv"}
        for nm, _ in params:
            if nm in reserved:
                raise Blocked("parameter name is a Crust reserved word: " + nm)
        if name in reserved:
            raise Blocked("function name is a Crust reserved word: " + name)
        lines = self.render_stmts(stmts)
        if tail is not None:
            lines.append(f"return {tail};")
        body_txt = "\n    ".join(lines)
        ptxt = ", ".join(f"{nm}: {ty}" for nm, ty in params)
        return f"fn {name}({ptxt}) -> {ret} {{\n    {body_txt}\n}}\n"

    # ---- block ------------------------------------------------------
    def block(self):
        raise NotImplementedError

    def block_body(self, p: P):
        p.expect("{")
        stmts = []
        tail = None
        while True:
            if p.at("}"):
                p.next()
                break
            if p.at(";"):
                p.next()
                continue
            tok = p.peek()
            if tok[0] == "ident" and tok[1] == "let":
                p.next()
                m = p.next()
                if m[0] != "ident":
                    raise Blocked("unsupported let pattern")
                ty = None
                if p.at(":"):
                    p.next()
                    tt = p.next()
                    ty = self.scalar_type(tt[1])
                    if ty is None:
                        raise Blocked("unsupported let type " + tt[1])
                if not p.at("="):
                    raise Blocked("let without initializer unsupported")
                p.next()
                expr, p = self.expr(p)
                p.expect(";")
                stmts.append(("let", m[1], ty, expr))
                continue
            if tok[0] == "ident" and tok[1] == "return":
                p.next()
                if p.at(";"):
                    raise Blocked("bare return unsupported")
                expr, p = self.expr(p)
                p.expect(";")
                stmts.append(("return", None, None, expr))
                continue
            # Crust's function layer has no bare `if` statements: a bare if fails
            # to parse ("expected '}', found 'if'"). Only `if ... else ...` is an
            # expression, so Rust `if cond { return x; }` must not be emitted.

            expr, p = self.expr(p)
            if p.at(";"):
                p.next()
                stmts.append(("expr", None, None, expr))
                continue
            if p.at("}"):
                p.next()
                tail = expr
                break
            raise Blocked("unexpected token after expression: " + p.peek()[1])
        return stmts, tail


    def _if_is_statement(self, p):
        """Look ahead past the condition block: an `if` is a statement when its
        block ends with `}` and the next token is not `else`."""
        # scan to the `{` of the then-block at depth 0
        i = p.i
        depth = 0
        while i < len(p.t):
            t = p.t[i]
            if t[0] == "punct":
                if t[1] in "([":
                    depth += 1
                elif t[1] in ")]":
                    depth -= 1
                elif t[1] == "{" and depth == 0:
                    break
            i += 1
        if i >= len(p.t):
            return False
        # walk to matching close brace (ignoring nested braces; strings already tokenized)
        d = 0
        j = i
        while j < len(p.t):
            if p.t[j][0] == "punct" and p.t[j][1] == "{":
                d += 1
            elif p.t[j][0] == "punct" and p.t[j][1] == "}":
                d -= 1
                if d == 0:
                    break
            j += 1
        j += 1
        if j >= len(p.t):
            return False
        return not (p.t[j][0] == "ident" and p.t[j][1] == "else")

    def if_stmt(self, p):
        p.expect("if")
        cond, p = self.expr(p)
        stmts, tail = self.block_body(p)
        if tail is not None:
            raise Blocked("statement if with non-diverging tail")
        if not any(s[0] == "return" for s in stmts):
            raise Blocked("statement if whose block does not return")
        inner = self.render_stmts(stmts)
        return f"if {cond} {{ {' '.join(inner)} }}", p


    def rewrite_return_if(self, p):
        """Rewrite a Rust if-statement whose branches all return into one
        Crust return-if expression. Fails with Blocked otherwise."""
        p.expect("if")
        cond, p = self.expr(p)
        then_stmts, then_tail = self.block_body(p)
        if then_tail is not None:
            raise Blocked("branch does not return")
        then_vals = self.return_values(then_stmts)
        if not p.at("else"):
            raise Blocked("no else branch")
        p.next()
        if p.at("if"):
            else_val, _ = self.rewrite_return_if(p)
            else_txt = else_val
        else:
            else_stmts, else_tail = self.block_body(p)
            if else_tail is not None:
                raise Blocked("else branch does not return")
            else_vals = self.return_values(else_stmts)
            if len(else_vals) != 1:
                raise Blocked("else branch has several returns")
            else_txt = else_vals[0]
        if len(then_vals) != 1:
            raise Blocked("then branch has several returns")
        return f"if {cond} {{ {then_vals[0]} }} else {{ {else_txt} }}", p

    def return_values(self, stmts):
        if len(stmts) != 1 or stmts[0][0] != "return":
            raise Blocked("branch is not a single return")
        return [stmts[0][3]]


    def _guard_rewrite(self, body):
        """Rewrite `{ if c1 { return v1; } if c2 { return v2; } ... tail }`
        into `{ if c1 { v1 } else { if c2 { v2 } else { tail } } }` — a single
        Crust tail if-expression. Returns None when the shape does not match."""
        toks = tokenize(body)
        p = P(toks)
        try:
            p.expect("{")
            guards = []
            while True:
                if not (p.peek()[0] == "ident" and p.peek()[1] == "if"):
                    break
                save = p.i
                p.next()
                try:
                    cond, p = self.block_cond(p)
                except Blocked:
                    p.i = save
                    break
                if not p.at("{"):
                    p.i = save
                    break
                stmts, tail = self.block_body(p)
                if tail is not None:
                    p.i = save
                    break
                if len(stmts) != 1 or stmts[0][0] != "return":
                    raise Blocked("guard if body is not a single return")
                if p.at("else"):
                    p.i = save
                    break
                guards.append((cond, stmts[0][3]))
            if not guards:
                return None
            tail_expr, p = self.expr(p)
            p.expect("}")
            if p.peek()[0] != "eof":
                raise Blocked("trailing tokens after guard body")
            out = tail_expr
            for cond, val in reversed(guards):
                out = f"if {cond} {{ {val} }} else {{ {out} }}"
            return "{ return " + out + "; }"
        except Blocked:
            return None

    def block_cond(self, p):
        """Parse an if-condition up to its opening brace."""
        # reuse the expression parser, which stops at '{'
        return self.expr(p)

    def render_stmts(self, stmts):
        out = []
        for s in stmts:
            if s[0] == "let":
                ty = f": {s[2]}" if s[2] else ""
                out.append(f"let {s[1]}{ty} = {s[3]};")
            elif s[0] == "return":
                out.append(f"return {s[3]};")
            elif s[0] == "ifstmt":
                out.append(s[3])
            else:
                out.append(f"{s[3]};")
        return out

    # ---- expressions -------------------------------------------------
    def expr(self, p):
        return self.binary(p, 0)

    def binary(self, p, level):
        if level == len(self.PREC):
            return self.unary(p)
        left, p = self.binary(p, level + 1)
        ops = self.PREC[level]
        while True:
            t = p.peek()
            if t[0] == "punct" and t[1] in ops:
                op = p.next()[1]
                right, p = self.binary(p, level + 1)
                left = f"({left} {op} {right})"
                continue
            if t[0] == "punct" and t[1] in ("&", "^", "|"):
                raise Blocked("bitwise operator " + t[1] + " has no Crust counterpart")
            break
        return left, p


    def matches_macro(self, p):
        p.expect("matches")
        p.expect("!")
        p.expect("(")
        scrut, p = self.expr(p)
        p.expect(",")
        pats = []
        while True:
            pats.append(self.pattern(p))
            if p.at("|"):
                p.next()
                continue
            break
        p.expect(")")
        conds = []
        for pat in pats:
            if pat[0] == "lit":
                conds.append(f"{scrut} == {pat[1]}")
            elif pat[0] == "range":
                conds.append(f"({scrut} >= {pat[1]} && {scrut} <= {pat[2]})")
            else:
                raise Blocked("unsupported matches! pattern")
        if not conds:
            raise Blocked("empty matches! pattern")
        return "(" + " || ".join(conds) + ")", p

    def unary(self, p):
        t = p.peek()
        if t[0] == "punct" and t[1] == "!":
            p.next()
            inner, p = self.unary(p)
            return f"!({inner})", p
        if t[0] == "punct" and t[1] == "-":
            raise Blocked("unary minus unsupported")
        return self.postfix(p)

    def postfix(self, p):
        val, p = self.primary(p)
        while True:
            t = p.peek()
            if t[0] == "punct" and t[1] == ".":
                mname = p.peek(1)
                if mname[0] == "ident" and mname[1] == "is_ascii":
                    p.next()
                    p.next()
                    if not p.at("("):
                        raise Blocked("is_ascii reference unsupported")
                    p.next()
                    if not p.at(")"):
                        raise Blocked("is_ascii takes no arguments")
                    p.next()
                    val = f"({val} <= 127)"
                    continue
                raise Blocked("method/field access unsupported")
            break
        return val, p

    def primary(self, p):
        t = p.peek()
        if t[0] == "int":
            p.next()
            return str(int_value(t[1])), p
        if t[0] == "char":
            p.next()
            return str(char_value(t[1])), p
        if t[0] == "bchar":
            p.next()
            return str(char_value(t[1])), p
        if t[0] == "str" or t[0] == "bstr":
            raise Blocked("string literal unsupported in function layer")
        if t[0] == "ident" and t[1] == "size_of" and p.peek(1)[1] == "!":
            p.next(); p.next(); p.expect("(")
            p.expect("<")
            ty = p.next()
            p.expect(">")
            p.expect(")")
            sizes = {"u8": 1, "u16": 2, "u32": 4, "u64": 8, "u128": 16, "usize": 8}
            if ty[1] not in sizes:
                raise Blocked("size_of type unsupported: " + ty[1])
            return str(sizes[ty[1]]), p
        if t[0] == "ident":
            name = t[1]
            if name == "matches":
                return self.matches_macro(p)
            if name == "true":
                p.next()
                return "true", p
            if name == "false":
                p.next()
                return "false", p
            if name == "if":
                return self.if_expr(p)
            if name == "match":
                return self.match_expr(p)
            if name in ("loop", "while", "for", "unsafe"):
                raise Blocked("control flow " + name + " unsupported")
            p.next()
            if p.peek()[1] == "(":
                p.next()
                args = []
                if not p.at(")"):
                    while True:
                        a, p = self.expr(p)
                        args.append(a)
                        if p.at(","):
                            p.next()
                            continue
                        break
                p.expect(")")
                if name not in self.fn_names and name not in ("min", "max"):
                    raise Blocked("call to non-lowered function " + name)
                if name in ("min", "max"):
                    if len(args) != 2:
                        raise Blocked("min/max arity unsupported")
                    return f"if {args[0]} <= {args[1]} {{ {args[0]} }} else {{ {args[1]} }}", p
                return f"{name}({', '.join(args)})", p
            return name, p
        if t[0] == "punct" and t[1] == "(":
            p.next()
            inner, p = self.expr(p)
            p.expect(")")
            return f"({inner})", p
        raise Blocked("unsupported token " + repr(t[1]))

    def if_expr(self, p):
        p.expect("if")
        if p.at("let"):
            raise Blocked("if-let unsupported")
        cond, p = self.expr(p)
        then_stmts, then_tail = self.block_body(p)
        else_txt = None
        if p.at("else"):
            p.next()
            if p.at("if"):
                else_txt, p = self.if_expr(p)
            else:
                es, et = self.block_body(p)
                else_txt = self.block_text(es, et)
        else:
            raise Blocked("if without else unsupported")
        then_txt = self.block_text(then_stmts, then_tail)
        return f"if {cond} {{ {then_txt} }} else {{ {else_txt} }}", p

    def block_text(self, stmts, tail):
        parts = []
        if not tail:
            raise Blocked("branch block without a value")
        for s in stmts:
            if s[0] == "let":
                ty = f": {s[2]}" if s[2] else ""
                parts.append(f"let {s[1]}{ty} = {s[3]};")
            elif s[0] == "return":
                parts.append(f"return {s[3]};")
            elif s[0] == "ifstmt":
                parts.append(s[3])
            else:
                parts.append(f"{s[3]};")
        parts.append(tail)
        return " ".join(parts)

    def match_expr(self, p):
        p.expect("match")
        scrut, p = self.expr(p)
        # reject scrutinee with side effects? our exprs are pure
        p.expect("{")
        arms = []
        while True:
            if p.at("}"):
                p.next()
                break
            pats = []
            while True:
                pats.append(self.pattern(p))
                if p.at("|"):
                    p.next()
                    continue
                break
            p.expect("=>")
            if p.at("{"):
                bstmts, btail = self.block_body(p)
                body = self.block_text(bstmts, btail)
            else:
                body, p = self.expr(p)
            arms.append((pats, body))
            if p.at(","):
                p.next()
                continue
        if not arms:
            raise Blocked("empty match")
        if arms[-1][0] != [("wild",)]:
            raise Blocked("match without trailing wildcard")
        out = arms[-1][1]
        for pats, body in reversed(arms[:-1]):
            conds = []
            for pat in pats:
                if pat[0] == "lit":
                    v = pat[1]
                    conds.append(f"{scrut} == {v}")
                elif pat[0] == "range":
                    conds.append(f"({scrut} >= {pat[1]} && {scrut} <= {pat[2]})")
                else:
                    raise Blocked("unexpected pattern in non-final arm")
            cond = " || ".join(conds) if conds else "false"
            out = f"if {cond} {{ {body} }} else {{ {out} }}"
        return out, p

    def pattern(self, p):
        t = p.next()
        if t[0] == "int":
            v = int_value(t[1])
            if p.at(".."):
                p.next()
                p.expect("=")
                hi = p.next()
                if hi[0] != "int":
                    raise Blocked("unsupported range end")
                return ("range", v, int_value(hi[1]))
            return ("lit", v)
        if t[0] in ("char", "bchar"):
            v = char_value(t[1])
            if p.at(".."):
                p.next()
                p.expect("=")
                hi = p.next()
                if hi[0] not in ("char", "bchar"):
                    raise Blocked("unsupported range end")
                return ("range", v, char_value(hi[1]))
            return ("lit", v)
        if t[0] == "ident" and t[1] == "_":
            return ("wild",)
        if t[0] == "ident" and t[1] in ("true", "false"):
            return ("lit", t[1])
        raise Blocked("unsupported match pattern " + repr(t[1]))


def split_top(s: str, sep: str):
    out, depth, cur = [], 0, ""
    for ch in s:
        if ch in "(<[":
            depth += 1
        elif ch in ")>]":
            depth -= 1
        if ch == sep and depth == 0:
            out.append(cur)
            cur = ""
        else:
            cur += ch
    if cur.strip():
        out.append(cur)
    return out


def main():
    inv = json.loads(Path(sys.argv[1]).read_text())
    outdir = Path(sys.argv[2])
    outdir.mkdir(parents=True, exist_ok=True)
    cands = [e for e in inv["entries"] if e["kind"] == "top-level" and not e["flags"]]
    names = {e["name"] for e in cands}
    L = Lower(names)
    results = []
    written = set()
    for e in cands:
        rec = {"file": e["file"], "line": e["line"], "name": e["name"],
               "body_sha256": e["body_sha256"]}
        try:
            src = L.lower(e)
            rec["status"] = "generated"
            rec["crust"] = src
            rec["crust_sha256"] = hashlib.sha256(src.encode()).hexdigest()
            # disambiguate duplicate names by crate prefix (e.g. regex-lite is_hex)
            stem = e["name"]
            if stem in written:
                stem = e["file"].split("/")[0].replace("-", "_") + "_" + stem
            written.add(e["name"])
            rec["crust_file"] = stem + ".crust"
            (outdir / (stem + ".crust")).write_text(src)
        except Blocked as b:
            rec["status"] = "blocked"
            rec["reason"] = str(b)
        except Exception as ex:  # noqa: BLE001
            rec["status"] = "blocked"
            rec["reason"] = f"internal: {type(ex).__name__}: {ex}"
        results.append(rec)
    Path(outdir / "lowered.json").write_text(json.dumps(results, ensure_ascii=False, indent=1))
    print(json.dumps({
        "candidates": len(cands),
        "generated": sum(1 for r in results if r["status"] == "generated"),
        "blocked": sum(1 for r in results if r["status"] == "blocked"),
    }, indent=2))


if __name__ == "__main__":
    main()
