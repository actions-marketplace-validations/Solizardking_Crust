"""`crust lab`: replay the research proofs and say exactly what was checked.

    crust lab list                     every artifact, without running anything
    crust lab verify [ID...]           replay them and write a report
    crust lab compare MINE [REPORT]    compare two reports, artifact by artifact
    crust lab show REPORT              the report as a Markdown table

A report is a dated snapshot. It names the exact bytes, statements, axioms and tools, so
someone else can run the same thing and compare. It is not an audit, and a proof here is
about a model unless its own scope says otherwise.
"""
import fnmatch
import hashlib
import json
import os
import platform
import re
import subprocess
import sys
import tempfile
import time
import urllib.error
import urllib.request
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
CATALOG = "research/lab/catalog.json"
REPORT = "research/lab/report.json"
REPORT_SCHEMA = "crust/research-lab-report/v1"
VERSION = "1.0.0"
SPEC, C_CODE, LEAN, SOURCE = "spec_receipt", "c_receipt", "lean_file", "spec_file"
RECEIPT_KINDS = {"crust/verification-receipt/v1": SPEC, "crust/c-verification-receipt/v1": C_CODE}
STATUSES = ("verified", "failed", "not_run")
# Imported Crust-SVM snapshot: a Lake package whose Lean files import LeanSVM.*, which the lab does
# not build. It is checked by crust-svm/scripts/check.sh instead (see docs/crust-svm.md).
# crypto-notes/ and percolator-crust/ are imported snapshots with their own checkers
# (see docs/sync-provenance.md); crypto-notes/ also carries deliberate sorry controls.
# The Clarity counter is a Lake package with its own Lean version, built on lean-clarity (see its README).
SEPARATE_PROJECTS = ("crust-svm/", "crypto-notes/", "percolator-crust/", "svm-notes/research/clarity-capped-counter/")
LEAN_SECONDS = 900
MAX_STATEMENT = 1500
# A checker that accepts any of these is broken, and none of its verdicts count.
FAKES = {
    "sorry": "theorem t : False := by sorry",
    "a printed claim": "theorem t : False := sorryAx _ true\n#eval IO.println \"'t' does not depend on any axioms\"",
    "its own axiom": "axiom a : False\ntheorem t : False := a",
    "an unnamed second theorem": "theorem fine : True := trivial\ntheorem t : False := by sorry",
}


class LabError(ValueError):
    """A problem with the lab's own files or arguments. Safe to print."""


def _sha256(data):
    return hashlib.sha256(data).hexdigest()


def _git_blob(data):
    return hashlib.sha1(b"blob %d\0" % len(data) + data).hexdigest()


def _git(root, *args):
    try:
        done = subprocess.run(["git", *args], cwd=root, capture_output=True, timeout=60)
    except (OSError, subprocess.TimeoutExpired):
        return None
    return done.stdout if done.returncode == 0 else None


# ---------------------------------------------------------------- what there is to check

def load_catalog(root=ROOT):
    return json.loads((root / CATALOG).read_text(encoding="utf-8"))


def _group(path, catalog):
    for group in catalog["groups"]:
        if any(fnmatch.fnmatchcase(path, pattern) for pattern in group["match"]):
            return group["id"]
    return "other"


