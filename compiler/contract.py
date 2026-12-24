"""Contract layer: stateful Crust source for multi-target code generation.

Additive only: the existing `policy`, `fn` and `spec` grammars are
untouched; a contract file starts with the `contract` keyword and is handled entirely here.

    contract Escrow {
      error ERR_A, ERR_B;
      record Order { exists: bool, status: u64, buyer: id }
      state now: u64;
      map balances: id -> u64;
      map orders: id -> Order;
      init(op: id) { operator = op; }
      action deposit(order_id: id, amount: u64) {
        require orders[order_id].exists == false else ERR_A;
        let fee: u64 = amount / 100;
        balances[caller] = balances[caller] - amount;
        orders[order_id] = Order { exists: true, status: 1, buyer: caller };
      }
    }

Semantics (identical on every target, see contract_interp.py for the
reference): actions are atomic; statements run in order; a failed
`require` rejects with its named error; u64 arithmetic is checked and any
overflow, underflow or division by zero rejects with ERR_ARITHMETIC; a map
entry that was never written reads as the zero value (0, false, ZERO_ID).
`caller` is the transaction signer. `&&` and `||` short-circuit.

Restriction for account-based targets (Anchor): within one action a map is
accessed through at most one key expression, and that key expression may
not read anything the action assigns. The checker enforces this for every
target so all targets accept the same programs.
"""
import json
import re

from .errors import CompileError

SCHEMA = "crust/contract-ir/v1"
SCALARS = ("u64", "bool", "id")
KEY_TYPES = ("u64", "id")
ARITH_ERROR = "ERR_ARITHMETIC"
U64_MAX = 2 ** 64 - 1

_KEYWORDS = {"contract", "error", "record", "state", "map", "init", "action",
             "require", "else", "let", "true", "false", "caller", "ZERO_ID",
             "u64", "bool", "id"}
# Names that would break a generated target (Rust, Solidity, Lean).
_LEAN_RESERVED = {
    "open", "theorem", "lemma", "def", "let", "fun", "have", "show", "from", "at", "by", "then",
    "namespace", "section", "end", "variable", "structure", "inductive", "class", "instance",
    "with", "deriving", "axiom", "example", "abbrev", "opaque", "protected", "noncomputable",
    "mutual", "import", "export", "universe", "set_option", "syntax", "attribute", "local",
    "scoped", "calc", "nomatch", "termination_by", "decreasing_by", "Type", "Prop", "Sort",
    "sorry", "admit", "notation", "infix", "prefix", "postfix", "omit", "include", "suffices",
    "obtain", "forall", "Exists", "Except", "State",
}
_TARGET_RESERVED = {
    "as", "break", "const", "continue", "crate", "dyn", "else", "enum", "extern", "fn", "for",
    "if", "impl", "in", "loop", "match", "mod", "move", "mut", "pub", "ref", "return", "self",
    "Self", "static", "struct", "super", "trait", "type", "unsafe", "use", "where", "while",
    "async", "await", "abstract", "become", "box", "do", "final", "macro", "override", "priv",
    "typeof", "unsized", "virtual", "yield", "try", "address", "contract", "mapping", "memory",
    "storage", "calldata", "payable", "public", "private", "internal", "external", "view",
    "pure", "returns", "emit", "event", "modifier", "constructor", "function", "uint", "int",
    "bytes", "string", "this", "msg", "block", "tx", "new", "delete", "assembly",
    "seconds", "minutes", "hours", "days", "weeks", "years", "wei", "gwei", "ether", "after",
    "alias", "apply", "auto", "byte", "case", "copyof", "define", "implements", "inline",
    "mutable", "null", "of", "partial", "promise", "reference", "relocatable", "sealed", "sizeof",
    "supports", "switch", "typedef", "unchecked", "var", "fixed", "ufixed", "receive",
    "fallback", "immutable", "constant", "indexed", "anonymous", "interface", "library",
    "using", "is", "revert", "assert", "selfdestruct", "gasleft", "keccak256", "sha256",
    "ecrecover", "abi", "super", "true", "false", "type", "Pubkey", "Ok", "Err", "Result",
    "Option", "Some", "None", "String", "Vec", "Box", "u8", "u16", "u32", "u128", "i64",
    "ctx", "accounts", "state", "system_program", "a", "value", "caller", "default", "fun", "theorem", "def", "structure",
}

