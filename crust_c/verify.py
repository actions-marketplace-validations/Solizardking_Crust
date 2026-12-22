"""Re-check a crust/c-verification-receipt/v1 document.

Nothing in the receipt is trusted. The checker takes only the C source and the
spec from it, proves them again from Crust's own templates, and requires the
result to equal the receipt in every field. Three fields describe the machine
that made the receipt and are not compared: ``source_path``, ``gcc_version``
and ``ubsan_stderr``. No path or command in a receipt is ever used.
"""

from pathlib import Path

from . import FIDELITY, SCHEMA_RECEIPT, profiles
from .canon import canonical_bytes
from .errors import CError
from .frontend import lower_text
from .limits import MAX_RECEIPT_BYTES, read_bounded, strict_json
from .prove import LeanUnavailable, prove_text
from .replay import ReplayError, ReplayUnavailable
from .spec import spec_from_object

SCHEMA_CHECK = "crust/c-receipt-check/v1"
NOT_RUN = "Unknown/not run"
MODEL_CHECKED = "C model checked"
MODEL_REFUTED = "Refuted in the C model"
WITNESS_REPLAYED = "GCC witness replayed"
_FIELDS = {
    "schema": str, "kind": str, "fidelity": str, "scope": str, "function": str, "source_path": str,
    "source_text": str, "source_sha256": str, "ir": dict, "ir_sha256": str, "spec": dict,
    "model_text": str, "model_sha256": str, "lean_artifact": str, "lean_artifact_sha256": str,
    "checker": dict, "axiom_policy": list, "static_ub_sites": list, "witnesses": list,
    "obligations": list, "summary": dict, "verdict": str,
}
_OPTIONAL = {"profile": str, "roles": dict}
_MACHINE = ("gcc_version", "ubsan_stderr")


def _rows(rows):
    """Witness rows without the fields that describe the machine."""
    return [{k: v for k, v in row.items() if k not in _MACHINE} if isinstance(row, dict) else row
            for row in rows]


def _comparable(receipt: dict) -> dict:
    out = {k: v for k, v in receipt.items() if k != "source_path"}
    out["witnesses"] = _rows(out["witnesses"])
    out["obligations"] = [
        {**item, "witness": _rows([item.get("witness")])[0]} if isinstance(item, dict) else item
        for item in out["obligations"]]
    return out


def _same(a, b) -> bool:
    return canonical_bytes(a) == canonical_bytes(b)          # 1, 1.0 and true are different


def _shape_error(receipt):
    if not isinstance(receipt, dict):
        return "receipt is not a JSON object"
    if receipt.get("schema") != SCHEMA_RECEIPT:
        return f"expected schema {SCHEMA_RECEIPT}"
    for name, kind in {**_FIELDS, **_OPTIONAL}.items():
        if name not in receipt:
            if name in _FIELDS:
                return f"receipt missing {name}"
        elif not isinstance(receipt[name], kind):
            return f"receipt field {name} has the wrong type"
    unknown = set(receipt) - set(_FIELDS) - set(_OPTIONAL)
    if unknown:
        return f"receipt has unknown field {sorted(unknown)[0]!r}"
    return None


def check_receipt(receipt, environ=None) -> dict:
    """Return a crust/c-receipt-check/v1 report.

    ``status`` is ``proved``, ``refuted`` or ``unknown``. Unknown covers a
    malformed or altered receipt, a missing tool and a timeout; ``rejected``
    tells the first group from the other two.
    """
    report = {
        "schema": SCHEMA_CHECK, "status": "unknown", "rejected": False, "reason": None,
        "labels": {"c_model": NOT_RUN, "gcc_witness": NOT_RUN}, "fidelity": FIDELITY,
        "function": None, "profile": None, "domain": None, "source_sha256": None,
        "model_sha256": None, "witnesses": 0, "obligations": [],
    }

    def reject(reason):
        report.update(status="unknown", rejected=True, reason=reason, obligations=[],
                      labels={"c_model": NOT_RUN, "gcc_witness": NOT_RUN})
        return report

    try:
        problem = _shape_error(receipt)
        if problem:
            return reject(problem)
        if len(canonical_bytes(receipt)) > MAX_RECEIPT_BYTES:
            return reject(f"receipt is larger than {MAX_RECEIPT_BYTES} bytes")
        spec = spec_from_object(receipt["spec"])
        profile = profiles.match(lower_text(receipt["source_text"]), spec)
    except CError as exc:
        return reject(f"embedded source or spec refused: {exc}")
    except (RecursionError, TypeError, ValueError) as exc:
        return reject(f"receipt is malformed: {type(exc).__name__}")
    if profile is None:
        return reject("embedded source and spec match no proof profile")

    def replayed(rows):
        if not _same(_rows(rows), _rows(receipt["witnesses"])):
            raise CError("witness replay does not match the receipt", 1, 1)
        report["labels"]["gcc_witness"] = WITNESS_REPLAYED
        report["witnesses"] = len(rows)

    try:
        fresh = prove_text(receipt["source_text"], spec, receipt["source_path"], environ, replayed)["receipt"]
    except (LeanUnavailable, ReplayUnavailable) as exc:
        report["reason"] = str(exc)
        return report
    except (CError, ReplayError) as exc:
        return reject(str(exc))
    mine, theirs = _comparable(fresh), _comparable(receipt)
    for name in sorted(set(mine) | set(theirs)):
        if name not in mine or name not in theirs or not _same(mine[name], theirs[name]):
            return reject(f"receipt field {name} does not match a fresh proof")
    proved = fresh["verdict"] == "verified"
    report.update(
        status="proved" if proved else "refuted", function=fresh["function"], profile=profile["name"],
        domain=profiles.domain(profile), source_sha256=fresh["source_sha256"], model_sha256=fresh["model_sha256"],
        obligations=[{k: item[k] for k in ("name", "claim", "verdict", "axioms")} for item in fresh["obligations"]])
    report["labels"]["c_model"] = MODEL_CHECKED if proved else MODEL_REFUTED
    return report


def verify_receipt(receipt, environ=None):
    """(exit code, messages): 0 proved, 2 refuted or rejected, 3 could not run."""
    report = check_receipt(receipt, environ)
    return exit_code(report), messages(report)


def exit_code(report: dict) -> int:
    if report["status"] == "proved":
        return 0
    return 2 if report["status"] == "refuted" or report["rejected"] else 3


def messages(report: dict) -> list:
    if report["status"] == "unknown":
        word = "receipt rejected" if report["rejected"] else "not checked"
        lines = [f"{word}: {report['reason']}"]
        if report["labels"]["gcc_witness"] != NOT_RUN:
            lines.append(f"{report['labels']['gcc_witness']}: {report['witnesses']} cases; the proof was not checked")
        return lines
    lines = [f"obligation {o['name']}: {o['verdict']}, axioms {o['axioms']}" for o in report["obligations"]]
    lines.append(f"{report['labels']['gcc_witness']}: {report['witnesses']} cases on this machine")
    lines.append("domain: " + "; ".join(report["domain"]))
    if report["status"] == "proved":
        lines.append("receipt verified: every obligation proved (c11 subset model; not machine code)")
    else:
        lines.append("receipt is consistent and the counterexample is proved, but the spec claim is refuted")
    return lines


def load_receipt(path: Path):
    data = read_bounded(path, MAX_RECEIPT_BYTES)
    try:
        return strict_json(data.decode("utf-8"))
    except ValueError as exc:                                # includes UnicodeDecodeError
        raise CError(f"cannot read receipt {path}: {exc}", 1, 1) from exc

