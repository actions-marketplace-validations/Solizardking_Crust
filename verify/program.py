"""Prove a Crust ``program``: the compiled bytes, and the rules its author wrote.

Two steps, both for every possible input:

1. **Bytes.** The compiled ELF does exactly what the source says: same result,
   same error code, same account data. The meaning of the source is defined
   here, not in the compiler, so a compiler bug fails this step.
2. **Rules.** Each ``ensure`` and ``always`` holds whenever the instruction
   succeeds. ``always`` is assumed for the accounts an instruction receives and
   proved again for what it leaves, so it holds from creation onwards.
   ``once`` is about any number of calls: see ``prove_once``.

Rules use ordinary whole numbers: nothing in them wraps or overflows.
A broken rule comes back with an example input, which is replayed on the
compiled bytes before it is reported.
"""
import hashlib
import random
import struct
import time

import z3

from compiler import ast_nodes as A
from compiler.program import (ERR_ACCOUNT, ERR_ARITHMETIC, ERR_FUNDS, ERR_NO_MATCH, SIGNS, SYSTEM_SIZES, TOKEN_FIELDS,
                              TOKENS, WRITES, Assign, Field, IfStmt, Instruction, Require, Send, authority_name,
                              data_size, layouts, network_sizes)
from compiler.program_sbpf import compile_program

from .exact import MAX, TOKEN_PROGRAM, W, Input, Machine, Path, Unproved, explore
from .programs import (LIMITS, Accept, Account, Divider, Reject, amm_lemmas, compare, same32)


class Stop(Exception):
    """The instruction fails with this error code."""

    def __init__(self, code):
        self.code = code


class _Return(Exception):
    def __init__(self, value):
        self.value = value