_TOKEN = re.compile(
    r"(?P<ws>\s+)|(?P<comment>//[^\n]*)|(?P<num>\d+)|(?P<ident>[A-Za-z_][A-Za-z0-9_]*)"
    r"|(?P<op>->|==|!=|<=|>=|&&|\|\||[{}()\[\];:,.+\-*/%<>=!])")


class Tok:
    __slots__ = ("kind", "text", "line", "col")

    def __init__(self, kind, text, line, col):
        self.kind, self.text, self.line, self.col = kind, text, line, col


def tokenize(source):
    toks, pos, line, col = [], 0, 1, 1
    while pos < len(source):
        m = _TOKEN.match(source, pos)
        if not m:
            raise CompileError(f"unexpected character {source[pos]!r}", line, col)
        text = m.group(0)
        if m.lastgroup not in ("ws", "comment"):
            toks.append(Tok(m.lastgroup, text, line, col))
        for ch in text:
            line, col = (line + 1, 1) if ch == "\n" else (line, col + 1)
        pos = m.end()
    toks.append(Tok("eof", "", line, col))
    return toks


def is_contract_source(source):
    try:
        toks = tokenize(source)
    except CompileError:
        return False
    return toks[0].kind == "ident" and toks[0].text == "contract"


# --------------------------------------------------------------------------- parser

