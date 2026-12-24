#!/usr/bin/env python3
"""Sanitizers, Miri and fuzzing, with one form of record. Run in a note's folder.

    dynamic.py sanitize|miri|fuzz NAME PATH... [-C FOLDER] [--seconds N] [--options TEXT] -- COMMAND...

COMMAND runs in FOLDER, in a copy of the note that holds only PATH.... With RECORD=1, as under check.sh
--record, the result is stored as results/KIND-NAME.txt. TEXT is added to ASAN_OPTIONS, or replaces MIRIFLAGS.

sanitize  For C, the command compiles with $SANITIZE. For Rust, it is cargo test --tests. Fails on any report,
          also from a child process, and if no process ran under the sanitizer or cargo ran no test.
miri      The command is cargo miri test. Fails if no test ran, or if cargo built anything outside Miri.
fuzz      The command builds libFuzzer programs: $FUZZ_CC -o $OUT/TARGET ..., or cargo fuzz build. It may put
          inputs into $SEEDS/TARGET/. Each program runs for N seconds: 30, or 3600 for a record.
"""
import argparse, os, re, shutil, subprocess, sys, tempfile
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

sys.dont_write_bytecode = True
import record

NIGHTLY = "nightly-2026-11-14"  # for Miri alone
CARGO_FUZZ = "0.13.2"
SANITIZE = "-fsanitize=address,undefined -fno-sanitize-recover=all -fno-omit-frame-pointer -g"
# Adds the flag to those of the note's own configuration, for all but build scripts and macros.
WRAPPER = '#!/bin/sh\ncase " $* " in *" --target "*) exec "$@" -Zsanitizer=address ;; *) exec "$@" ;; esac\n'
# GCC's library for undefined behaviour ignores log_path beside that for addresses, but it calls this hook.
HOOK = '#include <stdio.h>\nvoid __ubsan_on_report(void) { FILE *f = fopen(LOG, "w"); fputs("runtime error: ", f); fclose(f); }'
REPORT = r"ERROR: \w+Sanitizer.*|runtime error: .*"
COUNTS = r"^(test result: .*?)(?:; finished.*)?$|^((?:PASS|ok) .*|(?!running).*\b\d+ (?:vectors|cases|tests)\b.*)$"


def run(command, folder, **env):
    child = subprocess.run(command, cwd=folder, env={**os.environ, **env}, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                           text=True, errors="replace")
    print(child.stdout)
    return child.returncode == 0, child.stdout


def skip(why):
    print("SKIP", why)
    sys.exit(77)


def counts(out):
    return [a or b for a, b in re.findall(COUNTS, out, re.M)]


def host(folder):
    try:
        return re.search(r"host: (\S+)", subprocess.check_output(["rustc", "-vV"], cwd=folder, text=True))[1]
    except FileNotFoundError:
        return ""


def tests(out):
    return sum(map(int, re.findall(r"^test result: ok. (\d+) passed", out, re.M)))


def sanitize(command, folder, work, options):
    (work / "rustc").write_text(WRAPPER)
    (work / "rustc").chmod(0o755)
    (work / "log").mkdir()
    subprocess.run(["cc", "-shared", "-fPIC", f'-DLOG="{work}/log/hook"', "-xc", "-", "-o", work / "hook.so"], input=HOOK, text=True, check=True)
    passed, out = run(command, folder, SANITIZE=SANITIZE, LD_PRELOAD=str(work / "hook.so"),
                      RUSTC_WRAPPER=str(work / "rustc"), RUSTC_BOOTSTRAP="1",
                      CARGO_BUILD_TARGET=host(folder), CARGO_TARGET_DIR=str(work / "target"),
                      ASAN_OPTIONS=f"atexit=1:log_path={work}/log/a:verify_asan_link_order=0:detect_stack_use_after_return=1:{options.options}",
                      UBSAN_OPTIONS=f"log_path={work}/log/u:print_stacktrace=1")
    logs = [path.read_text(errors="replace") for path in (work / "log").iterdir()]
    reports = [log for log in [*logs, out] if re.search(REPORT, log)]
    print(*reports[:3], sep="\n")
    passed = passed and (tests(out) or not (work / "target").exists())
    body = [*counts(out), f"processes under the sanitizer: {len(logs)}", f"reports: {len(reports)}"]
    return passed and logs and not reports, body


