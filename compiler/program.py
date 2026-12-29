"""Crust programs: write your own Solana program, with the rules it must keep.

    program tip_jar;

    account Jar {
        owner: key,
        total: u64,
        always owner == old(owner);
    }

    instruction tip(jar: mut Jar, amount: u64) {
        require amount > 0;
        jar.total = jar.total + amount;
        ensure jar.total == old(jar.total) + amount;
    }

This module parses and checks such a file. ``program_sbpf`` compiles it and
``verify.program`` proves it. See docs/write-a-program.md.
"""
import hashlib
from pathlib import Path
from dataclasses import dataclass, field, replace

from . import ast_nodes as A
from .errors import CompileError
from .lexer import KEYWORDS, tokenize
from .parser import Parser
from .typecheck import BUILTIN_FNS, U64_MAX, _FnChecker

RESERVED = KEYWORDS | {"program", "account", "instruction", "always", "require", "ensure", "once", "mark", "old", "new",
                       "mut", "signer", "key", "u64", "bool", "str", "address", "U64_MAX", "wallet", "send", "close",
                       "lamports", "available", "system_program", "tokens", "token_program"}
# How an instruction may receive an account:
#   read, mut, new   an account of this program
#   signer           a signing wallet; payer is a signer that may also send SOL ("mut signer")
#   wallet           any wallet that may receive SOL ("mut wallet")
#   tokens           an SPL token account; mut_tokens can send or receive ("mut tokens")
#   mint             an SPL mint whose supply can never grow: no mint and no freeze authority ("fixed mint")
# Added by the compiler when an instruction needs them:
#   system           Solana's system program, for a payer sending SOL
#   authority        the address that holds a program account's tokens
#   token_program    the SPL Token program, for sending tokens
#   mark             the empty account whose existence says that an ID was used
SIGNS, WRITES = ("signer", "payer", "new"), ("mut", "new", "payer", "wallet", "mut_tokens", "mark")
TOKENS = ("tokens", "mut_tokens")
# Data sizes of accounts that are not the program's own, as they are on Solana today.
# The system program holds its own name: "system_program" on devnet and "solana_system_program"
# on mainnet. An instruction that uses it is compiled and proved once for each length.
SYSTEM_SIZES = (14, 21)
# Compile-time network target: which of those sizes a build emits layouts for.
# "both" (the default) compiles and proves every layout, as always. A single
# network emits only its own layout: the program is smaller, and it stops with
# error 3 on the other network, whose System Program account has the other size.
NETWORK_SIZES = {"devnet": (SYSTEM_SIZES[0],), "mainnet": (SYSTEM_SIZES[1],), "both": SYSTEM_SIZES}
NETWORKS = tuple(NETWORK_SIZES)
SIZES = {"system": SYSTEM_SIZES[0], "tokens": 165, "mut_tokens": 165, "mint": 82, "token_program": 36}
TOKEN_PROGRAM = "TokenkegQfeZyiNwAJbNbGKPFXCWuBvf9Ss623VQ5DA"
TOKEN_PROGRAM_BYTES = bytes.fromhex("06ddf6e1d765a193d9cbe146ceeb79ac1cb485ed5f5b37913a8cf5857eff00a9")
TOKEN_FIELDS = {"mint": ("key", 0), "owner": ("key", 32), "amount": ("u64", 64)}
# Error codes. Each ``require`` gets its own, counted from FIRST_REQUIRE in source order.
ERR_ACCOUNT, ERR_ARITHMETIC, ERR_NO_MATCH, ERR_FUNDS, ERR_USED, FIRST_REQUIRE = 1, 2, 3, 4, 5, 6000
MARK_RENT = 128 * 6960  # lamports that keep an empty account alive; see AccountType.reserve
MAX_ACCOUNTS, MAX_FIELDS, MAX_ARGS = 12, 64, 32


@dataclass
class Field(A.Node):
    """``jar.total`` or ``jar.address``."""
    account: str = ""
    name: str = ""


@dataclass
class Assign(A.Node):
    target: Field = None
    expr: object = None


@dataclass
class Require(A.Node):
    expr: object = None
    code: int = 0
    text: str = ""


@dataclass
class IfStmt(A.Node):
    cond: object = None
    then: list = None
    otherwise: list = None


@dataclass
class Send(A.Node):
    """``send amount from a to b``, or ``close a to b`` when there is no amount."""
    amount: object = None
    source: str = ""
    target: str = ""


@dataclass
class Mark(A.Node):
    """``mark id per vault from payer``: stop if ``id`` was marked before, otherwise mark it for good."""
    arg: str = ""
    account: str = ""
    payer: str = ""

    @property
    def name(self):
        return f"{self.arg}_mark"


@dataclass
class Rule(A.Node):
    expr: object = None
    text: str = ""


@dataclass
class Once(A.Node):
    """``once epoch per vault``: no value of ``epoch`` is ever accepted twice for the same vault."""
    arg: str = ""
    account: str = ""

    @property
    def text(self):
        return f"{self.arg} per {self.account}"


