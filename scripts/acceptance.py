"""The release acceptance checks: one command here, the same command in CI.

    python scripts/acceptance.py [CHECK ...] [--strict] [--json report.json]

Each check is PASS, FAIL or NOT RUN. A check that could not run is never reported as passed, and
--strict turns it into a failure. RELEASE-CHECKLIST.md says what each one means.
"""
import argparse
from concurrent.futures import ThreadPoolExecutor
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
import tempfile
import time

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
CRUST = [sys.executable, str(ROOT / "crust")]
CHECKS = {}


class NotRun(Exception):
    pass


def check(name):
    def add(function):
        CHECKS[name] = function
        return function
    return add


def need(ok, what):
    if not ok:
        raise AssertionError(what)


def run(*command, code=0, timeout=900, **more):
    done = subprocess.run([str(c) for c in command], cwd=ROOT, capture_output=True, text=True, timeout=timeout, **more)
    need(done.returncode == code, f"{' '.join(map(str, command[-4:]))} ended with {done.returncode}, not {code}\n"
         + (done.stdout + done.stderr)[-2500:])
    return done.stdout + done.stderr


def text(path):
    return (ROOT / path).read_text(encoding="utf-8")


def tracked(*patterns):
    """Files in the repository, so a build folder or node_modules is never read."""
    listed = subprocess.run(["git", "ls-files", "-co", "--exclude-standard", "--", *patterns], cwd=ROOT, capture_output=True, text=True)
    if listed.returncode:
        raise NotRun("this needs a git checkout")
    return [p for p in listed.stdout.splitlines() if (ROOT / p).is_file()]


@check("version")
def version():
    from compiler.version import __version__
    need(re.fullmatch(r"\d+\.\d+\.\d+", __version__), f"odd version {__version__}")
    need(run(*CRUST, "--version").split()[:2] == ["crust", __version__], "crust --version disagrees")
    lock = json.loads(text("sdk/typescript/package-lock.json"))
    for where, found in (("package.json", json.loads(text("sdk/typescript/package.json"))["version"]),
                         ("package-lock.json", lock["version"])):
        need(found == __version__, f"sdk/typescript/{where} says {found}, not {__version__}")
    tag, commit = (re.search(rf'^{n}="(.*)"$', text("install.sh"), re.M).group(1) for n in ("RELEASE", "RELEASE_COMMIT"))
    need(bool(tag) == bool(commit), "install.sh must set both RELEASE and RELEASE_COMMIT, or neither")
    need(not tag or re.fullmatch(r"v\d+\.\d+\.\d+", tag) and re.fullmatch(r"[0-9a-f]{40}", commit),
         "install.sh must name a vX.Y.Z tag and a full commit")
    return f"{__version__}, installer: {tag or 'no release yet, installs main'}"


@check("pins")
def pins():
    from compiler.version import Z3_VERSION
    seen = 0
    for path in tracked("*.md", "*.yml", "*.html", "*.sh", "*.txt", "*.lock", "Dockerfile"):
        # an install command, or a requirement line: "z3-solver" alone or before a version, marker, extra or comment
        for found in re.finditer(r"(?:pip install[^\n`]*?\bz3-solver\b|^z3-solver(?=[ \t]*(?:[=<>~!;#\\@\[]|$)))(==[\d.]+)?", text(path), re.M):
            seen += 1
            pin = (found.group(1) or "").removeprefix("==")
            need(pin in (Z3_VERSION, Z3_VERSION + ".0"), f"{path} installs z3-solver {pin or 'without a version'}, not {Z3_VERSION}")
    need(seen > 10, "found too few install commands, so this check is not reading them")
    for path in ("native/requirements-install.lock", "e2b_runtime/requirements.lock"):
        for entry in text(path).replace("\\\n", " ").strip().splitlines():
            need("==" in entry and "--hash=sha256:" in entry, f"{path}: not held to a hash: {entry[:60]}")
    return f"Z3 {Z3_VERSION} in {seen} places, and every lock entry has a hash"


