#!/usr/bin/env python3
"""mutants.py [TEXT]: alters the tool, one place at a time; selftest.sh has to fail on each.  Run it first; it has to say PASS.  Some changes show only against the kernel's steps, so not under RUN."""
import os, shutil, subprocess, sys, tempfile
from concurrent.futures import ThreadPoolExecutor
HERE = os.path.dirname(os.path.abspath(__file__))
RULES = [  # old text, new text
    ('fr = set(S("adc adcs', 'fr = set(S("adc'), ("sbc sbcs ngc ngcs csel", "sbc ngc ngcs csel"), ("cneg ccmp ccmn fcsel", "cneg ccmn fcsel"), ("cneg ccmp ccmn", "cneg ccmp"),
    ('fw = set(S("adds ', 'fw = set(S("'), ("ands bics negs", "ands negs"), ('keep = set(S("movk ', 'keep = set(S("'), ("bfi bfxil bfc\"))\n#", "bfxil bfc\"))\n#"),
    (" & ~mask(r for r in srcs if r[1] != 4)", ""), ("base in lanes_acc or ", ""), (' or base in ("orr", "bic") and len(src) < 2', ""),
    ("2: 8 * upper}", "2: 0}"), ("(e, 0, r[2])", "(e, 0, 0)"), ("(8, 8) if narrows", "(8, 0) if narrows"), ("QC * bool(saturates.match(op))", "0"),
    ("k * n // 2 + i // 2", "i // 2"), ("both(2 * i + k)", "both(2 * i)"), ("i - i % 2 + k", "i - i % 2"), ("i // n * 16 // el + i % n", "i"),
    ("// 8 // el - 1", "// 8 // el - 1 & 1"), ("rs[1][2] // el", "0"), ('IND * (op == "tbx")', "0"), ("[d] * (op in whole_acc)", "[]"),
    ("z[op in zpure:]", "z[1:]"), ("sh=int(ops[1][1:], 0) // 8", "sh=0"), (" + rs[at + 1:]", ""), ("R(ADDR, addr=addr)", "R(NOP)"),
    ("R(ADDR, FW, addr=mask(map(reg, ops)))", "R(ADDR, FW)"), ("LOADX if m[2] else LOAD, regs=[rs[0][0]]", "LOAD, regs=[rs[0][0]]"),
    ("IND * bool(lane) | ", ""), ("sh=el * int(lane[1]) if lane else 0", "sh=0"), ('SLOW * op.endswith("div")', "0"), ("fl | SLOW, dst", "fl, dst"),
    ("regs=[rs[2][0]], src=mask(srcs), addr=narrow", "src=mask(srcs), addr=narrow"), ('R(ALU, FR, dst=rs[0][0], dw=4)', "R(ALU, dst=rs[0][0], dw=4)"),
    ("R(ALU, FW, src=mask(rs))", "R(ALU, FW)"), ("R(JUMP, src=mask(rs))", "R(JUMP)"), ("mask(rs) or 1 << 30", "0"), ("src=0x13f", "src=0"),
    ("INSERT if d[3] else COPY", "COPY"), ("sh=s[2])", "sh=0)"), ('sh=at * (op == "bfxil")', "sh=0"), ("and ops[-1] == ops[-2]", ""),
    ("src=mask(rs[:1]), addr=addr", "addr=addr"), ("v(\\d+)\\.4b\\[(\\d+)\\]\", t): return 32 + int(m[1])", "v(\\d+)\\.4b\\[(\\d+)\\]\", t): return 64"),
]
TAINT = [
    ("|| (r->fl & FR && flags)", ""), ("if (r->fl & FW) flags = s;", ""), ("narrow >> i & 1 ? 15", "narrow >> i & 1 ? 7"), ("(ones(r->sh) | (", "(0 | ("),
    ("(reg[r->r[0]] >> i | (", "(("), ("reg[r->dst] = t;\n        break;\n    case COND", "break;\n    case COND"), ("e * r->n)) * width", "e)) * width"),
    ("(i + e * r->n) * width, width, t", "(i + e) * width, width, t"), ("r->fl & PART ? acc_n : r->width", "r->fl & PART ? 8 : r->width"), ("r->fl & PART ? vl : r->dw", "r->dw"),
    ("wipe(at, n);", "wipe(at, n + 8);"), ("fpsr = !!any(r->src, 0)", "fpsr"), ("wipe(acc_lo, acc_n)", "wipe(acc_lo, 4)"),
    ('if (r->kind == SVC && !harmless((u32)value(8))) report("system call", pc);', ""), ("published += load(at + i, 1)", "published++"),
    ('if (load(at + i, 1)) report("system call", pc);', ";"), ('case UNKNOWN: report("unknown instruction", pc);', "case UNKNOWN:"),
    ("poke(at, replay, n), ", ""), ('if (r->n && reg[r->r[0]]) report("mode", pc);', ""),
    ("s ? ones(r->width) : load(acc_lo, r->width)", "load(acc_lo, r->width)"), (" || t == MMAP ||", " ||"), ("== GETRANDOM ||", "== 0 ||"),
    ("0x0102040810204080 >> 56", "0x0102040810204000 >> 56"), ("0x8040201008040201", "0x8040201008040200"), ('report("second thread", C.pc - 4)', "depth = depth"), ("apart_by = 6", "apart_by = 1"),
]
STEP = [
    ("op ? vl : vl / 8", "vl"), ("field(w, 21, 16) * 8", "field(w, 21, 16) * 4"), ("high <= low ? high : 3 - high", "high"), ("high <= low ? low : 3 - low", "low"),
    ("* (vl >> size)", "* vl"), ("n++ << size != i", "n++ < 0"), ("vector && opc & 2 ? 4 : size", "size"), ("how == 1 ? 0 : field(w, 20, 12)", "field(w, 20, 12)"),
    ("op & 8 ? (u64)(int32_t)index : (u32)index", "(u32)index"), ("if (!(op & 2)) index", "if (0) index"), ("op & 1 ? scale : 0", "scale"), ("op == 12 ? READS : BOTH", "BOTH"),
    ("vector ? size : size >> 1", "size"), ("bits(w, 24, 23) == 1 ? 0 :", "0 ? 0 :"), ("\\3\\1\\2", "\\3\\2\\2"), ("2 + (w >> 10 & 1)", "2"), ("(w >> 21 & 1) + 1", "1"),
    ("8 << size, BOTH", "4 << size, BOTH"), ("opc ? READS : WRITES", "READS"), ("2 + (size & 1);", "2 + size;"), (" & -zva", ""), ("size == 3 && opc == 2 ? PREFETCH", "opc == 2 ? PREFETCH"),
    ("!!n << memory", "1 << memory"), ("c && !z", "c"), ("n == v && !z", "n == v"), ("t = n == v; break", "t = n; break"), ("t ^ (cond & 1)", "t"), ("w >> 31 ? v : (u32)v", "v"),
    ("(w >> 31) * 32 + ", ""), ("if (w >> 31) C.x[30] = pc + 4;", ""), ("if (bits(w, 22, 21) == 1) C.x[30] = pc + 4;", ""), (" + bits(w, 30, 29)", ""), ("(pc & ~4095ull)", "pc"),
    ("C.x[bits(w, 20, 16)] = 0", "fault = 0"), (", C.x[through] = kept", ""), ("!(w & 31) << 5 | ", ""), ("3u << bits(w, 9, 5) | ", ""), ("3u << bits(w, 4, 0) | ", ""),
    ("w & 0xffe0001f", "w"), ("if (signs(w)) copy = 0xd503201f;", ""), ("if (signs(w)) return C.x[30];", ""), ("threads = 1", "threads = 0"), ("shared = 1", "shared = 0"),
    ("!= diverted[i]", "!= diverted[i] && !text"), ("a.at < text_end && ", "!text && "), ("memset((void *)x[0], 0x5a, x[1]), ", ""), ("argument = x[0];", ""), ("leave_follower(), make_follower()", "leave_follower()"),
    (" | 3u << bits(w, 20, 16)", ""), ("msr nzcv, x1", "nop"), ("(w >> 30 & 1) << 31 | ", ""), ("waiting = SYS(GETPID), ", ""),
]