@dataclass
class AccountType(A.Node):
    name: str = ""
    fields: list = field(default_factory=list)   # [(name, "u64" | "key")]
    rules: list = field(default_factory=list)
    owner: bytes = None    # another program's address, when that program writes these accounts
    foreign_tag: int = 0   # the first 8 bytes that program gives them

    @property
    def tag(self):
        return self.foreign_tag if self.owner else _tag(f"account:{self.name}")

    def offset(self, name):
        """Byte offset of a field in the account data. The first 8 bytes are the tag."""
        at = 8
        for other, typ in self.fields:
            if other == name:
                return at
            at += size_of(typ)
        raise KeyError(name)

    @property
    def size(self):
        return 8 + sum(size_of(t) for _, t in self.fields)

    @property
    def reserve(self):
        """Lamports that always stay behind, so Solana does not delete the account.

        This is the rent-exempt minimum at Solana's original rate. The rate has been lowered since,
        so it may keep more than the network asks for. ``close`` returns it.
        """
        return (128 + self.size) * 6960


@dataclass
class Instruction(A.Node):
    name: str = ""
    accounts: list = field(default_factory=list)  # [(name, kind, AccountType or None)], see SIGNS
    args: list = field(default_factory=list)      # [(name, "u64" | "key")]
    body: list = field(default_factory=list)
    ensures: list = field(default_factory=list)
    once: list = field(default_factory=list)
    holders: dict = field(default_factory=dict)   # token account -> whose tokens they are
    system_size: int = SYSTEM_SIZES[0]  # see layouts()
    fast: bool = False  # compiled a second time for speed by --optimize
    outside: bool = False  # used by the prover for something that happens without a call

    @property
    def tag(self):
        return _tag(f"global:{self.name}")

    @property
    def size(self):
        return 8 + sum(size_of(t) for _, t in self.args)

    @property
    def mark(self):
        return next((s for s in self.body if isinstance(s, Mark)), None)

    def arg_offset(self, name):
        at = 8
        for other, typ in self.args:
            if other == name:
                return at
            at += size_of(typ)
        raise KeyError(name)


@dataclass
class Program:
    name: str
    accounts: dict
    instructions: list
    functions: dict
    requires: list
    standalone: bool = False  # raw standalone ABI: no discriminators, one signer+writable account
    imports: list = field(default_factory=list)   # [{"module","path","sha256","names"}], in use order
    has_instruction_arrays: bool = False  # experimental instruction-local subset


def data_size(ins, kind, typ):
    """Bytes of data the account must have."""
    if kind == "system":
        return ins.system_size
    return typ.size if typ else SIZES.get(kind, 0)


def network_sizes(network):
    """The System Program account sizes a network target compiles and proves for."""
    try:
        return NETWORK_SIZES[network]
    except KeyError:
        raise CompileError(f"unknown network {network!r}: use 'devnet', 'mainnet' or 'both'") from None


def layouts(ins, sizes=SYSTEM_SIZES):
    """The instruction once for every way its accounts can be laid out in the input."""
    if not any(kind == "system" for _, kind, _ in ins.accounts):
        return [ins]
    return [replace(ins, system_size=size) for size in sizes]


def size_of(typ):
    return 32 if typ == "key" else 8


B58 = "123456789ABCDEFGHJKLMNPQRSTUVWXYZabcdefghijkmnopqrstuvwxyz"


def address_bytes(text):
    """The 32 bytes of a base58 address, or None."""
    if not 32 <= len(text) <= 44 or any(c not in B58 for c in text):
        return None
    n = 0
    for c in text:
        n = n * 58 + B58.index(c)
    raw = n.to_bytes(33, "big")
    zeros = len(text) - len(text.lstrip("1"))
    ok = raw[0] == 0 and len(raw[1:]) - len(raw[1:].lstrip(b"\0")) == zeros
    return raw[1:] if ok else None


def _tag(text):
    """Anchor's 8-byte discriminator, so existing Solana clients can use the program."""
    return int.from_bytes(hashlib.sha256(text.encode()).digest()[:8], "little")


def is_program(source):
    """True if the first declaration in the file is ``program``."""
    try:
        first = tokenize(source)[0]
    except CompileError:
        return False
    if first.kind == "IDENT" and first.text == "standalone":
        try:
            second = tokenize(source)[1]
        except (CompileError, IndexError):
            return False
        return second.kind == "IDENT" and second.text == "program"
    return first.kind == "IDENT" and first.text == "program"