def artifacts(root=ROOT, catalog=None):
    """Every Lean file, proof receipt and spec in the repository, plus the pinned files elsewhere.

    They are found, not listed by hand, so a new proof cannot be left out by accident. A spec is
    listed on its own only when no receipt here holds the same source.
    """
    from compiler.spec import is_spec_source
    catalog = catalog or load_catalog(root)
    listed = _git(root, "ls-files", "-z", "*.lean", "*.json", "*.crust")
    if listed is None:
        raise LabError("run this in a git clone of Crust, so that it can list the proof files")
    found, specs, recorded = [], {}, set()
    for path in sorted(listed.decode("utf-8").split("\0")):
        if not path or not (root / path).is_file() or path in catalog["not_proofs"]:
            continue
        if path.startswith(SEPARATE_PROJECTS):
            continue
        kind = LEAN if path.endswith(".lean") else None
        if path.endswith(".json") and "receipt" in path and not path.startswith("research/"):
            try:
                receipt = json.loads((root / path).read_bytes())
                kind = RECEIPT_KINDS.get(receipt.get("schema"))
            except (ValueError, AttributeError):
                kind = None
            if kind == SPEC:
                recorded.add(receipt.get("source"))
        if path.endswith(".crust"):
            text = (root / path).read_text(encoding="utf-8")
            if is_spec_source(text):
                specs[path] = text
        if kind:
            found.append({"id": path, "kind": kind, "group": _group(path, catalog), "path": path})
    found += [{"id": path, "kind": SOURCE, "group": _group(path, catalog), "path": path}
              for path, text in specs.items() if text not in recorded]
    found.sort(key=lambda item: item["id"])
    for source in catalog["elsewhere"]:
        for item in source["files"]:
            found.append({
                "id": f"{source['repository'].split('/')[1]}:{item['path']}", "kind": item["kind"],
                "group": item["group"], "path": item["path"], "repository": source["repository"],
                "commit": source["commit"], "sha256": item["sha256"]})
    return found


def fetch(repository, commit, path, root=ROOT, offline=False, sha256=None):
    """One file at one commit, from this clone, the cache or GitHub. Returns (bytes, problem)."""
    if repository == "Solizardking/Crust":
        data = _git(root, "show", f"{commit}:{path}")
        if data is not None:
            return data, None
    cache = Path(os.environ.get("XDG_CACHE_HOME") or Path.home() / ".cache") / "crust-lab"
    cached = cache / hashlib.sha256(f"{repository}@{commit}:{path}".encode()).hexdigest()
    if cached.is_file():
        data = cached.read_bytes()
        if sha256 is None or _sha256(data) == sha256:
            return data, None
    if offline:
        return None, "not downloaded yet, and --offline was given"
    url = f"https://raw.githubusercontent.com/{repository}/{commit}/{path}"
    try:
        with urllib.request.urlopen(url, timeout=30) as reply:
            data = reply.read(8 << 20)
    except urllib.error.HTTPError as exc:
        return None, "not public: GitHub answers 404" if exc.code == 404 else f"GitHub answers {exc.code}"
    except OSError as exc:
        return None, f"download failed: {exc}"
    try:
        cache.mkdir(parents=True, exist_ok=True)
        cached.write_bytes(data)
    except OSError:
        pass                                    # a cache is a convenience
    return data, None


# ---------------------------------------------------------------- checking one artifact

def _theorem(name, statement, axioms):
    statement = " ".join(statement.split())
    short = statement if len(statement) <= MAX_STATEMENT else statement[:MAX_STATEMENT] + "…"
    return {"name": name, "statement": short, "statement_sha256": _sha256(statement.encode("utf-8")),
            "axioms": sorted(axioms)}


def _imports(path, text, root, seen):
    """Local Lean files that `text` imports, in build order. Lean's own modules are not local."""
    out = []
    for module in re.findall(r"^import\s+(\S+)", text, re.M):
        for folder in (path.parent, root):
            local = folder / f"{module}.lean"
            if module not in seen and re.fullmatch(r"\w+", module) and local.is_file():
                seen.add(module)
                inner = local.read_text(encoding="utf-8")
                out += _imports(local, inner, root, seen) + [(module, inner)]
                break
    return out


