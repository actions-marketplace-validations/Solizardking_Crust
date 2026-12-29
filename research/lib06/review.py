"""LIB-06. Run from a clean, reviewed checkout of the assigned snapshot."""
import csv
import hashlib
import json
import os
from pathlib import Path
import re
import runpy
import struct
import subprocess
import sys
import tempfile

PIN = "d68a9372b06a9067839ea989e3cd70a25b4f983f"
USAGE = Path("research/solana-usage")
SPL = Path("research/lib-02-solana-spl-types")
DEX = Path("research/lib03")
QUOTE = Path("research/lib04")
TOKEN = Path("examples/lib05-metadata")
SCALAR = Path("stdlib/solana_types.crust")


def require(ok, detail):
    if not ok:
        raise ValueError(detail)


def read(path):
    return json.loads(path.read_bytes())


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def run(*args, expected=0):
    result = subprocess.run([sys.executable, "-B", *args], capture_output=True,
                            text=True, timeout=120)
    if result.returncode != expected:
        raise RuntimeError(f"{args}: {result.stdout}\n{result.stderr}")
    return result


def unit_tests():
    counts = {}
    for folder in (USAGE, SPL, DEX, QUOTE):
        args = ["research.lib03.test_lib03"] if folder == DEX else ["discover", "-s", folder]
        log = run("-m", "unittest", *args).stderr
        count = re.search(r"Ran (\d+) tests", log)
        require(count and log.strip().endswith("OK"), log)
        counts[folder.name] = int(count[1])
    return counts


def inventory():
    run(USAGE / "build_inventory.py")
    fixture = USAGE / "fixture"
    expected = read(fixture / "expected_receipt.json")
    for name, sha in expected["inputs_sha256"].items():
        require(digest(fixture / name) == sha, name)
    table = fixture / "expected_inventory.csv"
    require(digest(table) == expected["inventory_sha256"], table)
    rows = list(csv.DictReader(table.read_text().splitlines()))
    totals = [int(row["solscan_total_transactions_7d"]) for row in rows]
    require(totals == sorted(totals, reverse=True) and len(rows) == 50, "fixture order")
    programs = USAGE / "programs.json"
    recorded = read(USAGE / "snapshot_receipt.json")
    require(digest(programs) == recorded["inputs_sha256"][programs.name], programs)
    return {"fixture_rows": len(rows), "real_ranking": "not run: private inputs absent"}


def provenance():
    programs = read(USAGE / "programs.json")["programs"]
    by_id = {row["program_id"]: row for row in programs}
    require(len(programs) == len(by_id), "duplicate identity")
    for row in programs:
        rev = row["revision"]
        if rev:
            require(re.fullmatch("[0-9a-f]{40}", rev) and rev in row["address_stated_in"], row["name"])
    entries = read(DEX / "catalog.json")["entries"]
    matched = []
    for entry in entries:
        name = entry["program_name"]
        require(re.fullmatch("[0-9a-f]{64}", entry["idl_sha256"]), name)
        require(re.fullmatch("[0-9a-f]{40}", entry["idl_source_commit"]), name)
        peer = by_id[entry["program_id"]]
        matched.append({"name": name, "identity": peer["name"], "id": entry["program_id"],
                        "inventory_revision": peer["revision"], "inventory_license": peer["license"],
                        "interface": entry["idl_source_repo"] + "@" + entry["idl_source_commit"],
                        "path": entry["idl_path"], "version": entry["idl_version"],
                        "recorded_idl_sha256": entry["idl_sha256"]})
    return {"identity_rows": len(programs), "interface_rows": len(entries),
            "distinct_ids_union": len(by_id), "joins": matched,
            "missing_revision": [x["name"] for x in programs if not x["revision"]],
            "missing_license": [x["name"] for x in programs if not x["license"]]}


def native_gap():
    for name, sha in read(SPL / "receipt.json")["files"].items():
        require(digest(Path(name)) == sha, name)
    verifier = SPL / "verify_native.py"
    result = run(verifier, expected=1)
    error = result.stderr.splitlines()[-1]
    require(error == "KeyError: 'no such function: is_display_decimals'", result.stderr)
    # Test the two exported predicates in a disposable verifier. Drop the
    # nonexistent legacy alias rather than counting one function twice.
    source = verifier.read_text().replace('"is_display_decimals"', '"is_valid_display_decimals"')
    source = source.replace('"is_spl_decimals_u8_field"', '"is_valid_mint_decimals_field"')
    lines = [line for line in source.splitlines() if '"is_valid_spl_decimals"' not in line]
    with tempfile.TemporaryDirectory() as tmp:
        test = Path(tmp) / verifier.name
        test.write_text("\n".join(lines) + "\n")
        (test.parent / "solana_spl_types.py").write_bytes((SPL / "solana_spl_types.py").read_bytes())
        retry = run(test, "--repo-root", Path.cwd()).stdout.splitlines()[-1]
    require(retry == "ALL 34 comparisons + 2 trap checks passed", retry)
    return {"published_verifier": "FAIL", "error": error,
            "completed_before_error": result.stdout.count("interp == generated == reference"),
            "temporary_verifier_only": retry}