class _Parser(Parser):
    fixed_bytes = True  # instruction-local fixed byte arrays; checked subset below
    bare_if = True

    def __init__(self, source, modules=None, chain=()):
        super().__init__(tokenize(source))
        self.lines = source.split("\n")
        self.requires = []
        self.modules = modules or ModuleResolver()
        self.chain = chain          # modules being loaded, outermost first (cycle check)
        self.imports, self.origin = [], {}

    def name(self, what):
        tok = self.expect_ident()
        if tok.text in RESERVED or tok.text in BUILTIN_FNS:
            raise CompileError(f"{what} name {tok.text!r} is a reserved word", tok.line, tok.col)
        if not tok.text.isascii():
            raise CompileError(f"{what} name {tok.text!r} must be ASCII", tok.line, tok.col)
        return tok

    def text_until_here(self, start):
        end = self.peek()
        if start.line == end.line:
            return self.lines[start.line - 1][start.col - 1:end.col - 1].strip()
        parts = [self.lines[start.line - 1][start.col - 1:], *self.lines[start.line:end.line - 1],
                 self.lines[end.line - 1][:end.col - 1]]
        return " ".join(p.split("//")[0].strip() for p in parts).strip()

    def rule(self, node):
        """``<keyword> <expression>;``"""
        self.next()
        start = self.peek()
        expr = self.parse_expr()
        text = self.text_until_here(start)
        self.expect_punct(";")
        node.expr, node.text, node.line, node.col = expr, text, start.line, start.col
        return node

    def comma_list(self, close, item):
        while not self.at_punct(close):
            item()
            if not self.at_punct(","):
                break
            self.next()

    def program(self):
        standalone = False
        if self.at_ident("standalone"):
            self.next()
            standalone = True
        self.expect_ident("program")
        name = self.name("program").text
        self.expect_punct(";")
        accounts, instructions, functions = {}, [], {}
        while self.peek().kind != "EOF":
            t = self.peek()
            if self.at_ident("account"):
                decl, table = self.account(), accounts
            elif self.at_ident("fast") or self.at_ident("instruction"):
                fast = self.at_ident("fast")
                if fast:
                    self.next()
                    if not self.at_ident("instruction"):
                        raise CompileError("'fast' goes in front of 'instruction'", t.line, t.col)
                decl, table = self.instruction(), {i.name: i for i in instructions}
            elif self.at_ident("fn"):
                decl, table = self.parse_fn(), functions
                self.origin[decl.name] = None
            elif self.at_ident("use"):
                self.use(functions)
                continue
            else:
                raise CompileError(f"expected 'use', 'account', 'instruction' or 'fn', found {t.text!r}", t.line, t.col)
            if decl.name in table:
                raise CompileError(f"{decl.name!r} is declared twice", t.line, t.col)
            if isinstance(decl, Instruction):
                decl.fast = fast
                instructions.append(decl)
            else:
                table[decl.name] = decl
        if not instructions:
            raise CompileError("a program needs at least one instruction", 1, 1)
        program = Program(name, accounts, instructions, functions, self.requires, imports=self.imports)
        program.standalone = standalone
        return program

    def module_file(self):
        """A module: only ``use`` and ``fn`` declarations. Returns its functions."""
        functions = {}
        while self.peek().kind != "EOF":
            t = self.peek()
            if self.at_ident("use"):
                self.use(functions)
            elif self.at_ident("fn"):
                fn = self.parse_fn()
                if fn.name in functions:
                    raise CompileError(f"{fn.name!r} is declared twice", t.line, t.col)
                functions[fn.name] = fn
                self.origin[fn.name] = None
            else:
                raise CompileError(f"a module holds only 'use' and 'fn', found {t.text!r}", t.line, t.col)
        return functions

    def use(self, functions):
        """``use std::math::{a, b};`` or ``use std::math::a;``  Names are explicit; there is no ``*``."""
        kw = self.next()
        parts, names = [self.name("module")], []
        while True:
            self.expect_punct(":")
            self.expect_punct(":")
            if self.at_punct("{"):
                self.next()
                self.comma_list("}", lambda: names.append(self.expect_ident()))
                self.expect_punct("}")
                break
            if self.at_punct("*"):
                raise CompileError("import functions by name; 'use ...::*' is not supported", kw.line, kw.col)
            parts.append(self.expect_ident())
            if not self.at_punct(":"):
                names.append(parts.pop())
                break
        self.expect_punct(";")
        if not parts[1:] or not names:
            raise CompileError("write 'use std::module::name;' or 'use std::module::{a, b};'", kw.line, kw.col)
        parts = [t.text for t in parts]
        module = self.modules.load(tuple(parts), self.chain, kw)
        wanted = module.closure([n.text for n in names], names)
        for name, fn in wanted.items():
            if name in functions:
                if self.origin.get(name) == module.sha256 or functions[name] is fn:
                    continue
                raise CompileError(f"{name!r} is imported from {'::'.join(parts)} but already declared", kw.line, kw.col)
            functions[name] = fn
            self.origin[name] = module.sha256
        self.imports.append({"module": "::".join(parts), "path": module.label, "sha256": module.sha256,
                             "names": sorted(n.text for n in names)})

    def account(self):
        kw = self.next()
        decl = AccountType(name=self.name("account").text, line=kw.line, col=kw.col)
        if self.at_ident("from"):
            self.foreign(decl)
        self.expect_punct("{")
        while not self.at_punct("}"):
            if self.at_ident("always"):
                if decl.owner:
                    raise CompileError("'always' is for accounts of this program; another program writes this one",
                                       self.peek().line, self.peek().col)
                decl.rules.append(self.rule(Rule()))
                continue
            tok = self.name("field")
            if any(tok.text == n for n, _ in decl.fields):
                raise CompileError(f"field {tok.text!r} is declared twice", tok.line, tok.col)
            self.expect_punct(":")
            decl.fields.append((tok.text, self.word_type()))
            if not self.at_punct("}"):
                self.expect_punct(",")
        self.expect_punct("}")
        if not 1 <= len(decl.fields) <= MAX_FIELDS:
            raise CompileError(f"an account needs 1 to {MAX_FIELDS} fields", kw.line, kw.col)
        return decl

    def foreign(self, decl):
        """``from "<program address>" tagged "<8 letters>"``: accounts that another program writes."""
        self.next()
        at, owner = self.peek(), self._parse_primary()
        decl.owner = address_bytes(owner.value) if isinstance(owner, A.StrLit) else None
        if decl.owner is None:
            raise CompileError("write the other program's address in quotes after 'from'", at.line, at.col)
        self.expect_ident("tagged")
        at, tag = self.peek(), self._parse_primary()
        raw = tag.value.encode() if isinstance(tag, A.StrLit) else b""
        if len(raw) != 8 or not tag.value.isascii():
            raise CompileError("the tag is the first 8 bytes of the account, as 8 ASCII letters in quotes", at.line, at.col)
        decl.foreign_tag = int.from_bytes(raw, "little")

    def word_type(self):
        t = self.expect_ident()
        if t.text not in ("u64", "key"):
            raise CompileError(f"unknown type {t.text!r}, expected u64 or key", t.line, t.col)
        return t.text

    def instruction(self):
        kw = self.next()
        ins = Instruction(name=self.name("instruction").text, line=kw.line, col=kw.col)
        self.expect_punct("(")

        def parameter():
            tok = self.name("parameter")
            if any(tok.text == p[0] for p in ins.accounts + ins.args):
                raise CompileError(f"parameter {tok.text!r} is declared twice", tok.line, tok.col)
            self.expect_punct(":")
            typ = self.expect_ident()
            mutable = typ.text == "mut" and self.at_ident("tokens")
            if mutable or typ.text == "tokens":
                if mutable:
                    self.next()
                ins.accounts.append((tok.text, "mut_tokens" if mutable else "tokens", None))
                if self.at_ident("of"):
                    self.next()
                    ins.holders[tok.text] = self.expect_ident()
            elif typ.text == "fixed" and self.at_ident("mint"):
                self.next()
                ins.accounts.append((tok.text, "mint", None))
            elif typ.text in ("u64", "key"):
                ins.args.append((tok.text, typ.text))
            elif typ.text == "signer":
                ins.accounts.append((tok.text, "signer", None))
            elif typ.text in ("mut", "new"):
                what = self.expect_ident()
                if what.text in ("signer", "wallet") and typ.text == "mut":
                    ins.accounts.append((tok.text, "payer" if what.text == "signer" else "wallet", None))
                else:
                    ins.accounts.append((tok.text, typ.text, what))
            elif typ.text == "wallet":
                raise CompileError("write 'mut wallet': a wallet is there to receive SOL", typ.line, typ.col)
            else:
                ins.accounts.append((tok.text, "read", typ))
        self.comma_list(")", parameter)
        self.expect_punct(")")
        if len(ins.accounts) > MAX_ACCOUNTS or len(ins.args) > MAX_ARGS:
            raise CompileError(f"an instruction takes at most {MAX_ACCOUNTS} accounts and {MAX_ARGS} values",
                               kw.line, kw.col)
        ins.body = self.statements(ins)
        return ins

    def statements(self, ins=None):
        """``ins`` collects the rules of an instruction; nested blocks may not have any."""
        self.expect_punct("{")
        out = []
        while not self.at_punct("}"):
            t = self.peek()
            if t.kind == "EOF":
                raise CompileError("unterminated block", t.line, t.col)
            if self.at_ident("ensure"):
                if ins is None:
                    raise CompileError("'ensure' belongs at the top level of an instruction", t.line, t.col)
                rule = self.rule(Rule())
                rule.after = len(out)
                ins.ensures.append(rule)
            elif self.at_ident("once"):
                if ins is None:
                    raise CompileError("'once' belongs at the top level of an instruction", t.line, t.col)
                self.next()
                node = Once(arg=self.expect_ident().text, line=t.line, col=t.col)
                self.expect_ident("per")
                node.account = self.expect_ident().text
                self.expect_punct(";")
                ins.once.append(node)
            elif self.at_ident("require"):
                node = self.rule(Require(code=FIRST_REQUIRE + len(self.requires)))
                self.requires.append(node)
                out.append(node)
            elif self.at_ident("if"):
                out.append(self.if_statement())
            elif self.at_ident("mark"):
                if ins is None:
                    raise CompileError("'mark' belongs at the top level of an instruction", t.line, t.col)
                self.next()
                node = Mark(arg=self.expect_ident().text, line=t.line, col=t.col)
                self.expect_ident("per")
                node.account = self.expect_ident().text
                self.expect_ident("from")
                node.payer = self.expect_ident().text
                self.expect_punct(";")
                if any(isinstance(s, Mark) for s in out):
                    raise CompileError("an instruction can mark one ID", t.line, t.col)
                out.append(node)
            elif self.at_ident("send") or self.at_ident("close"):
                self.next()
                node = Send(line=t.line, col=t.col)
                if t.text == "send":
                    node.amount = self.parse_expr()
                    self.expect_ident("from")
                node.source = self.expect_ident().text
                self.expect_ident("to")
                node.target = self.expect_ident().text
                self.expect_punct(";")
                out.append(node)
            elif self.at_ident("let"):
                self.next()
                name = self.name("binding")
                ann = None
                if self.at_punct(":"):
                    self.next()
                    ann = self._type_name()
                self.expect_punct("=")
                out.append(A.Let(name=name.text, type_ann=ann, expr=self.parse_expr(), line=name.line, col=name.col))
                self.expect_punct(";")
            else:
                target = self._parse_primary()
                if not isinstance(target, Field):
                    raise CompileError("expected a statement: let, if, require, ensure, once, mark, send, close or an assignment",
                                       t.line, t.col)
                self.expect_punct("=")
                out.append(Assign(target=target, expr=self.parse_expr(), line=t.line, col=t.col))
                self.expect_punct(";")
        self.expect_punct("}")
        return out

    def if_statement(self):
        t = self.expect_ident("if")
        node = IfStmt(cond=self.parse_expr(), line=t.line, col=t.col)
        node.then, node.otherwise = self.statements(), []
        if self.at_ident("else"):
            self.next()
            node.otherwise = [self.if_statement()] if self.at_ident("if") else self.statements()
        return node

    def _parse_primary(self):
        node = super()._parse_primary()
        if isinstance(node, A.Ident) and self.at_punct("."):
            self.next()
            return Field(account=node.name, name=self.expect_ident().text, line=node.line, col=node.col)
        return node