def _check_lean(data, item, root, lean):
    from prover.lean_audit import audit
    text = data.decode("utf-8")
    imports = _imports(root / item["path"], text, root, set()) if "repository" not in item else []
    result = audit(lean, text, None, LEAN_SECONDS, imports)
    # Structures and inductive types bring theorems of their own. They are audited like the rest,
    # and counted apart, because nobody wrote them.
    written = set(re.findall(r"\b(?:theorem|lemma)\s+([\w.'«»]+)", text))
    last = {name.split(".")[-1] for name in written}
    mine = [n for n in sorted(result.theorems) if n.split(".")[-1] in last]
    theorems = [_theorem(n, result.theorems[n].get("statement", ""), result.theorems[n].get("axioms", []))
                for n in mine]
    extra = {"generated_theorems": len(result.theorems) - len(mine)}
    if imports:
        extra["imports"] = [{"module": m, "sha256": _sha256(t.encode("utf-8"))} for m, t in imports]
    if not result.accepted:
        return ("not_run" if result.returncode in (124, 127) else "failed"), result.reason, theorems, extra
    return "verified", None, theorems, extra


def _check_spec(data, item, root, lean):
    from prover.engine import verify_receipt
    receipt = json.loads(data)
    code, messages = verify_receipt(receipt)
    rows = receipt.get("obligations") or []
    theorems = [_theorem(r["name"], r["statement"], r.get("axioms") or []) for r in rows] if code == 0 else []
    if code:
        return "failed", messages[-1], theorems, {}
    # verify_receipt passes over obligations that nobody claims to have proved here.
    skipped = [r["name"] for r in rows if r["status"] != "proved" or r["backend"] != "lean-local"]
    if skipped or not rows:
        return "not_run", f"no local proof to replay for: {', '.join(skipped) or 'anything'}", theorems, {}
    return "verified", None, theorems, {"source_sha256": receipt["source_sha256"]}


def _check_source(data, item, root, lean):
    """A spec that nobody has kept a receipt for: prove it now. An `omni` spec is proved once per chain."""
    from compiler.omnichain import compile_omni
    from prover.engine import prove_spec
    text = data.decode("utf-8")
    with tempfile.TemporaryDirectory(prefix="crust-lab-") as tmp:
        if re.search(r"^\s*chain\s+omni\s*;", text, re.M):
            bundle = Path(tmp) / "bundle"
            compile_omni(text, bundle)
            paths = {f"{p.parent.name}.": p for p in sorted(bundle.glob("*/*.crust"))}
        else:
            (Path(tmp) / "spec.crust").write_bytes(data)
            paths = {"": Path(tmp) / "spec.crust"}
        receipts = {prefix: prove_spec(path) for prefix, path in paths.items()}
    rows = [(prefix, r) for prefix, receipt in receipts.items() for r in receipt["obligations"]]
    bad = [f"{prefix}{r['name']}: {r.get('reason') or r['status']}" for prefix, r in rows
           if r["status"] != "proved" or r["backend"] != "lean-local"]
    theorems = [_theorem(prefix + r["name"], r["statement"], r["axioms"] or []) for prefix, r in rows if not bad]
    if bad or not rows:
        return "failed", bad[0] if bad else "the spec has no obligation", [], {}
    return "verified", None, theorems, {}


def _check_c(data, item, root, lean):
    from crust_c.verify import check_receipt
    report = check_receipt(json.loads(data))
    theorems = [_theorem(o["name"], o["claim"], o["axioms"]) for o in report["obligations"]]
    if report["status"] == "unknown":
        return ("failed" if report["rejected"] else "not_run"), report["reason"], theorems, {}
    if report["status"] == "refuted":
        return "verified", None, theorems, {
            "refutes": "The proof is a counterexample: the C function does not meet its specification."}
    return "verified", None, theorems, {}


CHECKS = {LEAN: _check_lean, SPEC: _check_spec, C_CODE: _check_c, SOURCE: _check_source}


