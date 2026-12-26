"""Read-only M2 discovery: compiler/target honesty, Crustium status, launch.crust.trade.

Nothing here compiles caller input, runs a proof, signs, broadcasts, touches a
wallet or secret, or contacts a caller-supplied URL. The only network access is
one bounded public GET of the fixed launch.crust.trade launches listing, cached
for 60 seconds, with no redirects and no credentials. When that GET fails, the
committed repository description is returned and labeled as a snapshot.
"""
from __future__ import annotations

import http.client
import json
import threading
import time
import urllib.request
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
LAUNCH = "https://launch.crust.trade"
LAUNCH_API = LAUNCH + "/api/crust/launches"
REPO = "https://github.com/Solizardking/Crust"
MAX_BYTES = 1_000_000
CACHE_SECONDS = 60
MAX_LAUNCHES = 20

KIND_LABELS = {
    "fixed-lowering": "fixed lowering: one fixed program image; source must match the fixed shape",
    "source-literal": "source literal on a fixed ABI: only a bounded literal (such as a greeting or seed) comes from source",
    "source-driven": "bounded source-driven: source expressions or named kernels within a fixed ABI and limits",
}

_CACHE = {"at": 0.0, "data": None, "fetched_at": None}
_LOCK = threading.Lock()


class _NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *args, **kwargs):
        return None


def _fetch_launches():
    req = urllib.request.Request(LAUNCH_API, headers={"User-Agent": "crust-mcp", "Accept": "application/json"})
    with urllib.request.build_opener(_NoRedirect()).open(req, timeout=4) as response:
        body = response.read(MAX_BYTES + 1)
    if len(body) > MAX_BYTES:
        raise ValueError("Launch listing too large")
    return json.loads(body)


def _lean_version():
    try:
        text = (ROOT / "lean-toolchain").read_text(encoding="utf-8").strip()
    except OSError:
        return None
    return text.split(":", 1)[1] if ":" in text else text or None


def _z3_version():
    try:
        import z3  # optional; absence is reported, never installed
        return z3.get_version_string()
    except Exception:
        return None


def compiler_info() -> dict:
    from crustcli.sbpf_targets import SBPF_TARGETS
    from studio.playground import SBPF_EMITTERS
    hosted = set(SBPF_EMITTERS)
    targets = []
    kinds = {}
    for t in SBPF_TARGETS:
        kind = t.get("kind")
        kinds[kind] = kinds.get(kind, 0) + 1
        targets.append({
            "name": t["name"],
            "kind": kind,
            "kind_meaning": KIND_LABELS.get(kind, "unclassified target kind; see crust_targets"),
            "source_shape": t.get("source_shape"),
            "example_source": t.get("example_source"),
            "notes": t.get("notes"),
            "hosted_compile": t["name"] in hosted,
        })
    z3_version = _z3_version()
    return {
        "status": "repository_snapshot",
        "read_only": True,
        "language": "Crust is a proof-oriented language with experimental Solana sBPF targets.",
        "not_claimed": [
            "Not an official Solana language.",
            "Not a general-purpose SVM or Solana compiler: each target accepts one program shape.",
            "Not a Rootbit replacement and not an SPL Token or Token-2022 drop-in.",
            "Not audited production infrastructure. Experimental and unaudited.",
        ],
        "target_count": len(targets),
        "targets_by_kind": dict(sorted(kinds.items())),
        "kind_meanings": KIND_LABELS,
        "targets": targets,
        "hosted_compile_targets": sorted(t["name"] for t in targets if t["hosted_compile"]),
        "existing_tools": {
            "crust_targets": "lists targets and accepted shapes",
            "crust_check": "parse and type-check only; no proof",
            "crust_compile": "compiles bounded source for one target; does not deploy",
            "crust_compute_profile": "static instruction count and CU bounds; not measured CU",
            "crust_devnet_compare": "byte comparison with recorded devnet programs; a match is not a proof",
        },
        "proof_tiers": [
            {"tier": "parse_and_typecheck", "tool": "crust check", "meaning": "Source parses and type-checks. No proof."},
            {"tier": "z3_compiled_byte_rules", "tool": "crust program",
             "meaning": "Z3 checks declared rules against the compiled program bytes for supported program shapes. Scoped to those rules and bytes; not a full semantic proof.",
             "available_in_this_process": z3_version is not None, "z3_version": z3_version,
             "run_by_this_tool": False},
            {"tier": "lean_exact_elf", "tool": "Lean " + str(_lean_version()),
             "lean_toolchain": _lean_version(),
             "meaning": "Separate Lean 4 kernel check of an exact-ELF refinement certificate where one exists. A Lean model theorem is not an exact-ELF proof unless exact-ELF refinement was checked. Most native targets have no exact-ELF certificate.",
             "run_by_this_tool": False},
            {"tier": "runtime_replay", "tool": "CTC1 LiteSVM / Agave replay",
             "meaning": "Local runtime replay receipt. A passing replay is evidence, not a proof.",
             "run_by_this_tool": False},
        ],
        "evidence_separation": "Compiler success, runtime replay, exact-byte recognition, Z3 byte checks and Lean kernel checking are distinct results. Report each as passed, failed or not run.",
        "crustium": crustium_status(),
        "source": REPO,
    }