class _Checker(_FnChecker):
    """Types for program bodies: adds key, account fields and ``old``."""

    def __init__(self, program):
        super().__init__({f.name: ([t for _, t in f.params], f.ret_type) for f in program.functions.values()})
        self.fields, self.old_ok, self.in_rule = {}, set(), False

    def _expr_inner(self, node, env, fn):
        if isinstance(node, Field):
            if (node.account, node.name) not in self.fields:
                self.fail(node, f"unknown field {node.account}.{node.name}")
            return self.fields[node.account, node.name]
        if isinstance(node, A.StrLit):
            self.fail(node, "text is only allowed inside trap()")
        if isinstance(node, A.Call) and node.name == "old":
            if not self.in_rule:
                self.fail(node, "old() is only for 'ensure' and 'always' rules")
            if len(node.args) != 1:
                self.fail(node, "old() takes one field")
            arg = node.args[0]
            name = arg.account if isinstance(arg, Field) else getattr(arg, "name", None)
            if name not in self.old_ok:
                self.fail(node, "old() takes a field of an account that existed before the instruction")
            return self._expr(arg, env, fn)
        if isinstance(node, A.Call) and node.name == "trap" and len(node.args) == 1:
            if not isinstance(node.args[0], A.StrLit):
                self.fail(node, "trap() takes a text literal")
            return "never"
        typ = super()._expr_inner(node, env, fn)
        if isinstance(node, (A.If, A.Match)) and typ == "key":
            self.fail(node, "if and match cannot produce a key; compare or assign the keys directly")
        return typ

    @staticmethod
    def fail(node, message):
        raise CompileError(message, node.line, node.col)

    def want(self, node, env, typ, what):
        got = self._expr(node, env, None)
        if got != typ:
            self.fail(node, f"{what} must be {typ}, found {got}")

    def send(self, ins, s, env, top, rest):
        kinds = {n: kind for n, kind, _ in ins.accounts}
        for name in (s.source, s.target):
            if name not in kinds:
                self.fail(s, f"{name!r} is not an account of this instruction")
        if s.source == s.target:
            self.fail(s, "send and close need two different accounts")
        if TOKENS[1] in (kinds[s.source], kinds[s.target]) or TOKENS[0] in (kinds[s.source], kinds[s.target]):
            return self.send_tokens(ins, s, env, kinds)
        if kinds[s.target] not in WRITES:
            self.fail(s, f"{s.target} cannot receive SOL; declare it as 'mut'")
        if s.amount is None:
            if kinds[s.source] != "mut":
                self.fail(s, "close takes a 'mut' account of this program")
            if not top or any(_mentions(r, s.source) for r in rest):
                self.fail(s, f"close {s.source} last, at the top level of the instruction")
            self.moved = True
            return
        self.want(s.amount, env, "u64", "the amount to send")
        if kinds[s.source] == "payer":
            # Solana checks that SOL balances when one program calls another.
            if self.moved:
                self.fail(s, "a wallet has to send before a program account does")
        elif kinds[s.source] in ("mut", "new"):
            self.moved = True
        else:
            self.fail(s, f"{s.source} cannot send SOL; it must be a 'mut' account of this program or a 'mut signer'")

    def send_tokens(self, ins, s, env, kinds):
        if s.amount is None:
            self.fail(s, "closing a token account is not supported yet")
        for name in (s.source, s.target):
            if kinds[name] != "mut_tokens":
                self.fail(s, f"{name} must be declared as 'mut tokens' to send or receive tokens")
        self.want(s.amount, env, "u64", "the amount to send")
        if s.source not in ins.holders:
            self.fail(s, f"say whose tokens {s.source} holds: 'mut tokens of' a signer or an account of this program")
        if kinds[ins.holders[s.source]] == "wallet":
            self.fail(s, f"{ins.holders[s.source]} must sign to send tokens; declare it as 'signer'")
        if self.moved:
            self.fail(s, "send tokens before a program account sends SOL or closes")

    def mark(self, ins, s):
        if s.arg not in dict(ins.args):
            self.fail(s, f"{s.arg!r} must be a value sent with this instruction")
        if ins_kind(ins, s.account) not in ("read", "mut"):
            self.fail(s, f"{s.account!r} must be an existing account of this program")
        if ins_kind(ins, s.payer) != "payer":
            self.fail(s, f"{s.payer!r} pays for the mark, so declare it as 'mut signer'")
        if self.moved:
            self.fail(s, "mark the ID before a program account sends SOL")

    def statements(self, ins, body, env, writable, scopes=None):
        env = dict(env)
        for i, s in enumerate(body):
            if scopes is not None:
                scopes[i] = dict(env)
            if isinstance(s, A.Let):
                typ = self._expr(s.expr, env, None)
                if s.type_ann not in (None, typ):
                    self.fail(s, f"let {s.name!r} is annotated {s.type_ann} but has type {typ}")
                if typ not in ("u64", "bool") and not (typ.startswith("[u8;") and isinstance(s.expr, A.ByteArray)):
                    self.fail(s, f"let {s.name!r} must hold u64 or bool, found {typ}")
                if s.name in env or s.name in writable or any(s.name == a[0] for a in ins.accounts):
                    self.fail(s, f"the name {s.name!r} is already used")
                env[s.name] = typ
            elif isinstance(s, Assign):
                f = s.target
                want = self._expr(f, env, None)
                if ins_kind(ins, f.account) in TOKENS and f.name != "address":
                    self.fail(f, "use 'send' to move tokens")
                if f.name in ("lamports", "available"):
                    self.fail(f, "use 'send' or 'close' to move SOL")
                if f.account not in writable or f.name == "address":
                    self.fail(f, f"{f.account}.{f.name} cannot be changed here; declare the account as 'mut'")
                self.want(s.expr, env, want, f"the value for {f.account}.{f.name}")
            elif isinstance(s, Require):
                self.want(s.expr, env, "bool", "a requirement")
            elif isinstance(s, Mark):
                self.mark(ins, s)
            elif isinstance(s, Send):
                self.send(ins, s, env, top=scopes is not None, rest=body[i + 1:])
            else:
                self.want(s.cond, env, "bool", "an if condition")
                self.statements(ins, s.then, env, writable)
                self.statements(ins, s.otherwise, env, writable)
        if scopes is not None:
            scopes[len(body)] = env


