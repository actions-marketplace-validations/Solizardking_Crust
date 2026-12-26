"""Read-only toolchain tools for the public MCP endpoint (stdlib only).

Checks and compiles bounded Crust source in process, and compares the six
recorded devnet programs with a fresh build. Nothing here runs uploaded
Python, Lean or native code, signs, deploys, or contacts a caller-supplied
URL. A byte match says which program is deployed. It is not a proof.
"""
from __future__ import annotations

import base64
import hashlib
import json
from pathlib import Path
import threading
import time
import urllib.request

ROOT = Path(__file__).resolve().parents[1]
MAX_SOURCE = 16384
DEVNET_RPC = "https://api.devnet.solana.com"
RPC_TIMEOUT = 8
RPC_MAX_BYTES = 2_000_000
DEVNET_CACHE_SECONDS = 120
PROGRAMDATA_HEADER = 45
SITE = "https://crust.trade"

# Deployed 22 December 2026 (Solizardking/crust-computer PR #10).
DEVNET_PROGRAMS = {
    "hello": ("ShaRNFaTX3NRYLiXz9fpZKkLVdhfMXMJDt6WHHRtRMN", "sbpf-hello", "native/examples/hello.crust"),
    "counter": ("Bvff3sufqGM5Nhvt3dYdxvsLj3LKbdEygKsL4NiMTgXc", "sbpf-counter", "native/examples/counter.crust"),
    "checked-debit": ("3UkzYWS3v5dRGHDwUb4pugiJPt5usQG5DuNYCjb6k1Bb", "sbpf-canary", "native/examples/checked_debit.crust"),
    "finance": ("ANsmo1hf24Gd9KQgPqeX8GjbNGLN6kEfG5oMMo5oSGKv", "sbpf-finance", "native/examples/finance.crust"),
    "token": ("A98RnqUSqN4hXSqMMjHiBwyXgHDiHxFsv2MAAoVb9yNT", "sbpf-token", "stdlib/token.crust"),
    "draft-amm": ("FrL1k9hsaEc87tzEN6n381mthJtC8p6FCXyH2X1qb6NU", "sbpf-draft-amm", "native/examples/draft_amm.crust"),
}
MATCH_NOTE = ("A match identifies the deployed bytes. It is not a proof or an audit, and the "
              "upgrade authority can still replace the program.")


def _source(value) -> str:
    if type(value) is not str or not 1 <= len(value) <= MAX_SOURCE:
        raise ValueError(f"source must contain 1-{MAX_SOURCE} characters.")
    return value


def _emitters() -> tuple:
    from studio.playground import SBPF_EMITTERS
    return SBPF_EMITTERS


def list_targets() -> dict:
    from crustcli.sbpf_targets import SBPF_TARGETS
    hosted = set(_emitters())
    return {
        "count": len(SBPF_TARGETS),
        "targets": [{k: t[k] for k in ("name", "kind", "source_shape", "example_source")}
                    | {"hosted": t["name"] in hosted} for t in SBPF_TARGETS],
        "note": "Each target accepts one program shape. Crust is not a general Solana compiler.",
    }


def example(target: str) -> dict:
    from crustcli.sbpf_targets import SBPF_TARGETS
    for item in SBPF_TARGETS:
        if item["name"] == target:
            text = (ROOT / item["example_source"]).read_text(encoding="utf-8")
            return {"target": target, "path": item["example_source"], "source": text}
    raise ValueError("Unknown target. Call crust_targets for the list.")


def check(source) -> dict:
    from compiler.errors import CompileError
    from compiler.parser import parse_source
    from compiler.program import is_program, parse_program
    from compiler.spec import check_spec, is_spec_source, parse_spec_source
    from compiler.typecheck import check_module
    source = _source(source)
    digest = hashlib.sha256(source.encode("utf-8")).hexdigest()
    kind = "module"
    try:
        if is_spec_source(source):
            kind = "chain-spec"
            check_spec(parse_spec_source(source))
        elif is_program(source):
            kind = "program"
            parse_program(source)
        else:
            check_module(parse_source(source))
    except CompileError as exc:
        return {"ok": False, "kind": kind, "error": exc.format("source.crust"),
                "line": exc.line, "col": exc.col, "source_sha256": digest}
    return {"ok": True, "kind": kind, "source_sha256": digest,
            "note": "The source parsed and type-checked. No proof was run."}


