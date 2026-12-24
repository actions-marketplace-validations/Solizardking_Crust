#!/usr/bin/env python3
"""rules.py BINARY OUT: a rule for each instruction of a static AArch64 program, read by taint.c.  What is not listed is unknown and is reported when it runs."""
import re, struct, subprocess, sys, tempfile
UNKNOWN, ALU, LANES, PERMUTE, TABLE, COPY, INSERT, LOAD, LOADX, LOADN, STORE, STOREN, ATOMIC, COND, JUMP, CALL, RET, ZVA, SVC, DIT, NOP, ADDR, FROM_FPSR, TO_FPSR = range(24)
FR, FW, SLOW, QC, IND, EXCL, PART, COUNT = 1, 2, 4, 8, 16, 32, 64, 128
S = str.split
alu = set(S("""add adds sub subs adc adcs sbc sbcs and ands orr orn eor eon bic bics mul madd msub mneg umulh smulh umull smull umaddl smaddl umsubl smsubl lsl lsr asr ror
 neg negs ngc ngcs mvn extr ubfx sbfx ubfiz sbfiz uxtb uxth sxtb sxth sxtw clz cls rbit rev rev16 rev32 csel csinc csinv csneg cset csetm cinc cinv cneg udiv sdiv
 adr adrp movz movn movk bfi bfxil bfc cmp cmn tst ccmp ccmn crc32b crc32cb crc32x crc32cx crc32w crc32cw smnegl umnegl"""))
nodst = set(S("cmp cmn tst ccmp ccmn fcmp fcmpe"))
fw = set(S("adds subs adcs sbcs ands bics negs ngcs cmp cmn tst ccmp ccmn fcmp fcmpe"))
fr = set(S("adc adcs sbc sbcs ngc ngcs csel csinc csinv csneg cset csetm cinc cinv cneg ccmp ccmn fcsel"))
keep = set(S("movk bfi bfxil bfc"))
# Vectors.  An element of the result follows from the elements of the same number in the sources (and in the result, if it accumulates).
lanes = set(S("""add sub and orr orn eor bic eor3 bcax mvn not neg abs mul pmul rax1 xar cmeq cmhi cmhs cmgt cmge cmtst cmlt cmle shl ushr sshr srshr urshr cnt rbit clz cls
 smax smin umax umin shadd uhadd srhadd urhadd shsub uhsub sabd uabd ushl sshl urshl srshl sqshl uqshl sqshlu sqrshl uqrshl sqdmulh sqrdmulh sqadd uqadd sqsub uqsub sqabs sqneg
 umull smull pmull sqdmull ushll sshll shll uxtl sxtl uaddl saddl usubl ssubl uaddw saddw usubw ssubw
 xtn shrn rshrn addhn raddhn subhn rsubhn sqxtn uqxtn sqxtun sqshrn uqshrn sqrshrn uqrshrn sqshrun sqrshrun"""))
lanes_acc = set(S("bsl bit bif sli sri usra ssra srsra ursra mla mls saba uaba umlal smlal umlsl smlsl uabal sabal sqrdmlah sqrdmlsh sqdmlal sqdmlsl suqadd usqadd"))
saturates = re.compile("sq|uq|suq|usq")  # and records it in FPSR
# All of the result follows from all of the sources.
whole = set(S("movi mvni addp addv uaddlv saddlv umaxp uminp smaxp sminp umaxv uminv smaxv sminv uaddlp saddlp aesmc aesimc sha1h"))
whole_acc = set(S("""aese aesd sha1c sha1p sha1m sha1su0 sha1su1 sha256h sha256h2 sha256su0 sha256su1 sha512h sha512h2 sha512su0 sha512su1
 uadalp sadalp udot sdot usdot ummla smmla usmmla"""))