PROGRAM_OWNED = ("read", "mut", "new")


def authority_name(holder):
    return f"{holder}_authority"


def ins_kind(ins, name):
    return next((kind for n, kind, _ in ins.accounts if n == name), None)


def _mentions(node, name):
    if name in (getattr(node, "account", None), getattr(node, "source", None), getattr(node, "target", None)) or (
            isinstance(node, A.Ident) and node.name == name):
        return True
    items = vars(node).values() if isinstance(node, A.Node) else node if isinstance(node, (list, tuple)) else ()
    return any(_mentions(i, name) for i in items)


def _sends(body):
    for s in body:
        if isinstance(s, Send):
            yield s
        elif isinstance(s, IfStmt):
            yield from _sends(s.then)
            yield from _sends(s.otherwise)


def _check_functions(program, checker):
    for fn in program.functions.values():
        if fn.name in RESERVED or fn.name in BUILTIN_FNS:
            checker.fail(fn, f"function name {fn.name!r} is reserved")
        if "str" in [t for _, t in fn.params] + [fn.ret_type]:
            checker.fail(fn, "functions in a program take and return u64 or bool")
        checker.check_fn(fn)
    state = {}

    def visit(name, node):
        if isinstance(node, A.Call) and node.name in program.functions:
            if state.get(node.name) == "open":
                checker.fail(node, f"{node.name} calls itself; recursion is not supported in programs")
            if node.name not in state:
                state[node.name] = "open"
                visit(node.name, program.functions[node.name].body)
                state[node.name] = "done"
        for value in vars(node).values() if isinstance(node, A.Node) else node if isinstance(node, (list, tuple)) else ():
            visit(name, value)
    for fn in program.functions.values():
        visit(None, A.Call(name=fn.name, line=fn.line, col=fn.col))