def check(item, root=ROOT, lean=None, offline=False):
    """Replay one artifact. Only `verified` means that everything in it was checked again."""
    began, result = time.monotonic(), dict(item, status="not_run", reason=None, theorems=[])
    if "repository" in item:
        data, problem = fetch(item["repository"], item["commit"], item["path"], root, offline, item["sha256"])
        if data is None:
            return dict(result, reason=problem)
        if _sha256(data) != item["sha256"]:
            return dict(result, status="failed", reason="the file differs from its pinned SHA-256")
    else:
        data = (root / item["path"]).read_bytes()
    result.update(sha256=_sha256(data), git_blob=_git_blob(data), bytes=len(data))
    if lean is None:
        return dict(result, reason="Lean was not found")
    try:
        status, reason, theorems, extra = CHECKS[item["kind"]](data, item, root, lean)
    except Exception as exc:                    # a crash is a failure to check, never a pass
        status, reason, theorems, extra = "failed", f"the check stopped: {type(exc).__name__}: {exc}", [], {}
    result.update(extra, status=status, reason=reason, theorems=theorems)
    return dict(result, seconds=round(time.monotonic() - began, 1))


def self_test(lean):
    """Names of the fake proofs that the checker accepted. Anything but [] stops the run."""
    from prover.lean_audit import audit
    return [name for name, source in FAKES.items() if audit(lean, source).accepted]


def check_baselines(root=ROOT, offline=False):
    """The files that each frozen baseline pins: are they still there, byte for byte?"""
    out = []
    for manifest in sorted((root / "research" / "baselines").glob("*/manifest.json")):
        for pin in json.loads(manifest.read_text(encoding="utf-8"))["artifacts"]:
            data, problem = fetch(pin["repository"], pin["commit"], pin["path"], root, offline)
            same = data is not None and _git_blob(data) == pin["git_blob_sha"]
            out.append({"baseline": manifest.parent.name, "repository": pin["repository"], "commit": pin["commit"],
                        "path": pin["path"], "git_blob": pin["git_blob_sha"],
                        "sha256": _sha256(data) if data is not None else None,
                        "status": "matches" if same else "not_run" if data is None else "failed",
                        "reason": None if same else problem or "the file differs from its pinned git blob"})
    return out


def check_programs(catalog, online):
    """Deployed programs against pinned SHA-256s, through a public RPC. Reads only."""
    from types import SimpleNamespace
    from crustcli.note import _ev_onchain_program
    keep = ("reason", "slot", "onchain_sha256", "upgrade_authority")
    out = []
    for pin in catalog["programs"]:
        seen = _ev_onchain_program(SimpleNamespace(online=online, environ=os.environ), dict(pin, kind="onchain-program"))
        out.append(dict(pin, status="matches" if seen["label"] == "matched" else seen["label"],
                        **{k: seen.get(k) for k in keep}))
    return out


def environment(root, lean):
    from prover.engine import lean_version
    commit = _git(root, "rev-parse", "HEAD")
    changed = _git(root, "status", "--porcelain", "--untracked-files=no", "--", ".", ":!research/lab")
    tools = ("crustcli/lab.py", "prover/engine.py", "prover/lean_audit.py", "prover/lean_audit.lean")
    real = _real_lean(lean)
    checker = real and real.with_name("leanchecker" + real.suffix)
    return {
        "crust_commit": commit.decode().strip() if commit else None,
        "crust_changed": None if changed is None else bool(changed.strip()),
        "lean": lean_version(lean) if lean else None,
        "lean_sha256": _sha256(real.read_bytes()) if real else None,
        "leanchecker_sha256": _sha256(checker.read_bytes()) if checker and checker.is_file() else None,
        "checker_sha256": {name: _sha256((root / name).read_bytes()) for name in tools},
        "python": platform.python_version(), "system": f"{platform.system()} {platform.machine()}",
    }


def _real_lean(lean):
    """The Lean binary itself. `lean` on the PATH is often elan's small launcher."""
    if not lean:
        return None
    try:
        done = subprocess.run([str(lean), "--print-prefix"], capture_output=True, text=True, timeout=60)
    except (OSError, subprocess.TimeoutExpired):
        return None
    path = Path(done.stdout.strip()) / "bin" / ("lean.exe" if os.name == "nt" else "lean")
    return path if done.returncode == 0 and path.is_file() else None