def _need_z3():
    from compiler.version import Z3_VERSION, z3_version
    if z3_version() is None:
        raise NotRun("z3-solver is not installed: use native/requirements-install.lock")
    need(z3_version() == Z3_VERSION, f"Z3 {z3_version()} is installed, not {Z3_VERSION}")


def _need_solders():
    try:
        import solders  # noqa: F401
    except ImportError:
        raise NotRun("solders is not installed: use native/requirements-install.lock") from None


@check("five-minutes")
def five_minutes():
    _need_z3()
    start = time.time()
    with tempfile.TemporaryDirectory() as folder:
        mine, out = Path(folder) / "my_program.crust", Path(folder) / "build"
        run(*CRUST, "new", "solana-program", "--out", mine)
        need("PROVED. 9 of 9 rules" in run(*CRUST, "program", mine, "--out-dir", out), "the starter was not proved")
        need(sorted(p.suffix for p in out.iterdir()) == [".json", ".json", ".so"], "expected a program, an IDL and a receipt")
        need("MATCHES" in run(*CRUST, "program", mine, "--receipt", out / "agent_budget.proof.json"), "the receipt does not hold")
        source, line = mine.read_text(encoding="utf-8"), "    require amount <= budget.limit - budget.spent;\n"
        need(line in source and line.strip() in text("docs/FIVE-MINUTES.md"), "the guide removes a line the starter does not have")
        mine.write_text(source.replace(line, ""), encoding="utf-8")
        need("BROKEN" in run(*CRUST, "program", mine, "--out-dir", out, code=1), "the broken program was not caught")
        need(not list(out.glob("*.so")), "a program that is not proved was written")
    seconds = time.time() - start
    need(seconds < 60, f"it took {seconds:.0f} s")
    return f"new, prove, check the receipt and catch a broken rule in {seconds:.1f} s"


@check("sdk-python")
def sdk_python():
    _need_z3()
    _need_solders()
    for name in ("payments", "token_accounting", "agent_policy"):
        run(*CRUST, "python", ROOT / f"sdk/python/examples/{name}.py")
    run(*CRUST, "python", ROOT / "sdk/python/make_vectors.py", "--check")
    return "three examples ran in the local VM and match the vectors"


@check("sdk-typescript")
def sdk_typescript():
    node = shutil.which("node")
    found = subprocess.run([node, "--version"], capture_output=True, text=True).stdout if node else ""
    parts = tuple(int(n) for n in re.findall(r"\d+", found)[:2])
    if parts < (22, 18):
        raise NotRun(f"needs Node 22.18 or newer, found {found.strip() or 'none'}")
    out = run(node, "--test", ROOT / "sdk/typescript/test/sdk.test.ts")
    passed = re.search(r"\bpass ([1-9]\d*)", out)
    need(passed and re.search(r"\bfail 0\b", out), out[-1500:])
    return f"{passed.group(1)} tests"


@check("installer")
def installer():
    need(text("install.sh") == text("site/install.sh"), "install.sh and site/install.sh differ")
    if os.name == "nt":
        raise NotRun("needs a POSIX shell")
    run("sh", "-n", ROOT / "install.sh")
    with tempfile.TemporaryDirectory() as home:
        for bad in (["--version", "latest"], ["--version", "0.1.0", "--ref", "main"], ["--version"], ["--ref", "$(id)"]):
            run("sh", ROOT / "install.sh", *bad, code=1, env={"HOME": home, "PATH": os.environ["PATH"]})
        need(not any(Path(home).iterdir()), "a refused option left files behind")
    return "both copies are the same, and bad options are refused"


