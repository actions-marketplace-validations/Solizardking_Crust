# SPDX-License-Identifier: Apache-2.0
"""DGP-01 (#869) | Reproduce the fictional LP lane of Crust PR #808.

Start in the root of the branch containing this script. Run these commands
in a fresh shell with unused sibling directories. The replay runs in a
separate #808 worktree so the script never edits the original snapshot.

    set -eu
    runner="$PWD/benchmarks/dgp01_lp_replay.py"
    pin=aafafdc7a7a5a01b29b4c164b0478b1b996f6158
    git fetch https://github.com/Solizardking/Crust.git refs/pull/808/head
    git worktree add --detach ../crust-808 "$pin"
    cd ../crust-808
    test "$(git rev-parse HEAD)" = "$pin"
    python3.12 -m venv ../dgp-env
    . ../dgp-env/bin/activate
    python -m pip install solders==0.29.0 z3-solver==5.5.0.0

Offline from here. Run both native builds and the local replay

    src=research/liquidity-pools/program/fictional_lp_pool.crust
    python crust program "$src" --jobs 4 --out-dir ../standard
    python crust program "$src" --jobs 4 --optimize --out-dir ../optimized
    python "$runner" ../standard ../optimized > ../dgp01.json

Debian 13 x86_64, AMD EPYC 9V74, CPython 3.12.16, Crust CLI 0.1.0.
LiteSVM with the snapshot's mainnet features and signature checks off.
NullSigner inserts zero placeholders for synthetic accounts. No RPC.

Build                    primary CU     18-call CU    8 refusals CU   bytes
Native default               235.00          2941             1045     9792
Native --optimize            235.00          2934             1045     9736
#808 manual rewrite          218.43          2758             1005     6856
Prior FlyingSpud manual      133.86          1948              796     4896

The only compiler option changed was --optimize. It saved 56 bytes and
7 CU on create_pool alone. Primary CU averages the seven successful
initial deposit, deposit and redeem calls. Both native builds passed 74
scoped rules and the Crust byte checker. No exact-ELF Lean check, audit
or proof of either manual rewrite. The #808 rewrite matches the published
rows but differs from native on two wrong-holder error codes. Its timing
is descriptive only. No ranking or deployment is claimed. The 18 cases
cover setup, deposits and redemptions. No swaps are scored. Account
comparisons include the watched accounts and instruction accounts,
excluding the separate synthetic fee payer.

The default run checks the native rows against summary.json and the
manual #808 rows against harness/raw-results.json. Build the proofs
afresh as above. Comparing receipt contents does not rerun the prover.

The last row is a separate historical experiment. Optionally add the exact
FlyingSpud.so as a third argument to replay that row locally if available.
This PR supplies no manual rewrite or executable. The default run is
self-contained given the pinned checkout and dependencies.
AI assistance: ChatGPT Codex for code, testing and documentation.
"""
import argparse
import hashlib
import json
import sys
from pathlib import Path
from unittest.mock import patch

import solders
from solders.null_signer import NullSigner

PIN = "aafafdc7a7a5a01b29b4c164b0478b1b996f6158"
GP = Path("benchmarks/defi-grand-prix-local/defi-grand-prix")
HARNESS = GP / "harness"
SRC = Path("research/liquidity-pools/program/fictional_lp_pool.crust")
SAVED = GP / "proofs/lp/fictional_lp_pool.proof.json"
IDL = GP / "build/lp/fictional_lp_pool.idl.json"
SUMMARY = GP / "summary.json"
PINS = {
    SRC: "e9af93f9f2cb3bbab27361501820e98e6e650b6ef9aa41c3fa21f7ec0f1d21bb",
    HARNESS / "common.py": "ae1b594dd000abbd4a03718cb6ff5cdd8d532b270be62492bff96c55e2c12052",
    HARNESS / "run_grand_prix.py": "cc789e6f0cf25b534a42139e454779ef7fe17914c797d0027d408482446f576a",
    HARNESS / "raw-results.json": "013cc0ffbbccbca1bde706b346d238f90e74754b19566a27906b5e954d9010e4",
    IDL: "f54f4aeace17f78e8979148b38b52e94a38436a518b0f2c37b0840d73c1843f9",
    SAVED: "bca82465c0b83db069aeb322dba99ad6156ea6b1d5c30cb378c87a8ff6d1a1f3",
    SUMMARY: "43f72d3fcd57f832926861757c701430ee7e5c47e51ea7a72f19878c3a4fc4be",
}
ELFS = {
    "standard": "e6d50c7027658ea730159410cc2c76f6ce8b468945f5dd56363a5f69d7b6ba73",
    "optimized": "8422e73b27528b4bf0b90b19ca938473b5b2b51e6f20dc2dd39517093dd5efa9",
    "pr808": "1aed35508bc735662e43bee3b33c715d8098b06250da6bffeaa9bd108b4b16c5",
    "previous": "d17a9b80db8603d31ae6b462e0062db29d0fafe66f9d2458d9de3733e58b345d",
}


def require(condition, message):
    if not condition:
        raise ValueError(message)


def sha(data):
    return hashlib.sha256(data).hexdigest()