def summarize(report):
    rows = report["results"]
    return {"artifacts": len(rows), "theorems": sum(len(r["theorems"]) for r in rows if r["status"] == "verified"),
            **{status: sum(r["status"] == status for r in rows) for status in STATUSES}}


def verify(root=ROOT, ids=(), by=None, independent=False, offline=False, online=False, jobs=2, say=print):
    from prover.engine import find_lean
    catalog, lean = load_catalog(root), find_lean(os.environ)
    items = artifacts(root, catalog)
    if ids:
        unknown = [i for i in ids if not any(fnmatch.fnmatchcase(a["id"], i) for a in items)]
        if unknown:
            raise LabError(f"no artifact matches {', '.join(unknown)}; see `crust lab list`")
        items = [a for a in items if any(fnmatch.fnmatchcase(a["id"], i) for i in ids)]
    if lean:
        accepted = self_test(lean)
        if accepted:
            raise LabError(f"the checker accepted a false proof ({', '.join(accepted)}), so nothing here can be trusted")
        say(f"checker refused all {len(FAKES)} fake proofs")

    def one(item):
        row = check(item, root, lean, offline)
        say(f"{row['status']:<9} {row['id']}" + (f": {row['reason']}" if row["reason"] else ""))
        return row

    with ThreadPoolExecutor(max(1, jobs)) as pool:
        results = list(pool.map(one, items))
    report = {
        "schema": REPORT_SCHEMA, "lab_version": VERSION,
        "date": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "by": {"name": by, "independent": bool(independent)},
        "environment": environment(root, lean),
        "refused_fakes": sorted(FAKES) if lean else [],
        "complete": not ids, "results": results,
        "baselines": [] if ids else check_baselines(root, offline),
        "programs": [] if ids else check_programs(catalog, online),
        "limits": catalog["limits"],
    }
    report["summary"] = summarize(report)
    return report


# ---------------------------------------------------------------- reading reports

def problems(report):
    """What is wrong with a report's own shape. It says nothing about whether the results are true."""
    if type(report) is not dict or report.get("schema") != REPORT_SCHEMA:
        return [f"not a {REPORT_SCHEMA} report"]
    out = [f"missing {k}" for k in ("lab_version", "date", "by", "environment", "results", "summary", "limits")
           if k not in report]
    if out:
        return out
    for row in report["results"]:
        name = row.get("id")
        if row.get("status") not in STATUSES or row.get("kind") not in CHECKS:
            out.append(f"{name}: unknown status or kind")
        elif row["status"] == "verified" and not (re.fullmatch(r"[0-9a-f]{64}", row.get("sha256") or "") and row["theorems"]):
            out.append(f"{name}: verified, but without a hash or a theorem")
        elif row["status"] != "verified" and not row.get("reason"):
            out.append(f"{name}: {row['status']} without a reason")
    if len({r.get("id") for r in report["results"]}) != len(report["results"]):
        out.append("an artifact is listed twice")
    if not out and report["summary"] != summarize(report):
        out.append("the summary does not match the results")
    return out


def _claims(row):
    return sorted((t["name"], t["statement_sha256"], tuple(t["axioms"])) for t in row["theorems"])