class Meaning:
    """What an instruction means: runs the source on integers or on unknowns."""

    def __init__(self, program, ins, src):
        self.program, self.ins, self.src = program, ins, src
        self.at, self.types, end = {}, {}, 8
        for name, kind, typ in ins.accounts:
            self.at[name] = Account(src, end, data_size(ins, kind, typ))
            self.types[name], end = typ, self.at[name].end
        self.ix, self.writes = end, {}
        self.checked = True

    def matches(self):
        """Is this the instruction being called? The lengths fix where everything else is."""
        if self.src.word(0) != len(self.ins.accounts):
            return False
        if not all(self.at[n].unique() and self.at[n].sized() for n, _, _ in self.ins.accounts):
            return False
        return self.src.word(self.ix) == self.ins.size and self.src.word(self.ix + 8) == self.ins.tag

    def check_accounts(self):
        for name, kind, typ in self.ins.accounts:
            a = self.at[name]
            zero = {"payer": a.owner(), "system": a.key()}.get(kind)  # owned by, or being, the system program
            ok = ((kind not in SIGNS or a.signer()) and (kind not in WRITES or a.writable())
                  and (zero is None or all(self.src.word(zero + k) == 0 for k in range(0, 32, 8)))
                  and (typ is None or (same32(self.src, a.owner(), self.ix + 8 + self.ins.size)
                                       and self.src.word(a.data) == (0 if kind == "new" else typ.tag))))
            if not ok:
                raise Stop(ERR_ACCOUNT)
            if kind in TOKENS or kind == "token_program":
                if self.key(a.key() if kind == "token_program" else a.owner()) != TOKEN_PROGRAM:
                    raise Stop(ERR_ACCOUNT)
            # Byte 108 is the account's state, 1 for usable. The next four are set for wrapped SOL.
            if kind in TOKENS and self.src.word(a.data + 104) // (1 << 32) != 1:
                raise Stop(ERR_ACCOUNT)
        for name, holder in self.ins.holders.items():
            if self.key(self.at[name].data + 32) != self.holder_key(holder):
                raise Stop(ERR_ACCOUNT)
        for name, kind, _ in self.ins.accounts:
            if kind == "authority" and self.key(self.at[name].key()) != self.holder_key(name[:-len(authority_name(""))]):
                raise Stop(ERR_ACCOUNT)

    def key(self, at):
        return tuple(self.src.word(at + k) for k in range(0, 32, 8))

    def holder_key(self, holder):
        """Who holds the tokens: a wallet itself, or the address derived from a program account."""
        a = self.at[holder]
        if self.types[holder] is None:
            return self.key(a.key())
        return tuple(self.src.pda(self.key(a.key()), self.key(a.owner()))[:4])

    def run(self):
        """Execute the body. Fills ``writes`` and records the locals each rule can see."""
        for name, kind, typ in self.ins.accounts:
            if kind == "new":
                self.writes[self.at[name].data] = typ.tag
                self.writes.update({self.at[name].data + k: 0 for k in range(8, typ.size, 8)})
        env, self.scopes = self.arguments(), {0: self.arguments()}
        if self.ins.outside:
            self.move(None, "account", env["sent"])
        for i, s in enumerate(self.ins.body):
            self.statement(s, env)
            self.scopes[i + 1] = dict(env)

    def arguments(self):
        env = {"U64_MAX": MAX}
        for name, typ in self.ins.args:
            at = self.ix + 8 + self.ins.arg_offset(name)
            env[name] = self.read(at, typ, old=True)
        env.update({n: self.read(self.at[n].key(), "key", old=True) 
                    for n, kind, typ in self.ins.accounts if not typ and kind not in TOKENS})
        return env

    def read(self, at, typ, old=False):
        word = lambda k: self.src.word(k) if old or k not in self.writes else self.writes[k]
        return tuple(word(at + k) for k in range(0, 32, 8)) if typ == "key" else word(at)

    def field(self, account, name, old=False):
        a, typ = self.at[account], self.types[account]
        if name == "address":
            return self.read(a.key(), "key", old=True)
        if name in ("lamports", "available"):
            held = self.read(a.at + 72, "u64", old)
            return held if name == "lamports" else held - typ.reserve if held >= typ.reserve else 0
        if typ is None:
            typ, off = TOKEN_FIELDS[name]
            return self.read(a.data + off, typ, old)
        return self.read(a.data + typ.offset(name), dict(typ.fields)[name], old)

    # --- statements ---
    def statement(self, s, env):
        if isinstance(s, A.Let):
            env[s.name] = self.value(s.expr, env)
        elif isinstance(s, Require):
            if not self.value(s.expr, env):
                raise Stop(s.code)
        elif isinstance(s, Assign):
            value, typ = self.value(s.expr, env), self.types[s.target.account]
            at = self.at[s.target.account].data + typ.offset(s.target.name)
            for k, word in enumerate(value if isinstance(value, tuple) else (value,)):
                self.writes[at + 8 * k] = word
        elif isinstance(s, Send) and s.source in self.ins.holders:
            amount, old = self.value(s.amount, env), {n: self.field(n, "amount") for n in (s.source, s.target)}
            if self.field(s.source, "mint") != self.field(s.target, "mint"):
                raise Stop(ERR_ACCOUNT)
            if old[s.source] < amount:
                raise Stop(ERR_FUNDS)
            if old[s.target] + amount > MAX:
                raise Stop(ERR_ARITHMETIC)
            self.writes[self.at[s.source].data + 64] = old[s.source] - amount
            self.writes[self.at[s.target].data + 64] = old[s.target] + amount
        elif isinstance(s, Send):
            held = self.field(s.source, "lamports")
            if s.amount is None:
                self.move(s.source, s.target, held)
                self.writes.update({self.at[s.source].data + k: 0 for k in range(0, self.types[s.source].size, 8)})
                return
            amount, keep = self.value(s.amount, env), self.types[s.source]
            if held - (keep.reserve if keep else 0) < amount:
                raise Stop(ERR_FUNDS)
            self.move(s.source, s.target, amount)
        elif isinstance(s, IfStmt):
            inner = dict(env)
            for t in s.then if self.value(s.cond, env) else s.otherwise:
                self.statement(t, inner)

    def move(self, source, target, amount):
        total = self.field(target, "lamports") + amount
        if total > MAX:
            raise Stop(ERR_ARITHMETIC)
        if source:
            self.writes[self.at[source].at + 72] = self.field(source, "lamports") - amount
        self.writes[self.at[target].at + 72] = total

    # --- expressions; conditions come back as True or False, splitting the case if needed ---
    def number(self, value):
        """In code a result must fit u64. In rules it is just a number."""
        if self.checked and not (value >= 0 and value <= MAX):
            raise Stop(ERR_ARITHMETIC)
        return value

    def value(self, n, env, old=False):
        if isinstance(n, (A.IntLit, A.BoolLit)):
            return n.value
        if isinstance(n, A.Ident):
            return env[n.name](old) if callable(env[n.name]) else env[n.name]
        if isinstance(n, Field):
            return self.field(n.account, n.name, old)
        if isinstance(n, A.Unary):
            return not self.value(n.expr, env, old)
        if isinstance(n, A.BinOp):
            return self.binary(n, env, old)
        if isinstance(n, A.Compare):
            left = self.value(n.first, env, old)
            for op, right in n.ops:
                right = self.value(right, env, old)
                if not self.compare(op, left, right):
                    return False
                left = right
            return True
        if isinstance(n, A.If):
            if self.value(n.cond, env, old):
                return self.block(n.then, env, old)
            if isinstance(n.otherwise, A.Block):
                return self.block(n.otherwise, env, old)
            return None if n.otherwise is None else self.value(n.otherwise, env, old)
        if isinstance(n, A.Match):
            value = self.value(n.scrut, env, old)
            for pattern, arm in n.arms:
                if pattern.kind == "binding":
                    return self.value(arm, {**env, pattern.name: value}, old)
                if pattern.kind == "wildcard" or value == pattern.value:
                    return self.value(arm, env, old)
        if isinstance(n, A.Call):
            return self.call(n, env, old)
        raise Unproved(f"unsupported expression {type(n).__name__}")

    @staticmethod
    def compare(op, a, b):
        if isinstance(a, tuple):
            same = all(x == y for x, y in zip(a, b))
            return same if op == "==" else not same
        return bool({"==": lambda: a == b, "!=": lambda: a != b, "<": lambda: a < b, "<=": lambda: a <= b,
                     ">": lambda: a > b, ">=": lambda: a >= b}[op]())

    def binary(self, n, env, old):
        if n.op in ("&&", "||"):
            left = self.value(n.left, env, old)
            return left if left == (n.op == "||") else self.value(n.right, env, old)
        a, b = self.value(n.left, env, old), self.value(n.right, env, old)
        if n.op in "/%":
            return self.divide(a, b)[n.op == "%"]
        return self.number(a + b if n.op == "+" else a - b if n.op == "-" else a * b)

    def divide(self, a, b):
        if not self.checked and not (a >= 0 and b > 0):
            raise Unproved("a rule divides by zero or by a negative number")
        if b == 0:
            raise Stop(ERR_ARITHMETIC)
        q = a // b
        return q, a - q * b

    def call(self, n, env, old):
        if n.name == "old":
            return self.value(n.args[0], env, True)
        if n.name == "trap":
            raise Stop(ERR_ARITHMETIC)
        args = [self.value(a, env, old) for a in n.args]
        if n.name == "assert":
            if not args[0]:
                raise Stop(ERR_ARITHMETIC)
            return True
        if n.name == "muldiv":
            return self.number(self.divide(args[0] * args[1], args[2])[0])
        fn = self.program.functions[n.name]
        try:
            return self.block(fn.body, {"U64_MAX": MAX, **{p: v for (p, _), v in zip(fn.params, args)}}, old)
        except _Return as result:
            return result.value

    def block(self, block, env, old):
        env = dict(env)
        for s in block.stmts:
            if isinstance(s, A.Return):
                raise _Return(self.value(s.expr, env, old))
            value = self.value(s.expr, env, old)
            if isinstance(s, A.Let):
                env[s.name] = value
        return None if block.tail is None else self.value(block.tail, env, old)

    # --- rules ---
    def rule(self, expr, env):
        self.checked = False
        try:
            return bool(self.value(expr, env))
        except Stop:
            raise Unproved("a rule calls trap() or assert()") from None
        finally:
            self.checked = True

    def account_rule(self, name, rule, before=False):
        """An ``always`` rule about one account, before or after the instruction."""
        fields = [*dict(self.types[name].fields), "lamports", "available"]
        if not before and self.writes.get(self.at[name].data) == 0:
            return True  # the account was closed
        env = {"U64_MAX": MAX, **{f: (lambda old, f=f: self.field(name, f, old or before)) for f in fields}}
        return self.rule(rule.expr, env)


