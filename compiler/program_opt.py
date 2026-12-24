"""Shorter code for the body of a program instruction. Used by ``crust program --optimize``.

The code generator loads a field every time the source names it. This pass keeps values in registers
instead. It works on straight-line code only: every jump leaves for an error exit, where no register
matters. Anything else is left as it was.

- A value is loaded or computed once, and a stored value is not read back.
- A check that an earlier check already settled is dropped, such as the borrow check in ``a - b`` after
  ``require b <= a``.
- The result of an operation takes the register of an operand that is not needed again.

Nothing here has to be trusted. ``verify/program.py`` proves the final bytes against the source.
"""
from .sbpf_finance_wide import ADD, LDX, MOV, MOVI, MUL, STX

LDDW, JLT, JGT, JLE, JGE = 0x18, 0xad, 0x2d, 0xbd, 0x3d
FRAME, INPUT = 10, 1
REGISTERS = (2, 3, 4, 5, 6, 7, 8, 9, 0)
ALU = range(0x07, 0xb0, 0x10)       # 64-bit, constant operand; + 8 for a register. No neg, mov or arsh
JUMPS = {0x15, 0x25, 0x35, 0x55, 0xa5, 0xb5}  # unsigned, constant operand; + 8 for a register


class _Leave(Exception):
    """Not straight-line code this pass understands."""


def _values(rows, jumps, errors):
    """([value], [step]): what the code computes, without registers."""
    values, known, steps, regs, memory, at_least, settled = [], {}, [], {}, {}, set(), set()

    def value(key):
        if key not in known:
            known[key] = len(values)
            values.append(key)
            steps.append(("make", known[key]))
        return known[key]

    def read(r):
        if r not in regs:
            raise _Leave
        return regs[r]

    k = 0
    while k < len(rows):
        code, d, s, off, imm = rows[k]
        if code in (LDX, STX):
            base = s if code == LDX else d
            if base not in (INPUT, FRAME):
                raise _Leave
            if code == LDX:
                if (base, off) not in memory:
                    if base == FRAME:
                        raise _Leave
                    # The step number keeps this apart from a load before an overlapping store.
                    memory[base, off] = value(("load", off, len(steps)))
                regs[d] = memory[base, off]
            else:
                for other in [m for m in memory if m[0] == base and m[1] != off and abs(m[1] - off) < 8]:
                    del memory[other]
                memory[base, off] = read(s)
                if base == INPUT:  # the frame ends with the instruction
                    steps.append(("store", off, read(s)))
        elif code == MOV:
            regs[d] = read(s)
        elif code == MOVI:
            regs[d] = value(("const", imm))
        elif code == LDDW:
            k += 1
            regs[d] = value(("wide", imm, rows[k][4]))
        elif code in ALU and code not in (0x87,):
            regs[d] = value(("alui", code, read(d), imm))
        elif code - 8 in ALU and code != 0x8f:
            regs[d] = value(("alu", code, read(d), read(s)))
        elif k in jumps and jumps[k] in errors and (code in JUMPS or code - 8 in JUMPS):
            a, b = read(d), read(s) if code - 8 in JUMPS else None
            step = ("check", code, a, b, imm, jumps[k])
            done = step in settled or code == JLT and (a, b) in at_least or code == JGT and (b, a) in at_least
            if not done:
                steps.append(step)
                settled.add(step)
            if code in (JLT, JLE):
                at_least.add((a, b))
            if code in (JGT, JGE):
                at_least.add((b, a))
        else:
            raise _Leave
        k += 1
    return values, steps


def _uses(step, values):
    if step[0] == "make":
        kind, *rest = values[step[1]]
        return rest[1:3] if kind == "alu" else rest[1:2] if kind == "alui" else []
    return [step[2]] if step[0] == "store" else [v for v in step[2:4] if v is not None]


def _needed(values, steps):
    """The steps whose result something uses, in order."""
    wanted, kept = set(), []
    for step in reversed(steps):
        if step[0] != "make" or step[1] in wanted:
            kept.append(step)
            wanted.update(_uses(step, values))
    return kept[::-1]


def _last_uses(values, steps):
    return {v: i for i, step in enumerate(steps) for v in _uses(step, values)}


def optimize_body(rows, jumps, errors):
    """(rows, {row: label}) for one body. ``jumps`` maps a row to its label, ``errors`` are the error labels."""
    try:
        values, steps = _values(rows, jumps, errors)
    except _Leave:
        return rows, jumps
    steps = _needed(values, steps)
    # An addition overflowed if the sum is below either operand. Ask about the one that is needed later anyway.
    for i, step in enumerate(steps):
        if step[0] == "check" and step[1] == JLT and values[step[2]][:2] == ("alu", ADD) and step[3] in values[step[2]][2:]:
            _, _, a, b = values[step[2]]
            other, last = b if step[3] == a else a, _last_uses(values, steps)
            if last[step[3]] == i and last[other] > i:
                steps[i] = (*step[:3], other, *step[4:])
    last = _last_uses(values, steps)
    free, where, out, targets = list(REGISTERS), {}, [], {}

    def release(i, step):
        for v in set(_uses(step, values)):
            if last[v] == i and v in where:
                free.insert(0, where.pop(v))

    for i, step in enumerate(steps):
        if step[0] == "store":
            out.append((STX, INPUT, where[step[2]], step[1], 0))
        elif step[0] == "check":
            _, code, a, b, imm, label = step
            targets[len(out)] = label
            out.append((code, where[a], 0 if b is None else where[b], 0, imm))
        else:
            kind, *rest = values[step[1]]
            if kind in ("alu", "alui"):
                code, a = rest[:2]
                b = rest[2] if kind == "alu" else None
                if code in (ADD, MUL) and last[a] != i and last[b] == i:
                    a, b = b, a
                if last[a] == i and a != b:
                    reg = where.pop(a)
                else:
                    if not free:
                        return rows, jumps
                    reg = free.pop(0)
                    out.append((MOV, reg, where[a], 0, 0))
                out.append((code, reg, 0 if b is None else where[b], 0, rest[2] if b is None else 0))
            else:
                if not free:
                    return rows, jumps
                reg = free.pop(0)
                if kind == "load":
                    out.append((LDX, reg, INPUT, rest[0], 0))
                elif kind == "const":
                    out.append((MOVI, reg, 0, 0, rest[0]))
                else:
                    out += [(LDDW, reg, 0, 0, rest[0]), (0, 0, 0, 0, rest[1])]
            where[step[1]] = reg
        release(i, step)
    return (out, targets) if len(out) < len(rows) else (rows, jumps)