class _Parser:
    def __init__(self, source):
        self.toks = tokenize(source)
        self.i = 0

    def peek(self, k=0):
        return self.toks[self.i + k]

    def next(self):
        tok = self.toks[self.i]
        self.i += 1
        return tok

    def err(self, msg, tok=None):
        tok = tok or self.peek()
        raise CompileError(msg, tok.line, tok.col)

    def at(self, text):
        return self.peek().text == text and self.peek().kind in ("op", "ident")

    def expect(self, text):
        tok = self.next()
        if tok.text != text or tok.kind not in ("op", "ident"):
            self.err(f"expected {text!r}, found {tok.text or 'end of input'!r}", tok)
        return tok

    def name(self, what="name"):
        tok = self.next()
        if tok.kind != "ident":
            self.err(f"expected {what}, found {tok.text or 'end of input'!r}", tok)
        if tok.text in _KEYWORDS:
            self.err(f"{what} {tok.text!r} is a reserved word", tok)
        if tok.text.startswith(("hint_", "_", "v_")):
            self.err(f"{what} {tok.text!r}: the prefixes hint_, v_ and _ are reserved for "
                     "generated code", tok)
        if tok.text in _TARGET_RESERVED or tok.text in _LEAN_RESERVED:
            self.err(f"{what} {tok.text!r} is reserved by a code generation target", tok)
        return tok

    def type_(self):
        tok = self.next()
        if tok.kind != "ident":
            self.err("expected a type", tok)
        return tok.text

    def pos(self, tok):
        return {"line": tok.line, "col": tok.col}

    def parse(self):
        self.expect("contract")
        name = self.name("contract name")
        self.expect("{")
        c = {"schema": SCHEMA, "name": name.text, "errors": [], "records": [], "state": [],
             "maps": [], "init": None, "actions": []}
        while not self.at("}"):
            tok = self.peek()
            if tok.text == "error":
                self.next()
                while True:
                    c["errors"].append({"name": self.name("error name").text, **self.pos(tok)})
                    if not self.at(","):
                        break
                    self.next()
                self.expect(";")
            elif tok.text == "record":
                self.next()
                rname = self.name("record name")
                self.expect("{")
                fields = []
                while not self.at("}"):
                    fname = self.name("field name")
                    self.expect(":")
                    fields.append({"name": fname.text, "type": self.type_(), **self.pos(fname)})
                    if not self.at(","):
                        break
                    self.next()
                self.expect("}")
                c["records"].append({"name": rname.text, "fields": fields, **self.pos(rname)})
            elif tok.text == "state":
                self.next()
                sname = self.name("state name")
                self.expect(":")
                c["state"].append({"name": sname.text, "type": self.type_(), **self.pos(sname)})
                self.expect(";")
            elif tok.text == "map":
                self.next()
                mname = self.name("map name")
                self.expect(":")
                key = self.type_()
                self.expect("->")
                c["maps"].append({"name": mname.text, "key": key, "value": self.type_(),
                                  **self.pos(mname)})
                self.expect(";")
            elif tok.text == "init":
                self.next()
                if c["init"] is not None:
                    self.err("duplicate init", tok)
                c["init"] = {"name": "init", "params": self.params(), "body": self.block(),
                             **self.pos(tok)}
            elif tok.text == "action":
                self.next()
                aname = self.name("action name")
                c["actions"].append({"name": aname.text, "params": self.params(),
                                     "body": self.block(), **self.pos(aname)})
            else:
                self.err(f"expected a contract item, found {tok.text or 'end of input'!r}")
        self.expect("}")
        if self.peek().kind != "eof":
            self.err("unexpected input after contract")
        return c

    def params(self):
        self.expect("(")
        params = []
        while not self.at(")"):
            pname = self.name("parameter name")
            self.expect(":")
            params.append({"name": pname.text, "type": self.type_(), **self.pos(pname)})
            if not self.at(","):
                break
            self.next()
        self.expect(")")
        return params

    def block(self):
        self.expect("{")
        stmts = []
        while not self.at("}"):
            tok = self.peek()
            if tok.text == "require":
                self.next()
                cond = self.expr()
                self.expect("else")
                err = self.next()
                if err.kind != "ident":
                    self.err("expected an error name", err)
                stmts.append({"k": "require", "cond": cond, "err": err.text, **self.pos(tok)})
            elif tok.text == "let":
                self.next()
                lname = self.name("local name")
                self.expect(":")
                ltype = self.type_()
                self.expect("=")
                stmts.append({"k": "let", "name": lname.text, "type": ltype, "expr": self.expr(),
                              **self.pos(tok)})
            else:
                target = self.lvalue()
                self.expect("=")
                stmts.append({"k": "assign", "target": target, "expr": self.expr(), **self.pos(tok)})
            self.expect(";")
        self.expect("}")
        return stmts

    def lvalue(self):
        tok = self.name("assignment target")
        node = {"k": "name", "name": tok.text, **self.pos(tok)}
        if self.at("["):
            self.next()
            key = self.expr()
            self.expect("]")
            node = {"k": "index", "map": tok.text, "key": key, **self.pos(tok)}
            if self.at("."):
                self.next()
                f = self.name("field name")
                node = {"k": "field", "base": node, "name": f.text, **self.pos(f)}
        return node

    # precedence: || < && < comparison < + - < * / % < unary < postfix
    def expr(self):
        left = self.and_()
        while self.at("||"):
            tok = self.next()
            left = {"k": "or", "l": left, "r": self.and_(), **self.pos(tok)}
        return left

    def and_(self):
        left = self.cmp()
        while self.at("&&"):
            tok = self.next()
            left = {"k": "and", "l": left, "r": self.cmp(), **self.pos(tok)}
        return left

    def cmp(self):
        left = self.add()
        if self.peek().text in ("==", "!=", "<", "<=", ">", ">=") and self.peek().kind == "op":
            tok = self.next()
            left = {"k": "cmp", "op": tok.text, "l": left, "r": self.add(), **self.pos(tok)}
            if self.peek().text in ("==", "!=", "<", "<=", ">", ">=") and self.peek().kind == "op":
                self.err("chained comparisons need parentheses")
        return left

    def add(self):
        left = self.mul()
        while self.peek().kind == "op" and self.peek().text in ("+", "-"):
            tok = self.next()
            left = {"k": "bin", "op": tok.text, "l": left, "r": self.mul(), **self.pos(tok)}
        return left

    def mul(self):
        left = self.unary()
        while self.peek().kind == "op" and self.peek().text in ("*", "/", "%"):
            tok = self.next()
            left = {"k": "bin", "op": tok.text, "l": left, "r": self.unary(), **self.pos(tok)}
        return left

    def unary(self):
        if self.peek().kind == "op" and self.peek().text == "!":
            tok = self.next()
            return {"k": "not", "e": self.unary(), **self.pos(tok)}
        return self.postfix()

    def postfix(self):
        node = self.primary()
        while True:
            if self.at("["):
                if node["k"] != "name":
                    self.err("only a map name can be indexed")
                self.next()
                key = self.expr()
                self.expect("]")
                node = {"k": "index", "map": node["name"], "key": key,
                        "line": node["line"], "col": node["col"]}
            elif self.at("."):
                self.next()
                f = self.name("field name")
                node = {"k": "field", "base": node, "name": f.text, **self.pos(f)}
            else:
                return node

    def primary(self):
        tok = self.next()
        p = self.pos(tok)
        if tok.kind == "num":
            value = int(tok.text)
            if value > U64_MAX:
                self.err("integer literal exceeds u64", tok)
            return {"k": "int", "v": value, **p}
        if tok.kind == "op" and tok.text == "(":
            e = self.expr()
            self.expect(")")
            return e
        if tok.kind == "ident":
            if tok.text in ("true", "false"):
                return {"k": "bool", "v": tok.text == "true", **p}
            if tok.text == "ZERO_ID":
                return {"k": "zero_id", **p}
            if tok.text == "caller":
                return {"k": "caller", **p}
            if tok.text in _KEYWORDS:
                self.err(f"unexpected {tok.text!r}", tok)
            if self.at("{") and tok.text[:1].isupper():
                self.next()
                fields = {}
                while not self.at("}"):
                    f = self.name("field name")
                    self.expect(":")
                    if f.text in fields:
                        self.err(f"duplicate field {f.text!r}", f)
                    fields[f.text] = self.expr()
                    if not self.at(","):
                        break
                    self.next()
                self.expect("}")
                return {"k": "record", "name": tok.text, "fields": fields, **p}
            return {"k": "name", "name": tok.text, **p}
        self.err(f"expected an expression, found {tok.text or 'end of input'!r}", tok)