fp = set(S("fadd fsub fmul fdiv fsqrt fmadd fmsub fnmsub fneg fabs fcmp fcmpe fcsel scvtf ucvtf fcvtzs fcvtzu fcvt frintm frintp frintz frintn frinta fmax fmin"))
# SVE2: all of the result follows from all of the sources, at the vector length of the run.
# Predicates carry no taint and select the first lanes: ptrue, pfalse and whilelo (whose operands count as addresses) are their only known writers.
zpure, zacc = set(S("adr mul sqrdmulh")), set(S("mla sqrdmlah"))
W = dict(x=8, w=4, q=16, d=8, s=4, h=2, b=1)

def reg(t):
    """(number, bytes, lowest byte, is a lane) or None; 0-30 general, 31 sp, 32-63 vector, 64 the zero register"""
    if t in ("sp", "wsp"): return 31, 8, 0, False
    if t in ("xzr", "wzr"): return 64, W[t[0]], 0, False
    if m := re.fullmatch(r"([xw])(\d+)", t): return int(m[2]), W[m[1]], 0, False
    if m := re.fullmatch(r"([qdshb])(\d+)", t): return 32 + int(m[2]), W[m[1]], 0, False
    if m := re.fullmatch(r"v(\d+)\.(\d+)([bhsdq])", t): return 32 + int(m[1]), int(m[2]) * W[m[3]], 0, False
    if m := re.fullmatch(r"v(\d+)\.([bhsd])\[(\d+)\]", t): return 32 + int(m[1]), W[m[2]], W[m[2]] * int(m[3]), True
    if m := re.fullmatch(r"v(\d+)\.4b\[(\d+)\]", t): return 32 + int(m[1]), 4, 4 * int(m[2]), True

def operands(s):
    out, depth, cur = [], 0, ""
    for c in s:
        depth += c in "[{"; depth -= c in "]}"
        if c == "," and not depth: out.append(cur.strip()); cur = ""
        else: cur += c
    return out + [cur.strip()] * bool(cur.strip())

def mask(rs): return sum({1 << r[0] for r in rs if r and r[0] < 64})
def inner(o): return [reg(t.strip()) for t in re.sub(r"[\[\]{}!]", "", o).split(",")]

def element(o): return W[o.split("[")[0][-1] if "." in o else o[0]]