def check_program(program):
    checker = _Checker(program)
    _check_functions(program, checker)
    for decl in program.accounts.values():
        checker.fields, checker.in_rule = {}, True
        checker.old_ok = {n for n, _ in decl.fields} | {"lamports", "available"}
        for rule in decl.rules:
            checker.want(rule.expr, {"U64_MAX": "u64", "lamports": "u64", "available": "u64", **dict(decl.fields)},
                         "bool", "a rule")
    for ins in program.instructions:
        resolved = []
        for name, kind, typ in ins.accounts:
            if typ:
                if typ.text not in program.accounts:
                    raise CompileError(f"unknown account type {typ.text!r}", typ.line, typ.col)
                line, typ = typ, program.accounts[typ.text]
                if typ.owner and kind != "read":
                    raise CompileError(f"{typ.name} belongs to another program; this program can only read it",
                                       line.line, line.col)
            resolved.append((name, kind, typ))
        ins.accounts = resolved
        env = {"U64_MAX": "u64", **dict(ins.args)}
        checker.fields = {}
        for name, kind, typ in ins.accounts:
            checker.fields[name, "lamports"] = "u64"
            if kind in TOKENS:
                checker.fields[name, "address"] = "key"
                checker.fields.update({(name, f): t for f, (t, _) in TOKEN_FIELDS.items()})
            elif kind == "mint":
                checker.fields[name, "address"], checker.fields[name, "supply"] = "key", "u64"
                checker.fields[name, "decimals"] = "u64"
            elif not typ:
                env[name] = "key"
            else:
                checker.fields[name, "address"], checker.fields[name, "available"] = "key", "u64"
                checker.fields.update({(name, f): t for f, t in typ.fields})
        for name, holder in ins.holders.items():
            foreign = any(n == holder.text and t is not None and t.owner for n, _, t in ins.accounts)
            if foreign or ins_kind(ins, holder.text) in (None, "mint", *TOKENS):
                raise CompileError(f"{holder.text!r} is not a wallet or an account of this program that can hold tokens",
                                   holder.line, holder.col)
            ins.holders[name] = holder.text
        writable = {n for n, kind, _ in ins.accounts if kind in ("mut", "new")}
        checker.in_rule, checker.moved, scopes = False, False, {}
        checker.statements(ins, ins.body, env, writable, scopes)
        checker.in_rule = True
        checker.old_ok = {n for n, kind, _ in ins.accounts if kind != "new"}
        for rule in ins.ensures:
            checker.want(rule.expr, scopes[rule.after], "bool", "a rule")
        for rule in ins.once:
            if ins.mark and (ins.mark.arg, ins.mark.account) == (rule.arg, rule.account):
                continue
            if rule.arg not in dict(ins.args):
                checker.fail(rule, f"{rule.arg!r} must be a value sent with this instruction")
            if dict(ins.args)[rule.arg] != "u64":
                checker.fail(rule, f"a key cannot be counted; add 'mark {rule.arg} per {rule.account} from' a paying signer")
            if ins_kind(ins, rule.account) != "mut":
                checker.fail(rule, f"{rule.account!r} must be a 'mut' account of this program, which remembers what was used")
        payers, sources = {n for n, kind, _ in ins.accounts if kind == "payer"}, [s.source for s in _sends(ins.body)]
        # Accounts the calls need. Clients see them in the IDL, in this order.
        held = {ins.holders[s] for s in sources if s in ins.holders and ins_kind(ins, ins.holders[s]) in PROGRAM_OWNED}
        extra = [(authority_name(n), "authority") for n, _, _ in ins.accounts if n in held]
        extra += [(ins.mark.name, "mark")] if ins.mark else []
        extra += [("system_program", "system")] * (bool(ins.mark) or any(s in payers for s in sources))
        extra += [("token_program", "token_program")] * any(s in ins.holders for s in sources)
        for name, kind in extra:
            if ins_kind(ins, name) or name in dict(ins.args):
                raise CompileError(f"the name {name!r} is needed for an account Crust adds", ins.line, ins.col)
            ins.accounts.append((name, kind, None))
        if len(ins.accounts) > MAX_ACCOUNTS:
            raise CompileError(f"this instruction needs {len(ins.accounts)} accounts with the ones Crust adds; "
                               f"the limit is {MAX_ACCOUNTS}", ins.line, ins.col)
    return program