def compile_source(source, target) -> dict:
    from compiler.errors import CompileError
    from studio.playground import compile_any
    source = _source(source)
    if target not in _emitters():
        raise ValueError("target must be one of " + ", ".join(_emitters()) + ".")
    try:
        built = compile_any(source, target)
    except CompileError as exc:
        return {"ok": False, "target": target, "error": exc.format("source.crust"),
                "line": exc.line, "col": exc.col}
    return {"ok": True, "target": target, "filename": built["filename"],
            "size_bytes": built["size_bytes"], "sha256": built["sha256"],
            "elf_base64": built["binary_b64"],
            "note": "Built, not proved, replayed or deployed."}


def compute_profile(target: str) -> dict:
    """Static profile of a fixed repository example in the compiler worker."""
    from verify.cu_report import analyze_elf, CuReportError
    if target not in _emitters():
        raise ValueError("Unknown hosted target.")
    source = example(target)["source"]
    built = compile_source(source, target)
    if not built["ok"]:
        return built
    try:
        profile = analyze_elf(base64.b64decode(built["elf_base64"], validate=True))
    except CuReportError:
        return {"ok": False, "target": target, "note": "No usable static CU profile for this artifact."}
    cu = profile["cu"]
    return {"ok": True, "target": target, "sha256": built["sha256"], "size_bytes": built["size_bytes"],
            "source_sha256": hashlib.sha256(source.encode()).hexdigest(), "instruction_count": profile["instruction_count"],
            "static_cu": {k: cu[k] for k in ("min", "max", "min_kind", "max_kind", "instruction_floor", "path_kind", "syscall_extra_cu")},
            "note": "Static instruction bounds for a shipped example only; not measured execution, network cost or a proof."}


def benchmarks() -> dict:
    receipts = ROOT / "native/receipts"
    amm = json.loads((receipts / "draft-amm-same-vm.json").read_text(encoding="utf-8"))
    fin = json.loads((receipts / "finance-full-14-op-rematch.json").read_text(encoding="utf-8"))
    p = amm["programs"]
    mean = fin["accepted"]["mean_cu"]
    return {
        "unit": "mean compute units in a local test VM; lower is better",
        "rows": [
            {"workload": "Token transfer", "cases": 147, "crust": {"cu": 95, "bytes": 880},
             "pinocchio_0.10.2": {"cu": 127, "bytes": 1688}},
            {"workload": "14 finance operations", "cases": 140000,
             "crust": {"cu": round(mean["crust"], 2), "bytes": fin["crust"]["elf_bytes"]},
             "rootbit_3.5": {"cu": round(mean["rootbit"], 2), "bytes": fin["rootbit"]["elf_bytes"]},
             "crust_paired": fin["accepted"]["paired"]},
            {"workload": "Draft AMM", "cases": amm["swaps"],
             "crust": {"cu": p["crust"]["mean_cu"], "bytes": p["crust"]["elf_bytes"]},
             "rootbit": {"cu": p["rootbit"]["mean_cu"], "bytes": p["rootbit"]["elf_bytes"]},
             "rattle_0.4.0": {"cu": p["rattle"]["mean_cu"], "bytes": p["rattle"]["elf_bytes"]}},
        ],
        "limits": ["Rows use different programs and inputs, so do not compare rows.",
                   "Rootbit has the smaller binary on both finance and the AMM.",
                   "Local measurement only: not network fees, a leaderboard result or a proof."],
        "live": "https://benchmarks.crust.trade",
        "receipts": "https://github.com/Solizardking/Crust/tree/main/native/receipts",
    }


# -------------------------------------------------------------- devnet compare

_CACHE: dict = {}
_CACHE_LOCK = threading.Lock()


def _rpc(method: str, params: list):
    body = json.dumps({"jsonrpc": "2.0", "id": 1, "method": method, "params": params}).encode()
    from studio.site_app import helius_url
    req = urllib.request.Request(helius_url("devnet") or DEVNET_RPC, data=body, headers={
        "Content-Type": "application/json", "User-Agent": "crust-devnet-compare"})
    with urllib.request.urlopen(req, timeout=RPC_TIMEOUT) as resp:
        raw = resp.read(RPC_MAX_BYTES + 1)
    if len(raw) > RPC_MAX_BYTES:
        raise ValueError("response too large")
    return json.loads(raw)["result"]