def dex():
    output = run("-m", "research.lib03.replay").stdout
    require(output.encode() == (DEX / "receipt.json").read_bytes(), "DEX receipt")
    examples = json.loads(output)["examples"]
    for row in examples:
        encoded = struct.pack("<BHHBxx", *row["unpacked"])
        require(encoded.hex() == row["packed_le_hex"], row["label"])
        require(int.from_bytes(encoded, "little") == row["packed"], row["label"])
    return {"byte_identical_receipt": True, "fictional_records_repacked": len(examples)}


def quotes():
    for line in (QUOTE / "SHA256SUMS").read_text().splitlines():
        sha, name = line.split()
        require(digest(QUOTE / name) == sha, name)
    for name, sha in read(QUOTE / "receipt.json")["sha256"].items():
        require(digest(QUOTE / name) == sha, name)
    log = run(QUOTE / "verify_native.py", "--no-write").stdout
    require("ALL 733 comparisons per backend + 14 trap checks passed" in log, log)
    with tempfile.TemporaryDirectory() as tmp:
        target = Path(tmp) / "quote.py"
        run("crust", "compile", "--target", "python", "--out", target, QUOTE / "quote_display.crust")
        sha = digest(target)
    require(sha == read(QUOTE / "crust_receipt.json")["cli"]["generated_python_sha256"], sha)
    return {"native": log.splitlines()[-1], "generated_python_sha256": sha}


def metadata():
    actual = json.loads(run("-I", TOKEN / "replay.py").stdout)
    expected = read(TOKEN / "receipt.json")
    old = expected["sha256"].pop("compiler")
    new = actual["sha256"].pop("compiler")
    require(actual == expected and old != new, "unexpected LIB-05 receipt delta")
    return {"recorded_compiler": old, "snapshot_compiler": new,
            "other_fields_equal": True, "artifacts": actual["sha256"]}


def compatibility():
    sys.path[:0] = [str(Path.cwd()), str(SPL.resolve())]
    import solana_spl_types as spl
    from research.lib04.quote_display import AtomicAmount
    from compiler.interp import call, load_module

    token = runpy.run_path(str(TOKEN / "replay.py"))
    module = load_module((TOKEN / "metadata.crust").read_text())

    def invoke(name, *args):
        return call(module, name, *args)

    samples = (0, 1, 105, 1000, 1_500_000_000, 2**53 + 1, 2**64 - 1)
    different_strings = 0
    for scale in range(19):
        for amount in samples:
            fixed = token["units"](invoke, {"supply": amount, "decimals": scale})
            digits = str(amount).zfill(scale + 1)
            expected = digits[:-scale] + "." + digits[-scale:] if scale else digits
            require(fixed == expected, (amount, scale, fixed))
            short = spl.format_token_amount(amount, scale)
            require(short == AtomicAmount("demo", amount, scale).display(), (amount, scale))
            require(spl.parse_token_amount(fixed, scale) == amount, fixed)
            require(spl.parse_token_amount(short, scale) == amount, short)
            different_strings += short != fixed
    require(token["units"](invoke, {"supply": 105}) is None, "missing precision")
    return {"amounts": samples, "scale_range": [0, 18], "triples": len(samples) * 19,
            "different_format_same_units": different_strings, "missing_scale": "unknown"}


def main():
    head = subprocess.check_output(["git", "rev-parse", "HEAD"], text=True).strip()
    require(head == PIN, f"Run in pinned checkout {PIN}, got {head}")
    require(not subprocess.check_output(["git", "status", "--porcelain"]), "use a clean checkout")
    os.environ["PATH"] = str(Path(sys.executable).parent) + os.pathsep + os.environ["PATH"]
    os.environ["PYTHONDONTWRITEBYTECODE"] = "1"
    files = subprocess.check_output(["git", "ls-files", "--", USAGE, SPL, SCALAR, DEX, QUOTE, TOKEN], text=True)
    hashes = {name: digest(Path(name)) for name in files.splitlines()}
    report = {"snapshot": head, "inputs_sha256": hashes, "tests": unit_tests(),
              "LIB-01": inventory(), "LIB-02": native_gap(), "LIB-03": dex(),
              "LIB-04": quotes(), "LIB-05": metadata(), "catalog": provenance(),
              "shared_display": compatibility()}
    print(json.dumps(report, indent=2, sort_keys=True))


if __name__ == "__main__":
    main()
