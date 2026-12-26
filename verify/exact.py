"""Exact-integer symbolic execution of sBPF programs.

``verify.sbpf`` hands Z3 64-bit words, which stalls on multiply and divide.
Here every value is a polynomial with integer coefficients over unknowns, so
products and quotients stay exact, and Z3 only refutes linear facts about the
monomials.

How a proof is built:

* ``run`` interprets the program. Python integers and ``Sym`` values take the
  same code path, so the interpreter can also be run on concrete inputs.
* Comparing two ``Sym`` values asks the current ``Path`` which answers are
  possible and explores each of them. "Possible" is an over-approximation: a
  branch is dropped only when Z3 refutes it.
* Machine words wrap at 2^64 explicitly. Nothing is assumed not to overflow.
* The specification is ordinary Python run on the same symbols.

Anything outside the model raises ``Unproved``. It is never read as a proof.
"""
import struct
from math import gcd

import z3

W = 1 << 64
MAX = W - 1
INPUT = 0x4_0000_0000
STACK = 0x2_0000_0000 + 0x1000
SOL_LOG = 0x207559BD
SOL_INVOKE_SIGNED = 0xA22B9C85
SOL_FIND_PDA = 0x48504A38
# TokenkegQfeZyiNwAJbNbGKPFXCWuBvf9Ss623VQ5DA
TOKEN_PROGRAM = struct.unpack("<4Q", bytes.fromhex("06ddf6e1d765a193d9cbe146ceeb79ac1cb485ed5f5b37913a8cf5857eff00a9"))


class Unproved(Exception):
    """The program left the model, or a goal could not be established."""


class Impossible(Exception):
    """No input takes this path: one of its choices contradicts what was known before it."""


# --- polynomials ---------------------------------------------------------
# {sorted tuple of unknown names: coefficient}; () is the constant term.

def _padd(p, q, k=1):
    r = dict(p)
    for m, c in q.items():
        c = r.get(m, 0) + k * c
        if c:
            r[m] = c
        else:
            r.pop(m, None)
    return r


def _pmul(p, q):
    r = {}
    for m, c in p.items():
        for n, d in q.items():
            key = tuple(sorted(m + n))
            v = r.get(key, 0) + c * d
            if v:
                r[key] = v
            else:
                r.pop(key, None)
    return r


def _const(p):
    """The integer value of a constant polynomial, else None."""
    return p.get((), 0) if not p or (len(p) == 1 and () in p) else None