def _build(name: str) -> tuple[bytes, dict]:
    from studio.playground import _emit_sbpf
    address, target, path = DEVNET_PROGRAMS[name]
    source = (ROOT / path).read_text(encoding="utf-8")
    elf = _emit_sbpf(source, target)
    return elf, {"program": name, "address": address, "target": target, "source_path": path,
                 "source": source, "build_bytes": len(elf),
                 "build_sha256": hashlib.sha256(elf).hexdigest(),
                 "explorer": f"https://explorer.solana.com/address/{address}?cluster=devnet"}


def devnet_compare(name, rpc=None) -> dict:
    """Build one recorded program now and compare it with the bytes on devnet."""
    if name not in DEVNET_PROGRAMS:
        raise ValueError("program must be one of " + ", ".join(DEVNET_PROGRAMS) + ".")
    now = time.monotonic()
    with _CACHE_LOCK:
        hit = _CACHE.get(name)
        if rpc is None and hit and now - hit[0] < DEVNET_CACHE_SECONDS:
            return dict(hit[1], cached=True)
    elf, out = _build(name)
    call = rpc or _rpc
    try:
        parsed = call("getAccountInfo", [out["address"], {"encoding": "jsonParsed"}])
        data_address = parsed["value"]["data"]["parsed"]["info"]["programData"]
        account = call("getAccountInfo", [data_address, {"encoding": "base64"}])
        raw = base64.b64decode(account["value"]["data"][0])
        slot = account["context"]["slot"]
    except Exception as exc:  # offline, rate limited, closed or malformed
        return out | {"status": "unavailable", "reason": f"Devnet read failed ({type(exc).__name__}).",
                      "note": "No comparison was made."}
    chain = raw[PROGRAMDATA_HEADER:]
    # The loader may leave zero padding after the program.
    match = chain[:len(elf)] == elf and not any(chain[len(elf):])
    out |= {"status": "match" if match else "different", "cluster": "devnet", "read_at_slot": slot,
            "upgradeable": len(raw) > 12 and raw[12] == 1, "note": MATCH_NOTE, "cached": False}
    if rpc is None:
        with _CACHE_LOCK:
            _CACHE[name] = (now, out)
    return out


def devnet_programs() -> dict:
    items = []
    for name in DEVNET_PROGRAMS:
        _, item = _build(name)
        item.pop("source")
        items.append(item)
    return {"cluster": "devnet", "count": len(items), "programs": items,
            "note": "Unaudited test programs. Call crust_devnet_compare to check the live bytes."}


# ------------------------------------------------------------------------- MCP

def _schema(properties=None, required=()):
    return {"type": "object", "properties": properties or {}, "required": list(required),
            "additionalProperties": False}


_SOURCE_PROP = {"type": "string", "minLength": 1, "maxLength": MAX_SOURCE, "description": "Crust source text."}


def _tool(name, description, properties=None, required=(), open_world=False):
    return {"name": name, "description": description, "inputSchema": _schema(properties, required),
            "annotations": {"readOnlyHint": True, "openWorldHint": open_world}}


