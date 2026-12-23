"""Decide whether Lean accepted a proof, without trusting what the proof prints.

`lean file.lean` exiting 0 is not a proof. `sorry` is only a warning, options such
as `debug.skipKernelTC` skip the kernel, and text on stdout (including something
that looks like `#print axioms` output) is under the file's control. So a proof
counts here only after three separate processes agree:

1. `lean -o` elaborates the file to an `.olean`. Its output is a log, never evidence.
2. `leanchecker` replays every declaration of that `.olean` through Lean's kernel.
3. `lean_audit.lean` loads the `.olean` as data, runs none of its code, and reports
   each theorem's statement and axioms.

`accepted` also requires the axioms to be within Lean's standard three.

Elaborating a Lean file can run arbitrary code (`#eval`, macros). This module makes
such a file unable to fake a verdict through its output; it is not a sandbox. Run
files from people you do not trust in a container without credentials.
"""
import json
import os
import subprocess
import tempfile
from pathlib import Path

STANDARD_AXIOMS = frozenset(("propext", "Classical.choice", "Quot.sound"))
AUDITOR = Path(__file__).with_name("lean_audit.lean")
MODULE = "CrustAuditSubject"


class Audit:
    """`returncode`, `log` and `reason` describe the run; `theorems` maps each
    requested name to its report. Only `accepted` means proved."""

    def __init__(self, returncode, log, reason=None, theorems=None):
        self.returncode, self.log, self.reason = returncode, log, reason
        self.theorems = theorems or {}

    @property
    def accepted(self):
        return self.returncode == 0 and self.reason is None


def _run(argv, cwd, timeout, env=None):
    try:
        done = subprocess.run([str(a) for a in argv], cwd=cwd, env=env, capture_output=True,
                              text=True, encoding="utf-8", errors="replace", timeout=timeout)
    except subprocess.TimeoutExpired:
        return 124, "", f"timed out after {timeout}s"
    except OSError as exc:
        return 127, "", f"cannot run {argv[0]}: {exc}"
    return done.returncode, done.stdout, done.stderr


def _nonstandard(name, report):
    if not report.get("found"):
        return f"{name}: no such declaration in the compiled file"
    if not report["own"] or not report["theorem"]:
        return f"{name}: not a theorem of this file"
    extra = sorted(set(report["axioms"]) - STANDARD_AXIOMS)
    if extra:
        return f"{name}: rests on {', '.join(extra)}"
    return None


def audit(lean, source, theorems=None, timeout=180, imports=()):
    """Check `source` and the named `theorems` with the Lean binary `lean`.

    Without names, every theorem the file declares is checked, and an axiom it declares is a
    refusal. `imports` lists (module name, source) for local files it needs, in build order.
    They are compiled and replayed through the kernel too.
    """
    with tempfile.TemporaryDirectory(prefix="crust-audit-") as tmp:
        log, search = "", {**os.environ, "LEAN_PATH": tmp}
        modules = [*imports, (MODULE, source)]
        for module, text in modules:
            (Path(tmp) / f"{module}.lean").write_text(text, encoding="utf-8")
            rc, out, err = _run([lean, "-o", f"{module}.olean", f"{module}.lean"], tmp, timeout, search)
            log += out + err
            if rc != 0:
                return Audit(rc, log, "lean rejected the file")

        rc, prefix, err = _run([lean, "--print-prefix"], tmp, 30)
        bin_dir = Path(prefix.strip()) / "bin"
        checker = bin_dir / ("leanchecker.exe" if os.name == "nt" else "leanchecker")
        if rc != 0 or not checker.is_file():
            return Audit(127, log, "leanchecker not found next to lean (Lean 4.28 or later ships it)")
        env = {**os.environ, "LEAN_PATH": tmp,
               "PATH": os.pathsep.join((str(bin_dir), os.environ.get("PATH", "")))}
        for module, _ in modules:
            rc, out, err = _run([checker, module], tmp, timeout, env)
            if rc != 0:
                return Audit(rc, log, f"the kernel replay refused the file: {(out + err).strip()[-300:]}")

        names = ["--all"] if theorems is None else theorems
        rc, out, err = _run([lean, "--run", AUDITOR, MODULE, *names], tmp, timeout, env)
        try:
            reports = {r["name"]: r for r in json.loads(out)} if rc == 0 else None
        except (ValueError, KeyError, TypeError):
            reports = None
        if theorems is None:
            theorems = sorted(reports or ())
            if reports is not None and not theorems:
                return Audit(1, log, "the file declares no theorem")
        if reports is None or set(reports) != set(theorems):
            return Audit(rc or 1, log, f"the axiom audit did not run: {err.strip()[-300:]}")
    problems = [p for p in (_nonstandard(n, reports[n]) for n in theorems) if p]
    return Audit(0, log, "; ".join(problems) or None, reports)