def compare(mine, other):
    """[(verdict, artifact, detail)]. `differs` is the only verdict that disputes a result."""
    theirs, rows = {r["id"]: r for r in other["results"]}, []
    for row in mine["results"]:
        old = theirs.pop(row["id"], None)
        if old is None:
            rows.append(("new", row["id"], "only in the first report"))
        elif "not_run" in (row["status"], old["status"]):
            rows.append(("not_compared", row["id"], row["reason"] or old["reason"]))
        elif row["sha256"] != old["sha256"]:
            rows.append(("changed", row["id"], "the file is a different version"))
        elif row["status"] != old["status"]:
            rows.append(("differs", row["id"], f"{row['status']} here, {old['status']} there: {row['reason'] or old['reason']}"))
        elif _claims(row) != _claims(old):
            rows.append(("differs", row["id"], "same file, but other statements or axioms"))
        else:
            rows.append(("same", row["id"], None))
    if mine.get("complete", True):
        rows += [("missing", name, "only in the second report") for name in sorted(theirs)]
    return rows


def _cell(text):
    return str(text).replace("|", "\\|").replace("\n", " ")


def _url(row):
    if "repository" in row:
        return f"https://github.com/{row['repository']}/blob/{row['commit']}/{row['path']}"
    return f"../../{row['path']}"


def markdown(report, catalog):
    s, env, by = report["summary"], report["environment"], report["by"]
    commit = env["crust_commit"] or "unknown"
    lines = [
        "# Verification report", "",
        f"{s['verified']} of {s['artifacts']} artifacts verified, {s['failed']} failed, {s['not_run']} not run. "
        f"{s['theorems']} theorems.", "",
        f"- **When:** {report['date']}",
        f"- **Who:** {by['name'] or 'not stated'}" + (", as an independent reviewer" if by["independent"] else ", not an independent reviewer"),
        f"- **Crust:** `{commit}`" + (" with uncommitted changes" if env["crust_changed"] else ""),
        f"- **Lean:** {env['lean']}, binary `{env['lean_sha256']}`",
        f"- **Kernel replay:** `leanchecker`, binary `{env['leanchecker_sha256']}`",
        f"- **Machine:** {env['system']}, Python {env['python']}",
        f"- **Fake proofs refused first:** {', '.join(report['refused_fakes']) or 'none tried'}", "",
        "Generated by `crust lab show`. The [JSON](report.json) has every statement and axiom.", "", "## Limits", "",
        *[f"- {limit}" for limit in report["limits"]], ""]
    names = {g["id"]: g for g in catalog["groups"]}
    for group in [*names, "other"]:
        rows = [r for r in report["results"] if r["group"] == group]
        if not rows:
            continue
        about = names.get(group, {"title": "Other", "scope": "Not described in the catalog yet."})
        lines += [f"## {about['title']}", "", about["scope"], "", "| Artifact | Result | Theorems | Axioms | SHA-256 |",
                  "| --- | --- | --- | --- | --- |"]
        for r in rows:
            axioms = sorted({a for t in r["theorems"] for a in t["axioms"]})
            result = r["status"].replace("_", " ") + (f": {_cell(r['reason'])}" if r["reason"] else "")
            if r.get("refutes"):
                result += " (a counterexample)"
            lines.append(f"| [{_cell(r['id'])}]({_url(r)}) | {result} | {len(r['theorems'])} | "
                         f"{', '.join(axioms) or 'none'} | `{r.get('sha256') or 'none'}` |")
        lines.append("")
    if report["baselines"]:
        lines += ["## Frozen baselines", "", "| Baseline | Pinned file | Result | SHA-256 |", "| --- | --- | --- | --- |"]
        lines += [f"| {p['baseline']} | {p['repository'].split('/')[1]}: {p['path']} at `{p['commit'][:9]}` | "
                  f"{p['status'].replace('_', ' ')}" + (f": {_cell(p['reason'])}" if p["reason"] else "") +
                  f" | `{p['sha256'] or 'none'}` |" for p in report["baselines"]] + [""]
    if report["programs"]:
        lines += ["## Deployed programs", "", "Matching bytes show which program is deployed, not that it is correct. "
                  "Each result trusts the RPC and holds for the slot shown. An upgradeable program can change.", "",
                  "| Program | Cluster | Result | Slot | SHA-256 |", "| --- | --- | --- | --- | --- |"]
        lines += [f"| {p['title']} `{p['program']}` | {p['cluster']} | {p['status'].replace('_', ' ')}" +
                  (f": {_cell(p['reason'])}" if p["reason"] else "") + (", upgradeable" if p["upgrade_authority"] else "") +
                  f" | {p['slot'] or 'none'} | `{p['elf_sha256']}` |" for p in report["programs"]] + [""]
    return "\n".join(lines)


