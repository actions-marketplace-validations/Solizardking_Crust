"""Crust research notes for the SVM: the ``crust-svm-research/v1`` evidence profile.

A note is a directory that states claims about a Solana/SVM design and links each
claim to evidence that Crust can re-check. The layout and the claim/trust
sections follow the format of Anthropic's crypto-notes repository
(README with what is proved and what is trusted, a SOUNDNESS file of claims,
a ``check.sh`` with ``quick`` and ``full`` levels, a ``lean/`` folder whose
proofs may not use ``sorry``, extra axioms or ``native_decide``). Nothing of
that repository's cryptography is reused here.

Evidence comes in three classes that never mix:

* ``model_proofs``: Lean theorems about models (a hand-written ``.lean`` file, or
  the obligations of a Crust chain spec discharged by ``crust prove``). Only
  this class may carry the label ``proved``.
* ``signature_conformance``: vectors and KATs replayed through Crust's existing
  PQ code (``pq_registry.py``, ``pq_shield.py``, ``stdlib/pq.crust``).
* ``executable``: sBPF artifacts (build, static CU and size, ``verify-artifact``,
  the wide-expression bytecode checker), computed size budgets against SVM
  limits, deployed programs compared with a pinned hash (only with ``--online``),
  and transaction references that are only ever ``referenced``.

A claim cites evidence of its own class only. ``check_note`` runs every item and
returns a receipt; ``validate_receipt`` re-checks a receipt's shape, its class
separation and its verdict without running anything. Standard library only;
optional tools (Lean, ``cryptography`` with ML-DSA, ``z3``) are reported as
``not_run`` when absent, never as passed.
"""
from __future__ import annotations

import base64
import hashlib
import json
import os
import platform
import re
import shutil
import subprocess
import tempfile
import urllib.request
from pathlib import Path

from prover.lean_audit import STANDARD_AXIOMS

ROOT = Path(__file__).resolve().parent.parent

PROFILE = "crust-svm-research/v1"
MANIFEST_KIND = "note"
RECEIPT_KIND = "receipt"
MANIFEST_NAME = "note.json"
RECEIPT_PATH = Path("results") / "receipt.json"
SOUNDNESS_NAME = "SOUNDNESS.md"

CLASSES = ("model_proofs", "signature_conformance", "executable")
KINDS = {
    "model_proofs": ("lean-file", "crust-spec"),
    "signature_conformance": ("registry-intent-vectors", "registry-v1-commitments",
                              "pq-shield-policy", "pq-shield-detached"),
    "executable": ("sbpf-build", "sbpf-wide-expr-proof", "sbpf-verify-artifact",
                   "sbpf-pq-gate-proof", "sbpf-litesvm-cases", "sbpf-lean-correspondence",
                   "size-budget", "onchain-program", "devnet-tx"),
}
# Labels are disjoint by design except for not_run and failed: "proved" exists
# only for model proofs, and "referenced" only for executable evidence.
LABELS = {
    "model_proofs": ("proved", "not_run", "failed"),
    "signature_conformance": ("conformant", "checked", "tested", "fail-closed",
                              "not_run", "failed"),
    "executable": ("symbolic-checked", "replayed", "matched", "measured", "computed",
                   "referenced", "not_run", "failed"),
}
LABEL_MEANING = {
    "proved": "Lean's kernel accepted the named theorems, replayed from the compiled file; their "
              "axioms are within the three standard ones (propext, Classical.choice, "
              "Quot.sound).",
    "conformant": "Every vector was replayed and gave the expected result.",
    "checked": "A program evaluated the property on every input of a finite domain; no theorem.",
    "tested": "Run on some inputs.",
    "fail-closed": "No vector was wrongly accepted, but some were not replayed (a provider is "
                   "missing) or were refused for another reason than expected.",
    "symbolic-checked": "A Z3 search over the bytecode model found no disagreeing input. "
                        "Not a Lean proof; trusts the sBPF model and Z3.",
    "replayed": "The ELF ran on concrete inputs (LiteSVM) with the expected results.",
    "matched": "The program deployed at the named address had exactly the pinned bytes at the "
               "recorded slot. It says nothing about what those bytes do.",
    "measured": "Read from the ELF bytes by a static tool (verify/cu_report.py); not a runtime "
                "measurement.",
    "computed": "Computed from published sizes and SVM limits.",
    "referenced": "A transaction signature named by the author; Crust neither fetched nor "
                  "re-executed it.",
    "not_run": "The check did not run (a tool is missing); never counted as passing.",
    "failed": "The check ran and failed.",
}

# A readable early refusal, not the soundness check: that is prover/lean_audit.py,
# which does not depend on the text of the file.
FORBIDDEN_LEAN = ("sorry", "sorryAx", "admit", "native_decide", "bv_decide", "decide!", "axiom",
                  "implemented_by", "extern", "unsafe", "opaque", "partial",
                  "ofReduceBool", "trustCompiler", "skipKernelTC", "run_cmd", "run_elab",
                  "run_meta", "#eval", "initialize", "macro", "macro_rules", "elab",
                  "elab_rules")

# SVM pieces the profile is about. ML-DSA-44 and registry sizes come from
# pq_registry.py so that a note and the verifier cannot disagree.
SVM_CONSTANTS = {
    "signature_scheme": "ed25519",
    "ed25519_public_key_bytes": 32,
    "ed25519_signature_bytes": 64,
    "packet_bytes": 1232,
    "tx_v1_bytes": 4096,
    "tx_compute_unit_cap": 1_400_000,
    "sbpf_version": 3,
    "pq_registry_format": "clawd-pqkr-v1",
}
REQUIRED_README_HEADINGS = ("## Claim", "## What is proved", "## What is trusted",
                            "## How to check")
CLUSTERS = ("devnet", "testnet", "edgenet", "mainnet-beta")
UPGRADEABLE_LOADER = "BPFLoaderUpgradeab1e11111111111111111111111"
# Genesis hash and default public RPC; the hash is checked before anything is read.
CLUSTER_RPC = {
    "mainnet-beta": ("5eykt4UsFv8P8NJdTREpY1vzqKqZKvdpKuc147dw2N9d",
                     "https://api.mainnet-beta.solana.com"),
    "devnet": ("EtWTRABZaYq6iMfeYKouRu166VU2xqa1wcaWoxPkrZBG", "https://api.devnet.solana.com"),
}
_ID = re.compile(r"[A-Za-z0-9_.:-]{1,64}")
_B58 = "123456789ABCDEFGHJKLMNPQRSTUVWXYZabcdefghijkmnopqrstuvwxyz"


class NoteError(Exception):
    """The note or receipt is malformed (exit 2)."""


# ---------------------------------------------------------------- helpers

