#!/usr/bin/env python3
"""Offline builder for the LIB-01 Solana usage inventory. Makes no network calls.

Replay the committed synthetic fixture (every value in it is invented):

    python3 -B research/solana-usage/build_inventory.py

Build the real ranking from your own snapshot, which Git ignores:

    python3 -B research/solana-usage/build_inventory.py --snapshot research/solana-usage/local
"""
import argparse
import csv
import hashlib
import io
import json
import re
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
FIXTURE = HERE / "fixture"
REGISTRY = HERE / "programs.json"
SNAPSHOT_RECEIPT = HERE / "snapshot_receipt.json"
LEADERBOARD, CROSSCHECK, ADDRESSES = "leaderboard.txt", "crosscheck.json", "addresses.csv"
WINDOW_DAYS = 7
TOP_N = 50
ADDRESS = re.compile(r"[1-9A-HJ-NP-Za-km-z]{32,44}")
COUNT = re.compile(r"\d{1,3}(?:,\d{3})*")
BASES = {"confirmed_program", "short_address", "solscan_copy",
         "solscan_name_check", "third_party_label", "pending"}
# The only receipt fields that may be committed for a real snapshot: digests,
# row tallies and names from programs.json. No figures from either source.
PUBLIC_FIELDS = ("schema", "slot", "issue", "status", "ranking_metric", "crosscheck_metric",
                 "inputs_sha256", "inventory_sha256", "leaderboard_rows_parsed",
                 "address_basis", "identities_confirmed", "identities_unconfirmed",
                 "confirmed_programs_missing_from_ranking")


def sha256(data):
    return hashlib.sha256(data).hexdigest()


def as_json(value):
    return json.dumps(value, indent=2, sort_keys=True) + "\n"


def load_leaderboard(text):
    """Parse leaderboard text as copied from the page, and validate it."""
    lines = [line.strip() for line in text.splitlines() if line.strip()]
    rows, i = [], 0
    while i < len(lines):
        if lines[i] != str(len(rows) + 1):
            i += 1
            continue
        start = i + 2 if lines[i + 1] == "image" else i + 1
        label, total, success, rate = lines[start:start + 4]
        if not (COUNT.fullmatch(total) and COUNT.fullmatch(success)):
            raise ValueError(f"rank {len(rows) + 1}: counts are not readable")
        end = start + 4
        while not lines[end].startswith("$"):  # active users and their change
            end += 1
        row = {"rank": len(rows) + 1, "label": label,
               "transactions": int(total.replace(",", "")),
               "successful_transactions": int(success.replace(",", "")),
               "interaction_volume_usd": lines[end][1:].replace(",", "")}
        shown = float(rate.rstrip("%"))
        if abs(100 * row["successful_transactions"] / row["transactions"] - shown) > 0.011:
            raise ValueError(f"rank {row['rank']}: success rate does not match the counts")
        if rows and row["transactions"] > rows[-1]["transactions"]:
            raise ValueError(f"rank {row['rank']}: not sorted by total transactions")
        rows.append(row)
        i = end + 1
    if len(rows) < TOP_N:
        raise ValueError(f"need at least {TOP_N} programs, got {len(rows)}")
    if len({row["label"] for row in rows}) != len(rows):
        raise ValueError("duplicate program label")
    return rows


def load_registry(text):
    """Validate confirmed program identities and return them by address."""
    programs = {}
    for entry in json.loads(text)["programs"]:
        program = entry["program_id"]
        if not ADDRESS.fullmatch(program) or program in programs:
            raise ValueError(f"bad or duplicate registry address {program!r}")
        for key in ("name", "project", "docs", "address_stated_in"):
            if not entry[key]:
                raise ValueError(f"{program}: missing {key}")
        if bool(entry["repository"]) != bool(re.fullmatch(r"[0-9a-f]{40}", entry["revision"] or "")):
            raise ValueError(f"{program}: a repository needs a full pinned revision")
        if entry["license"] and not entry["repository"]:
            raise ValueError(f"{program}: license recorded without a repository")
        programs[program] = entry
    return programs


def load_addresses(text, registry):
    """Map each leaderboard label to a full address, or to None when pending."""
    out = {}
    for row in csv.DictReader(io.StringIO(text)):
        label, program, basis = row["label"], row["program_id"], row["basis"]
        if basis not in BASES or label in out:
            raise ValueError(f"{label}: unknown basis or duplicate label")
        if basis == "pending":
            if program:
                raise ValueError(f"{label}: pending entries have no address")
        elif not ADDRESS.fullmatch(program) or not row["source"]:
            raise ValueError(f"{label}: needs a full address and a source")
        if basis == "short_address" and label != program[:6] + program[-6:]:
            raise ValueError(f"{label}: address does not match the short form")
        if basis == "confirmed_program" and program not in registry:
            raise ValueError(f"{label}: not in the program registry")
        out[label] = {"program_id": program or None, "basis": basis}
    full = [entry["program_id"] for entry in out.values() if entry["program_id"]]
    if len(set(full)) != len(full):
        raise ValueError("one address is mapped to two labels")
    return out


def sampling_step(values, tolerance=1.0):
    """Largest step for which every value is a whole multiple, or None.

    A step well above 1 means the published figures are scaled-up samples.
    """
    smallest = min(values)
    for k in range(10, 1001):
        step = smallest / k
        for value in sorted(values):  # refine the step as multiples grow
            n = round(value / step)
            if abs(value - n * step) > max(tolerance, n * tolerance / k):
                break
            step = value / n
        else:
            if all(abs(v - round(v / step) * step) <= tolerance for v in values):
                return step
    return None