# --------------------------------------------------------------------------- checker

def _fail(msg, node):
    raise CompileError(msg, node.get("line"), node.get("col"))


class _Checker:
    def __init__(self, c):
        self.c = c
        self.errors = {}
        for e in c["errors"]:
            if e["name"] in self.errors or e["name"] == ARITH_ERROR:
                _fail(f"duplicate or reserved error {e['name']!r}", e)
            self.errors[e["name"]] = e
        self.records = {}
        globals_ = set()
        for r in c["records"]:
            if r["name"] in self.records or not r["name"][:1].isupper():
                _fail(f"record names must be unique and capitalised: {r['name']!r}", r)
            seen = set()
            for f in r["fields"]:
                if f["name"] in seen:
                    _fail(f"duplicate field {f['name']!r}", f)
                seen.add(f["name"])
                if f["type"] not in SCALARS:
                    _fail(f"record fields must be u64, bool or id, not {f['type']!r}", f)
            if not r["fields"]:
                _fail("a record needs at least one field", r)
            self.records[r["name"]] = {f["name"]: f["type"] for f in r["fields"]}
        self.state = {}
        for s in c["state"]:
            if s["type"] not in SCALARS:
                _fail(f"state must be u64, bool or id, not {s['type']!r}", s)
            self._unique(s, globals_)
            self.state[s["name"]] = s["type"]
        self.maps = {}
        for m in c["maps"]:
            if m["key"] not in KEY_TYPES:
                _fail(f"map keys must be u64 or id, not {m['key']!r}", m)
            if m["value"] not in SCALARS and m["value"] not in self.records:
                _fail(f"unknown map value type {m['value']!r}", m)
            self._unique(m, globals_)
            self.maps[m["name"]] = m
        names = set()
        for a in c["actions"]:
            if a["name"] in names or a["name"] == "init":
                _fail(f"duplicate action {a['name']!r}", a)
            names.add(a["name"])
        if not c["actions"]:
            raise CompileError("a contract needs at least one action")

    def _unique(self, item, seen):
        if item["name"] in seen:
            _fail(f"duplicate name {item['name']!r}", item)
        seen.add(item["name"])

    def run(self):
        if self.c["init"] is not None:
            self.check_body(self.c["init"], is_init=True)
        for a in self.c["actions"]:
            self.check_body(a, is_init=False)
        self.c["errors_all"] = [e["name"] for e in self.c["errors"]] + [ARITH_ERROR]
        return self.c

    def check_body(self, action, is_init):
        self.params = {}
        for p in action["params"]:
            if p["type"] not in SCALARS:
                _fail(f"parameters must be u64, bool or id, not {p['type']!r}", p)
            if p["name"] in self.params or p["name"] in self.state or p["name"] in self.maps:
                _fail(f"parameter {p['name']!r} shadows another name", p)
            self.params[p["name"]] = p["type"]
        self.locals = {}
        self.is_init = is_init
        self.access = {}        # map -> canonical key expression (json)
        self.assigned = set()   # ("state", name) / ("map", name)
        for stmt in action["body"]:
            if stmt["k"] == "require":
                if self.expr(stmt["cond"]) != "bool":
                    _fail("require needs a bool condition", stmt)
                if stmt["err"] not in self.errors:
                    _fail(f"undeclared error {stmt['err']!r}", stmt)
            elif stmt["k"] == "let":
                if stmt["name"] in self.locals or stmt["name"] in self.params \
                        or stmt["name"] in self.state or stmt["name"] in self.maps:
                    _fail(f"local {stmt['name']!r} shadows another name", stmt)
                if stmt["type"] not in SCALARS:
                    _fail("let types must be u64, bool or id", stmt)
                t = self.expr(stmt["expr"])
                if t != stmt["type"]:
                    _fail(f"let {stmt['name']}: declared {stmt['type']}, got {t}", stmt)
                self.locals[stmt["name"]] = t
            else:
                self.assign(stmt)
        action["map_keys"] = {m: json.loads(k) for m, k in sorted(self.access.items())}
        action["writes_maps"] = sorted(n for kind, n in self.assigned if kind == "map")

    def assign(self, stmt):
        target = stmt["target"]
        if target["k"] == "name":
            if target["name"] not in self.state:
                _fail(f"can only assign state, map entries or record fields; {target['name']!r} "
                      "is not state", target)
            ttype = self.state[target["name"]]
            vtype = self.expr(stmt["expr"])
            self.assigned.add(("state", target["name"]))
        else:
            if self.is_init:
                _fail("init may only assign state, not map entries", target)
            ttype = self.expr(target, lvalue=True)
            if stmt["expr"]["k"] == "record":
                vtype = self.record(stmt["expr"])
            else:
                vtype = self.expr(stmt["expr"])
            base = target if target["k"] == "index" else target["base"]
            self.assigned.add(("map", base["map"]))
        if ttype != vtype:
            _fail(f"assignment type mismatch: target {ttype}, value {vtype}", stmt)

    def record(self, e):
        if e["name"] not in self.records:
            _fail(f"unknown record {e['name']!r}", e)
        fields = self.records[e["name"]]
        if set(e["fields"]) != set(fields):
            missing = sorted(set(fields) - set(e["fields"]))
            extra = sorted(set(e["fields"]) - set(fields))
            _fail(f"record {e['name']} literal must set every field exactly "
                  f"(missing {missing}, unknown {extra})", e)
        for fname, fe in e["fields"].items():
            t = self.expr(fe)
            if t != fields[fname]:
                _fail(f"field {fname}: expected {fields[fname]}, got {t}", fe)
        e["t"] = e["name"]
        return e["name"]

    def _reads(self, e, out):
        k = e["k"]
        if k == "name" and e["name"] in self.state:
            out.add(("state", e["name"]))
        if k == "index":
            out.add(("map", e["map"]))
        for child in ("l", "r", "e", "key", "base"):
            if child in e:
                self._reads(e[child], out)
        return out

    def expr(self, e, lvalue=False, allow_record=False):
        t = self._expr(e, lvalue)
        if t in self.records and not (lvalue or allow_record):
            _fail("a record value can only be used through one of its fields", e)
        e["t"] = t
        return t

    def _expr(self, e, lvalue):
        k = e["k"]
        if k == "int":
            return "u64"
        if k == "bool":
            return "bool"
        if k == "zero_id":
            return "id"
        if k == "caller":
            if self.is_init:
                _fail("caller is not available in init", e)
            return "id"
        if k == "name":
            n = e["name"]
            for scope, kind in ((self.locals, "local"), (self.params, "param"),
                                (self.state, "state")):
                if n in scope:
                    e["scope"] = kind
                    return scope[n]
            if n in self.maps:
                _fail(f"map {n!r} must be indexed", e)
            _fail(f"unknown name {n!r}", e)
        if k == "index":
            if e["map"] not in self.maps:
                _fail(f"unknown map {e['map']!r}", e)
            m = self.maps[e["map"]]
            kt = self.expr(e["key"])
            if kt != m["key"]:
                _fail(f"map {m['name']} key must be {m['key']}, got {kt}", e)
            canon = json.dumps(_strip(e["key"]), sort_keys=True)
            prev = self.access.get(m["name"])
            if prev is not None and prev != canon:
                _fail(f"map {m['name']!r} is accessed with two different key expressions in one "
                      "action; bind the key to one parameter or local first", e)
            for read in self._reads(e["key"], set()):
                if read in self.assigned:
                    _fail(f"key of map {m['name']!r} reads {read[1]!r}, which this action "
                          "assigns earlier", e)
            self.access[m["name"]] = canon
            return m["value"]
        if k == "field":
            bt = self.expr(e["base"], lvalue=lvalue, allow_record=True)
            if e["base"]["k"] != "index" or bt not in self.records:
                _fail("field access needs a record-valued map entry", e)
            if e["name"] not in self.records[bt]:
                _fail(f"record {bt} has no field {e['name']!r}", e)
            return self.records[bt][e["name"]]
        if lvalue:
            _fail("invalid assignment target", e)
        if k == "record":
            _fail("a record literal may only be assigned to a map entry", e)
        if k == "not":
            if self.expr(e["e"]) != "bool":
                _fail("! needs a bool", e)
            return "bool"
        if k in ("and", "or"):
            if self.expr(e["l"]) != "bool" or self.expr(e["r"]) != "bool":
                _fail(f"{'&&' if k == 'and' else '||'} needs bool operands", e)
            return "bool"
        if k == "bin":
            if self.expr(e["l"]) != "u64" or self.expr(e["r"]) != "u64":
                _fail(f"{e['op']} needs u64 operands", e)
            return "u64"
        if k == "cmp":
            lt, rt = self.expr(e["l"]), self.expr(e["r"])
            if lt != rt or lt not in SCALARS:
                _fail(f"cannot compare {lt} with {rt}", e)
            if e["op"] not in ("==", "!=") and lt != "u64":
                _fail(f"{e['op']} needs u64 operands", e)
            return "bool"
        _fail(f"unsupported expression {k!r}", e)


def _strip(e):
    if isinstance(e, dict):
        return {k: _strip(v) for k, v in e.items() if k not in ("line", "col", "t", "scope")}
    if isinstance(e, list):
        return [_strip(v) for v in e]
    return e


def parse_contract(source):
    return _Parser(source).parse()


def load_contract(source):
    """Parse and check; returns the contract IR (a JSON-serialisable dict)."""
    return _Checker(parse_contract(source)).run()


def dumps(ir):
    return json.dumps(ir, indent=2, sort_keys=True, ensure_ascii=True) + "\n"


def zero_value(ir, typ):
    if typ == "u64":
        return 0
    if typ == "bool":
        return False
    if typ == "id":
        return 0
    rec = next(r for r in ir["records"] if r["name"] == typ)
    return {f["name"]: zero_value(ir, f["type"]) for f in rec["fields"]}