def _tight(p):
    """An integer-equivalent form of p >= 0: divide by the common factor, round down."""
    g = gcd(*(c for m, c in p.items() if m))
    if g < 2:
        return p
    return {m: c // g for m, c in p.items() if c // g}


_CONSTRAINTS = {}  # Z3 terms are the same on every path, and building them dominates replay
_NAMES = {}


def named(kind, *definition):
    """One name per definition, so that a fact about a derived unknown means the same on every path."""
    return f"{kind}{_NAMES.setdefault((kind, *definition), len(_NAMES))}"


class Path:
    """One line of execution: the facts known on it and the choices made.

    ``region`` says which inputs this path is about: facts that hold for them, each as the terms of a sum that is not
    negative. When a question comes up that the region answers, that is the answer. A new question that has two possible
    answers is followed with one, and the region with the other goes to ``todo``. So the regions always cover every input,
    in whatever order the questions come.

    A ``light`` path leaves out the slow last resorts and has a short time limit. It then follows a case that more effort
    could have ruled out, and notes that choice in ``doubts``. With full effort those choices are checked again.
    """

    def __init__(self, region=(), doubts=(), light=False):
        self.region, self.taken, self.todo = frozenset(region), [], []
        self.light, self.doubts, self.gave_up = light, set(doubts), False
        self.solver = z3.SolverFor("QF_LRA")
        self.solver.set("timeout", 1_500 if light else 20_000)
        self.vars, self.facts, self.floors = {}, [], {}
        self.names, self.meaning = set(), {}  # meaning: how each derived unknown is computed
        self.linear, self.products, self.queries = {}, {}, 0
        self.known = set()  # facts already established, to answer a repeated question at once
        self.curved = set()  # unknowns that depend on a product of others

    # unknowns are non-negative integers
    def fresh(self, name, below=W):
        if name in self.names:
            raise ValueError(f"unknown {name} already exists")
        self.names.add(name)
        s = Sym(self, {(name,): 1})
        self.assume(s.p)
        if below is not None:
            self.assume(_padd({(): below - 1}, s.p, -1))
        return s

    def _holds(self, p):
        """The Z3 constraint p >= 0, with a variable per monomial."""
        for m in p:
            if m and m not in self.vars:
                self.vars[m] = z3.Real("*".join(m))
                if len(m) > 1:  # product of non-negative unknowns
                    self.solver.add(self.vars[m] >= 0)
        key = frozenset(p.items())
        if key not in _CONSTRAINTS:
            if len(_CONSTRAINTS) > 200_000:
                _CONSTRAINTS.clear()
            terms = [z3.RealVal(c) * self.vars[m] if m else z3.RealVal(c) for m, c in p.items()]
            _CONSTRAINTS[key] = (z3.Sum(terms) if terms else z3.RealVal(0)) >= 0
        return _CONSTRAINTS[key]

    def assume(self, p):
        """Record the fact p >= 0."""
        p = _tight(p)
        self.solver.add(self._holds(p))
        self.known.add(frozenset(p.items()))
        self.facts.append(p)
        if max(map(len, p), default=0) == 1:
            key = frozenset((m, c) for m, c in p.items() if m)
            if p.get((), 0) < self.linear.get(key, {}).get((), W * W):  # keep the strongest bound
                self.linear[key] = p

    def _refuted(self, p):
        """True only if p >= 0 contradicts the facts, even over the reals."""
        p = _tight(p)
        c = _const(p)
        if c is not None:
            return c < 0
        self.queries += 1
        answer = self.solver.check(self._holds(p))
        self.gave_up |= answer == z3.unknown
        return answer == z3.unsat

    def _relevant(self, p):
        """Linear facts connected to an unknown that occurs in a product, if ``p`` is too."""
        seen = {a for m in self.vars if len(m) > 1 for a in m}
        rest, picked, grew = [({a for m in f for a in m}, f) for f in self.linear.values()], [], True
        while grew:
            grew, later = False, []
            for names, f in rest:
                if names & seen:
                    picked.append(f)
                    grew, seen = True, seen | names
                else:
                    later.append((names, f))
            rest = later
        return picked if any(a in seen for m in p for a in m) else []

    def _saturate(self, p):
        """Add products of two known linear facts whose monomials all occur already."""
        added, facts = False, self._relevant(p)
        for i, f in enumerate(facts):
            for g in facts[:i + 1]:
                key = (id(f), id(g))
                if key not in self.products:
                    q = _pmul(f, g)
                    if all(m in self.vars for m in q if len(m) > 1):
                        self.products[key] = f, g  # keeps both alive, so ids stay unique
                        self.solver.add(self._holds(q))
                        added = True
        return added

    def _refuted_with_products(self, p):
        """Last resort: multiply facts and the hypothesis p >= 0 pairwise, for this query only."""
        facts = self._relevant(p)
        if not facts:
            return False
        if max(map(len, p)) == 1:
            facts.append(p)
        known = dict(self.vars)
        self.solver.push()
        try:
            for i, f in enumerate(facts):
                for g in facts[:i + 1]:
                    self.solver.add(self._holds(_pmul(f, g)))
            return self._refuted(p)
        finally:
            self.solver.pop()
            self.vars = known

    def _deep(self, p):
        """Could a product of facts say anything about p?"""
        return any(len(m) > 1 or any(a in self.curved for a in m) for m in p)

    def refuted(self, p):
        if self._refuted(p) or (self._saturate(p) and self._refuted(p)):
            return True
        if _const(p) is not None:
            return False
        if self.light and not self._deep(p):
            self.gave_up = True
            return False
        return self._refuted_with_products(p)

    def nonneg(self, p):
        """Decide p >= 0, exploring both answers when both remain possible."""
        c = _const(p)
        if c is not None:
            return c >= 0
        no = _padd({(): -1}, p, -1)  # p <= -1
        yes_key, no_key = (frozenset(_tight(q).items()) for q in (p, no))
        if yes_key in self.known:
            return True
        if no_key in self.known:
            return False
        self.gave_up = False
        if yes_key in self.region or no_key in self.region:
            answer = yes_key in self.region
            if not self.light and (yes_key if answer else no_key) in self.doubts and self.refuted(p if answer else no):
                raise Impossible
        elif self._refuted(p):  # the cheap question for both answers, before the expensive one for either
            answer = False
        elif self._refuted(no):
            answer = True
        elif self.refuted(p):
            answer = False
        elif self.refuted(no):
            answer = True
        else:
            answer = True
            if self.gave_up:
                self.doubts |= {yes_key, no_key}
            self.todo.append((self.region.union(self.taken, (no_key,)), frozenset(self.doubts)))
        self.taken.append(yes_key if answer else no_key)
        self.assume(p if answer else no)
        return answer

    def floor(self, a, d):
        """The exact floor(a / d) for a >= 0 and d > 0, as one shared unknown."""
        ca, cd = _const(a), _const(d)
        if ca is not None and cd is not None:
            return {(): ca // cd} if ca // cd else {}
        g = gcd(*a.values(), *d.values())
        if g > 1:  # floor(ga / gd) = floor(a / d)
            a, d = ({m: c // g for m, c in p.items()} for p in (a, d))
        if _const(d) == 1:
            return a
        key = (frozenset(a.items()), frozenset(d.items()))
        if key not in self.floors:
            if not self.refuted(_padd({(): -1}, a, -1)) or not self.refuted(_padd({}, d, -1)):
                raise Unproved("division needs a non-negative dividend and a positive divisor")
            above = {(): -1}
            if self.refuted(_padd(a, d, -1)):  # a < d
                self.floors[key] = {}
                return {}
            if cd is None:
                cd = _const(d)
            if cd:  # a = d * whole + rest with 0 <= rest < d
                whole = {m: c // cd for m, c in a.items() if c % cd == 0}
                rest = {m: c for m, c in a.items() if c % cd}
                if whole and rest and self.refuted(_padd({(): -1}, rest, -1)) and self.refuted(_padd(rest, d, -1)):
                    self.floors[key] = whole
                    return whole
            one = self.refuted(_padd(_padd(d, a, -1), above))  # a >= d
            if one and self.refuted(_padd(a, d, -2)):  # a < 2d
                self.floors[key] = {(): 1}
                return {(): 1}
            name = named("q", *key)
            q = self.fresh(name, None).p
            self.meaning[name] = "floor", a, d
            if not cd or self._deep(a):
                self.curved.add(name)
            rest = _padd(a, _pmul(q, d), -1)
            self.assume(rest)
            self.assume(_padd(_padd(d, rest, -1), above))
            if one:
                self.assume(_padd(q, above))
            self.floors[key] = q
        return self.floors[key]


    def _has_bitwise(self, p, seen=None):
        seen = set() if seen is None else seen
        for m in p:
            for name in m:
                if name in seen:
                    continue
                seen.add(name)
                info = self.meaning.get(name)
                if not info:
                    continue
                if info[0] in ("and", "or", "xor"):
                    return True
                if info[0] == "floor" and (self._has_bitwise(info[1], seen) or self._has_bitwise(info[2], seen)):
                    return True
        return False

    def _fits_u64(self, p):
        """True if the exact integer polynomial p is proved to satisfy 0 <= p < W on this path."""
        c = _const(p)
        if c is not None:
            return 0 <= c < W
        return self.refuted(_padd({(): -1}, p, -1)) and self.refuted(_padd(p, {(): -W}))

    def bitwise_equal(self, a, b):
        """Fallback: the same values as 64-bit bit-vectors, under the facts already assumed on this path.

        Only applies when at least one operand depends on bitwise operations, and both operands
        plus every sub-expression converted to a 64-bit bit-vector are independently proved to fit
        in [0, 2**64 - 1], preserving exact integer equality.
        Used only when the linear check cannot decide. A failure here leaves the result unproved.
        """
        pa, pb = _poly(a), _poly(b)
        if not (self._has_bitwise(pa) or self._has_bitwise(pb)):
            return False
        try:
            if not (self._fits_u64(pa) and self._fits_u64(pb)):
                return False
            left, right = self._bv(a), self._bv(b)
        except Unproved:
            return False
        if left is None or right is None:
            return False
        solver = z3.Solver()
        solver.set("timeout", 5000)
        for fact in self._bv_facts():
            solver.add(fact)
        solver.add(left != right)
        return solver.check() == z3.unsat

    def _bv_facts(self):
        facts = []
        for p in getattr(self, "facts", ()):
            term = self._int_poly(p)
            if term is not None:
                facts.append(term >= 0)
        return facts

    def _bv_poly(self, p):
        total = z3.BitVecVal(0, 64)
        for m, c in p.items():
            term = z3.BitVecVal(c % W, 64)
            for name in m:
                bv = self._bv_name(name)
                if bv is None:
                    return None
                term = term * bv
            total = total + term
        return total

    def _bv(self, x):
        if isinstance(x, int):
            return z3.BitVecVal(x % W, 64)
        if isinstance(x, Sym):
            return self._bv_poly(x.p)
        return None

    def _int_poly(self, p):
        total = 0
        for m, c in p.items():
            term = c
            for name in m:
                bv = self._bv_name(name)
                if bv is None:
                    return None
                term = term * z3.BV2Int(bv, is_signed=False)
            total = total + term
        return total

    def _bv_name(self, name):
        info = self.meaning.get(name)
        if not info:
            if not self._fits_u64({(name,): 1}):
                return None
            return z3.BitVec(name, 64)
        kind = info[0]
        if kind in ("and", "or", "xor"):
            if not (self._fits_u64(info[1]) and self._fits_u64(info[2])):
                return None
            a, b = self._bv_poly(info[1]), self._bv_poly(info[2])
            if a is None or b is None:
                return None
            return {"and": a & b, "or": a | b, "xor": a ^ b}[kind]
        if kind == "floor":
            if not (self._fits_u64(info[1]) and self._fits_u64(info[2])):
                return None
            a, d = self._bv_poly(info[1]), self._bv_poly(info[2])
            if a is None or d is None:
                return None
            return z3.UDiv(a, d)
        return None

    def equal(self, a, b):
        """Prove a == b on this path."""
        d = _padd(_poly(a), _poly(b), -1)
        g = gcd(*d.values())
        d = {m: c // g for m, c in d.items()}
        if not d or (self.refuted(_padd(d, {(): -1})) and self.refuted(_padd(_padd({}, d, -1), {(): -1}))):
            return True
        return self.bitwise_equal(a, b)


def _poly(x):
    if isinstance(x, Sym):
        return x.p
    return {(): int(x)} if x else {}


class Sym:
    """An exact integer that depends on unknowns. Comparisons branch the path."""
    __slots__ = ("path", "p")
    __hash__ = None

    def __init__(self, path, p):
        self.path, self.p = path, p

    def _new(self, p):
        c = _const(p)
        return Sym(self.path, p) if c is None else c

    def __add__(self, o):
        return self._new(_padd(self.p, _poly(o)))
    __radd__ = __add__

    def __sub__(self, o):
        return self._new(_padd(self.p, _poly(o), -1))

    def __rsub__(self, o):
        return self._new(_padd(_poly(o), self.p, -1))

    def __mul__(self, o):
        return self._new(_pmul(self.p, _poly(o)))
    __rmul__ = __mul__

    def __floordiv__(self, o):
        return self._new(self.path.floor(self.p, _poly(o)))

    def __rfloordiv__(self, o):
        return self._new(self.path.floor(_poly(o), self.p))

    def __mod__(self, o):
        return self - (self // o) * o

    def __rmod__(self, o):
        return o - (o // self) * self

    def __and__(self, o):
        if not isinstance(o, int) or o < 0:
            return _bitop("and", self, o)
        total, low = 0, 0
        while o >> low:  # one run of ones at a time
            if not o >> low & 1:
                low += 1
                continue
            high = low
            while o >> high & 1:
                high += 1
            part = self // (1 << low) % (1 << high - low)
            total = total + (_flag(part) if low else part) * (1 << low)
            low = high
        return total
    __rand__ = __and__

    def __or__(self, o):
        return _or(self, o)
    __ror__ = __or__

    def __xor__(self, o):
        return _xor(self, o)
    __rxor__ = __xor__

    def __invert__(self):
        return W - 1 - self

    def __ge__(self, o):
        return self.path.nonneg((self - o).p if isinstance(self - o, Sym) else _poly(self - o))

    def __le__(self, o):
        return self.path.nonneg(_poly(o - self))

    def __gt__(self, o):
        return self.path.nonneg(_poly(self - o - 1))

    def __lt__(self, o):
        return self.path.nonneg(_poly(o - self - 1))

    def __eq__(self, o):
        return self >= o and self <= o

    def __ne__(self, o):
        return not self == o

    def __bool__(self):
        return self != 0


# --- the machine ---------------------------------------------------------

ALU = {0x0f: "add", 0x1f: "sub", 0x2f: "mul", 0x3f: "div", 0x4f: "or", 0x5f: "and",
       0x6f: "lsh", 0x7f: "rsh", 0x9f: "mod", 0xaf: "xor"}
JMP = {0x1d: "eq", 0x5d: "ne", 0x2d: "gt", 0x3d: "ge", 0xad: "lt", 0xbd: "le", 0xcd: "slt", 0x7d: "sge"}


def _twos(p):
    """Largest power of two dividing every coefficient."""
    k = 64
    for c in p.values():
        k = min(k, (c & -c).bit_length() - 1)
    return k


def _or(a, b):
    if isinstance(a, int) and isinstance(b, int):
        return a | b
    if not isinstance(a, Sym) and a == 0:
        return b
    if not isinstance(b, Sym) and b == 0:
        return a
    path = (a if isinstance(a, Sym) else b).path
    for hi, lo in ((a, b), (b, a)):  # no shared bits: or is addition
        if path.refuted(_padd(_poly(lo), {(): -(1 << _twos(_poly(hi)))})):
            return a + b
    name = named("or", frozenset(frozenset(_poly(x).items()) for x in (a, b)))
    if name in path.names:
        return Sym(path, {(name,): 1})
    o = path.fresh(name)  # max(a, b) <= a | b <= a + b
    path.meaning[name] = "or", _poly(a), _poly(b)
    for p in (_padd(o.p, _poly(a), -1), _padd(o.p, _poly(b), -1), _padd(_poly(a + b), o.p, -1)):
        path.assume(p)
    return o


def _bitop(kind, a, b):
    """A named unknown for a bitwise result, with 0 <= result and result bounded by the operands."""
    if isinstance(a, int) and isinstance(b, int):
        return {"and": a & b, "or": a | b, "xor": a ^ b}[kind]
    path = (a if isinstance(a, Sym) else b).path
    key = frozenset(frozenset(_poly(x).items()) for x in (a, b))
    name = named(kind, key)
    if name in path.names:
        return Sym(path, {(name,): 1})
    o = path.fresh(name)
    path.meaning[name] = kind, _poly(a), _poly(b)
    path.assume(o.p)  # result >= 0
    if kind == "and":
        for x in (a, b):
            path.assume(_padd(_poly(x), o.p, -1))  # result <= each operand
    elif kind == "or":
        for x in (a, b):
            path.assume(_padd(o.p, _poly(x), -1))
        path.assume(_padd(_poly(a + b), o.p, -1))
    else:
        path.assume(_padd(_poly(a + b), o.p, -1))
        path.assume(_padd({(): W - 1}, o.p, -1))
    return o


def _xor(a, b):
    if isinstance(a, int) and isinstance(b, int):
        return a ^ b
    if (isinstance(b, int) and b == W - 1) or (isinstance(a, int) and a == W - 1):
        x = a if not (isinstance(a, int) and a == W - 1) else b
        return W - 1 - x
    if isinstance(a, int) or isinstance(b, int):
        c, x = (a, b) if isinstance(a, int) else (b, a)
        if isinstance(x, Sym) and c >= 0:
            return _or(x, c) - (x & c)
    return _bitop("xor", a, b)


def _flag(x):

    """The same number, with a case of its own for 1. Facts are refuted over the reals, where a flag could be 1.004."""
    return 1 if x == 1 else x


def alu(op, a, b):
    if op == "add":
        r = a + b
        return r - W if r >= W else r
    if op == "sub":
        return a - b if a >= b else a - b + W
    if op == "mul":
        r = a * b  # a case of its own if it fits, since the program may check afterwards that it did
        return r if r < W else r % W
    if op == "div":
        return a // b
    if op == "mod":
        return a % b
    if op == "or":
        return _or(a, b)
    if op == "and":
        if isinstance(a, int) and isinstance(b, int):
            return a & b
        if isinstance(b, int) and b >= 0:
            return a & b
        if isinstance(a, int) and a >= 0:
            return b & a
        return _bitop("and", a, b)
    if op == "xor":
        return _xor(a, b)
    if not isinstance(b, int):
        raise Unproved("shift by an unknown amount")
    return a // (1 << (b & 63)) if op == "rsh" else (a * (1 << (b & 63))) % W


def compare(op, a, b):
    if op in ("slt", "sge"):  # the top bit counts as minus 2^63
        a, b = (v - W if v >= 1 << 63 else v for v in (a, b))
        return bool(a < b) == (op == "slt")
    return bool({"eq": lambda: a == b, "ne": lambda: a != b, "gt": lambda: a > b,
                 "ge": lambda: a >= b, "lt": lambda: a < b, "le": lambda: a <= b}[op]())


class Input:
    """Program input whose every 8-byte word is an arbitrary unknown."""

    def __init__(self, path, cases=None):
        """``cases`` maps an offset to values worth a case of their own once someone asks for a byte there."""
        self.path, self.first, self.derived, self.cases = path, {}, {}, dict(cases or {})

    def word(self, off):
        if off % 8 or not 0 <= off < 1 << 20:
            raise Unproved(f"input read at offset {off}")
        if off not in self.first:
            self.first[off] = self.path.fresh(f"in{off}")
        return self.first[off]

    def pda(self, seed, program):
        """The address and bump derived from a list of seeds: unknown, but the same every time."""
        key = str([[sorted(_poly(w).items()) for w in part] for part in (*seed, program)])
        if key not in self.derived:
            self.derived[key] = [self.path.fresh(f"{named('pda', key)}_{k}", 256 if k == 4 else W) for k in range(5)]
        return self.derived[key]

    def split(self, off, values):
        """Case split: on some paths the word is one of ``values`` and becomes that constant. Where it is not, the code that
        compares whole words is about to give up, so the words after it need no split."""
        word = self.word(off)
        for v in values:
            if word == v:
                self.first[off] = v
                return
        if values:
            self.cases.clear()

    def byte(self, off):
        self.split(off & ~7, self.cases.pop(off & ~7, ()))
        return (self.word(off & ~7) // (1 << 8 * (off & 7))) % 256


class Machine:
    FRAME = STACK

    def __init__(self, elf, source):
        """``source`` supplies the initial input: ``word(offset)`` and ``byte(offset)``."""
        self.code, self.entry, self.rodata = load(elf)
        self.input, self.stores, self.stack, self.logs, self.calls = source, {}, {}, [], []
        self.derived = []  # addresses derived so far: (seed pointer, bump pointer, words)
        self.reg = [0] * 11
        self.reg[1], self.reg[10] = INPUT, STACK

    def final(self, off):
        return self.stores[off] if off in self.stores else self.input.word(off)

    def _read(self, addr, size):
        if not isinstance(addr, int):
            raise Unproved("read at an unknown address")
        if addr >= INPUT:
            off = addr - INPUT
            if size == 1:
                if off & ~7 in self.stores:
                    raise Unproved("byte read of a word the program wrote")
                return self.input.byte(off)
            if size == 2:
                if off % 8 or off in self.stores:
                    raise Unproved("only the first half-word of an input word is modelled")
                return self.input.byte(off) + 256 * _flag(self.input.byte(off + 1))
            if size == 4:
                if off % 8 > 4:
                    raise Unproved("only four bytes inside one input word are modelled")
                return self.final(off & ~7) // (1 << 8 * (off % 8)) % (1 << 32)
            return self.final(off)
        if size == 8 and addr in self.stack:
            return self.stack[addr]
        raise Unproved(f"read of memory the program never wrote at {addr:#x}")

    def _write(self, addr, value):
        if not isinstance(addr, int) or addr % 8:
            raise Unproved("write at an unknown or unaligned address")
        if INPUT <= addr < INPUT + (1 << 20):
            self.stores[addr - INPUT] = value
        elif STACK - 0x1000 <= addr < STACK:
            self.stack[addr] = value
        else:
            raise Unproved(f"write outside the input and stack at {addr:#x}")

    def _log(self):
        addr, size = self.reg[1], self.reg[2]
        if not (isinstance(addr, int) and isinstance(size, int)):
            raise Unproved("log of an unknown message")
        for base, data in self.rodata:
            if base <= addr and addr + size <= base + len(data):
                self.logs.append(data[addr - base:addr - base + size])
                self.reg[0] = 0
                for r in range(1, 6):  # caller-saved registers do not survive a syscall
                    self.reg[r] = None
                return
        raise Unproved("log of memory outside the read-only data")

    def _surely(self, value, want, what):
        """The value is ``want`` on this path, or the call is outside the model."""
        same = value.path.equal(value, want) if isinstance(value, Sym) else value == want
        if not same:
            raise Unproved(f"call to another program: {what}")

    def _word(self, at):
        return self._read(at, 8)

    def _same_key(self, a, b, what):
        """Two addresses, each given as four words, are equal."""
        for x, y in zip(a, b):
            if not isinstance(x, Sym):
                x, y = y, x
            self._surely(x, y, what)

    def _key(self, at):
        return [self._word(at + k) for k in range(0, 32, 8)]

    def _find_pda(self):
        """Derive an address from its seeds. The result is a fixed function of its inputs."""
        R = self.reg
        seeds, program, out, bump = self._seeds(R[1], R[2]), R[3], R[4], R[5]
        self._surely(self._word(bump), 0, "the bump slot is not clear")
        words = self.input.pda(self._seed_words(seeds), self._key(program))
        for k in range(4):
            self._write(out + 8 * k, words[k])
        self._write(bump, words[4])
        self.derived.append((seeds, bump, program, words))
        R[0] = 0
        for r in range(1, 6):
            R[r] = None

    def _seeds(self, at, count):
        """The (pointer, length) pairs of a seed list. Only whole words are modelled."""
        if not isinstance(count, int) or not 1 <= count <= 15:
            raise Unproved("unexpected number of seeds")
        seeds = [(self._word(at + 16 * i), self._word(at + 16 * i + 8)) for i in range(count)]
        if any(length not in (8, 32) for _, length in seeds if isinstance(length, int)) or not all(
                isinstance(length, int) for _, length in seeds):
            raise Unproved("unexpected seed length")
        return seeds

    def _seed_words(self, seeds):
        return [[self._word(at + k) for k in range(0, length, 8)] for at, length in seeds]

    def _signed_for(self, count):
        """The derived address that the program signs for, or None."""
        self._surely(count, 1, "unexpected number of signers")
        seeds = self._word(self.reg[4])
        n = self._word(self.reg[4] + 8) - 1
        parts = self._seeds(seeds, n)
        self._surely(self._word(seeds + 16 * n + 8), 1, "unexpected seed length")
        for found, bump, program, words in self.derived:
            if (found, bump) == (parts, self._word(seeds + 16 * n)):
                self._surely(self._word(bump), words[4], "the bump changed")
                self._same_key(self.input.pda(self._seed_words(parts), self._key(program))[:4], words[:4], "the seeds changed")
                return words[:4]
        raise Unproved("call to another program: signs with seeds that were not derived first")

    def _call_program(self):
        """The calls to other programs that are modelled: a SOL transfer, a token transfer and a change of owner.

        Everything the call depends on is checked here. False means Solana would abort
        the transaction. Solana also aborts if SOL moved directly before the call does not
        balance; that is not modelled, and it can only turn a success into a failure.
        """
        R, word = self.reg, self._word
        program, metas, count, data, size = (word(R[1] + 8 * i) for i in range(5))
        if count not in (1, 2, 3) or R[3] != count:
            raise Unproved("call to another program: unexpected number of accounts")
        signed = None if R[5] == 0 else self._signed_for(R[5])
        accounts = []
        for i in range(count):
            key, flags = word(metas + 16 * i), word(metas + 16 * i + 8)
            info, at = R[2] + 56 * i, key - 8
            for off, want in ((0, key), (8, at + 72), (16, word(at + 80)), (24, at + 88), (32, at + 40)):
                self._surely(word(info + off), want, "wrong account details")
            self._surely(word(info + 40), word(at + 88 + (word(info + 16) + 7 & ~7) + 10240), "wrong account details")
            writable, signs = flags & 1, flags >> 8
            if flags not in (0, 1, 0x100, 0x101):
                raise Unproved("call to another program: wrong account flags")
            if writable:
                self._surely(self._read(at + 2, 1), 1, "account is not writable")
            if signs and signed:
                self._same_key(self._key(key), signed, "signs for another address")
            elif signs:
                self._surely(self._read(at + 1, 1), 1, "the sender did not sign")
            self._surely(word(info + 48), (1 if signs and not signed else 0) | writable << 8, "wrong account flags")
            accounts.append((at, flags))
        if len({at for at, _ in accounts}) != count:
            raise Unproved("call to another program: the same account twice")
        low, high = word(data), word(data + 8)
        if count == 1:
            self._assign(program, accounts, size, data)
            return self._returned()
        if count == 2:
            source, target, amount = self._sol_transfer(program, accounts, size, low, high)
        else:
            source, target, amount = self._token_transfer(program, accounts, size, low, high)
        held, has = word(source), word(target)
        if amount > held or has + amount > MAX:
            return False
        self._write(source, held - amount)
        self._write(target, has + amount)
        return self._returned()

    def _returned(self):
        self.reg[0] = 0
        for r in range(1, 6):
            self.reg[r] = None
        return True

    def _assign(self, program, accounts, size, data):
        """The system program's Assign: an empty account that signs gets a new owner."""
        (target, flags), = accounts
        if (flags, size) != (0x101, 36):
            raise Unproved("call to another program: not a change of owner")
        self._same_key(self._key(program), [0] * 4, "not the system program")
        self._same_key(self._key(target + 40), [0] * 4, "the account already has an owner")
        self._surely(self._word(target + 80), 0, "the account holds data")
        words = [self._word(data + k) for k in range(0, 40, 8)]
        self._surely(words[0] % (1 << 32), 1, "not a change of owner")
        for k in range(4):
            self._write(target + 40 + 8 * k, words[k] // (1 << 32) + words[k + 1] % (1 << 32) * (1 << 32))

    def _sol_transfer(self, program, accounts, size, low, high):
        """The system program's Transfer. Returns the two balances and the amount."""
        (payer, a), (target, b) = accounts
        if (a, b, size) != (0x101, 1, 12):
            raise Unproved("call to another program: not a SOL transfer")
        self._same_key(self._key(program), [0] * 4, "not the system program")
        self._same_key(self._key(payer + 40), [0] * 4, "the payer is not a wallet")
        self._surely(self._word(payer + 80), 0, "the payer holds data")
        self._surely(low % (1 << 32), 2, "not a transfer")
        return payer + 72, target + 72, low // (1 << 32) + (high % (1 << 32)) * (1 << 32)

    def _token_transfer(self, program, accounts, size, low, high):
        """The SPL Token program's Transfer between two usable accounts that do not hold wrapped SOL."""
        (source, a), (target, b), (owner, c) = accounts
        if (a, b, c, size) != (1, 1, 0x100, 9):
            raise Unproved("call to another program: not a token transfer")
        self._same_key(self._key(program), TOKEN_PROGRAM, "not the token program")
        for at in (source, target):
            self._same_key(self._key(at + 40), TOKEN_PROGRAM, "not a token account")
            self._surely(self._word(at + 80), 165, "not a token account")
            self._surely(self._word(at + 88 + 104) // (1 << 32), 1, "the token account is frozen or wraps SOL")
        self._same_key(self._key(source + 88), self._key(target + 88), "different tokens")
        self._same_key(self._key(source + 88 + 32), self._key(owner + 8), "the signer does not own the tokens")
        self._surely(low % 256, 3, "not a transfer")
        return source + 88 + 64, target + 88 + 64, low // 256 + (high % 256) * (1 << 56)

    def run(self, pc=None, stop=(), cuts=None, limit=20_000):
        """Run until exit, a fault or a pc in ``stop``. Returns (kind, pc)."""
        pc, R, cuts = self.entry if pc is None else pc, self.reg, cuts or {}
        start = pc
        for step in range(limit):
            if pc in stop and (step or pc != start):
                return "stop", pc
            if pc in cuts:
                after = cuts[pc](self)
                if after != pc:
                    pc = after
                    continue
            if not 0 <= pc < len(self.code):
                return "fault", pc
            op, regs, off, imm = self.code[pc]
            d, s = regs & 15, regs >> 4
            if op == 0x18:
                R[d] = (imm & 0xFFFFFFFF) | (self.code[pc + 1][3] & 0xFFFFFFFF) << 32
                pc += 2
                continue
            if op == 0x95:
                if not self.calls:
                    return "exit", pc
                pc, R[6:11] = self.calls.pop()
                continue
            if op == 0x85 and s == 1:  # internal call: the VM saves r6-r9 and gives a new frame
                if len(self.calls) == 8:
                    raise Unproved("calls nested too deeply")
                self.calls.append((pc + 1, R[6:11]))
                R[10] = None  # callee frames are not modelled, so using one fails the proof
                pc += 1 + imm
                continue
            if op == 0x85 and s == 0 and imm & 0xFFFFFFFF == SOL_LOG:
                self._log()
            elif op == 0x85 and s == 0 and imm & 0xFFFFFFFF == SOL_FIND_PDA:
                self._find_pda()
            elif op == 0x85 and s == 0 and imm & 0xFFFFFFFF == SOL_INVOKE_SIGNED:
                if not self._call_program():
                    return "fault", pc
            elif op == 0xb7:
                R[d] = imm & MAX
            elif op == 0xbf:
                R[d] = R[s]
            elif op in (0x79, 0x71, 0x69, 0x61):
                R[d] = self._read(R[s] + off, {0x79: 8, 0x71: 1, 0x69: 2, 0x61: 4}[op])
            elif op in (0x7b, 0x7a):
                self._write(R[d] + off, R[s] if op == 0x7b else imm & MAX)
            elif op == 0x05:
                pc += off
            else:
                table = ALU if op | 8 in ALU else JMP if op | 8 in JMP else None
                if table is None or op & 7 not in (5, 7):
                    raise Unproved(f"opcode {op:#x} at {pc}")
                name, b = table[op | 8], R[s] if op & 8 else imm & MAX
                if R[d] is None or b is None:
                    raise Unproved("use of a register that a call destroyed")
                if table is JMP:
                    if compare(name, R[d], b):
                        pc += off
                elif name in ("div", "mod") and b == 0:
                    return "fault", pc
                else:
                    R[d] = alu(name, R[d], b)
            pc += 1
        raise Unproved("step limit reached")


def load(elf):
    """(decoded text, entry index, read-only segments) of a Crust ELF."""
    from verify.abi import elf_text
    text, _, entry = elf_text(elf)
    phoff, = struct.unpack_from("<Q", elf, 32)
    count, = struct.unpack_from("<H", elf, 56)
    rodata = []
    for i in range(count):
        kind, flags, at, vaddr, _, size, _, _ = struct.unpack_from("<IIQQQQQQ", elf, phoff + 56 * i)
        if kind == 1 and not flags & 1:
            rodata.append((vaddr, bytes(elf[at:at + size])))
    return [struct.unpack_from("<BBhi", text, i) for i in range(0, len(text), 8)], entry, rodata


def compared_words(elf):
    """{input offset: constants} for words that the code reads whole and compares at once. A hint: any answer is sound."""
    code, found = Machine(elf, None).code, {}
    for (op, regs, off, _), (then, against, _, value) in zip(code, code[1:]):
        if op == 0x79 and regs >> 4 == 1 and then == 0x55 and against & 15 == regs & 15 and value & 0xff == 0xff:
            found.setdefault(off, set()).add(value)
    return {off: tuple(sorted(v)) for off, v in found.items()}


def explore(check, limit=20_000, light=False):
    """Run ``check(path)`` on every path. Returns statistics, or raises ``Unproved``.

    ``light`` tries each path with little effort first, and with full effort only if that proves nothing.
    """
    todo, paths, queries = [((), ())], 0, 0
    while todo:
        region, doubts = todo.pop()
        path = Path(region, doubts, light)
        try:
            check(path)
        except Impossible:
            pass  # but the other answers on the way there still count
        except Unproved:
            if not light:
                raise
            queries += path.queries
            path = Path(region, doubts)
            try:
                check(path)
            except Impossible:
                pass
        todo += path.todo
        paths, queries = paths + 1, queries + path.queries
        if paths > limit:
            raise Unproved("path limit reached")
    return {"paths": paths, "queries": queries}