def meaning(program, src, sizes=SYSTEM_SIZES):
    """The whole program as a specification, over the given account layouts."""
    for ins in (layout for i in program.instructions for layout in layouts(i, sizes)):
        m = Meaning(program, ins, src)
        if m.matches():
            try:
                m.check_accounts()
                m.run()
                return Accept(m.writes)
            except Stop as stop:
                return Reject(stop.code)
    return Reject(ERR_NO_MATCH)


def _mentions(node, *names):
    if isinstance(node, (A.Call, A.Ident)) and node.name in names:
        return True
    items = vars(node).values() if isinstance(node, A.Node) else node if isinstance(node, (list, tuple)) else ()
    return any(_mentions(i, *names) for i in items)


def _mentions_old(node):
    return _mentions(node, "old")


def _anyone_sends(typ):
    """Anyone can add SOL to any account at any time, without calling the program."""
    return Instruction(name="anyone sends SOL to it", accounts=[("account", "mut", typ)], args=[("sent", "u64")],
                       outside=True)


# --- step 1: the bytes ---------------------------------------------------

def _divide_step(d):
    """Use the lemma about the shared division routine instead of re-running it."""
    def step(m):
        a, b, k = m.reg[6:9]
        for r in range(2, 10):
            m.reg[r] = None
        q = 0 if k == 0 else a * b // k
        fits = k != 0 and q <= MAX
        m.reg[0], m.reg[5] = (q, 0) if fits else (None, 1)
        return d.exits[0 if fits else 1]
    return step