STDLIB_DIR = Path(__file__).resolve().parent.parent / "stdlib"


class _Module:
    def __init__(self, label, sha256, functions):
        self.label, self.sha256, self.functions = label, sha256, functions

    def closure(self, names, tokens):
        """The named functions plus every function they call, nothing else."""
        out, todo = {}, list(zip(names, tokens))
        while todo:
            name, tok = todo.pop()
            if name in out:
                continue
            if name not in self.functions:
                raise CompileError(f"{self.label} has no function {name!r}", tok.line, tok.col)
            out[name] = self.functions[name]
            todo += [(c, tok) for c in _calls(self.functions[name].body) if c in self.functions]
        return out


def _calls(node):
    if isinstance(node, A.Call):
        yield node.name
    for value in vars(node).values() if isinstance(node, A.Node) else node if isinstance(node, (list, tuple)) else ():
        yield from _calls(value)


class ModuleResolver:
    """Finds ``use`` targets. ``std::a::b`` is ``stdlib/a/b.crust``; ``crate::a::b`` is ``<base_dir>/a/b.crust``.

    Each module is read once, hashed (SHA-256 of its bytes) and recorded in ``Program.imports``, so a
    receipt can pin exactly which library source a build used.
    """

    def __init__(self, base_dir=None, stdlib=STDLIB_DIR):
        self.base_dir, self.stdlib, self.cache = base_dir, Path(stdlib), {}

    def path(self, parts, tok):
        root, rest = parts[0], parts[1:]
        if root == "std":
            base = self.stdlib
        elif root == "crate" and self.base_dir is not None:
            base = Path(self.base_dir)
        else:
            raise CompileError("use paths start with 'std'" + (" or 'crate'" if self.base_dir is not None else
                               "; 'crate' needs a base directory"), tok.line, tok.col)
        path = base.joinpath(*rest[:-1], rest[-1] + ".crust").resolve()
        if base.resolve() not in path.parents:
            raise CompileError(f"module {'::'.join(parts)} is outside {root}", tok.line, tok.col)
        return path

    def load(self, parts, chain, tok):
        path = self.path(parts, tok)
        if path in chain:
            raise CompileError(f"modules import each other: {' -> '.join(map(str, [*chain, path]))}", tok.line, tok.col)
        if path in self.cache:
            return self.cache[path]
        try:
            raw = path.read_bytes()
        except OSError:
            raise CompileError(f"no module {'::'.join(parts)} (looked for {path.name})", tok.line, tok.col) from None
        label = "::".join(parts)
        try:
            parser = _Parser(raw.decode("utf-8"), self, (*chain, path))
            functions = parser.module_file()
        except CompileError as e:
            raise CompileError(f"in module {label}: {e.message if hasattr(e, 'message') else e}", tok.line, tok.col) from None
        self.cache[path] = _Module(label, hashlib.sha256(raw).hexdigest(), functions)
        return self.cache[path]