def survives(job):
    names, old, new = job
    name = next(n for n in names if old in open(f"{HERE}/{n}").read())
    with tempfile.TemporaryDirectory() as d:
        shutil.copytree(HERE + "/..", d + "/ct", ignore=shutil.ignore_patterns("build"))
        os.mkdir(d + "/ct/build")
        text = open(f"{HERE}/{name}").read()
        assert text.count(old) == 1, old
        open(f"{d}/ct/armtaint/{name}", "w").write(text.replace(old, new))
        for f in ("armtaint_leaks", "armtaint_trials"):  # newer than their sources, so that they stay
            shutil.copy(f"{HERE}/../build/{f}", d + "/ct/build")
        p = subprocess.run(["timeout", "-s", "KILL", "900", "sh", d + "/ct/armtaint/selftest.sh"], capture_output=True, text=True)
    if old == new:
        return p.returncode == 0
    if "Traceback" in p.stderr:
        p.returncode = 2
    print("caught" if p.returncode == 1 else "MISSED" if p.returncode in (0, 2) else "MISSED (does not end)", name, "|", old.split("\n")[0], flush=True)
    return p.returncode != 1  # 2: it does not build, or a script breaks


os.environ.update(KERNEL="0")
os.environ.pop("OUT", None)
chosen = [j for j in [(f, *m) for f, l in ((["rules.py"], RULES), (["follow.h", "taint.c"], TAINT), (["../armstep/access.h", "../armstep/run.h", "../armstep/step.h"], STEP)) for m in l] if "".join(sys.argv[1:]) in j[1]]
if not chosen or not survives((*chosen[0][:2], chosen[0][1])):
    sys.exit("no change is chosen, or selftest.sh fails without a change")
with ThreadPoolExecutor(int(os.environ.get("JOBS", 8))) as pool:
    missed = sum(pool.map(survives, chosen))
print(missed, "of", len(chosen), "missed")
sys.exit(missed != 0)