def crustium_status() -> dict:
    present = (ROOT / "research" / "crustium" / "README.md").is_file()
    return {
        "name": "Crustium",
        "status": "research_prototype" if present else "not_in_checkout",
        "hosted_service": False,
        "compiler": False,
        "summary": "Proposed Chromium-based browser research prototype with a Crust evidence and policy layer. Not a shipped browser, not a compiler, and no hosted service is linked.",
        "readme": REPO + "/tree/main/research/crustium",
        "receipt_preview": "research/crustium/receipt_preview.py reads a local public JSON receipt and summarizes it; it does not verify proofs, fetch URLs or execute anything.",
        "limits": "No wallet connection, transaction capability, credentials, browser control or deployment.",
    }


def _int(value):
    return value if type(value) is int and value >= 0 else None


def _short_text(value, limit=64):
    return value[:limit] if isinstance(value, str) else None


def _launch_view(row):
    # Public allowlist. Wallet addresses (creator), metadata URIs, signatures and trade history are not returned.
    if not isinstance(row, dict):
        return None
    return {
        "address": _short_text(row.get("address"), 64),
        "mint": _short_text(row.get("mint"), 64),
        "name": _short_text(row.get("name")),
        "symbol": _short_text(row.get("symbol"), 16),
        "trades": _int(row.get("trades")),
        "broken": row.get("broken") if isinstance(row.get("broken"), bool) else None,
    }


def _iso_ms(value):
    if type(value) not in (int, float):
        return None
    try:
        return datetime.fromtimestamp(value / 1000, timezone.utc).isoformat().replace("+00:00", "Z")
    except (OverflowError, OSError, ValueError):
        return None


def _fair_launch() -> dict:
    info = {
        "label": "TEST ONLY",
        "path": "examples/fair-launch",
        "url": REPO + "/tree/main/examples/fair-launch",
        "hosted_endpoint": None,
        "summary": "Fictional fair-launch allocation model in the repository, with a local-only static preview. Not a token sale, launch service or financial offer. Nothing is deployed.",
        "bounty_lanes": "Proposed FL-01 to FL-05 lanes are unfunded proposals.",
        "recorded_check": None,
    }
    try:
        data = json.loads((ROOT / "examples" / "fair-launch" / "results.json").read_text(encoding="utf-8"))
        if data.get("schema") == "crust/fair-launch-check/v1":
            info["recorded_check"] = {
                "status": data.get("status"),
                "fixtures": _int(data.get("fixtures")),
                "accepted_fixtures": _int(data.get("accepted_fixtures")),
                "refused_fixtures": _int(data.get("refused_fixtures")),
                "model_reference_mismatches": _int(data.get("model_reference_mismatches")),
                "stages": {k: v for k, v in (data.get("stages") or {}).items() if isinstance(v, str)},
                "scope": _short_text(data.get("scope"), 200),
                "note": "Recorded repository result from the author's checker. Not re-run by this tool, not a proof, not an audit.",
            }
    except (OSError, ValueError, AttributeError):
        pass
    return info


