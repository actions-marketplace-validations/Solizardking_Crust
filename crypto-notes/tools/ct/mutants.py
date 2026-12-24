#!/usr/bin/env python3
"""mutants.py [CPUS]: spoils the timing test in one place at a time; the named part of the self-test has to fail.  Half an hour."""
import os, shutil, subprocess, sys, tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
S = "simulate"
MUTANTS = [  # file, text, replacement, simulate.py or the planted operations
    ("sample.c", "+ seed % 8)", "+ 0)", "leak_link"),
    ("sample.c", "            _mm_setcsr(mxcsr);", "", "leak_mxcsr"),
    ("sample.c", "order[i / 2]", "order[i % n]", "leak_same"),
    ("sample.c", "CHAIN_CYCLES 3000.0", "CHAIN_CYCLES 2700.0", "cycles"),
    ("sample.c", "if (marked > b) b = marked;", "", "marked"),
    ("sample.c", "op->flags & CT_VARIES, distinct", "0, distinct", "public$"),
    ("sample.c", "set_delay(h[1],", "set_delay(0,", "cycles"),
    ("sample.c", "(u16)number[record[i]]", "record[i]", "cycles"),
    ("sample.c", "            memcpy(work, r + 8, len);", "", "leak_second"),
    ("inputs.py", "return integers(256 ** size, size, r) |", 'return {"0": lambda: bytes(size)} |', "leak_ones"),
    ("inputs.py", "for i, name, c in secret:", "for i, name, c in secret[:1]:", "leak_second"),
    ("inputs.py", 'if mark == "=":', "if False:", "public_fixed"),
    ("inputs.py", 'if hasattr(given, "relations"):', "if False:", "leak_relation"),
    ("inputs.py", "lambda i=i: bytes([i])", "lambda: bytes(1)", "leak_case"),
    ("inputs.py", " and not skip(g[0])", "", "accepted"),
    ("run.py", "return any(re.fullmatch(x,", "return any(re.search(x[-3:],", "leak_second|leak_next"),
    ("run.py", "judge.confirm(rows, judge.judge(*stored(c[\"key\"], 2))[0])", "rows.clear()", "leak_second"),
    ("run.py", 'elif flag == "stands" or flag == "open" and verdict != "differs":', "elif False:", "leak_finer"),
    ("judge.py", "total.sum(0) / np.maximum(count.sum(0), 1))", "np.random.default_rng(calls + time[0]).random(n))", "leak_finer"),
    ("judge.py", "z=z, varying", "z=0.0, varying", S),
    ("judge.py", "limit=limit ** 0.5", "limit=limit", S),
    ("judge.py", "= 4.5, 3.5, 2.5, 3.0, 5.8", "= 3.0, 3.5, 2.5, 3.0, 5.8", S),
    ("judge.py", "= 4.5, 3.5, 2.5, 3.0, 5.8", "= 4.5, 2.5, 2.5, 3.0, 5.8", S),
    ("judge.py", "= 4.5, 3.5, 2.5, 3.0, 5.8", "= 4.5, 3.5, 3.5, 1.0, 5.8", S),
    ("judge.py", "= 4.5, 3.5, 2.5, 3.0, 5.8", "= 4.5, 3.5, 2.5, 3.0, 4.0", S),
    ("judge.py", 'if flags & {"open", "flagged"}:', "if False:", S),
    ("judge.py", 'else "noisy")', 'else "pass")', S),
    ("judge.py", 'if abs(r["z"]) > FLAG else ""', 'if r["z"] > FLAG else ""', S),
    ("judge.py", "rms[g], 0.0, z_rms[g]", "rms[g], 0.0, 0.0", S),
    ("judge.py", "max(0, st.norm.isf(max(st.f.sf(", "min(0, st.norm.isf(max(st.f.sf(", S),
    ("judge.py", "0.0, max(z, 0), k)", "0.0, 0, k)", S),
    ("judge.py", "0.0, st.norm.isf(tail), k)", "0.0, 0, k)", S),
    ("judge.py", "previous[pick][ref]", "group[pick][ref]", S),
    ("judge.py", "c[0][g], c[1][g], c[2][g]", "c[0][g], c[1][g], 0", S),
    ("judge.py", "/ (REFERENCE - 1) * (1 + 1 / REFERENCE)", "/ (REFERENCE - 1) * 2", S),
]


def passes(d, by):
    run = lambda *c: subprocess.run(c, cwd=d, capture_output=True).returncode == 0
    if by == S:
        return run(sys.executable, "simulate.py")
    open(d + "/accept", "w").write("plant - accepted X:0\n")
    return run("make") and run("bash", "link.sh", "build", "plants", "plants.c", "-ldl") and run(
        sys.executable, "run.py", "out", "build/@/plants.so", "--inputs", "example/classes.py", "--accept", "accept", "--planted", "--no-controls",
        "--only", by, "--calls", "2000", "--seconds", "2", "--finer", "2", "--rounds", "1", *(["--cpus", sys.argv[1]] if sys.argv[1:] else []))


left = 0
for name, old, new, by in [("run.py", "", "", "."), ("run.py", "", "", S)] + MUTANTS:
    if by == "leak_mxcsr" and os.uname().machine != "x86_64":
        continue
    with tempfile.TemporaryDirectory() as t:
        d = shutil.copytree(HERE, t + "/ct", ignore=shutil.ignore_patterns("build", "target"))
        text = open(f"{d}/{name}").read()
        assert old in text, old
        open(f"{d}/{name}", "w").write(text.replace(old, new, 1))
        ok = passes(d, by) == (not old)
    left += not ok
    print("ok  " if ok else "FAIL", name, old and f"{old.strip()[:60]} -> {new[:40]}: {by}" or "unchanged: " + by, flush=True)
print("FAIL" if left else "PASS")
sys.exit(left > 0)