def native(directory, name, reference):
    elf = directory / "fictional_lp_pool.so"
    receipt = json.loads(elf.with_suffix(".proof.json").read_text())
    require(sha(elf.with_suffix(".idl.json").read_bytes()) == PINS[IDL], "Unexpected native IDL")
    require(receipt["source_sha256"] == PINS[SRC] and receipt["elf_sha256"] == ELFS[name],
            "Receipt does not identify expected source and ELF")
    require(receipt["elf_bytes"] == elf.stat().st_size, "Receipt size differs from ELF")
    require(receipt.get("optimize", False) is (name == "optimized"), "Wrong build mode")
    require(receipt["toolchain"] == reference["toolchain"], "Unexpected native toolchain")
    require(receipt["bytes"]["status"] == receipt["status"] == "proved"
            and len(receipt["rules"]) == 74 and all(r["status"] == "proved" for r in receipt["rules"]),
            "Incomplete native proof receipt")

    # These four fields differ between the two fresh builds. Check the ELF
    # digest in replay() and the declared size and mode above. Only time is
    # immaterial. Compare every rule, path count and limit with the GP run.
    def common_fields(report):
        return {k: v for k, v in report.items()
                if k not in ("seconds", "elf_sha256", "elf_bytes", "optimize")}

    require(common_fields(receipt) == common_fields(reference), "Proof differs from #808")
    return elf


def replay(h, common, path, name):
    require(sha(path.read_bytes()) == ELFS[name], f"Wrong ELF for {name}")
    send = h.send
    traces = []

    def observe(vm, pid, metas, payload, watch):
        keys = list(dict.fromkeys(list(watch) + [m[0] for m in metas]))

        def snapshot():
            state = []
            for key in keys:
                a = vm.get_account(key)
                state.append([str(key), bytes(a.data).hex(), a.lamports,
                              str(a.owner), a.executable, a.rent_epoch])
            return sha(json.dumps(state).encode())

        before = snapshot()
        placeholders = {k: NullSigner(k) for k in keys + [h.PAYER.pubkey()]}
        with patch.object(common, "KEYS", placeholders):
            result = send(vm, pid, metas, payload, watch)
        after = snapshot()
        require(result["ok"] or before == after, "Refusal changed an observed account")
        traces.append([str(pid), [(str(k), s, w) for k, s, w in metas],
                       payload.hex(), before, after, result["ok"]])
        return result

    with patch.object(h, "RESULTS", {}), patch.object(h, "send", observe), \
            patch.object(h, "elf_path", lambda *_: str(path)):
        h.run_lp("crust")
        rows = h.RESULTS["lp"]["crust"]
    require(len(rows) == len(traces) == 18 and all(r["pass"] for r in rows), "Fixture failure")
    primary = [r["cu"] for r in rows if r["ok"] and
               r["case"].startswith(("initial_deposit", "deposit", "redeem"))]
    refused = [r["cu"] for r in rows if not r["ok"]]
    require(len(primary) == 7 and len(refused) == 8, "Unexpected workload")
    return dict(sha256=ELFS[name], size=path.stat().st_size, primary=primary,
                mean=round(sum(primary) / 7, 2), total=sum(r["cu"] for r in rows),
                refused=sum(refused), rows=rows, traces=traces)


def main():
    parser = argparse.ArgumentParser(description="DGP-01 offline LP replay")
    for arg in ("standard", "optimized"):
        parser.add_argument(arg, type=Path)
    parser.add_argument("previous", type=Path, nargs="?")
    args = parser.parse_args()
    require(solders.__version__ == "0.29.0", "Use solders 0.29.0")
    for path, digest in PINS.items():
        require(sha(path.read_bytes()) == digest, f"Snapshot mismatch at {path}")
    sys.path[:0] = [str(HARNESS.resolve()), str(Path.cwd())]
    from compiler.version import toolchain
    import common
    import run_grand_prix as h

    reference = json.loads(SAVED.read_bytes())
    require(toolchain() == reference["toolchain"], "Compiler tree or Z3 differs from #808")
    inputs = {n: native(getattr(args, n), n, reference) for n in ("standard", "optimized")}
    inputs["pr808"] = GP / "beat-rootbit/lp.so"
    if args.previous:
        inputs["previous"] = args.previous
    runs = {n: replay(h, common, p, n) for n, p in inputs.items()}
    published = json.loads((HARNESS / "raw-results.json").read_text())["results"]["lp"]["crust"]
    require(runs["pr808"]["rows"] == published, "Could not reproduce published rows")
    base = runs["standard"]
    native_rows = json.loads(SUMMARY.read_bytes())["lp"]["crust"]["per_case"]
    for actual, expected in zip(base["rows"], native_rows, strict=True):
        require(all(actual[k] == v for k, v in expected.items()),
                f"Native result differs from #808 summary for {actual['case']}")
    for name, run in runs.items():
        require(run["traces"] == base["traces"], f"Input, state or outcome mismatch for {name}")
        diff = [[a["case"], a["code"], b["code"]] for a, b in zip(base["rows"], run["rows"])
                if a["code"] != b["code"]]
        expected = [["deposit by wrong holder (bob on alice position)", 6010, 6002],
                    ["redeem by wrong holder (alice on bob position)", 6021, 6002]]
        require(diff == (expected if name == "pr808" else []), f"Unexpected errors for {name}")
        run["error_differences_from_native"] = diff
    print(json.dumps(dict(snapshot=PIN, solders=solders.__version__, runs=runs), indent=2))


if __name__ == "__main__":
    main()