@check("contributors")
def contributors():
    stale = re.compile(r"authori[sz]ed (repository access|collaborator|access,|repo root)|written (contribution agreement|authorization)"
                       r"|under a proprietary license|does not grant public redistribution", re.I)
    for path in tracked("*.md", ".github/ISSUE_TEMPLATE/*"):
        found = stale.search(re.sub(r"\s+", " ", text(path)))
        need(not found, f"{path} still says: {found and found.group(0)}")
    for path in ("CONTRIBUTING.md", ".github/PULL_REQUEST_TEMPLATE.md"):
        for words in ("Apache 2.0", "Signed-off-by"):
            need(words in text(path), f"{path} does not mention {words}")
    return "Apache 2.0 with a sign-off, everywhere"


@check("archive")
def archive():
    from scripts.make_release import build
    if not (ROOT / ".git").exists():
        raise NotRun("this needs a git checkout")
    (name, one, manifest), (_, two, _) = build("HEAD"), build("HEAD")
    need(one == two, "two builds of the same commit differ")
    return f"{name}, {len(one):,} bytes, commit {manifest['commit'][:9]}"


@check("evidence")
def evidence():
    return run(sys.executable, "scripts/check_evidence.py").strip().splitlines()[-1]


@check("conformance")
def conformance():
    out = run(sys.executable, "-m", "unittest", "discover", "-s", "conformance/tests", "-p", "check_*.py")
    return re.search(r"Ran \d+ tests?", out).group(0)


@check("unit")
def unit():
    """Each test file in its own process, several at a time."""
    names = sorted(p.stem for p in (ROOT / "tests").glob("test_*.py"))

    def one(name):
        done = subprocess.run([sys.executable, "-m", "unittest", "discover", "-s", "tests", "-t", ".", "-p", f"{name}.py"], cwd=ROOT, capture_output=True, text=True)
        ran = re.search(r"^Ran (\d+) test", done.stderr, re.M)
        skipped = re.search(r"skipped=(\d+)", done.stderr)
        return name, done.returncode, int(ran.group(1)) if ran else 0, int(skipped.group(1)) if skipped else 0, done.stderr[-1500:]

    with ThreadPoolExecutor(max(1, os.cpu_count() or 1)) as pool:
        rows = list(pool.map(one, names))
    # Python 3.12 and later end with 5 when every test in a file was skipped.
    bad = [r for r in rows if r[1] and not (r[1] == 5 and r[2] == r[3])]
    need(not bad, "\n".join(f"{r[0]}:\n{r[4]}" for r in bad))
    total, skipped = sum(r[2] for r in rows), sum(r[3] for r in rows)
    need(total > 100, f"only {total} tests ran")
    return f"{total - skipped} passed, {skipped} skipped, in {len(names)} files"


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("checks", nargs="*", metavar="CHECK", help=", ".join(CHECKS))
    parser.add_argument("--strict", action="store_true", help="fail if a check could not run")
    parser.add_argument("--json", type=Path, help="also write a report here")
    args = parser.parse_args(argv)
    unknown = [c for c in args.checks if c not in CHECKS]
    if unknown:
        parser.error(f"unknown check {', '.join(unknown)}. There is: {', '.join(CHECKS)}")
    rows = []
    for name in args.checks or CHECKS:
        start = time.time()
        try:
            state, note = "PASS", CHECKS[name]()
        except NotRun as reason:
            state, note = "NOT RUN", str(reason)
        except Exception as error:                          # one broken check must not hide the others
            state, note = "FAIL", f"{type(error).__name__}: {error}"
        rows.append({"check": name, "result": state, "detail": note, "seconds": round(time.time() - start, 1)})
        print(f"{state:8} {name:15} {note}", flush=True)
    count = {s: sum(r["result"] == s for r in rows) for s in ("PASS", "FAIL", "NOT RUN")}
    print(f"\n{count['PASS']} passed, {count['FAIL']} failed, {count['NOT RUN']} not run")
    if args.json:
        args.json.write_text(json.dumps({"schema": "crust/acceptance/v1", "checks": rows}, indent=2) + "\n", encoding="utf-8")
    return 1 if count["FAIL"] or args.strict and count["NOT RUN"] else 0


if __name__ == "__main__":
    raise SystemExit(main())