def _check_divide_shell(build):
    """The few instructions around the proved division: entry test, flag and exit."""
    d, code = build.divider, Machine(build.elf, None).code
    if (code[d.entry] != (0x15, 8, d.overflow - d.entry - 1, 0) or d.start != d.entry + 1
            or d.exits != (d.done + 1, d.overflow + 1)
            or [code[i] for i in (d.done, d.exits[0], d.overflow, d.exits[1])]
            != [(0xb7, 5, 0, 0), (0x95, 0, 0, 0), (0xb7, 5, 0, 1), (0x95, 0, 0, 0)]):
        raise Unproved("the division routine does not have the expected shape")


def prove_bytes(build, sizes=SYSTEM_SIZES):
    cuts, lemmas = {}, {}
    if build.divider:
        d = build.divider
        _check_divide_shell(build)
        lemmas = amm_lemmas(build.elf, Divider(None, d.start, d.split, d.normal, d.done, d.overflow))
        cuts = {d.entry: _divide_step(d)}

    def check(path):
        machine = Machine(build.elf, Input(path))
        want = meaning(build.program, machine.input, sizes)
        compare(path, machine, machine.run(cuts=cuts), want)
    return {**explore(check), **({"lemmas": lemmas} if lemmas else {})}


# --- step 2: the rules ---------------------------------------------------