def _array_subset(program):
    """Instruction-local literal arrays and scalar reads only; no ABI/fast/function arrays."""
    found = False

    def visit(node, allow=False):
        nonlocal found
        if isinstance(node, A.ByteArray):
            found = True
            if not allow:
                raise CompileError("program byte arrays require a literal local binding", node.line, node.col)
            for item in node.items:
                visit(item)
            return
        if isinstance(node, A.ByteIndex):
            found = True
            if not isinstance(node.array, A.Ident):
                raise CompileError("program byte index requires a named local array", node.line, node.col)
            visit(node.index)
            return
        if isinstance(node, A.Node) and (node.typ or "").startswith("[u8;"):
            raise CompileError("program byte arrays may only be read by index", node.line, node.col)
        if isinstance(node, A.Let):
            visit(node.expr, isinstance(node.expr, A.ByteArray))
            return
        children = vars(node).values() if isinstance(node, A.Node) else node if isinstance(node, (list, tuple)) else ()
        for item in children:
            visit(item)

    for fn in program.functions.values():
        if any(t.startswith("[u8;") for _, t in fn.params) or fn.ret_type.startswith("[u8;"):
            raise CompileError("program functions cannot take or return byte arrays", fn.line, fn.col)
        visit(fn.body)
        if found:
            raise CompileError("byte arrays are only supported in instruction bodies", fn.line, fn.col)
    for decl in program.accounts.values():
        for rule in decl.rules:
            visit(rule)
            if found:
                raise CompileError("byte arrays are not supported in account rules", rule.line, rule.col)
    for ins in program.instructions:
        visit(ins.body)
        # Scalar comparisons with local indexed reads are allowed in ensures.
        visit(ins.ensures)
    if found and (program.standalone or any(ins.fast for ins in program.instructions)):
        raise CompileError("byte arrays are not supported in standalone or fast programs")
    return found


def parse_program(source, base_dir=None):
    """Parse and check a ``program`` file. ``base_dir`` enables ``use crate::...`` imports."""
    program = check_program(_Parser(source, ModuleResolver(base_dir)).program())
    program.has_instruction_arrays = _array_subset(program)
    return program


def idl(program):
    """An Anchor-format IDL, for wallets and client generators."""
    kind = {"u64": "u64", "key": "pubkey"}
    if getattr(program, "standalone", False):
        return {
            "address": "",
            "metadata": {"name": program.name, "version": "0.1.0", "spec": "0.1.0", "abi": "crust-standalone-raw"},
            "instructions": [{
                "name": i.name,
                "discriminator": [],
                "accounts": [{"name": n, "writable": True, "signer": True} for n, _, _ in i.accounts],
                "args": [{"name": n, "type": kind[t]} for n, t in i.args],
            } for i in program.instructions],
            "accounts": [{"name": a.name, "discriminator": []} for a in program.accounts.values()],
            "types": [{"name": a.name, "type": {"kind": "struct", "fields": [
                {"name": n, "type": kind[t]} for n, t in a.fields]}} for a in program.accounts.values()],
            "errors": [{"code": r.code, "name": f"Require{r.code}", "msg": f"required: {r.text}"}
                       for r in program.requires],
        }
    raw = lambda tag: list(tag.to_bytes(8, "little"))
    mark_seeds = lambda i: [{"kind": "account", "path": i.mark.account}, {"kind": "const", "value": raw(i.tag)},
                            {"kind": "arg", "path": i.mark.arg}]
    return {
        "address": "", "metadata": {"name": program.name, "version": "0.1.0", "spec": "0.1.0"},
        "instructions": [{
            "name": i.name, "discriminator": raw(i.tag),
            "accounts": [{"name": n, **({"writable": True} if k in WRITES else {}),
                          **({"signer": True} if k in SIGNS else {}),
                          **({"address": {"system": "1" * 32, "token_program": TOKEN_PROGRAM}[k]}
                             if k in ("system", "token_program") else {}),
                          **({"pda": {"seeds": [{"kind": "account", "path": n[:-len("_authority")]}]}}
                             if k == "authority" else {"pda": {"seeds": mark_seeds(i)}} if k == "mark" else {})} for n, k, _ in i.accounts],
            "args": [{"name": n, "type": kind[t]} for n, t in i.args]} for i in program.instructions],
        "accounts": [{"name": a.name, "discriminator": raw(a.tag)} for a in program.accounts.values()],
        "types": [{"name": a.name, "type": {"kind": "struct", "fields": [
            {"name": n, "type": kind[t]} for n, t in a.fields]}} for a in program.accounts.values()],
        "errors": [{"code": ERR_USED, "name": "AlreadyUsed", "msg": "this ID was used before"}
                   for _ in range(any(i.mark for i in program.instructions))] + [{"code": r.code, "name": f"Require{r.code}", "msg": f"required: {r.text}"}
                   for r in program.requires],
    }