def vector(R, op, ops, rs):
    d, el, upper = rs[0], element(ops[0]), op[-1] == "2"
    base = op[:-1] if upper and op[:-1] in lanes | lanes_acc else op
    src = [(r, element(o)) for r, o in zip(rs[1:], ops[1:]) if r]
    if base in lanes | lanes_acc:
        narrows = upper and src[0][1] > el  # writes the upper half and keeps the lower
        size, at = (8, 8) if narrows else (d[1], 0)
        src = [(d, el)] * (base in lanes_acc or base in ("orr", "bic") and len(src) < 2) + src
        where = [(e, 0, r[2]) if r[3] else (e, e, {1: 0, 2: 8 * upper}[r[1] // e * el // size]) for r, e in src]
        packed = int.from_bytes(bytes(sum(where, ())), "little")
        return R(LANES, IND * (base == "shll") | QC * bool(saturates.match(op)) | COUNT * (base.endswith(("ushl", "sshl", "rshl", "qshl")) and len(src) > 1), dst=d[0], dw=size, sh=at, regs=[r[0] for r, _ in src], width=el,
                 src=packed & 2 ** 64 - 1, addr=packed >> 64)
    n, k = d[1] // el, op[-1] == "2"
    both = lambda i: i // n * 16 // el + i % n  # element i of the two sources in a row
    order = (lambda i: i % 2 * 16 // el + k * n // 2 + i // 2) if op[:3] == "zip" else (lambda i: both(2 * i + k)) if op[:3] == "uzp" else \
            (lambda i: i % 2 * 16 // el + i - i % 2 + k) if op[:3] == "trn" else (lambda i: both(i + int(ops[3][1:], 0))) if op == "ext" else \
            (lambda i: i ^ int(op[3:]) // 8 // el - 1) if op[:3] == "rev" else (lambda i: rs[1][2] // el) if op == "dup" else None
    if order:
        packed = int.from_bytes(bytes(order(i // el) * el + i % el for i in range(d[1])), "little")
        return R(PERMUTE, dst=d[0], dw=d[1], regs=[r[0] for r, _ in src], src=packed & 2 ** 64 - 1, addr=packed >> 64)
    if op in ("tbl", "tbx"): return R(TABLE, IND * (op == "tbx"), dst=d[0], dw=d[1], sh=inner(ops[1])[0][0] - 32, regs=[rs[2][0]], width=len(inner(ops[1])))
    srcs = rs[1:]
    if op in whole | whole_acc: return R(ALU, dst=d[0], dw=16 if op in whole_acc else d[1], src=mask(srcs + [d] * (op in whole_acc)))
    return R(UNKNOWN)

def rule(op, ops):
    """kind, flags, dst, dst bytes, shift, n, width, four registers, sources, address registers"""
    R = lambda kind, fl=0, dst=64, dw=0, sh=0, regs=(), width=0, src=0, addr=0: (kind, fl, dst, dw, sh, len(regs), width, *(list(regs) + [64] * 4)[:4], src, addr)
    if op in ("ptrue", "pfalse"): return R(NOP)
    if op == "whilelo": return R(ADDR, FW, addr=mask(map(reg, ops)))
    if re.fullmatch("cnt[bhwd]", op) and len(ops) == 1: return R(ALU, dst=reg(ops[0])[0], dw=8)
    if m := re.fullmatch(r"(ld|st)1([bhwd]) \{ z(\d+)\.([bhsd]) \} p\d+(/z)? (\[[^z]*\])", " ".join([op] + ops)):
        if W[m[2].replace("d", "x")] == W[m[4]]: return R(LOAD if m[1] == "ld" else STORE, PART, regs=[32 + int(m[3])], addr=mask(inner(m[6])))
    if m := re.fullmatch(r"(ld|st)r z(\d+) (\[[^z]*\])", " ".join([op] + ops)): return R(LOAD if m[1] == "ld" else STORE, PART, regs=[32 + int(m[2])], addr=mask(inner(m[3])))
    if any(re.search(r"\b[zp]\d", o) for o in ops):
        z = [32 + int(n) for n in re.findall(r"\bz(\d+)\.d\b", " ".join(ops))]
        known = len(z) == 3 and op in zpure | zacc and (op == "mla") == bool(re.fullmatch(r"p\d+/m", ops[1])) and (op == "adr") == ("[" in "".join(ops))
        return R(ALU, PART, dst=z[0], src=sum({1 << n for n in z[op in zpure:]})) if known else R(UNKNOWN)
    rs = [reg(o) for o in ops]
    if any(re.match(r"[xwvqdshb]\d", o) and not r for o, r in zip(ops, rs)): return R(UNKNOWN)
    at = next((i for i, o in enumerate(ops) if o[0] == "["), None)
    addr = mask(inner(ops[at]) + rs[at + 1:]) if at is not None else 0
    if op in ("nop", "hint", "dmb", "dsb", "isb", "sb", "yield", "b", "clrex", "bti", "csdb"): return R(NOP)
    if op.startswith("b."): return R(COND, FR)
    if op in ("cbz", "cbnz", "tbz", "tbnz"):
        if op[0] == "t": return R(COND, regs=[rs[0][0]], width=1, sh=int(ops[1][1:], 0) // 8)
        return R(COND, regs=[rs[0][0]], width=rs[0][1])
    if op == "br": return R(JUMP, src=mask(rs))
    if op == "bl": return R(CALL)
    if op == "blr": return R(CALL, src=mask(rs))
    if op in ("ret", "retaa", "retab"): return R(RET, src=mask(rs) or 1 << 30)
    if op == "svc": return R(SVC, src=0x13f)
    if op == "dc" and ops[0] == "zva": return R(ZVA, regs=[rs[1][0]], addr=mask(rs))
    if op in ("prfm", "prfum"): return R(ADDR, addr=addr)
    if op == "msr" and ops[0].lower() == "dit" and ops[1][0] == "#": return R(DIT, sh=int(ops[1][1:], 0))
    if op == "msr" and ops[0].lower() == "dit": return R(DIT, regs=[rs[1][0]])
    if op in ("paciasp", "autiasp", "pacibsp", "autibsp"): return R(ALU, dst=30, dw=8, src=3 << 30)
    if op in ("bfxil", "bfi") and ops[0][0] == "x" and ops[1] != "xzr" and int(ops[2][1:], 0) % 8 == int(ops[3][1:], 0) % 8 == 0:  # whole bytes go over, the rest stays
        at, w = int(ops[2][1:], 0) // 8, int(ops[3][1:], 0) // 8
        return R(INSERT, dst=rs[0][0], dw=at * (op == "bfi"), sh=at * (op == "bfxil"), regs=[rs[1][0]], width=w)
    if op == "mrs" and ops[1] == "NZCV": return R(ALU, FR, dst=rs[0][0], dw=4)
    if op == "msr" and ops[0] == "NZCV": return R(ALU, FW, src=mask(rs))
    if op == "msr" and ops[0] == "FPSR": return R(TO_FPSR, src=mask(rs))
    if op == "mrs" and ops[1] == "FPSR": return R(FROM_FPSR, dst=rs[0][0])
    if op in ("cfinv", "axflag", "xaflag"): return R(ALU, FR | FW)
    if op in ("rmif", "setf8", "setf16"): return R(ALU, FR | FW, src=mask(rs))
    if op == "mrs" and ops[1].lower() in ("fpcr", "dit", "dczid_el0", "tpidr_el0", "cntvct_el0", "cntfrq_el0", "midr_el1", "ctr_el0"): return R(ALU, dst=rs[0][0], dw=8)
    if m := re.fullmatch(r"stl?xr([bh]?)", op): return R(STORE, EXCL, dst=rs[0][0], regs=[rs[1][0]], width=W[m[1]] if m[1] else rs[1][1], addr=addr)
    if m := re.fullmatch(r"(ld|st)(?:r|ur|ar|lr|apr|apur|lur|axr|xr)(s?)([bhw]?)", op):
        w = W[m[3]] if m[3] else rs[0][1]
        if m[1] == "st": return R(STORE, regs=[rs[0][0]], width=w, addr=addr)
        return R(LOADX if m[2] else LOAD, regs=[rs[0][0]], width=w, dw=rs[0][1], addr=addr)
    if op in ("stxp", "stlxp"): return R(STORE, EXCL, dst=rs[0][0], regs=[rs[1][0], rs[2][0]], width=rs[1][1], addr=addr)
    if op in ("ldp", "ldnp", "ldxp", "ldaxp"): return R(LOAD, regs=[rs[0][0], rs[1][0]], width=rs[0][1], addr=addr)
    if op == "ldpsw": return R(LOADX, regs=[rs[0][0], rs[1][0]], width=4, dw=8, addr=addr)
    if op in ("stp", "stnp"): return R(STORE, regs=[rs[0][0], rs[1][0]], width=rs[0][1], addr=addr)
    if m := re.fullmatch(r"(ld|st)([1-4])(r?)", op):
        lane = re.search(r"\}\[(\d+)\]", ops[0])
        names = [t.strip() for t in re.search(r"\{(.*)\}", ops[0])[1].split(",")]
        nums = [32 + int(re.match(r"v(\d+)", t)[1]) for t in names]
        el = W[names[0][-1]]
        full = el if lane else reg(names[0])[1]
        if m[2] == "1" and not m[3] and not lane: return R(LOAD if m[1] == "ld" else STORE, regs=nums, width=full, addr=addr)
        return R(LOADN if m[1] == "ld" else STOREN, IND * bool(lane) | EXCL * bool(m[3]), regs=nums, width=el, dw=full, sh=el * int(lane[1]) if lane else 0, addr=addr)
    if m := re.fullmatch(r"(cas|swp|ldadd|ldclr|ldset|ldeor)(a|al|l|)([bh]?)", op):
        w = W[m[3]] if m[3] else rs[0][1]
        base = inner(ops[at])[0][0]
        if m[1] == "cas": return R(ATOMIC, dst=rs[0][0], dw=w, regs=[base], width=w, src=mask(rs[:2]), addr=addr)
        return R(ATOMIC, IND * (m[1] == "swp"), dst=rs[1][0], dw=w, regs=[base], width=w, src=mask(rs[:1]), addr=addr)
    if at is not None or not rs: return R(UNKNOWN)
    d = rs[0]
    if op in ("mov", "fmov", "umov", "ins") and len(ops) == 2 and d:
        if not rs[1]: return R(ALU, dst=d[0], dw=d[1]) if not d[3] else R(UNKNOWN)
        s = rs[1]
        return R(INSERT if d[3] else COPY, dst=d[0], dw=d[2], regs=[s[0]], width=min(d[1], s[1]), sh=s[2])
    srcs = [r for o in ops[op not in nodst:] for r in (inner(o) if o[0] == "{" else [reg(o)]) if r]
    fl = FR * (op in fr) | FW * (op in fw)
    if op in ("eor", "sub", "subs", "cmp", "cmeq") and len(ops) == 3 - (op == "cmp") and ops[-1] == ops[-2]: srcs = []
    if op in fp: return R(ALU, fl | SLOW, dst=64 if op in nodst else d[0], dw=d[1], src=mask(srcs))
    if not d: return R(UNKNOWN)
    if 32 <= d[0] < 64: return R(UNKNOWN) if d[3] else vector(R, op, ops, rs) if srcs or len(ops) == 2 + ("lsl" in ops[-1] or "msl" in ops[-1]) else R(ALU, dst=d[0])
    if op in ("smov",): return R(ALU, dst=d[0], dw=d[1], src=mask(srcs))
    if op not in alu: return R(UNKNOWN)
    if op in keep: srcs.append(d)
    # a source named as a w register alone is read in its low bytes only
    narrow = mask(r for r in srcs if r[1] == 4) & ~mask(r for r in srcs if r[1] != 4)
    if op in ("lsl", "lsr", "asr", "ror") and rs[2]: return R(ALU, fl, dst=d[0], dw=d[1], regs=[rs[2][0]], src=mask(srcs), addr=narrow)
    return R(ALU, fl | SLOW * op.endswith("div"), dst=64 if op in nodst else d[0], dw=d[1], src=mask(srcs), addr=narrow)

def guarded(op, ops):
    try: return rule(op, ops)
    except (TypeError, KeyError, IndexError, AttributeError, ValueError, ZeroDivisionError): return [UNKNOWN] + [0] * 12

def listing(path):
    with tempfile.NamedTemporaryFile() as f:  # without the marks of data, so that code included as bytes is read as code
        subprocess.run(["llvm-objcopy", "--wildcard", "--strip-symbol=$d*", path, f.name], check=True)
        text = subprocess.run(["llvm-objdump", "-d", "-C", "--no-show-raw-insn", "--mattr=+v8.6a,+sha3,+sha2,+aes,+sm4,+dotprod,+i8mm,+sve2", f.name],
                              capture_output=True, text=True, check=True).stdout
    name = ""
    for line in text.split("\n"):
        if m := re.match(r"[0-9a-f]+ <(.*)>:$", line): name = m[1]
        elif m := re.match(r"\s*([0-9a-f]+):\s+(\S+)\s*(.*)", line):
            yield int(m[1], 16), name, m[2], operands(re.sub(r"\s*(//.*|<.*>)$", "", m[3]))

if __name__ == "__main__":
    rows = list(listing(sys.argv[1]))
    lo, hi = rows[0][0], rows[-1][0] + 4
    out, first = bytearray(32 * ((hi - lo) // 4)), {}
    with open(sys.argv[2] + ".txt", "w") as f:
        for pc, name, op, ops in rows:
            struct.pack_into("<11B5xQQ", out, (pc - lo) * 8, *guarded(op, ops))
            first.setdefault(name, pc)
            f.write(f"{pc:x}\t{name}\t{op}\t{', '.join(ops)}\n")
    open(sys.argv[2], "wb").write(struct.pack("<5Q", lo, hi, first["ct_begin"], first["ct_end"], first["ct_public"]) + out)