def rules_of(program):
    """Every (instruction, label, line, check) to prove; ``check(m)`` runs after success."""
    for ins in program.instructions:
        for rule in ins.ensures:
            yield ins, f"ensure {rule.text}", rule.line, lambda m, r=rule: m.rule(r.expr, m.scopes[r.after])
        for name, kind, typ in ins.accounts:
            if kind in ("mut", "new"):
                for rule in typ.rules:
                    if kind == "mut" or not _mentions_old(rule.expr):
                        yield (ins, f"always {rule.text} ({name}: {typ.name})", rule.line,
                               lambda m, n=name, r=rule: m.account_rule(n, r))


    for typ in program.accounts.values():
        for rule in typ.rules:
            if _mentions(rule.expr, "lamports", "available"):
                yield (_anyone_sends(typ), f"always {rule.text} ({typ.name})", rule.line,
                       lambda m, r=rule: m.account_rule("account", r))


def _run_with_assumptions(m):
    """Run one instruction from any state its accounts can be in. False if it does not apply."""
    for name, kind, typ in m.ins.accounts:
        for rule in typ.rules if kind in ("mut", "read") else ():
            if not _mentions_old(rule.expr) and not m.account_rule(name, rule, before=True):
                return False
    try:
        if not m.ins.outside:
            m.check_accounts()
        m.run()
    except Stop:
        return False
    return True


def prove_rule(build, ins, check, sizes=SYSTEM_SIZES):
    """None if proved for every layout in ``sizes``, otherwise (reason, example or None)."""
    return next(filter(None, (_prove_rule(build, layout, check) for layout in layouts(ins, sizes))), None)


def _prove_rule(build, ins, check):
    broken, succeeded = [], []

    def visit(path):
        m = Meaning(build.program, ins, Input(path))
        if _run_with_assumptions(m):
            succeeded.append(1)
            if not check(m):
                broken.append(path)
                raise Unproved("broken")
    try:
        explore(visit)
        # A rule about an instruction that always fails would hold for the wrong reason.
        return None if succeeded else ("this instruction can never succeed", None)
    except Unproved as error:
        if not broken:
            return str(error), None
    example = find_example(build, ins, check, broken[0])
    return ("there is an input that breaks it", example) if example else (
        "could not be decided: no proof and no breaking input found", None)


# --- rules about any number of calls -------------------------------------

# The checked version of lean/Once.lean. tests/test_program.py runs Lean on it and compares.
ONCE_SHA256 = "9b3f02b02d9f00b63e26f8cc924aaf5df0fdae038c8decd319403bd065c1aa8d"


class _After:
    """The input of the next call: the same accounts and data, as the last call left them."""

    def __init__(self, src, writes):
        self.src, self.writes, self.byte, self.pda = src, writes, src.byte, src.pda

    def word(self, off):
        return self.writes[off] if off in self.writes else self.src.word(off)


def _refuses_a_repeat(build, m):
    """Does the same call fail when it is sent again right away?"""
    again = _After(m.src, m.writes)
    if isinstance(m.src, Bytes):  # an example: ask the compiled program itself
        machine = Machine(build.elf, again)
        return machine.run()[0] != "exit" or machine.reg[0] != 0
    second = Meaning(build.program, m.ins, again)
    try:
        second.check_accounts()
        second.run()
    except Stop:
        return True
    return False