# ---------------------------------------------------------------- command line

def _load(path):
    try:
        report = json.loads(Path(path).read_text(encoding="utf-8"))
    except (OSError, ValueError) as exc:
        raise LabError(f"cannot read {path}: {exc}") from None
    found = problems(report)
    if found:
        raise LabError(f"{path}: {found[0]}")
    return report


def add_parser(sub):
    p = sub.add_parser("lab", help="replay the research proofs and compare reports")
    lab = p.add_subparsers(dest="lab_command", required=True)
    a = lab.add_parser("list", help="every artifact, without running anything")
    a.add_argument("--json", action="store_true")
    a = lab.add_parser("verify", help="replay the proofs and write a report")
    a.add_argument("ids", nargs="*", metavar="ID", help="artifact ids or patterns (default: all)")
    a.add_argument("--out", type=Path, default=Path("lab-report.json"))
    a.add_argument("--by", help="your name or handle, for the report")
    a.add_argument("--independent", action="store_true", help="you wrote neither the code nor its evidence")
    a.add_argument("--offline", action="store_true", help="download nothing")
    a.add_argument("--online", action="store_true", help="also read deployed programs from a public RPC")
    a.add_argument("--jobs", type=int, default=min(4, os.cpu_count() or 1))
    a = lab.add_parser("compare", help="compare your report with the published one")
    a.add_argument("mine", type=Path)
    a.add_argument("report", type=Path, nargs="?", default=ROOT / REPORT)
    a = lab.add_parser("show", help="a report as Markdown")
    a.add_argument("report", type=Path, nargs="?", default=ROOT / REPORT)
    p.set_defaults(func=run)


def run(args):
    """0 = everything asked for was checked and passed, 1 = something failed or differs,
    3 = nothing failed, but something was not checked."""
    try:
        if args.lab_command == "list":
            items = artifacts()
            print(json.dumps(items, indent=2) if args.json else "\n".join(f"{a['kind']:<13} {a['id']}" for a in items))
            return 0
        if args.lab_command == "verify":
            if args.offline and args.online:
                raise LabError("choose --offline or --online, not both")
            report = verify(ids=args.ids, by=args.by, independent=args.independent, offline=args.offline,
                            online=args.online, jobs=args.jobs, say=lambda line: print(line, flush=True))
            args.out.write_text(json.dumps(report, indent=1, ensure_ascii=False) + "\n", encoding="utf-8")
            s = report["summary"]
            print(f"{s['verified']} of {s['artifacts']} artifacts verified, {s['failed']} failed, {s['not_run']} not run; "
                  f"{s['theorems']} theorems\nreport -> {args.out}")
            rest = [r["status"] for r in report["baselines"] + report["programs"]]
            return 1 if s["failed"] or "failed" in rest else 3 if s["not_run"] else 0
        if args.lab_command == "compare":
            rows = compare(_load(args.mine), _load(args.report))
            for verdict, name, detail in rows:
                if verdict != "same":
                    print(f"{verdict:<13} {name}: {detail}")
            count = {v: sum(r[0] == v for r in rows) for v in dict.fromkeys(r[0] for r in rows)}
            print(", ".join(f"{n} {v.replace('_', ' ')}" for v, n in count.items()) or "nothing to compare")
            return 1 if count.get("differs") else 0 if set(count) == {"same"} else 3
        print(markdown(_load(args.report), load_catalog()))
        return 0
    except LabError as exc:
        print(f"crust lab: {exc}", file=sys.stderr)
        return 1