def _launch_static() -> dict:
    return {
        "site": LAUNCH,
        "network": "devnet",
        "labels": ["devnet", "TEST ONLY", "no real funds", "experimental", "unaudited", "mainnet NO-GO"],
        "read_only": True,
        "public_read_endpoints": [
            {"method": "GET", "url": LAUNCH_API, "purpose": "public listing of devnet test launches"},
        ],
        "not_exposed_here": "Launching, trading, faucet claims, uploads, wallet connection, signing and broadcasting are user actions on the site. This MCP never performs them.",
        "distinct_programs": [
            "launch.crust.trade: live devnet-only site where people launch and trade test tokens.",
            "examples/launchpad: Devnet/EdgeNet research bonding curve in this repository; it has run on EdgeNet only. Its scoped rule receipt is not assurance about any website.",
            "The earlier lean.trading mainnet curve is a separate program.",
        ],
        "research_launchpad": REPO + "/tree/main/examples/launchpad",
        "fair_launch": _fair_launch(),
        "mcp_actions": {"signs": False, "broadcasts": False, "wallet_access": False, "deploys": False},
    }


def _launches_board(fetch=None):
    with _LOCK:
        if fetch is None and _CACHE["data"] is not None and time.monotonic() - _CACHE["at"] < CACHE_SECONDS:
            # Cache hit, including a request that waited on the lock while another populated it.
            return _CACHE["data"] + (_CACHE["fetched_at"], True, max(0.0, time.monotonic() - _CACHE["at"]))
        try:
            data = (fetch or _fetch_launches)()
            if not isinstance(data, dict) or not isinstance(data.get("launches"), list) \
                    or len(data["launches"]) > 5000:
                raise ValueError("Unexpected launch listing")
            result = (data, "live")
        except (OSError, ValueError, KeyError, TypeError, http.client.HTTPException):
            # Includes timeouts, connection errors, bad JSON and interrupted HTTP responses.
            result = (None, "snapshot")
        fetched_at = datetime.now(timezone.utc).isoformat().replace("+00:00", "Z") if result[1] == "live" else None
        if fetch is None:
            _CACHE.update(at=time.monotonic(), data=result, fetched_at=fetched_at)
        return result + (fetched_at, False, 0.0)


def launch_discovery(fetch=None) -> dict:
    # One locked cache lookup inside _launches_board; every path returns four fields plus cache age.
    data, status, fetched_at, cache_hit, cache_age = _launches_board(fetch)
    out = {**_launch_static(), "status": status, "live_status": status == "live",
           "source": LAUNCH_API if status == "live" else "repository description (live listing unavailable)",
           "fetched_at": fetched_at if status == "live" else None,
           "cache_hit": bool(cache_hit and status == "live"),
           "cache_age_seconds": round(cache_age, 3) if cache_hit and status == "live" else 0.0,
           "listing_updated_at": None, "totals": None, "launches": [],
           "note": "Devnet test tokens only; no real funds. A live listing is public site data, not an audit or endorsement. "
                   "A snapshot means the live listing was unavailable; cached or snapshot results are not current availability."}
    if status != "live":
        return out
    rows = [v for v in (_launch_view(r) for r in data["launches"][:MAX_LAUNCHES]) if v is not None]
    totals = data.get("totals") if isinstance(data.get("totals"), dict) else {}
    out.update({
        "listing_updated_at": _iso_ms(data.get("updatedAt")),
        "totals": {k: _int(totals.get(k)) for k in ("launches", "trades", "wallets")},
        "launches": rows,
        "launches_returned": len(rows),
        "launches_truncated": len(data["launches"]) > MAX_LAUNCHES,
    })
    return out