def prove_once(build, ins, rule, sizes=SYSTEM_SIZES):
    """No value of ``rule.arg`` is accepted twice for the same account. Returns the result's fields.

    One field of the account has to act as a counter. Z3 proves two facts about it:

    * this instruction only succeeds when  field before <= value < field after
    * nothing else lowers the field, or closes the account

    ``lean/Once.lean`` proves, for every program and any number of calls, that these two
    facts are enough. Other instructions cannot touch the account at all: its tag makes
    ``new`` and every other account type refuse it.
    """
    program, typ = build.program, next(t for n, _, t in ins.accounts if n == rule.account)
    tags = [t.tag for t in program.accounts.values()]
    if 0 in tags or len(set(tags)) != len(tags):
        return {"status": "not proved", "reason": "two account types cannot be told apart"}

    failure = prove_rule(build, ins, lambda m: _refuses_a_repeat(build, m), sizes)
    if failure and failure[1]:
        return {"status": "broken", "reason": "the same call works twice in a row", "example": failure[1]}

    def closed(m, name):
        return m.writes.get(m.at[name].data) == 0

    def counts(m, f):
        value = m.arguments()[rule.arg]
        return not closed(m, rule.account) and m.field(rule.account, f, True) <= value < m.field(rule.account, f)

    why = None
    for f in [n for n, t in typ.fields if t == "u64"]:
        if prove_rule(build, ins, lambda m: bool(counts(m, f)), sizes):
            continue
        facts = [f"{ins.name}: old({rule.account}.{f}) <= {rule.arg} < {rule.account}.{f}"]
        for other in program.instructions:
            for name, kind, t in other.accounts:
                if kind != "mut" or t is not typ or (other is ins and name == rule.account):
                    continue
                failure = prove_rule(build, other, lambda m: not closed(m, name), sizes)
                reason = f"{other.name} can close {name}, and a new {typ.name} at the same address would accept old values"
                if not failure:
                    failure = prove_rule(build, other, lambda m: bool(m.field(name, f) >= m.field(name, f, True)), sizes)
                    reason = f"{other.name} can lower {name}.{f}, and old values would work again"
                if failure:
                    if not failure[1]:
                        reason = f"could not show that {other.name} leaves {name}.{f} alone or raises it: {failure[0]}"
                    why = why or {"status": "not proved", "reason": reason, **({"example": failure[1]} if failure[1] else {})}
                    break
                facts.append(f"{other.name}: {name}.{f} >= old({name}.{f})")
            else:
                continue
            break
        else:
            return {"status": "proved", "counter": f, "facts": facts, "theorem": "Crust.Once.never_twice",
                    "theorem_sha256": ONCE_SHA256}
    return why or {"status": "not proved",
                   "reason": f"no field of {typ.name} counts past {rule.arg}; for example, "
                             f"'require {rule.arg} == {rule.account}.next;' and then add 1 to it"}


class Bytes:
    """A concrete input. Words that were not given are zero."""

    def __init__(self, words):
        self.words = words

    def word(self, off):
        return self.words.get(off, 0)

    def byte(self, off):
        return self.word(off & ~7) >> 8 * (off & 7) & 255

    def pda(self, seed, program):
        address, bump = find_address(struct.pack("<4Q", *seed), struct.pack("<4Q", *program))
        return [*struct.unpack("<4Q", address), bump]