_NOTE_ID = {"type": "string", "pattern": "^SVMN-[0-9]{4,}$"}
TOOLS = [
    _tool("crust_evidence", "List Crust's tested and proved results by who checked them: reproduced, reviewed, recorded (the author's run only) "
          "or prototype. Never present a recorded or prototype result as independently checked. Give record_id for the full record.",
          {"level": {"type": "string", "enum": ["reproduced", "reviewed", "recorded", "prototype"]},
           "track": {"type": "string", "minLength": 1, "maxLength": 64, "description": "A track name from the result, such as Crust-C."},
           "record_id": {"type": "string", "pattern": "^EV-[0-9]{4}$"}}),
    _tool("crust_research_list", "List curated research notes with scoped verification metadata."),
    _tool("crust_research_search", "Search research note titles or IDs.", {"query": {"type": "string", "minLength": 1, "maxLength": 128}}, ("query",)),
    _tool("crust_research_get", "Return a pinned research paper reference.", {"note_id": _NOTE_ID}, ("note_id",)),
    _tool("crust_research_evidence", "Return committed receipt metadata and artifact hashes; no proof replay.", {"note_id": _NOTE_ID}, ("note_id",)),
    _tool("crust_research_status", "Return recorded verification and independent review status.", {"note_id": _NOTE_ID}, ("note_id",)),
    _tool("crust_bounty_list", "List open slots from the public board, with explicit freshness; no activation. "
          "Optional filters (track, status, keyword, limit, cursor or offset) return a filtered public list; with no arguments the open-only catalog is unchanged.",
          {"track": {"type": "string", "minLength": 1, "maxLength": 40, "pattern": "^[A-Za-z0-9<>._-]{1,40}$",
                     "description": "Track family derived from the slot ID prefix, e.g. BOT, STK, crust-svm. See crust_bounty_tracks."},
           "status": {"type": "string", "enum": ["open", "active", "accepted", "paid", "all"],
                      "description": "Defaults to open, which keeps the existing open-only catalog rules."},
           "keyword": {"type": "string", "minLength": 1, "maxLength": 80, "description": "Case-insensitive match in slot ID, title or scope."},
           "limit": {"type": "integer", "minimum": 1, "maximum": 50},
           "cursor": {"type": "string", "pattern": "^[0-9]{1,6}$", "description": "next_cursor from a previous page."},
           "offset": {"type": "integer", "minimum": 0, "maximum": 100000}}, open_world=True),
    _tool("crust_bounty_status", "Return the public board status of a slot by ID, or the original SVM Notes snapshot if no ID is supplied; no payout.", {"slot_id": {"type": "string", "pattern": "^[A-Za-z0-9._-]{1,80}$"}}, open_world=True),
    _tool("crust_bounty_overview", "Return public board totals, accepted-plus-paid progress toward the 100 milestone, claim-form vs milestone vs payout distinctions, freshness, and board/claim URLs. No private claim data.", open_world=True),
    _tool("crust_bounty_detail", "Explain one public slot: published status and lifecycle stage, why it is or is not listed as available, scope, reward terms, deadline and canonical GitHub links. Non-binding; eligibility is never inferred from names.",
          {"slot_id": {"type": "string", "pattern": "^[A-Za-z0-9._-]{1,80}$"}}, ("slot_id",), open_world=True),
    _tool("crust_bounty_tracks", "Aggregate public slot counts by track family derived from slot ID prefixes, with status counts and unfunded-proposal labels. Read-only.", open_world=True),
    _tool("crust_svm_research_wave", "List the five conditional SVM Notes assignments and public evidence links. Snapshot only; no proof verdict or payment."),
    _tool("crust_bounties", "List open bounty slots from the public board or explicitly labeled fallback; confirm availability and activation.", open_world=True),
    _tool("crust_contributor_guide", "Return contributor onboarding, public links and optional human-controlled local wallet guidance. No account or wallet operations."),
    _tool("crust_install_guide", "Return the pinned installer source and documentation for a human-controlled local install. Does not run an installer."),

    _tool("crust_check", "Parse and type-check Crust source. Returns ok, or an error with its line and column. Runs no proof.",
          {"source": _SOURCE_PROP}, ("source",)),
    _tool("crust_compile", "Compile Crust source for one native Solana target. Returns the ELF as base64 with its size and SHA-256. "
          "Does not deploy. Call crust_targets first: each target accepts one program shape.",
          {"source": _SOURCE_PROP, "target": {"type": "string", "description": "A hosted target name from crust_targets."}},
          ("source", "target")),
    _tool("crust_targets", "List the native Solana targets and the program shape each one accepts."),
    _tool("crust_example", "Get the example source for one target.",
          {"target": {"type": "string"}}, ("target",)),
    _tool("crust_devnet_programs", "List the six Crust programs on Solana devnet with addresses and build hashes."),
    _tool("crust_devnet_compare", "Build one listed program now, read it from Solana devnet, and compare every byte.",
          {"program": {"type": "string", "enum": list(DEVNET_PROGRAMS)}}, ("program",), open_world=True),
    _tool("crust_benchmarks", "Read the recorded compute-unit and size comparisons, including the ones Crust loses."),
    _tool("crust_compiler_info", "Describe Crust compiler targets by kind (fixed lowering, source literal on a fixed ABI, bounded source-driven), hosted compile availability, and proof tiers (Z3 compiled-byte checks vs Lean exact-ELF). Not a general-purpose SVM compiler; includes Crustium research-prototype status."),
    _tool("crust_launch_discovery", "Read-only discovery for launch.crust.trade and the TEST ONLY fair-launch example. Devnet / TEST ONLY / no real funds; mainnet NO-GO. Live public listing when reachable, otherwise a labeled snapshot. No signing, broadcasting, wallet or deployment.", open_world=True),
    _tool("crust_compute_profile", "Compile a fixed hosted example and return its static instruction count, CU bounds and artifact hash. No code execution or live-network claim.", {"target": {"type": "string"}}, ("target",)),
]
from studio import farm_preview
from studio import imp_preview
TOOLS += farm_preview.tools()
TOOLS += imp_preview.tools()
from studio import discovery_preview
TOOL_NAMES = frozenset(t["name"] for t in TOOLS)
METERED = frozenset({"crust_check", "crust_compile", "crust_devnet_compare", "crust_compute_profile"})


