"""Same-VM frozen-input comparison for Rootbit and Crust sBPF ELFs.

Replays identical instruction payloads against two trusted local ELFs,
including rejection and boundary cases. Each program is checked against
an independent oracle before compute units are compared. Gzip packaging
is out of scope here: this runner measures runtime behavior and CU.
"""
from __future__ import annotations

import hashlib
import json
import random
import statistics
import struct
from collections import Counter
from pathlib import Path

from native.finance_reference import reference as finance_reference

COMPARE_SCHEMA = "crust/rootbit-compare/v1"
SOLDERS_VERSION = "0.29.0"
MAX_U64 = (1 << 64) - 1
PID = bytes([42]) * 32
CELL = bytes([43]) * 32
VAULT_ORIGINAL = bytes(range(48))
FINANCE_ORIGINAL = b"\xff" * 48


def digest(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def dumps(obj: dict) -> str:
    return json.dumps(obj, indent=2, sort_keys=True, ensure_ascii=True) + "\n"


def vault_oracle(payload: bytes) -> tuple[bool, bytes]:
    words = struct.unpack("<10Q", payload)
    remaining = words[0]
    for operand in words[1:4]:
        if remaining < operand:
            return False, VAULT_ORIGINAL
        remaining -= operand
    return True, struct.pack("<Q", remaining) + VAULT_ORIGINAL[8:]


def finance_oracle(payload: bytes) -> tuple[bool, bytes]:
    words = list(struct.unpack("<10Q", payload))
    expected = finance_reference(words)
    if expected is None:
        return False, FINANCE_ORIGINAL
    return True, struct.pack("<6Q", *expected)


def vault_cases(seed: int, generated_per_class: int) -> list[bytes]:
    if not 0 <= seed <= MAX_U64 or not 1 <= generated_per_class <= 10_000:
        raise ValueError("use a u64 seed and 1..10,000 generated cases per outcome class")
    m = MAX_U64
    values = [
        (0, 0, 0, 0), (9, 2, 3, 1), (9, 2, 3, 4), (m, 0, 0, 0),
        (m, m, 0, 0), (m, 0, m, 0), (m, 0, 0, m),
        (0, 1, 0, 0), (5, 5, 1, 0), (5, 3, 2, 1),
        (m, m, 1, m), (m - 1, m, 0, 0), (m, m - 1, 1, 1),
    ]
    rng = random.Random(seed)
    for _ in range(generated_per_class):
        a = rng.getrandbits(64)
        b = rng.randrange(a + 1)
        c = rng.randrange(a - b + 1)
        d = rng.randrange(a - b - c + 1)
        reject = (a, b, c, a - b - c + 1) if a - b - c < m else (1, 1, 0, 1)
        values.extend(((a, b, c, d), reject))
    return [struct.pack("<10Q", *row, *(rng.getrandbits(64) for _ in range(6))) for row in values]


def add_liquidity_cases(seed: int, generated: int) -> list[bytes]:
    """Frozen Add Liquidity vectors, including explicit rejections."""
    fixed = [
        # accepts
        (5, 10, 20, 4, 8, 5, 0, 0, 0, 0),
        (5, 100, 50, 10, 5, 20, 1, 0, 0, 0),
        (5, 1, 1, 0, 1, 1, 0, 0, 0, 0),
        # rejections: zero liquidity, empty reserves, min_out, zero shares
        (5, 10, 20, 4, 8, 0, 0, 0, 0, 0),
        (5, 10, 20, 0, 0, 5, 0, 0, 0, 0),
        (5, 10, 20, 4, 8, 5, 10**9, 0, 0, 0),
        (5, 0, 0, 4, 8, 5, 0, 0, 0, 0),
        # unknown opcode nearby
        (0, 10, 20, 4, 8, 5, 0, 0, 0, 0),
        (15, 10, 20, 4, 8, 5, 0, 0, 0, 0),
    ]
    rng = random.Random(seed)
    rows = list(fixed)
    for _ in range(generated):
        rows.append((
            5,
            rng.randrange(0, 1 << 20),
            rng.randrange(0, 1 << 20),
            rng.randrange(0, 1 << 16),
            rng.randrange(0, 1 << 16),
            rng.randrange(0, 1 << 16),
            rng.randrange(0, 32),
            0, 0, 0,
        ))
    return [struct.pack("<10Q", *row) for row in rows]


def finance_cases(seed: int, per_op: int) -> list[bytes]:
    from native.finance_full_score import _realistic, _word

    rng = random.Random(seed)
    rows = []
    # Boundaries and unknown opcodes.
    for op in (0, 15, 16, MAX_U64):
        rows.append([op, *(_word(rng) for _ in range(9))])
    for op in range(1, 15):
        rows.append([op, *(_realistic(rng, op))])
        rows.append([op, *(_word(rng) for _ in range(9))])
        for _ in range(per_op):
            words = _realistic(rng, op) if rng.random() < 0.7 else [_word(rng) for _ in range(9)]
            rows.append([op, *words])
    return [struct.pack("<10Q", *row) for row in rows]


def run_elf(image: bytes, fixtures: list[bytes], oracle, origin: bytes, label: str) -> list[dict]:
    from solders import __version__
    from solders.account import Account
    from solders.instruction import AccountMeta, Instruction
    from solders.keypair import Keypair
    from solders.litesvm import LiteSVM
    from solders.pubkey import Pubkey
    from solders.transaction import Transaction
    from solders.transaction_metadata import TransactionMetadata

    if __version__ != SOLDERS_VERSION:
        raise RuntimeError(f"use Solders {SOLDERS_VERSION}, found {__version__}")
    pid = Pubkey.from_bytes(PID)
    cell = Pubkey.from_bytes(CELL)
    payer = Keypair.from_seed(bytes(range(32)))
    vm = LiteSVM()
    if not isinstance(vm.airdrop(payer.pubkey(), 1_000_000_000_000), TransactionMetadata):
        raise RuntimeError("offline test payer not funded")
    vm.add_program(pid, image)
    rows = []
    for i, payload in enumerate(fixtures):
        accepted, expected = oracle(payload)
        start = Account(10_000_000, origin, pid)
        vm.set_account(cell, start)
        vm.expire_blockhash()
        ix = Instruction(pid, payload, [AccountMeta(cell, False, True)])
        tx = Transaction.new_signed_with_payer([ix], payer.pubkey(), [payer], vm.latest_blockhash())
        result = vm.send_transaction(tx)
        ok = isinstance(result, TransactionMetadata)
        if ok != accepted:
            raise RuntimeError(f"{label} case {i}: expected accepted={accepted}, got {result}")
        if not ok and "Custom(1)" not in str(result.err()):
            raise RuntimeError(f"{label} case {i}: expected compact error 1, got {result.err()}")
        got = bytes(vm.get_account(cell).data)
        if got != expected:
            raise RuntimeError(f"{label} case {i}: account state differs from the oracle")
        meta = result if ok else result.meta()
        cu = meta.compute_units_consumed()
        rows.append({
            "case": i,
            "accepted": ok,
            "cu": cu,
            "payload_sha256": digest(payload),
        })
    return rows


def summarize(rows: list[dict]) -> dict:
    summary = {}
    for accepted, label in ((True, "accepted"), (False, "rejected")):
        costs = sorted(row["cu"] for row in rows if row["accepted"] == accepted)
        if not costs:
            summary[label] = {"cases": 0}
            continue
        summary[label] = {
            "cases": len(costs),
            "mean_cu": statistics.mean(costs),
            "max_cu": costs[-1],
            "p95_cu": costs[(95 * len(costs) + 99) // 100 - 1],
        }
    all_costs = sorted(row["cu"] for row in rows)
    summary["all"] = {
        "cases": len(all_costs),
        "mean_cu": statistics.mean(all_costs) if all_costs else None,
        "max_cu": all_costs[-1] if all_costs else None,
    }
    return summary


def paired_counts(before: list[dict], after: list[dict]) -> dict:
    if len(before) != len(after) or not before:
        raise ValueError("replays require the same nonempty fixture set")
    counts = {
        key: Counter({"before_lower": 0, "after_lower": 0, "tied": 0})
        for key in ("accepted", "rejected")
    }
    for left, right in zip(before, after, strict=True):
        if left["case"] != right["case"] or left["accepted"] != right["accepted"]:
            raise ValueError("case order or accept/reject differs")
        bucket = counts["accepted" if left["accepted"] else "rejected"]
        if left["cu"] < right["cu"]:
            bucket["before_lower"] += 1
        elif left["cu"] > right["cu"]:
            bucket["after_lower"] += 1
        else:
            bucket["tied"] += 1
    return {key: dict(value) for key, value in counts.items()}


def compare_elfs(
    before: bytes,
    after: bytes,
    *,
    profile: str,
    seed: int = 4242,
    generated: int = 32,
) -> dict:
    if profile == "vault-coverage":
        fixtures = vault_cases(seed, generated)
        oracle, origin = vault_oracle, VAULT_ORIGINAL
    elif profile == "add-liquidity":
        fixtures = add_liquidity_cases(seed, generated)
        oracle, origin = finance_oracle, FINANCE_ORIGINAL
    elif profile == "finance-full":
        fixtures = finance_cases(seed, generated)
        oracle, origin = finance_oracle, FINANCE_ORIGINAL
    else:
        raise ValueError(
            "profile must be vault-coverage, add-liquidity, or finance-full"
        )
    before_rows = run_elf(before, fixtures, oracle, origin, "before")
    after_rows = run_elf(after, fixtures, oracle, origin, "after")
    return {
        "schema": COMPARE_SCHEMA,
        "profile": profile,
        "runtime": f"local LiteSVM via Solders {SOLDERS_VERSION}",
        "seed": seed,
        "case_count": len(fixtures),
        "instruction_payloads_sha256": digest(b"".join(fixtures)),
        "includes_rejections": any(not finance_oracle(p)[0] if profile != "vault-coverage"
                                   else not vault_oracle(p)[0] for p in fixtures),
        "before": {
            "elf_bytes": len(before),
            "sha256": digest(before),
            "summary": summarize(before_rows),
        },
        "after": {
            "elf_bytes": len(after),
            "sha256": digest(after),
            "summary": summarize(after_rows),
        },
        "paired_counts": paired_counts(before_rows, after_rows),
        "output_mismatches": 0,
        "state_equivalence_checked": True,
        "formal_equivalence_proved": False,
        "download_compression_applied": False,
        "notes": [
            "Both ELFs ran on the same frozen payloads in isolated LiteSVM instances.",
            "Each side was checked against the independent oracle, including rejections.",
            "CU deltas are runtime measurements. ELF byte deltas are download/deploy size.",
            "This is not a formal proof and not a gzip packaging receipt.",
        ],
    }