def find_address(seed, program):
    """Solana's derived address for one seed: the first hash that is not a point on the ed25519 curve."""
    p = 2**255 - 19
    d = -121665 * pow(121666, -1, p) % p
    for bump in range(255, -1, -1):
        digest = hashlib.sha256(seed + bytes([bump]) + program + b"ProgramDerivedAddress").digest()
        y = int.from_bytes(digest, "little") & (1 << 255) - 1
        square = (y * y - 1) * pow(d * y * y + 1, -1, p) % p
        if square and pow(square, (p - 1) // 2, p) != 1:
            return digest, bump
    raise ValueError("no derived address")


def complete(program, ins, words):
    """Fill in the parts of an input that make the instruction apply."""
    m = Meaning(program, ins, Bytes({}))
    raw = {0: len(ins.accounts), m.ix: ins.size, m.ix + 8: ins.tag, **words}
    owner = [int.from_bytes(bytes([7] * 8), "little")] * 4
    for i, (name, kind, typ) in enumerate(ins.accounts):
        a = m.at[name]
        raw[a.at] = 255 | (kind in SIGNS) << 8 | (kind in WRITES) << 16
        raw[a.at + 80] = a.data_len
        if kind == "token_program":
            raw.update({a.key() + 8 * k: w for k, w in enumerate(TOKEN_PROGRAM)})
        if kind in TOKENS:
            raw.update({a.owner() + 8 * k: w for k, w in enumerate(TOKEN_PROGRAM)})
            raw[a.data + 104] = raw.get(a.data + 104, 0) % (1 << 32) + (1 << 32)
        if kind not in ("system", "token_program") and not any(a.key() + k in words for k in range(0, 32, 8)):
            raw[a.key()] = i + 1
        if typ:
            raw[a.data] = 0 if kind == "new" else typ.tag
            for k in range(4):
                raw[a.owner() + 8 * k] = raw[m.ix + 8 + ins.size + 8 * k] = owner[k]
    real = Meaning(program, ins, Bytes(raw))
    keys = {name: (real.at[name].data + 32, holder) for name, holder in ins.holders.items()}
    keys.update({n: (real.at[n].key(), n[:-len(authority_name(""))]) for n, kind, _ in ins.accounts if kind == "authority"})
    for at, holder in keys.values():
        raw.update({at + 8 * k: w for k, w in enumerate(real.holder_key(holder))})
    return raw


def breaks(build, ins, check, words):
    """Does the compiled program accept this input and break the rule?"""
    src = Bytes(complete(build.program, ins, words))
    m = Meaning(build.program, ins, src)
    if not _run_with_assumptions(m) or check(m):
        return None
    if ins.outside:
        return m
    machine = Machine(build.elf, src)
    kind, _ = machine.run()
    if kind != "exit" or machine.reg[0] != 0:
        return None
    return m if all(machine.final(k) == v for k, v in m.writes.items()) else None


def find_example(build, ins, check, path):
    for bound in (10, 10_000, MAX):
        solver, var = z3.Solver(), {}
        solver.set("timeout", 4000)

        def term(p):
            total = z3.IntVal(0)
            for m, c in p.items():
                t = z3.IntVal(c)
                for name in m:
                    if name not in var:
                        var[name] = z3.Int(name)
                        solver.add(var[name] >= 0, *([var[name] <= bound] if name.startswith("in") else []))
                    t = t * var[name]
                total = total + t
            return total
        for fact in path.facts:
            if any(fact):
                bounds = len(fact) == 2 and fact.get(()) == MAX
                if not bounds:
                    solver.add(term(fact) >= 0)
        if solver.check() == z3.sat:
            model = solver.model()
            words = {int(n[2:]): model.eval(v, True).as_long() for n, v in var.items() if n.startswith("in")}
            found = breaks(build, ins, check, words)
            if found:
                return describe(found)
    rng = random.Random(1)
    offsets = [int(n[2:]) for n in path.names if n.startswith("in")]
    for _ in range(3000):
        words = {o: rng.choice((0, 1, 2, 3, 999, 1000, MAX, rng.randrange(1 << rng.randrange(1, 65)))) for o in offsets}
        found = breaks(build, ins, check, words)
        if found:
            return describe(found)
    return None


def describe(m):
    """The breaking input and its effect, using the author's names."""
    show = lambda v: "0x" + b"".join(struct.pack("<Q", w) for w in v).hex() if isinstance(v, tuple) else v
    out = {"values": {n: show(m.scopes[0][n]) for n, _ in m.ins.args}, "before": {}, "after": {}}
    moves = {m.at[n].at + 72 for n, _, _ in m.ins.accounts} & set(m.writes)
    for name, kind, typ in m.ins.accounts:
        if kind in TOKENS:
            out["before"][f"{name}.amount"] = m.field(name, "amount", True)
            out["after"][f"{name}.amount"] = m.field(name, "amount")
        if moves and kind not in ("system", "token_program", "authority", *TOKENS):
            out["before"][f"{name}.lamports"] = m.field(name, "lamports", True)
            out["after"][f"{name}.lamports"] = m.field(name, "lamports")
        if typ:
            for f, _ in typ.fields:
                if kind != "new":
                    out["before"][f"{name}.{f}"] = show(m.field(name, f, True))
                if kind != "read":
                    out["after"][f"{name}.{f}"] = show(m.field(name, f))
    return out


def prove_program(source, build=None, network="both"):
    """Compile and prove. ``status`` is "proved" only if the bytes and every rule are.

    The proof covers the layouts of the compile-time ``network`` target, and the
    receipt names it: a "devnet" proof says nothing about the mainnet layout.
    A ``build`` passed in must have been compiled for the same target.
    """
    start = time.time()
    sizes = network_sizes(network)
    build = build or compile_program(source, network)
    row = {"schema": "crust/program-proof/v1", "program": build.program.name, "network": network,
           "source_sha256": hashlib.sha256(source.encode()).hexdigest(),
           "elf_sha256": hashlib.sha256(build.elf).hexdigest(), "elf_bytes": len(build.elf),
           "bytes": {"status": "proved"}, "rules": [], "limits": LIMITS_PROGRAM}
    try:
        row["bytes"].update(prove_bytes(build, sizes))
    except Unproved as error:
        row["bytes"] = {"status": "not proved", "reason": str(error)}
    for ins, label, line, check in rules_of(build.program):
        result = {"instruction": ins.name, "rule": label, "line": line, "status": "proved"}
        failure = prove_rule(build, ins, check, sizes)
        if failure:
            reason, example = failure
            result.update(status="broken" if example else "not proved", reason=reason,
                          **({"example": example} if example else {}))
        row["rules"].append(result)
    for ins in build.program.instructions:
        for rule in ins.once:
            row["rules"].append({"instruction": ins.name, "rule": f"once {rule.text}", "line": rule.line,
                                 **prove_once(build, ins, rule, sizes)})
    ok = row["bytes"]["status"] == "proved" and all(r["status"] == "proved" for r in row["rules"])
    row.update(status="proved" if ok else "not proved", seconds=round(time.time() - start, 1))
    return row


def report(row, filename="program"):
    """The result in plain text."""
    out = [f"{'proved' if row['bytes']['status'] == 'proved' else 'NOT PROVED':10}  the compiled bytes do what the source says"
           + (f": {row['bytes']['reason']}" if "reason" in row["bytes"] else "")]
    for r in row["rules"]:
        out.append(f"{'proved' if r['status'] == 'proved' else r['status'].upper():10}  {r['instruction']}: {r['rule']}")
        if r["status"] == "proved":
            continue
        out.append(f"            {filename}:{r['line']}: {r['reason']}")
        for title, values in r.get("example", {}).items():
            if values:
                out.append(f"            {title}: " + ", ".join(f"{k} = {short(v)}" for k, v in values.items()))
    if not row["rules"]:
        out.append("            no rules written: add 'ensure', 'always' or 'once' to say what must hold")
    done = sum(r["status"] == "proved" for r in row["rules"])
    out.append(f"{row['program']}: {row['status'].upper()}. {done} of {len(row['rules'])} rules, "
               f"{row['elf_bytes']} bytes, {row['seconds']} s")
    return "\n".join(out)


def short(value):
    """Keys are long, and an example rarely turns on more than their first bytes."""
    return f"{value[:10]}…" if isinstance(value, str) and len(value) > 12 else value


LIMITS_PROGRAM = [
    "Proves the compiled instructions against the meaning of the source, and the rules written in it.",
    "A rule you did not write is not checked.",
    "A 'once' rule holds for as long as the account exists. Lean checks the step from single calls to any number of "
    "calls; that the two proved facts are the ones the theorem asks for is read off by hand.",
    *LIMITS[1:],
]