def window_plausibility(doc, ranked):
    """Compare estimated 24h invocations with the leaderboard's daily average.

    The two sources use different metrics, days and methods, so this only tests
    whether a 7-day window is plausible. It never affects the ranking.
    """
    calls = {p["address"]: p["invocations"] for p in doc["programs"]}
    ratios = sorted(calls[a] * WINDOW_DAYS / tx for a, tx in ranked.items() if a in calls)
    step = sampling_step(list(calls.values()))
    return {
        "programs_in_both": len(ratios),
        "sampling_step": round(step, 2) if step else None,
        "estimated_24h_invocations_per_average_daily_transaction": {
            "min": round(ratios[0], 2), "median": round(ratios[len(ratios) // 2], 2),
            "max": round(ratios[-1], 2)} if ratios else None,
    }


def inventory_csv(rows, addresses, registry, crosscheck):
    other = {p["address"]: p["rank"] for p in crosscheck["programs"]}
    out = io.StringIO()
    writer = csv.writer(out, lineterminator="\n")
    writer.writerow(["rank", "program_id", "address_basis", "solscan_label",
                     "solscan_total_transactions_7d", "solscan_successful_transactions_7d",
                     "solscan_interaction_volume_usd_7d",
                     "programwatch_estimated_24h_invocation_rank", "identity", "name", "docs",
                     "repository", "revision", "license", "verified_build"])
    for row in rows:
        entry = addresses[row["label"]]
        program = entry["program_id"]
        known = registry.get(program)
        identity = ["confirmed", known["name"], known["docs"],
                    known["repository"] or "not public", known["revision"] or "",
                    known["license"] or "none stated",
                    str(known["verified_build"]).lower()] if known else ["unconfirmed", *[""] * 6]
        writer.writerow([row["rank"], program or "", entry["basis"], row["label"],
                         row["transactions"], row["successful_transactions"],
                         row["interaction_volume_usd"], other.get(program, ""), *identity])
    return out.getvalue()


def build(folder, registry_path):
    """Return (inventory text, receipt dict) for one folder of inputs."""
    raw = {name: (folder / name).read_bytes() for name in (LEADERBOARD, CROSSCHECK, ADDRESSES)}
    raw[registry_path.name] = registry_path.read_bytes()
    everything = load_leaderboard(raw[LEADERBOARD].decode("utf-8"))
    rows = everything[:TOP_N]
    registry = load_registry(raw[registry_path.name].decode("utf-8"))
    addresses = load_addresses(raw[ADDRESSES].decode("utf-8"), registry)
    if set(addresses) != {row["label"] for row in rows}:
        raise ValueError(f"{ADDRESSES} must list exactly the ranked labels")
    crosscheck = json.loads(raw[CROSSCHECK])
    table = inventory_csv(rows, addresses, registry, crosscheck)
    ranked = {addresses[row["label"]]["program_id"]: row["transactions"] for row in rows}
    ranked.pop(None, None)
    bases = [entry["basis"] for entry in addresses.values()]
    confirmed = sum(program in registry for program in ranked)
    return table, {
        "schema": "solana-usage/inventory-receipt/v3",
        "slot": "LIB-01", "issue": 1004,
        "status": "addresses_pending" if "pending" in bases else "ranked",
        "ranking_metric": "Solscan Total Transactions, 7D leaderboard, failed transactions included",
        "crosscheck_metric": "ProgramWatch estimated invocations over 24 hours, CPIs included",
        "inputs_sha256": {name: sha256(data) for name, data in raw.items()},
        "inventory_sha256": sha256(table.encode()),
        "leaderboard_rows_parsed": len(everything),
        "address_basis": {basis: bases.count(basis) for basis in sorted(BASES)},
        "identities_confirmed": confirmed,
        "identities_unconfirmed": TOP_N - confirmed,
        "confirmed_programs_missing_from_ranking": sorted(
            registry[p["address"]]["name"] for p in crosscheck["programs"][:10]
            if p["address"] in registry and p["address"] not in ranked),
        "window_plausibility": window_plausibility(crosscheck, ranked),
    }


def public_receipt(receipt):
    """Keep only the fields that carry no third-party figures."""
    return {name: receipt[name] for name in PUBLIC_FIELDS}


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--snapshot", type=Path, metavar="DIR",
                        help="build from your own snapshot and write the results into DIR")
    parser.add_argument("--write", action="store_true",
                        help="update the committed fixture outputs, or the snapshot receipt")
    args = parser.parse_args(argv)
    if args.snapshot:
        table, receipt = build(args.snapshot, REGISTRY)
        (args.snapshot / "inventory.csv").write_text(table, encoding="utf-8", newline="\n")
        (args.snapshot / "receipt.json").write_text(as_json(receipt), encoding="utf-8", newline="\n")
        expected = {SNAPSHOT_RECEIPT: as_json(public_receipt(receipt))}
    else:
        table, receipt = build(FIXTURE, FIXTURE / "programs.json")
        expected = {FIXTURE / "expected_inventory.csv": table,
                    FIXTURE / "expected_receipt.json": as_json(receipt)}
    different = []
    for path, text in expected.items():
        if args.write:
            path.write_text(text, encoding="utf-8", newline="\n")
        elif not path.exists() or path.read_bytes() != text.encode():
            different.append(path.name)
    if different:
        print("DIFFERS: " + ", ".join(different), file=sys.stderr)
        return 1
    print(f"OK: {receipt['status']}, {'snapshot' if args.snapshot else 'synthetic fixture'}, "
          f"inventory sha256 {receipt['inventory_sha256']}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