def miri(command, folder, work, options):
    if record.version("cargo", f"+{NIGHTLY}", "miri") == "absent":
        skip(f"needs: rustup toolchain install {NIGHTLY} --profile minimal -c miri -c rust-src")
    flags = options.options or "-Zmiri-strict-provenance -Zmiri-symbolic-alignment-check"
    passed, out = run(command, folder, RUSTUP_TOOLCHAIN=NIGHTLY, MIRIFLAGS=flags, CARGO_TARGET_DIR=str(work / "target"))
    alone = [p.name for p in (work / "target").glob("*/")] == ["miri"]
    return passed and alone and tests(out) and "Undefined Behavior" not in out, [f"{NIGHTLY} {flags}", *counts(out), f"tests passed: {tests(out)}"]


def fuzz(command, folder, work, options):
    seconds = options.seconds
    if "cargo fuzz" in " ".join(command) and record.version("cargo", "fuzz") != f"cargo-fuzz {CARGO_FUZZ}":
        skip(f"needs: cargo install --locked cargo-fuzz@{CARGO_FUZZ}")
    out, seeds = work / "out", work / "seeds"
    out.mkdir(), seeds.mkdir()
    built, _ = run(command, folder, OUT=str(out), SEEDS=str(seeds), CARGO_TARGET_DIR=str(out), RUSTC_BOOTSTRAP="1",
                   FUZZ_CC=f"clang -O1 {SANITIZE.replace('=address', '=fuzzer,address')}")
    targets = sorted(p for p in [*out.glob("*"), *out.glob("*-*-*/release/*")] if p.is_file() and os.access(p, os.X_OK))
    if unused := {p.name for p in seeds.iterdir()} - {p.name for p in targets}:
        sys.exit(f"no target for the seeds {min(unused)}")

    def one(target):
        corpus = seeds / target.name
        corpus.mkdir(exist_ok=True)
        given = list(corpus.iterdir())
        longest = max([4096, *(2 * p.stat().st_size for p in given)])
        log = subprocess.run([target, corpus, f"-max_total_time={seconds}", f"-max_len={longest}", "-seed=1", "-timeout=60",
                              "-print_final_stats=1", f"-artifact_prefix={tempfile.gettempdir()}/fuzz-{target.name}-"],
                             cwd=folder, capture_output=True, text=True, errors="replace")
        runs = re.findall(r"number_of_executed_units: *(\d+)", log.stderr)
        edges = re.findall(r"cov: (\d+)", log.stderr)
        passed = log.returncode == 0 and runs and edges and int(edges[-1]) > 1 and b"__asan_init" in target.read_bytes()
        if not passed:
            print(log.stderr[-3000:])
        return passed, f"{target.name}\t{seconds}\t{len(given)}\t{''.join(runs[-1:])}\t{''.join(edges[-1:])}\t{'ok' if passed else 'failed'}"

    with ThreadPoolExecutor(int(os.environ.get("JOBS", os.cpu_count()))) as pool:
        rows = list(pool.map(one, targets))
    return built and rows and all(p for p, _ in rows), ["target\tseconds\tseeds\tinputs\tedges\tresult", *(row for _, row in rows)]


def main():
    if "--" not in sys.argv:
        sys.exit(__doc__)
    at, stored = sys.argv.index("--"), os.environ.get("RECORD") == "1"
    parser = argparse.ArgumentParser(usage=__doc__)
    parser.add_argument("kind", choices=("sanitize", "miri", "fuzz"))
    parser.add_argument("name")
    parser.add_argument("paths", nargs="+")
    parser.add_argument("-C", default=".")
    parser.add_argument("--seconds", type=int, default=3600 if stored else 30)
    parser.add_argument("--options", default="")
    options, command = parser.parse_args(sys.argv[1:at]), sys.argv[at + 1:]
    before = record.digest(options.paths)
    with tempfile.TemporaryDirectory() as work:
        folder = record.copy(options.paths, Path(work, "tree")) / options.C
        passed, body = globals()[options.kind](command, folder, Path(work), options)
    verdict = "PASS" if passed else "FAIL"
    print(*(f"COUNT {line}" for line in body), verdict, sep="\n")
    if stored:
        record.write(f"results/{options.kind}-{options.name}.txt", options.kind, verdict, options.paths, "\n".join(body), before,
                     options=options.options,
                     command=f"{options.C}: {' '.join(' '.join(command).split())}")
    sys.exit(not passed)


if __name__ == "__main__":
    main()