def _sha(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def canonical(obj) -> bytes:
    return json.dumps(obj, sort_keys=True, ensure_ascii=False, indent=2).encode("utf-8") + b"\n"


def _component_sizes():
    import pq_registry as pr
    sizes = {}
    for name, pk, sig in pr.SCHEMES.values():
        sizes[f"{name}-public-key"], sizes[f"{name}-signature"] = pk, sig
    return {
        **sizes,
        "ed25519-signature": SVM_CONSTANTS["ed25519_signature_bytes"],
        "ed25519-public-key": SVM_CONSTANTS["ed25519_public_key_bytes"],
        "registry-record": pr.RECORD_LEN,
    }


def b58decode(text: str) -> bytes:
    if type(text) is not str or not text or any(c not in _B58 for c in text):
        raise ValueError("not base58")
    n = 0
    for c in text:
        n = n * 58 + _B58.index(c)
    body = n.to_bytes((n.bit_length() + 7) // 8, "big") if n else b""
    return b"\0" * (len(text) - len(text.lstrip("1"))) + body


def b58encode(data: bytes) -> str:
    n, out = int.from_bytes(data, "big"), ""
    while n:
        n, i = divmod(n, 58)
        out = _B58[i] + out
    return "1" * (len(data) - len(data.lstrip(b"\0"))) + out


def strip_lean(text: str) -> str:
    """Drop comments and string literals so the audit reads only code."""
    out, i, depth, n = [], 0, 0, len(text)
    while i < n:
        if depth:
            if text.startswith("/-", i):
                depth, i = depth + 1, i + 2
            elif text.startswith("-/", i):
                depth, i = depth - 1, i + 2
            else:
                out.append("\n" if text[i] == "\n" else " ")
                i += 1
        elif text.startswith("/-", i):
            depth, i = 1, i + 2
        elif text.startswith("--", i):
            j = text.find("\n", i)
            i = n if j < 0 else j
        elif text[i] == '"':
            j = i + 1
            while j < n and text[j] != '"':
                j += 2 if text[j] == "\\" else 1
            out.append('""')
            i = j + 1
        else:
            out.append(text[i])
            i += 1
    return "".join(out)


def audit_lean(text: str) -> list:
    """Forbidden tokens in Lean code, as (token, line). Comments are ignored.

    Stricter than crypto-notes' audit, which allows ``partial``/``opaque`` away
    from the theorems it lists; this profile has no basis file, so it refuses
    them everywhere.
    """
    code = strip_lean(text)
    found = []
    for lineno, line in enumerate(code.splitlines(), 1):
        for token in FORBIDDEN_LEAN:
            pattern = (re.escape(token) if not (token[0] + token[-1]).isalnum()
                       else r"(?<![A-Za-z0-9_.'])" + re.escape(token) + r"(?![A-Za-z0-9_'])")
            if re.search(pattern, line):
                found.append({"token": token, "line": lineno})
    return found


def declared_theorems(text: str) -> set:
    """Fully qualified names of ``theorem``/``lemma`` declarations (simple scan)."""
    names, stack = set(), []
    for line in strip_lean(text).splitlines():
        s = line.strip()
        m = re.match(r"namespace\s+([A-Za-z0-9_.']+)", s)
        if m:
            stack.append(m.group(1))
            continue
        m = re.match(r"end\s+([A-Za-z0-9_.']+)\s*$", s)
        if m and stack and stack[-1] == m.group(1):
            stack.pop()
            continue
        m = re.match(r"(?:@\[[^\]]*\]\s*)?(?:private\s+|protected\s+)?(?:theorem|lemma)\s+"
                     r"([A-Za-z0-9_.']+)", s)
        if m:
            names.add(".".join(stack + [m.group(1)]))
    return names


def _resolve(note_dir: Path, ref: str) -> Path:
    if type(ref) is not str or not ref:
        raise NoteError("path must be a non-empty string")
    if ref.startswith("crust:"):
        base, rel = ROOT, ref[len("crust:"):]
    else:
        base, rel = note_dir, ref
    if Path(rel).is_absolute():
        raise NoteError(f"{ref}: absolute paths are not allowed")
    path = (base / rel).resolve()
    if base.resolve() not in (path, *path.parents):
        raise NoteError(f"{ref}: path leaves its root")
    return path


# --------------------------------------------------------------- manifest

def load_manifest(note_dir: Path) -> dict:
    path = Path(note_dir) / MANIFEST_NAME
    try:
        manifest = json.loads(path.read_text(encoding="utf-8"))
    except FileNotFoundError:
        raise
    except (OSError, UnicodeError, json.JSONDecodeError) as exc:
        raise NoteError(f"{path}: {exc}") from exc
    errors = validate_manifest(manifest)
    if errors:
        raise NoteError("; ".join(errors))
    return manifest


def validate_manifest(m) -> list:
    errors = []
    if type(m) is not dict:
        return ["note.json: expected an object"]
    if m.get("profile") != PROFILE or m.get("kind") != MANIFEST_KIND:
        errors.append(f"note.json: expected profile {PROFILE!r} and kind {MANIFEST_KIND!r}")
    if m.get("chain") != "solana":
        errors.append("note.json: chain must be 'solana' (the SVM) in this profile")
    for key in ("id", "title"):
        if type(m.get(key)) is not str or not m.get(key):
            errors.append(f"note.json: {key} is required")
    ev = m.get("evidence")
    if type(ev) is not dict or set(ev) != set(CLASSES):
        errors.append(f"note.json: evidence must have exactly the classes {list(CLASSES)}")
        return errors
    owner = {}
    for cls in CLASSES:
        if type(ev[cls]) is not list:
            errors.append(f"evidence.{cls}: expected a list")
            continue
        for item in ev[cls]:
            if type(item) is not dict or type(item.get("id")) is not str \
                    or not _ID.fullmatch(item["id"]):
                errors.append(f"evidence.{cls}: each item needs an id")
                continue
            if item["id"] in owner:
                errors.append(f"evidence id {item['id']!r} appears twice")
            owner[item["id"]] = cls
            if item.get("kind") not in KINDS[cls]:
                other = [c for c in CLASSES if item.get("kind") in KINDS[c]]
                hint = f" (it belongs to {other[0]})" if other else ""
                errors.append(f"evidence.{cls}.{item['id']}: kind {item.get('kind')!r} is not "
                              f"allowed in {cls}{hint}")
            if cls == "executable" and item.get("kind") == "devnet-tx":
                if item.get("cluster") not in CLUSTERS:
                    errors.append(f"{item['id']}: cluster must be one of {list(CLUSTERS)}")
            if item.get("kind") == "onchain-program" and item.get("cluster") not in CLUSTER_RPC:
                errors.append(f"{item['id']}: cluster must be one of {sorted(CLUSTER_RPC)}")
    refs = {}
    for group in ("assumptions", "trusted"):
        entries = m.get(group, [])
        if type(entries) is not list:
            errors.append(f"note.json: {group} must be a list")
            continue
        for e in entries:
            if type(e) is not dict or type(e.get("id")) is not str or type(e.get("text")) is not str:
                errors.append(f"note.json: each of {group} needs id and text")
            else:
                refs[e["id"]] = group
    claims = m.get("claims")
    if type(claims) is not list or not claims:
        errors.append("note.json: at least one claim is required")
        return errors
    seen = set()
    for c in claims:
        if type(c) is not dict or type(c.get("id")) is not str or type(c.get("text")) is not str:
            errors.append("claims: each claim needs id and text")
            continue
        if c["id"] in seen:
            errors.append(f"claim {c['id']} appears twice")
        seen.add(c["id"])
        if c.get("class") not in CLASSES:
            errors.append(f"claim {c['id']}: class must be one of {list(CLASSES)}")
            continue
        evidence = c.get("evidence")
        if type(evidence) is not list or not evidence:
            errors.append(f"claim {c['id']}: cites no evidence")
            continue
        for e in evidence:
            if e not in owner:
                errors.append(f"claim {c['id']}: unknown evidence {e!r}")
            elif owner[e] != c["class"]:
                errors.append(f"claim {c['id']} ({c['class']}) cites {e!r} from {owner[e]}; "
                              "evidence classes may not be mixed")
        for key, group in (("rests_on", "assumptions"), ("trusts", "trusted")):
            for r in c.get(key, []):
                if refs.get(r) != group:
                    errors.append(f"claim {c['id']}: {key} names {r!r}, not one of {group}")
    return errors


def check_readme(note_dir: Path) -> list:
    try:
        text = (Path(note_dir) / "README.md").read_text(encoding="utf-8")
    except OSError:
        return ["README.md is missing"]
    heads = {line.strip() for line in text.splitlines() if line.startswith("## ")}
    return [f"README.md lacks the section {h!r}" for h in REQUIRED_README_HEADINGS
            if not any(x.startswith(h) for x in heads)]


# ------------------------------------------------------------- evidence

class _Ctx:
    def __init__(self, note_dir, mode, environ, online=False):
        self.dir = Path(note_dir)
        self.mode = mode
        self.environ = environ
        self.online = online
        self.files = {}
        self.builds = {}

    def read(self, ref):
        path = _resolve(self.dir, ref)
        data = path.read_bytes()
        self.files[ref] = _sha(data)
        return path, data


def _item(_spec, _cls, _label, **fields):
    out = {"id": _spec["id"], "kind": _spec["kind"], "class": _cls, "label": _label}
    out.update(fields)
    return out


def _lean_binary(environ):
    from prover.engine import find_lean, lean_version
    lean = find_lean(environ)
    if not lean or not (Path(lean).is_file() or shutil.which(lean)):
        return None, None
    return lean, lean_version(lean)


def _ev_lean_file(ctx, spec):
    cls = "model_proofs"
    path, data = ctx.read(spec.get("path", ""))
    text = data.decode("utf-8")
    theorems = spec.get("theorems")
    if type(theorems) is not list or not theorems:
        raise NoteError(f"{spec['id']}: lean-file needs a list of fully qualified theorems")
    violations = audit_lean(text)
    declared = declared_theorems(text)
    missing = [t for t in theorems if t not in declared]
    base = {"path": spec["path"], "sha256": ctx.files[spec["path"]], "theorems": theorems,
            "audit": {"forbidden": violations, "missing_theorems": missing,
                      "status": "passed" if not violations and not missing else "failed"}}
    if violations or missing:
        return _item(spec, cls, "failed", **base, kernel=None,
                     reason="static audit failed")
    lean, version = _lean_binary(ctx.environ)
    if not lean:
        return _item(spec, cls, "not_run", **base, kernel=None,
                     reason="lean not found (set CRUST_LEAN or install elan)")
    from prover.lean_audit import audit
    check = audit(lean, text, theorems, timeout=int(spec.get("timeout_s", 600)))
    base["statements"] = {t: r.get("statement") for t, r in check.theorems.items()}
    kernel = {"lean": version, "exit": check.returncode, "replayed": check.accepted,
              "axioms": {t: r.get("axioms") for t, r in check.theorems.items()}}
    if not check.accepted:
        reason = check.reason
        if check.log.strip() and not check.theorems:
            reason += ": " + check.log.strip()[-400:]
        return _item(spec, cls, "failed", **base, kernel=kernel, reason=reason)
    return _item(spec, cls, "proved", **base, kernel=kernel)


def _ev_crust_spec(ctx, spec):
    cls = "model_proofs"
    from compiler.errors import CompileError
    from compiler.spec import check_spec, parse_spec_source
    from prover.engine import ProverError, prove_spec
    path, data = ctx.read(spec.get("path", ""))
    source = data.decode("utf-8")
    try:
        parsed = check_spec(parse_spec_source(source))
    except CompileError as exc:
        return _item(spec, cls, "failed", path=spec["path"], sha256=ctx.files[spec["path"]],
                     reason=exc.format(spec["path"]))
    if parsed.chain != "solana":
        return _item(spec, cls, "failed", path=spec["path"], sha256=ctx.files[spec["path"]],
                     reason="the spec's chain must be solana")
    violations = []
    for ob in parsed.obligations:
        for v in audit_lean(getattr(ob, "proof", None) or ""):
            violations.append({"obligation": ob.name, **v})
    base = {"path": spec["path"], "sha256": ctx.files[spec["path"]], "spec": parsed.name,
            "obligations": [ob.name for ob in parsed.obligations],
            "audit": {"forbidden": violations, "status": "failed" if violations else "passed"}}
    if violations:
        return _item(spec, cls, "failed", **base, reason="a proof script uses a forbidden token")
    if _lean_binary(ctx.environ)[0] is None:
        return _item(spec, cls, "not_run", **base,
                     reason="lean not found (set CRUST_LEAN or install elan); obligations not attempted")
    try:
        receipt = prove_spec(path, environ=ctx.environ)
    except ProverError as exc:
        return _item(spec, cls, "failed", **base, reason=str(exc))
    statuses = {r["name"]: r["status"] for r in receipt["obligations"]}
    summary = receipt["summary"]
    base["prover"] = {"schema": receipt["schema"], "statuses": statuses,
                      "model_sha256": receipt["model_sha256"]}
    axioms = {r["name"]: r.get("axioms") for r in receipt["obligations"]}
    base["prover"]["axioms"] = axioms
    if summary["verified"]:
        extra = {n: sorted(set(a or []) - STANDARD_AXIOMS) for n, a in axioms.items()}
        if any(a is None for a in axioms.values()) or any(extra.values()):
            return _item(spec, cls, "failed", **base,
                         reason=f"axioms missing or non-standard: {extra}")
        return _item(spec, cls, "proved", **base)
    if summary["failed"]:
        return _item(spec, cls, "failed", **base, reason="an obligation failed")
    reasons = sorted({r["reason"] for r in receipt["obligations"] if r["reason"]})
    return _item(spec, cls, "not_run", **base, reason="; ".join(reasons)[:400])


def _have_mldsa():
    try:
        from cryptography.hazmat.primitives.asymmetric.mldsa import MLDSA44PublicKey  # noqa: F401
        return True
    except ImportError:
        return False


def _ev_registry_intent(ctx, spec):
    cls = "signature_conformance"
    import pq_registry as pr
    ref = spec.get("path", "crust:fixtures/pq-registry-intent-v1.json")
    _, data = ctx.read(ref)
    base = {"path": ref, "sha256": ctx.files[ref]}
    if spec.get("sha256") and spec["sha256"] != ctx.files[ref]:
        return _item(spec, cls, "failed", **base, reason="vector file hash differs from the pin")
    doc = json.loads(data)
    x = bytes.fromhex
    have = _have_mldsa()
    counts = {"cases": len(doc["cases"]), "matched": 0, "refused_otherwise": 0,
              "skipped_no_provider": 0, "wrongly_accepted": 0}
    for case in doc["cases"]:
        if not have and any(doc["keys"][s["key_index"]]["scheme_id"] == pr.ML_DSA_44
                            for s in case["signed"]):
            counts["skipped_no_provider"] += 1
            continue
        i, e, r = case["intent"], case["expected"], doc["record"]
        intent = pr.Intent(x(i["genesis_hex"]), x(i["registry_hex"]), x(i["verifier_hex"]),
                           x(i["authority_hex"]), x(i["commitment_hex"]),
                           x(i["action_digest_hex"]), i["nonce"], i["expires_slot"])
        expected = pr.Expected(x(e["genesis_hex"]), x(e["registry_hex"]), x(e["verifier_hex"]),
                               x(e["authority_hex"]), x(e["action_digest_hex"]), e["current_slot"])
        record = pr.Record(x(r["authority_hex"]), x(r["commitment_hex"]), tuple(r["scheme_ids"]))
        keys = doc["keys"]
        signed = [(keys[s["key_index"]]["scheme_id"], x(keys[s["key_index"]]["public_key_hex"]),
                   x(s["proof_hex"]), x(s["signature_hex"])) for s in case["signed"]]
        verdict, _ = pr.verify_all_and_advance(intent, expected, record, signed,
                                               case["required_scheme_ids"], case["next_nonce"])
        if verdict == case["result"]:
            counts["matched"] += 1
        elif verdict == "ok":
            counts["wrongly_accepted"] += 1
        else:
            # Refused, under another reason than the reference gives (for example
            # "Unsupported" where this side has no FN-DSA or SLH-DSA provider).
            counts["refused_otherwise"] += 1
    base.update(counts=counts, mldsa_provider=have,
                verifier="pq_registry.verify_all_and_advance (stdlib/pq_registry.crust verdict)")
    if counts["wrongly_accepted"]:
        return _item(spec, cls, "failed", **base, reason="a vector the reference rejects was accepted")
    if counts["matched"] == counts["cases"]:
        return _item(spec, cls, "conformant", **base)
    if counts["matched"] + counts["refused_otherwise"] == 0:
        return _item(spec, cls, "not_run", **base, reason="no vector could be replayed")
    return _item(spec, cls, "fail-closed", **base,
                 reason="some vectors were not replayed or were refused for another reason")


def _ev_registry_commitments(ctx, spec):
    cls = "signature_conformance"
    import pq_registry as pr
    ref = spec.get("path", "crust:fixtures/pq-key-registry-v1.json")
    _, data = ctx.read(ref)
    base = {"path": ref, "sha256": ctx.files[ref]}
    if spec.get("sha256") and spec["sha256"] != ctx.files[ref]:
        return _item(spec, cls, "failed", **base, reason="vector file hash differs from the pin")
    x = bytes.fromhex
    doc = json.loads(data)
    good = bad = 0
    for c in doc["cases"]:
        try:
            rec = pr.Record.from_account_data(x(c["record"]["bytes_hex"]))
            ok = ((rec.authority, rec.commitment) == (x(c["authority_hex"]), x(c["commitment_hex"]))
                  and list(rec.scheme_ids) == [k["scheme_id"] for k in c["keys"]]
                  and all(pr.verify_inclusion(rec.authority, rec.commitment, k["scheme_id"],
                                              x(k["public_key_hex"]), pr.parse_proof(x(p)))
                          for k, p in zip(c["keys"], c["inclusion_proofs_hex"])))
        except (ValueError, KeyError):
            ok = False
        good, bad = good + ok, bad + (not ok)
    base.update(format=doc.get("format"), cases=len(doc["cases"]), matched=good,
                verifier="pq_registry.Record.from_account_data + verify_inclusion")
    if bad:
        return _item(spec, cls, "failed", **base, reason=f"{bad} registry vectors did not match")
    return _item(spec, cls, "conformant", **base)


def _ev_pq_shield_policy(ctx, spec):
    """Every input of stdlib/pq.crust accepts_detached, against the stated rule."""
    cls = "signature_conformance"
    from compiler import interp
    ref = "crust:stdlib/pq.crust"
    _, data = ctx.read(ref)
    module = interp.load_module(data.decode("utf-8"))
    required = spec.get("required_suite", "ed25519+ml-dsa-44")
    suites = ("ml-dsa-44", "ed25519+ml-dsa-44", "unsupported")
    total, violations = 0, []
    for mode in ("fixture", "live"):
        for suite in suites:
            for bits in range(16):
                scope, pq, present, valid = (bool(bits & 8), bool(bits & 4),
                                             bool(bits & 2), bool(bits & 1))
                got = interp.call(module, "accepts_detached", mode, suite, scope, pq,
                                  present, valid) is True
                total += 1
                if got and not (mode == "fixture" and scope and pq):
                    violations.append([mode, suite, bits])
                if got and suite == "ed25519+ml-dsa-44" and not (present and valid):
                    violations.append([mode, suite, bits])
                if got and suite == "unsupported":
                    violations.append([mode, suite, bits])
                if suite == required and mode == "fixture" and scope and pq and present \
                        and valid and not got:
                    violations.append([mode, suite, bits, "honest input refused"])
            if interp.call(module, "permits_encryption", suite) is not False:
                violations.append(["permits_encryption", suite])
        if interp.call(module, "permits_live_payment", mode) is not False:
            violations.append(["permits_live_payment", mode])
    base = {"path": ref, "sha256": ctx.files[ref], "inputs": total, "required_suite": required,
            "properties": ["acceptance needs fixture mode, matching scope and a valid ML-DSA-44 "
                           "signature", "the hybrid suite needs a present and valid Ed25519 "
                           "signature", "unsupported suites and live mode never pass",
                           "no live payment or encryption path"]}
    if violations:
        return _item(spec, cls, "failed", **base, violations=violations[:20])
    return _item(spec, cls, "checked", **base)


def _ev_pq_shield_detached(ctx, spec):
    cls = "signature_conformance"
    ref = "crust:pq_shield.py"
    ctx.read(ref)
    base = {"path": ref, "sha256": ctx.files[ref]}
    if not _have_mldsa():
        return _item(spec, cls, "not_run", **base,
                     reason="cryptography with ML-DSA is not installed (requirements-pq.txt)")
    import pq_shield
    result = pq_shield.demo()
    keys = ("detached_verified", "missing_pq_rejected", "missing_classical_rejected",
            "changed_request_rejected")
    base["result"] = {k: result[k] for k in keys}
    if all(result[k] for k in keys):
        return _item(spec, cls, "tested", **base)
    return _item(spec, cls, "failed", **base, reason="a detached round trip failed")


def _ev_sbpf_build(ctx, spec):
    cls = "executable"
    from .main import _sbpf_emitters
    from verify.cu_report import analyze_elf
    target = spec.get("target")
    emitters = _sbpf_emitters()
    if target not in emitters:
        raise NoteError(f"{spec['id']}: unknown sbpf target {target!r}")
    _, data = ctx.read(spec.get("source", ""))
    source = data.decode("utf-8")
    image = emitters[target](source)
    report = analyze_elf(image)
    cap = SVM_CONSTANTS["tx_compute_unit_cap"]
    cu = report["cu"]
    checks = {"sbpf_version_is_3": report.get("sbpf_version") == SVM_CONSTANTS["sbpf_version"],
              "static_cu_bounded": (cu.get("max_kind") == "static" and not cu.get("loops")
                                  and not cu.get("callx")),
              "static_cu_max_within_tx_cap": isinstance(cu.get("max"), int) and cu["max"] <= cap}
    if spec.get("expect_elf_sha256"):
        checks["elf_sha256_matches_pin"] = _sha(image) == spec["expect_elf_sha256"]
    ctx.builds[spec["id"]] = (source, image)
    fields = {"source": spec["source"], "source_sha256": ctx.files[spec["source"]],
              "target": target, "elf_sha256": _sha(image), "elf_bytes": len(image),
              "sbpf_version": report.get("sbpf_version"),
              "static_cu": {"max": cu.get("max"), "floor": cu.get("instruction_floor", {}).get("cu"),
                            "kind": cu.get("max_kind")},
              "tx_compute_unit_cap": cap, "checks": checks,
              "method": "verify/cu_report.py analyze_elf on the emitted bytes (static)"}
    if not all(checks.values()):
        return _item(spec, cls, "failed", **fields, reason="a static bound failed")
    return _item(spec, cls, "measured", **fields)


def _build_for(ctx, spec):
    ref = spec.get("build")
    if ref not in ctx.builds:
        raise NoteError(f"{spec['id']}: build {ref!r} must be an earlier sbpf-build item")
    return ctx.builds[ref]


def _ev_wide_expr_proof(ctx, spec):
    cls = "executable"
    source, image = _build_for(ctx, spec)
    base = {"build": spec["build"], "elf_sha256": _sha(image)}
    try:
        from verify import wide_expr
    except ImportError as exc:
        return _item(spec, cls, "not_run", **base, reason=f"z3-solver is not installed ({exc})")
    try:
        result = wide_expr.prove(source, image, timeout_ms=int(spec.get("timeout_ms", 20_000)))
    except wide_expr.Unproved as exc:
        return _item(spec, cls, "failed", **base, reason=f"unproved: {exc}")
    status = result["result"]["status"]
    base.update(claim=result["claim"], assumes=result["assumes"], solver=result["solver"])
    return _item(spec, cls, "symbolic-checked" if status == "proved" else "failed", **base)


def _ev_pq_gate_proof(ctx, spec):
    """Crust's Z3 check of a sbpf-pq-gate ELF against its source (verify/pq_gate.py)."""
    cls = "executable"
    source, image = _build_for(ctx, spec)
    base = {"build": spec["build"], "elf_sha256": _sha(image)}
    try:
        from verify import pq_gate
    except ImportError as exc:
        return _item(spec, cls, "not_run", **base, reason=f"z3-solver is not installed ({exc})")
    try:
        result = pq_gate.prove(source, image, timeout_ms=int(spec.get("timeout_ms", 30_000)))
    except pq_gate.Unproved as exc:
        return _item(spec, cls, "failed", **base, reason=f"unproved: {exc}")
    base.update(claim=result["claim"], covers=result["covers"], assumes=result["assumes"],
                solver=result["solver"], paths=result["result"]["paths"],
                paths_by_exit_code=result["result"]["paths_by_exit_code"])
    return _item(spec, cls, "symbolic-checked", **base)


def _have_litesvm():
    try:
        from solders.litesvm import LiteSVM  # noqa: F401
        return True
    except ImportError:
        return False


def _ev_litesvm_cases(ctx, spec):
    """Run a sbpf-pq-gate ELF in LiteSVM on one case per exit path; record CU per path."""
    cls = "executable"
    source, image = _build_for(ctx, spec)
    base = {"build": spec["build"], "elf_sha256": _sha(image)}
    if not _have_litesvm():
        return _item(spec, cls, "not_run", **base,
                     reason="solders (LiteSVM) is not installed; pip install solders==0.29.0")
    from native import pq_gate as harness
    try:
        out, _ = harness.run(source)
    except harness.GateError as exc:
        return _item(spec, cls, "failed", **base, reason=str(exc))
    base.update(runtime=out["runtime"], paths=out["paths"], keys=out["keys"],
                claim="each case ran in a local LiteSVM with the exit code the written rule gives; "
                      "compute units are LiteSVM's, including the Clock sysvar call")
    return _item(spec, cls, "replayed", **base)


def _ev_lean_correspondence(ctx, spec):
    """Correspondence between the emitted bytes and the Lean gateError/authorize.

    Two parts, each recorded: (1) Z3 over the bytecode model, every input with a 64-bit slot and
    cutover, against the Crust source and a hand-written copy of the rule; (2) LiteSVM over every
    one of the 2^6 boolean fact combinations crossed with boundary (slot, cutover) pairs, whose
    exit codes must equal, row for row, the table in the named Lean file, where a model-proof
    item has Lean's kernel check that the Lean gateError gives exactly those codes."""
    cls = "executable"
    source, image = _build_for(ctx, spec)
    _, lean_data = ctx.read(spec.get("lean", ""))
    base = {"build": spec["build"], "elf_sha256": _sha(image), "lean": spec["lean"],
            "lean_sha256": ctx.files[spec["lean"]],
            "lean_theorem": spec.get("theorem", "Crust.SvmPqGate.observed_matches_gateError")}
    sub = {}
    try:
        from verify import pq_gate
        try:
            proof = pq_gate.prove(source, image, timeout_ms=int(spec.get("timeout_ms", 30_000)))
            sub["symbolic"] = {"status": "proved", "paths": proof["result"]["paths"],
                               "solver": proof["solver"]}
        except pq_gate.Unproved as exc:
            sub["symbolic"] = {"status": "failed", "reason": str(exc)}
    except ImportError as exc:
        sub["symbolic"] = {"status": "not_run", "reason": f"z3-solver is not installed ({exc})"}
    from native import pq_gate as harness
    table = harness.table_rows(lean_data.decode("utf-8"))
    if not _have_litesvm():
        sub["grid"] = {"status": "not_run", "reason": "solders (LiteSVM) is not installed"}
    else:
        try:
            _, rows = harness.run(source)
            got = [tuple(r["facts"][n] for n in harness.FACTS) + (r["slot"], r["cutover"], r["code"])
                   for r in rows]
            sub["grid"] = {"status": "matched" if got == table else "failed", "rows": len(got),
                           "lean_rows": len(table), "facts": list(harness.FACTS),
                           "boundary_pairs": [list(p) for p in harness.BOUNDARY]}
        except harness.GateError as exc:
            sub["grid"] = {"status": "failed", "reason": str(exc)}
    base["correspondence"] = sub
    base["covers"] = ("symbolic: exit code of the bytes = Crust gateError = hand-written svm-000001 rule, "
                      "every modelled input; grid: bytes in LiteSVM = the Lean table on "
                      f"{len(table)} rows (all 64 fact combinations x {len(harness.BOUNDARY)} slot/cutover pairs)")
    base["trusts"] = ["the sBPF and Clock model in verify/x402_release.py and verify/pq_gate.py, and Z3",
                      "LiteSVM (solders 0.29.0) as the SVM runtime for the grid",
                      "the fact encodings: the symbolic part reads facts from accounts as "
                      "compiler/sbpf_pq_gate.py documents; the grid uses one encoding per fact",
                      "codegen_lean: the Lean gateError is checked textually equal to its output "
                      "(tests/test_pq_gate.py), not proved equal to the Crust evaluator"]
    statuses = {k: v["status"] for k, v in sub.items()}
    if "failed" in statuses.values():
        return _item(spec, cls, "failed", **base, reason=f"correspondence failed: {statuses}")
    if statuses["symbolic"] == "proved" and statuses["grid"] == "matched":
        return _item(spec, cls, "symbolic-checked", **base)
    if statuses["grid"] == "matched":
        return _item(spec, cls, "replayed", **base, reason="z3 not installed: symbolic part not_run")
    return _item(spec, cls, "not_run", **base, reason=f"correspondence incomplete: {statuses}")


def _ev_verify_artifact(ctx, spec):
    cls = "executable"
    from verify.artifact import verify_artifact
    if spec.get("build"):
        _, image = _build_for(ctx, spec)
        tmp = tempfile.NamedTemporaryFile(suffix=".so", delete=False)
        tmp.write(image)
        tmp.close()
        elf = Path(tmp.name)
    else:
        elf, _ = ctx.read(spec.get("elf", ""))
        tmp = None
    try:
        receipt = verify_artifact(elf, abi=spec["abi"], spec=spec.get("spec"))
    finally:
        if tmp:
            os.unlink(tmp.name)
    replay, symbolic = receipt["replay"]["status"], receipt["symbolic"]["status"]
    base = {"abi": spec["abi"], "elf_sha256": receipt["elf_sha256"], "replay": replay,
            "symbolic": symbolic, "claim": receipt["claim"],
            "bytecode_verified": receipt["bytecode_verified"],
            "on_chain_verified": receipt["on_chain_verified"]}
    if symbolic in ("counterexample", "refuted", "disproved") or replay == "failed":
        return _item(spec, cls, "failed", **base, reason=receipt["claim"])
    if symbolic == "proved":
        return _item(spec, cls, "symbolic-checked", **base)
    if replay == "passed":
        return _item(spec, cls, "replayed", **base)
    return _item(spec, cls, "not_run", **base, reason=receipt["claim"])


def _ev_size_budget(ctx, spec):
    cls = "executable"
    sizes = _component_sizes()
    parts = []
    for comp in spec.get("components", []):
        if type(comp) is str and comp.startswith("bytes:") and comp[6:].isdigit():
            parts.append([comp, int(comp[6:])])
        elif comp in sizes:
            parts.append([comp, sizes[comp]])
        else:
            raise NoteError(f"{spec['id']}: unknown component {comp!r}; known: {sorted(sizes)}")
    limit_name = spec.get("limit", "packet")
    limits = {"packet": SVM_CONSTANTS["packet_bytes"], "tx-v1": SVM_CONSTANTS["tx_v1_bytes"]}
    if limit_name not in limits:
        raise NoteError(f"{spec['id']}: unknown limit {limit_name!r}")
    total, limit = sum(p[1] for p in parts), limits[limit_name]
    outcome = "fits" if total <= limit else "exceeds"
    expect = spec.get("expect")
    if expect not in ("fits", "exceeds"):
        raise NoteError(f"{spec['id']}: expect must be 'fits' or 'exceeds'")
    fields = {"components": parts, "total_bytes": total, "limit": limit_name,
              "limit_bytes": limit, "outcome": outcome, "expect": expect,
              "sources": "Ed25519 sizes from RFC 8032; PQ and registry sizes from "
                         "pq_registry.SCHEMES / RECORD_LEN; 1232-byte legacy and v0 packet, "
                         "4096-byte v1 transaction (SIMD-0296, SIMD-0385)"}
    if outcome != expect:
        return _item(spec, cls, "failed", **fields, reason=f"expected {expect}, got {outcome}")
    return _item(spec, cls, "computed", **fields)


def _rpc(url, method, params):
    request = urllib.request.Request(
        url, json.dumps({"jsonrpc": "2.0", "id": 1, "method": method, "params": params}).encode(),
        {"content-type": "application/json"})
    with urllib.request.urlopen(request, timeout=30) as response:
        reply = json.load(response)
    if "result" not in reply:
        raise ValueError(f"{method}: {reply.get('error')}")
    return reply["result"]


def _account(url, address):
    """(account, raw data, slot) at finalized commitment; account is None if absent."""
    result = _rpc(url, "getAccountInfo",
                  [address, {"encoding": "base64", "commitment": "finalized"}])
    value = result["value"]
    data = base64.b64decode(value["data"][0]) if value else b""
    return value, data, result["context"]["slot"]


def _ev_onchain_program(ctx, spec):
    """The ELF deployed at an upgradeable-loader address against a pinned SHA-256."""
    cls = "executable"
    pin = spec.get("elf_sha256")
    if type(pin) is not str or not re.fullmatch(r"[0-9a-f]{64}", pin):
        raise NoteError(f"{spec['id']}: elf_sha256 must be 64 lowercase hex digits")
    fields = {"cluster": spec["cluster"], "program": spec.get("program"), "elf_sha256": pin}
    if not ctx.online:
        return _item(spec, cls, "not_run", **fields, reason="needs --online (reads a public RPC)")
    genesis, url = CLUSTER_RPC[spec["cluster"]]
    url = ctx.environ.get("CRUST_NOTE_RPC_URL") or url
    try:
        if _rpc(url, "getGenesisHash", []) != genesis:
            return _item(spec, cls, "failed", **fields, reason="the RPC serves another cluster")
        program, data, _ = _account(url, spec.get("program"))
        if not program or program["owner"] != UPGRADEABLE_LOADER or data[:4] != b"\2\0\0\0":
            return _item(spec, cls, "failed", **fields,
                         reason="no upgradeable-loader program at this address")
        _, data, slot = _account(url, b58encode(data[4:36]))
    except (OSError, ValueError, KeyError, TypeError) as exc:
        return _item(spec, cls, "not_run", **fields, reason=f"RPC unavailable: {exc}")
    # ProgramData: tag 4 | slot 8 | authority option 1 + 32 | ELF, zero-padded to its allocation.
    if len(data) < 45:
        return _item(spec, cls, "failed", **fields, reason="the program has been closed")
    elf = data[45:]
    size = spec.get("elf_bytes", len(elf))
    onchain = _sha(elf[:size])
    fields.update(slot=slot, onchain_sha256=onchain, elf_bytes=size,
                  upgrade_authority=b58encode(data[13:45]) if data[12] else None)
    if onchain != pin or any(elf[size:]):
        return _item(spec, cls, "failed", **fields, reason="the deployed bytes differ from the pin")
    return _item(spec, cls, "matched", **fields)


def _ev_devnet_tx(ctx, spec):
    cls = "executable"
    sig = spec.get("signature")
    try:
        raw = b58decode(sig)
    except ValueError:
        raw = b""
    fields = {"cluster": spec.get("cluster"), "signature": sig, "what": spec.get("what", ""),
              "fetched": False, "re_executed": False}
    if len(raw) != 64:
        return _item(spec, cls, "failed", **fields,
                     reason="not a base58 transaction signature of 64 bytes")
    return _item(spec, cls, "referenced", **fields)


_RUNNERS = {
    "lean-file": _ev_lean_file, "crust-spec": _ev_crust_spec,
    "registry-intent-vectors": _ev_registry_intent,
    "registry-v1-commitments": _ev_registry_commitments,
    "pq-shield-policy": _ev_pq_shield_policy, "pq-shield-detached": _ev_pq_shield_detached,
    "sbpf-build": _ev_sbpf_build, "sbpf-wide-expr-proof": _ev_wide_expr_proof,
    "sbpf-verify-artifact": _ev_verify_artifact, "size-budget": _ev_size_budget,
    "sbpf-pq-gate-proof": _ev_pq_gate_proof, "sbpf-litesvm-cases": _ev_litesvm_cases,
    "sbpf-lean-correspondence": _ev_lean_correspondence,
    "onchain-program": _ev_onchain_program, "devnet-tx": _ev_devnet_tx,
}


# ------------------------------------------------------------- receipts

def _claim_status(labels):
    if "failed" in labels:
        return "failed"
    if "not_run" in labels:
        return "incomplete"
    if "fail-closed" in labels:
        return "partial"
    return "supported"


def _verdict(items, structure_errors):
    labels = [i["label"] for i in items]
    if structure_errors or "failed" in labels:
        return "fail"
    # A vector set with cases nobody replayed is not a check that ran.
    skipped = any((i.get("counts") or {}).get("skipped_no_provider") for i in items)
    return "incomplete" if "not_run" in labels or skipped else "pass"


def check_note(note_dir, mode="quick", environ=None, online=False) -> dict:
    """Run every evidence item of a note and return its receipt."""
    if mode not in ("quick", "full"):
        raise NoteError("mode must be quick or full")
    environ = os.environ if environ is None else environ
    note_dir = Path(note_dir)
    manifest = load_manifest(note_dir)
    ctx = _Ctx(note_dir, mode, environ, online)
    structure = check_readme(note_dir)
    evidence = {}
    for cls in CLASSES:
        evidence[cls] = []
        for spec in manifest["evidence"][cls]:
            try:
                item = _RUNNERS[spec["kind"]](ctx, spec)
            except FileNotFoundError as exc:
                item = _item(spec, cls, "failed", reason=f"missing file: {exc.filename}")
            if item["class"] != cls or item["label"] not in LABELS[cls]:
                raise AssertionError(f"runner broke class separation for {spec['id']}")
            evidence[cls].append(item)
    by_id = {i["id"]: i for cls in CLASSES for i in evidence[cls]}
    claims = []
    for c in manifest["claims"]:
        labels = [by_id[e]["label"] for e in c["evidence"]]
        claims.append({"id": c["id"], "text": c["text"], "class": c["class"],
                       "evidence": c["evidence"], "labels": labels,
                       "status": _claim_status(labels),
                       "rests_on": c.get("rests_on", []), "trusts": c.get("trusts", [])})
    items = [i for cls in CLASSES for i in evidence[cls]]
    lean, lean_ver = _lean_binary(environ)
    try:
        import z3  # noqa: F401
        have_z3 = True
    except ImportError:
        have_z3 = False
    manifest_bytes = (note_dir / MANIFEST_NAME).read_bytes()
    receipt = {
        "schema": PROFILE, "kind": RECEIPT_KIND, "mode": mode,
        "note": {"id": manifest["id"], "title": manifest["title"], "chain": "solana"},
        "manifest_sha256": _sha(manifest_bytes),
        "files": dict(sorted(ctx.files.items())),
        "svm": dict(SVM_CONSTANTS),
        "toolchain": {"python": platform.python_version(), "lean": lean_ver,
                      "mldsa_provider": _have_mldsa(), "z3": have_z3},
        "evidence": evidence,
        "summary": {cls: _count(evidence[cls]) for cls in CLASSES},
        "claims": claims,
        "assumptions": manifest.get("assumptions", []),
        "trusted": manifest.get("trusted", []),
        "structure_errors": structure,
        "boundaries": {"model_proofs_cover_bytecode": False,
                       "signature_conformance_is_onchain_verification": False,
                       "executable_evidence_is_a_proof": False,
                       "devnet_references_were_fetched": False},
        "verdict": _verdict(items, structure),
    }
    errors = validate_receipt(receipt)
    if errors:  # never emit a receipt our own validator rejects
        raise AssertionError("; ".join(errors))
    return receipt


def _count(items):
    out = {}
    for i in items:
        out[i["label"]] = out.get(i["label"], 0) + 1
    return dict(sorted(out.items()))


_RECEIPT_KEYS = {"schema", "kind", "mode", "note", "manifest_sha256", "files", "svm",
                 "toolchain", "evidence", "summary", "claims", "assumptions", "trusted",
                 "structure_errors", "boundaries", "verdict"}


def validate_receipt(r, note_dir=None) -> list:
    """Shape, class separation and verdict of a receipt; with ``note_dir``, also
    that the files it names still have the recorded hashes."""
    if type(r) is not dict:
        return ["receipt: expected an object"]
    errors = []
    if set(r) != _RECEIPT_KEYS:
        errors.append(f"receipt: fields differ: missing {sorted(_RECEIPT_KEYS - set(r))}, "
                      f"unknown {sorted(set(r) - _RECEIPT_KEYS)}")
        return errors
    if r["schema"] != PROFILE or r["kind"] != RECEIPT_KIND:
        errors.append(f"receipt: expected schema {PROFILE!r} kind {RECEIPT_KIND!r}")
    if r["mode"] not in ("quick", "full"):
        errors.append("receipt: mode must be quick or full")
    if r["svm"] != SVM_CONSTANTS:
        errors.append("receipt: svm constants differ from this profile")
    ev = r["evidence"]
    if type(ev) is not dict or set(ev) != set(CLASSES):
        return errors + [f"receipt: evidence must have exactly {list(CLASSES)}"]
    owner = {}
    for cls in CLASSES:
        for item in ev[cls]:
            if item.get("class") != cls:
                errors.append(f"{item.get('id')}: recorded class {item.get('class')!r} under {cls}")
            if item.get("kind") not in KINDS[cls]:
                errors.append(f"{item.get('id')}: kind {item.get('kind')!r} not allowed in {cls}")
            if item.get("label") not in LABELS[cls]:
                errors.append(f"{item.get('id')}: label {item.get('label')!r} not allowed in {cls}")
            if item.get("kind") == "devnet-tx" and item.get("label") not in ("referenced", "failed"):
                errors.append(f"{item.get('id')}: a devnet reference can only be 'referenced'")
            if item.get("label") == "proved" and (item.get("audit") or {}).get("status") != "passed":
                errors.append(f"{item.get('id')}: proved without a passing audit")
            if item.get("kind") == "lean-file" and item.get("label") == "proved":
                statements = item.get("statements") or {}
                axioms = (item.get("kernel") or {}).get("axioms") or {}
                for t in item.get("theorems") or ["<none>"]:
                    if not statements.get(t) or type(axioms.get(t)) is not list \
                            or set(axioms[t]) - STANDARD_AXIOMS:
                        errors.append(f"{item.get('id')}: {t} is called proved without a statement "
                                      "and standard axioms")
            if item.get("id") in owner:
                errors.append(f"{item.get('id')}: appears twice")
            owner[item.get("id")] = cls
        if r["summary"].get(cls) != _count(ev[cls]):
            errors.append(f"summary.{cls} does not match its items")
    for c in r["claims"]:
        labels = []
        for e in c.get("evidence", []):
            if owner.get(e) != c.get("class"):
                errors.append(f"claim {c.get('id')}: evidence {e!r} is not in {c.get('class')}")
            else:
                labels.append(next(i["label"] for i in ev[c["class"]] if i["id"] == e))
        if c.get("labels") != labels or c.get("status") != _claim_status(labels):
            errors.append(f"claim {c.get('id')}: labels or status do not match the evidence")
    if any(v is not False for v in r["boundaries"].values()):
        errors.append("receipt: boundaries must all be false")
    items = [i for cls in CLASSES for i in ev[cls]]
    if r["verdict"] != _verdict(items, r["structure_errors"]):
        errors.append(f"receipt: verdict {r['verdict']!r} does not follow from the evidence")
    if note_dir is not None:
        note_dir = Path(note_dir)
        try:
            if _sha((note_dir / MANIFEST_NAME).read_bytes()) != r["manifest_sha256"]:
                errors.append("note.json changed since the receipt")
            for ref, digest in r["files"].items():
                if _sha(_resolve(note_dir, ref).read_bytes()) != digest:
                    errors.append(f"{ref} changed since the receipt")
        except (OSError, NoteError) as exc:
            errors.append(f"cannot re-hash: {exc}")
    return errors


# ------------------------------------------------------------- rendering

def render_soundness(receipt: dict) -> str:
    """A crypto-notes-style SOUNDNESS.md, generated from the receipt."""
    note = receipt["note"]
    by_id = {i["id"]: i for cls in CLASSES for i in receipt["evidence"][cls]}
    titles = {"model_proofs": "Model proofs", "signature_conformance": "Signature conformance",
              "executable": "Executable evidence"}
    lines = [
        "# Soundness", "",
        f"Generated by `crust note check` from `results/receipt.json` (profile `{PROFILE}`, "
        f"mode `{receipt['mode']}`, verdict `{receipt['verdict']}`). Do not edit by hand.", "",
        f"Note: {note['title']} (`{note['id']}`), chain `solana` (SVM).", "",
        "The evidence is kept in three classes that never support each other's claims. A Lean "
        "theorem is about a model, not about the bytes of a program; a replayed vector is not an "
        "on-chain verification; a measurement or a devnet reference is not a proof.", "",
        "## Claims", "", "### Terms", "", "| Word | Meaning |", "|-|-|",
    ]
    order = [l for c in CLASSES for l in LABELS[c] if l not in ("not_run", "failed")]
    used = sorted({i["label"] for i in by_id.values()} - {"not_run", "failed"},
                  key=order.index) + ["not_run", "failed"]
    lines += [f"| {w} | {LABEL_MEANING[w]} |" for w in used]
    lines += ["| assumed | A hypothesis, numbered as in [Assumptions](#assumptions). |",
              "| trusted | A tool or model whose fault would void a claim, numbered as in "
              "[Trusted base](#trusted-base). |", ""]
    for cls in CLASSES:
        claims = [c for c in receipt["claims"] if c["class"] == cls]
        lines += [f"### {titles[cls]}", "", "| Claim | Word | Rests on | Evidence |", "|-|-|-|-|"]
        if not claims:
            lines.append("| (none) | | | |")
        for c in claims:
            rests = ", ".join(c["rests_on"] + c["trusts"])
            evid = ", ".join(f"`{e}`" for e in c["evidence"])
            word = ", ".join(sorted(set(c["labels"])))
            lines.append(f"| {c['id']}. {c['text']} | {word} | {rests} | {evid} |")
        lines.append("")
    lines += ["## Evidence", ""]
    for cls in CLASSES:
        lines += [f"### {titles[cls]}", "", "| Id | Kind | Label | Detail |", "|-|-|-|-|"]
        if not receipt["evidence"][cls]:
            lines.append("| (none) | | | |")
        for i in receipt["evidence"][cls]:
            lines.append(f"| `{i['id']}` | {i['kind']} | {i['label']} | {_detail(i)} |")
        lines.append("")
    stated = [(t, st) for i in receipt["evidence"]["model_proofs"]
              for t, st in (i.get("statements") or {}).items() if st]
    if stated:
        lines += ["### Statements", "",
                  "As Lean's kernel holds them, printed from the compiled file. Read these, not the "
                  "theorem names.", "", "```lean"]
        lines += [f"{t} :\n  " + st.replace("\n", "\n  ") for t, st in stated]
        lines += ["```", ""]
    lines += ["## Assumptions", ""]
    lines += [f"- **{a['id']}.** {a['text']}" for a in receipt["assumptions"]] or ["(none)"]
    lines += ["", "## Trusted base", ""]
    lines += [f"- **{t['id']}.** {t['text']}" for t in receipt["trusted"]] or ["(none)"]
    lines += ["", "## Running the checks", "",
              "    ./check.sh quick   # every check that can run here; missing tools are not_run",
              "    ./check.sh full    # the same, and fails unless every check ran", "",
              f"Toolchain of this receipt: Python {receipt['toolchain']['python']}, Lean "
              f"{receipt['toolchain']['lean'] or 'not found'}, ML-DSA provider "
              f"{'present' if receipt['toolchain']['mldsa_provider'] else 'absent'}, z3 "
              f"{'present' if receipt['toolchain']['z3'] else 'absent'}.", ""]
    return "\n".join(lines)


def _detail(i):
    k = i["kind"]
    if k == "lean-file":
        d = f"`{i['path']}`, {len(i['theorems'])} theorems; audit {i['audit']['status']}"
    elif k == "crust-spec":
        d = f"`{i['path']}`, {len(i.get('obligations', []))} obligations"
        if "audit" in i:
            d += f"; audit {i['audit']['status']}"
    elif k == "registry-intent-vectors":
        c = i.get("counts", {})
        d = (f"`{i['path']}`: {c.get('matched', 0)}/{c.get('cases', 0)} matched, "
             f"{c.get('skipped_no_provider', 0)} not replayed, "
             f"{c.get('wrongly_accepted', 0)} wrongly accepted")
    elif k == "registry-v1-commitments":
        d = f"`{i['path']}`: {i.get('matched', 0)}/{i.get('cases', 0)} records and inclusion proofs"
    elif k == "pq-shield-policy":
        d = f"`stdlib/pq.crust` on all {i.get('inputs', 0)} inputs"
    elif k == "sbpf-build":
        d = (f"`{i.get('source')}` as {i.get('target')}: {i.get('elf_bytes')} bytes, sBPF "
             f"v{i.get('sbpf_version')}, static max {i.get('static_cu', {}).get('max')} CU of "
             f"{i.get('tx_compute_unit_cap')}")
    elif k == "size-budget":
        d = (" + ".join(f"{n} {b}" for n, b in i.get("components", []))
             + f" = {i.get('total_bytes')} bytes, {i.get('outcome')} the {i.get('limit_bytes')}-byte "
             f"{i.get('limit')}")
    elif k == "onchain-program":
        d = f"{i.get('cluster')} `{i.get('program')}`, SHA-256 `{i.get('elf_sha256')}`"
        if i.get("slot"):
            d += (f", read at slot {i['slot']}; " + (f"upgradeable by `{i['upgrade_authority']}`"
                  if i.get("upgrade_authority") else "immutable"))
    elif k == "devnet-tx":
        d = f"{i.get('cluster')} `{i.get('signature')}`: {i.get('what')} (not fetched)"
    elif k == "sbpf-pq-gate-proof":
        d = (f"{i.get('claim', '')}; {i.get('paths')} paths, exit codes "
             f"{i.get('paths_by_exit_code')}") if i.get("paths") else i.get("claim", "")
    elif k == "sbpf-litesvm-cases":
        d = "; ".join(f"{p['case']}: exit {p['exit']}, {p['compute_units']} CU"
                      for p in i.get("paths", [])) or ""
        if i.get("runtime"):
            d = f"{i['runtime']}: " + d
    elif k == "sbpf-lean-correspondence":
        c = i.get("correspondence", {})
        d = (f"symbolic {c.get('symbolic', {}).get('status')}, grid {c.get('grid', {}).get('status')} "
             f"({c.get('grid', {}).get('rows', 0)} rows vs `{i.get('lean')}` "
             f"{i.get('lean_theorem')}). {i.get('covers', '')}")
    else:
        d = i.get("claim", "")
    if i.get("reason"):
        d += f". {i['reason']}"
    return d.replace("|", "\\|").replace("\n", " ")


# ----------------------------------------------------------------- init

def _readme_template(title, note_id):
    return f"""# {title}

A Crust research note for the SVM, in the `{PROFILE}` evidence profile.

## Claim

State the claim in one paragraph: what about Solana/SVM authorization (Ed25519 accounts,
the 1232-byte packet, the 1.4M CU transaction cap, sBPF v3, the PQ key registry v1) this
note says, and what it does not say.

## What is proved

Lean theorems about models, and nothing else (`lean/`, `spec.crust`). The audit refuses
`sorry`, `admit`, `axiom`, `native_decide`, `bv_decide`, `opaque`, `partial`, `unsafe`,
`extern` and `implemented_by`, and a theorem counts as proved only when Lean's kernel accepts
it from the three standard axioms. See [SOUNDNESS.md](SOUNDNESS.md).

## What is tested and measured

Signature conformance (vectors, detached PQ checks) and executable evidence (sBPF builds,
static CU and size, devnet references) are listed separately in [SOUNDNESS.md](SOUNDNESS.md).
They are never proofs.

## What is trusted

The assumptions (A1, ...) and trusted base (T1, ...) in `note.json`, rendered in
[SOUNDNESS.md](SOUNDNESS.md#assumptions).

## How to check

    ./check.sh quick   # every check that can run here; missing tools are reported as not_run
    ./check.sh full    # fails unless Lean, the ML-DSA provider and z3 all ran
    ./check.sh full --online   # also compares deployed programs with their pinned hashes

Both write `results/receipt.json` and regenerate `SOUNDNESS.md`. `crust note validate
results/receipt.json --note .` re-checks a receipt without running anything.
"""


CHECK_SH = """#!/usr/bin/env bash
# ./check.sh quick   the crust-svm-research/v1 checks that can run here; missing tools are not_run
# ./check.sh full    the same, but exit 3 unless every check ran (Lean, ML-DSA provider, z3)
# Add --online to also compare deployed programs with their pinned hashes.
# CRUST names the crust command; else crust on PATH, else $CRUST_ROOT/crust, else the enclosing Crust checkout.
set -euo pipefail
cd "$(dirname "$0")"
level="${1:-quick}"; shift || true
case "$level" in quick|full) ;; *) echo "usage: ./check.sh quick|full [--online]" >&2; exit 64 ;; esac
if [[ -n "${CRUST:-}" ]]; then cmd=($CRUST)
elif command -v crust >/dev/null 2>&1; then cmd=(crust)
elif [[ -n "${CRUST_ROOT:-}" ]]; then cmd=(python3 "$CRUST_ROOT/crust")
else
    root=$PWD  # a note inside a Crust checkout finds its ./crust
    while [[ $root != / && ! -f $root/crustcli/note.py ]]; do root=$(dirname "$root"); done
    [[ -f $root/crustcli/note.py ]] || { echo "check.sh: set CRUST or CRUST_ROOT, or put crust on PATH" >&2; exit 3; }
    cmd=(python3 "$root/crust")
fi
exec "${cmd[@]}" note check . --mode "$level" "$@"
"""


def _scaffold_manifest(note_id, title):
    return {
        "profile": PROFILE, "kind": MANIFEST_KIND, "id": note_id, "title": title,
        "chain": "solana",
        "evidence": {
            "model_proofs": [
                {"id": "spec", "kind": "crust-spec", "path": "spec.crust"},
                {"id": "lean", "kind": "lean-file", "path": "lean/Note.lean",
                 "theorems": ["Crust.Note.allowed_requires_signer",
                              "Crust.Note.allowed_requires_scope"]},
            ],
            "signature_conformance": [
                {"id": "registry-v1", "kind": "registry-v1-commitments",
                 "path": "crust:fixtures/pq-key-registry-v1.json"},
            ],
            "executable": [
                {"id": "ed25519-fits", "kind": "size-budget",
                 "components": ["ed25519-signature", "ed25519-public-key"],
                 "limit": "packet", "expect": "fits"},
            ],
        },
        "claims": [
            {"id": "C1", "class": "model_proofs", "evidence": ["spec", "lean"],
             "text": "In the model, `allowed` holds only with a signer in scope.",
             "rests_on": [], "trusts": ["T1"]},
            {"id": "C2", "class": "signature_conformance", "evidence": ["registry-v1"],
             "text": "Crust decodes PQ key registry v1 records and their inclusion proofs as "
                     "the registry's vectors do.", "rests_on": [], "trusts": ["T2"]},
            {"id": "C3", "class": "executable", "evidence": ["ed25519-fits"],
             "text": "One Ed25519 signature and key fit in a 1232-byte packet.",
             "rests_on": [], "trusts": []},
        ],
        "assumptions": [],
        "trusted": [
            {"id": "T1", "text": "Lean's kernel, and the Crust spec compiler that states the model."},
            {"id": "T2", "text": "The vendored vector files and pq_registry.py."},
        ],
    }


SPEC_TEMPLATE = """// Replace with the policy this note is about. Chain specs are models: a proof here says
// nothing about deployed bytecode.
spec note_policy {
  chain solana;

  fn allowed(signed: bool, inScope: bool) -> bool {
    signed && inScope
  }

  obligation allowed_requires_signer {
    statement: "∀ (s i : Bool), allowed s i = true → s = true";
    proof: "by decide";
  }
}
"""

LEAN_TEMPLATE = """-- Model of the note's policy. Core Lean only; checked with `lean Note.lean`.
-- Forbidden: sorry, admit, axiom, native_decide, bv_decide, opaque, partial, unsafe.
namespace Crust.Note

def allowed (signed inScope : Bool) : Bool := signed && inScope

theorem allowed_requires_signer (s i : Bool) (h : allowed s i = true) : s = true := by
  cases s <;> cases i <;> simp_all [allowed]

theorem allowed_requires_scope (s i : Bool) (h : allowed s i = true) : i = true := by
  cases s <;> cases i <;> simp_all [allowed]

end Crust.Note
"""


def init_note(note_dir, chain="solana", note_id=None, title=None, force=False) -> list:
    if chain not in ("solana", "svm"):
        raise NoteError(f"chain {chain!r} is not supported: {PROFILE} covers Solana/SVM only")
    note_dir = Path(note_dir)
    note_id = note_id or note_dir.resolve().name
    if not _ID.fullmatch(note_id):
        raise NoteError(f"note id {note_id!r} must match {_ID.pattern}")
    title = title or note_id.replace("-", " ").capitalize()
    files = {
        "README.md": _readme_template(title, note_id),
        MANIFEST_NAME: canonical(_scaffold_manifest(note_id, title)).decode("utf-8"),
        "spec.crust": SPEC_TEMPLATE,
        "lean/Note.lean": LEAN_TEMPLATE,
        "lean/lean-toolchain": (ROOT / "lean-toolchain").read_text(encoding="utf-8"),
        "check.sh": CHECK_SH,
    }
    existing = [name for name in files if (note_dir / name).exists()]
    if existing and not force:
        raise FileExistsError(f"{note_dir}: would overwrite {', '.join(existing)} (use --force)")
    for name, text in files.items():
        path = note_dir / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8")
    (note_dir / "check.sh").chmod(0o755)
    return sorted(files)


def write_outputs(note_dir, receipt, out=None, soundness=True):
    note_dir = Path(note_dir)
    out = Path(out) if out else note_dir / RECEIPT_PATH
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_bytes(canonical(receipt))
    if soundness:
        (note_dir / SOUNDNESS_NAME).write_text(render_soundness(receipt), encoding="utf-8")
    return out