def call_tool(name: str, args: dict) -> dict:
    spec = next(t for t in TOOLS if t["name"] == name)["inputSchema"]
    if set(args) - set(spec["properties"]) or set(spec["required"]) - set(args):
        raise ValueError("Unexpected or missing arguments for " + name + ".")
    if name == "crust_evidence":
        from studio import research_registry
        return research_registry.evidence(args)
    if name.startswith("crust_research_"):
        from studio import research_registry
        return research_registry.call(name, args)
    if name in ("crust_bounty_overview", "crust_bounty_detail", "crust_bounty_tracks"):
        from studio import contributor_preview
        if name == "crust_bounty_overview":
            return contributor_preview.overview()
        if name == "crust_bounty_tracks":
            return contributor_preview.tracks()
        return contributor_preview.detail(args["slot_id"])
    if name in ("crust_bounty_list", "crust_bounty_status"):
        from studio import contributor_preview
        return ((contributor_preview.list_slots(args) if args else contributor_preview.catalog()) if name == "crust_bounty_list" else
                contributor_preview.slot_status(args["slot_id"]) if "slot_id" in args else contributor_preview.research_wave())
    if name == "crust_svm_research_wave":
        from studio import contributor_preview
        return contributor_preview.research_wave()
    if name in ("crust_bounties", "crust_contributor_guide"):
        from studio import contributor_preview
        return contributor_preview.catalog() if name == "crust_bounties" else contributor_preview.onboarding()
    if name.startswith("crust_farm_"):
        return farm_preview.call(name, args)
    if name.startswith("crust_imp_"):
        return imp_preview.call(name, args)
    if name == "crust_compiler_info":
        return discovery_preview.compiler_info()
    if name == "crust_launch_discovery":
        return discovery_preview.launch_discovery()
    if name in ("crust_check", "crust_compile", "crust_compute_profile"):
        from studio import sandbox
        return sandbox.run("tool", name, args)
    if name == "crust_install_guide":
        return {"status": "source_install_guidance", "source_revision": "d9d37c0b0633161b8359c841c46b7cabd68092ab",
                "installer_source": "https://github.com/Solizardking/Crust/blob/d9d37c0b0633161b8359c841c46b7cabd68092ab/install.sh",
                "installer": "https://crust.trade/install.sh", "guide": "https://crust.trade/SKILL.md",
                "standalone_binary_release": "not_published", "execution": "human_review_required"}
    if name == "crust_targets":
        return list_targets()
    if name == "crust_example":
        return example(args["target"])
    if name == "crust_devnet_programs":
        return devnet_programs()
    if name == "crust_devnet_compare":
        return devnet_compare(args["program"])
    return benchmarks()


def site_programs() -> str:
    """Content of site/programs.json, the page's copy of the six programs."""
    keys = ("program", "address", "target", "source_path", "source", "build_bytes", "build_sha256")
    items = []
    for name in DEVNET_PROGRAMS:
        _, item = _build(name)
        items.append({k: item[k] for k in keys})
    return json.dumps({"schema": "crust/site-programs/v1", "programs": items}, indent=1) + "\n"


if __name__ == "__main__":  # python3 -m studio.toolchain > site/programs.json
    print(site_programs(), end="")
