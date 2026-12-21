"""Unchanged Anchor-client replay for the source-driven draft AMM.

The independent 0tx Draft Compare check (LiteSVM 0.13.1) derives instruction
tags from the original Anchor names, never from a candidate IDL, then
submits the same client encoding to a replacement image. This module is
the in-repo reconstruction of that client contract:

* discriminators are recomputed from ``global:init``,
  ``global:swap_x_for_y``, ``global:swap_y_for_x`` and ``account:Pool``;
* instruction data is 8-byte tag plus two little-endian u64 arguments;
* the pool is 24 bytes: account discriminator plus two reserves;
* the seven boundary cases and the 100-swap xorshift sequence match the
  published replay spec.

It runs in solders LiteSVM 0.29.0 against the Crust-emitted ELF. It is
not a rerun of 0sumTX's Rust Draft Compare harness, and it does not load
the original Anchor ``.so``. No network, no keys, no deploy.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import struct
from pathlib import Path

from compiler.anchor_idl import (
    account_discriminator,
    discriminator_u64,
    instruction_discriminator,
    load_idl,
)
from compiler.sbpf_draft_amm import compile_draft_amm
from native.anchor_client import encode_instruction
import native.draft_amm_reference as ref

ROOT = Path(__file__).resolve().parent
REPO = ROOT.parent
IDL_PATH = REPO / "fixtures/anchor/draft_amm.idl.json"
SPEC_PROGRAM_ID = "FCuEXpfr8X3b4RukatCvYejbzgVGbKxFzwvV3rkRfAXy"
MASK64 = (1 << 64) - 1
CONTROL_AMOUNT = 10 ** 3  # published exact-minimum case: offer this many units
FEE_DENOM = 10 ** 3       # 0.3% fee denominator from the replay spec

# Published independent-harness identity. Recorded so a later rerun of that
# harness can be compared; this module does not execute it.
INDEPENDENT_HARNESS = {
    "name": "0sumTX Draft Compare",
    "source": "https://github.com/0sumTX/rattle-draft-proof/blob/9351ff6fd4e89f109e9df6efd676ede376471938/migration/src/main.rs",
    "litesvm": "0.13.1",
    "client_rule": "derive tags from original Anchor names; never read the candidate IDL",
    "rerun_in_this_module": False,
}


def client_discriminators():
    """Tags an unchanged Anchor client sends. Computed, not copied from the ELF."""
    return {
        "init": int.from_bytes(instruction_discriminator("init"), "little"),
        "swap_x_for_y": int.from_bytes(instruction_discriminator("swap_x_for_y"), "little"),
        "swap_y_for_x": int.from_bytes(instruction_discriminator("swap_y_for_x"), "little"),
        "pool_header": int.from_bytes(account_discriminator("Pool"), "little"),
    }


def _custom_code(failed):
    import re
    try:
        err = failed.err()
    except TypeError:
        err = failed.err
    match = re.search(r"Custom\((\d+)\)", str(err))
    return int(match.group(1)) if match else None


def _units(meta):
    units = meta.compute_units_consumed
    return units() if callable(units) else units


def _xorshift64(seed):
    state = seed & MASK64
    while True:
        state ^= (state << 13) & MASK64
        state ^= state >> 7
        state ^= (state << 17) & MASK64
        state &= MASK64
        yield state


def run_anchor_client_replay(out_receipt=None):
    from solders.account import Account
    from solders.instruction import AccountMeta, Instruction
    from solders.keypair import Keypair
    from solders.litesvm import LiteSVM
    from solders.pubkey import Pubkey
    from solders.transaction import Transaction
    from solders.transaction_metadata import TransactionMetadata
    from solders import __version__

    abi = load_idl(IDL_PATH).to_manifest()
    tags = client_discriminators()
    # Cross-check the in-tree oracle constants against the name-derived tags.
    oracle = {
        "init": ref.INIT,
        "swap_x_for_y": ref.SWAP_X_FOR_Y,
        "swap_y_for_x": ref.SWAP_Y_FOR_X,
        "pool_header": ref.POOL_HEADER,
    }
    if tags != oracle:
        raise RuntimeError(f"client tags {tags} disagree with draft_amm_reference {oracle}")

    image = compile_draft_amm((REPO / "native/examples/draft_amm.crust").read_text(encoding="utf-8"))
    sha = hashlib.sha256(image).hexdigest()

    vm = LiteSVM()
    payer = Keypair.from_seed(bytes(range(32)))
    vm.airdrop(payer.pubkey(), 10**12)
    pid = Pubkey.from_string(SPEC_PROGRAM_ID)
    pool = Pubkey.from_bytes(bytes([7]) * 32)
    vm.add_program(pid, image)

    def pack_state(kind, x, y):
        return struct.pack("<3Q", kind, x, y)

    def set_pool(data: bytes):
        vm.set_account(pool, Account(10_000_000, data, pid))

    def send(name, args):
        vm.expire_blockhash()
        data = encode_instruction(abi, name, args)
        ix = Instruction(pid, data, [AccountMeta(pool, False, True)])
        result = vm.send_transaction(
            Transaction.new_signed_with_payer([ix], payer.pubkey(), [payer], vm.latest_blockhash()))
        raw = bytes(vm.get_account(pool).data)
        state = struct.unpack("<3Q", raw)
        if isinstance(result, TransactionMetadata):
            return True, None, state, _units(result), data
        meta = result.meta() if callable(result.meta) else result.meta
        return False, _custom_code(result), state, _units(meta), data

    failures = []
    controls = []

    def expect(label, start, name, args, want_ok, want_code, want_state, reset):
        if reset:
            set_pool(start)
        ok, code, state, cu, data = send(name, args)
        tag = int.from_bytes(data[:8], "little")
        passed = (ok == want_ok) and (code == want_code) and (state == want_state)
        # Discriminator on the wire must be the name-derived tag.
        rust = {"init": "init", "swap_x_for_y": "swap_x_for_y", "swap_y_for_x": "swap_y_for_x"}[name]
        if tag != tags[rust]:
            passed = False
        controls.append({
            "label": label, "ok": ok, "custom": code, "state": list(state),
            "cu": cu, "tag": tag, "pass": passed,
        })
        if not passed:
            failures.append(
                f"control {label}: got ok={ok} code={code} state={state} want "
                f"ok={want_ok} code={want_code} state={want_state}")

    header = tags["pool_header"]
    live = pack_state(header, 500_000, 500_000)
    empty = pack_state(0, 0, 0)
    live_state = (header, 500_000, 500_000)
    after_exact = (header, 501_000, 499_005)

    set_pool(live)
    expect("exact minimum 995", live, "swap_x_for_y",
           {"amount_in": CONTROL_AMOUNT, "min_out": 995}, True, None, after_exact, False)
    expect("minimum above quote 996", live, "swap_x_for_y",
           {"amount_in": CONTROL_AMOUNT, "min_out": 996}, False, 6000, live_state, True)
    expect("minimum below quote 994", live, "swap_x_for_y",
           {"amount_in": CONTROL_AMOUNT, "min_out": 994}, True, None, after_exact, True)
    expect("zero input", live, "swap_x_for_y",
           {"amount_in": 0, "min_out": 0}, False, 6001, live_state, True)
    expect("rounds to zero", live, "swap_y_for_x",
           {"amount_in": 1, "min_out": 0}, False, 6002, live_state, True)
    expect("repeat init", live, "init",
           {"reserve_x": 500_000, "reserve_y": 500_000}, False, 2013, live_state, True)
    expect("fresh init", empty, "init",
           {"reserve_x": 500_000, "reserve_y": 500_000}, True, None, live_state, True)

    # Wrong tag: an unchanged client never sends this, and the program must refuse.
    set_pool(live)
    vm.expire_blockhash()
    bogus = struct.pack("<3Q", 1, CONTROL_AMOUNT, 0)
    ix = Instruction(pid, bogus, [AccountMeta(pool, False, True)])
    result = vm.send_transaction(
        Transaction.new_signed_with_payer([ix], payer.pubkey(), [payer], vm.latest_blockhash()))
    bogus_ok = isinstance(result, TransactionMetadata)
    bogus_state = struct.unpack("<3Q", bytes(vm.get_account(pool).data))
    bogus_pass = (not bogus_ok) and bogus_state == live_state
    if not bogus_pass:
        failures.append(f"unknown discriminator was not refused: ok={bogus_ok} state={bogus_state}")

    # Fresh pool, initialized through the same client encoding an Anchor user sends.
    set_pool(empty)
    ok, code, state, _cu, _data = send("init", {"reserve_x": 500_000, "reserve_y": 500_000})
    if not ok or state != live_state:
        failures.append(f"swap-sequence init failed: ok={ok} code={code} state={state}")
    reserves = [500_000, 500_000]
    gen = _xorshift64(42)
    swaps = []
    swap_cu = []
    for n in range(100):
        seed = next(gen)
        i = n % 2
        name = "swap_x_for_y" if i == 0 else "swap_y_for_x"
        amount = 1 + seed % (reserves[i] // 10)
        net = amount - amount * 3 // FEE_DENOM
        out = (net * reserves[1 - i]) // (reserves[i] + net)
        reserves[i] += amount
        reserves[1 - i] -= out
        ok, code, state, cu, data = send(name, {"amount_in": amount, "min_out": out})
        want = (header, reserves[0], reserves[1])
        passed = ok and state == want
        swap_cu.append(cu)
        swaps.append({
            "i": n, "name": name, "amount": amount, "min_out": out,
            "ok": ok, "custom": code, "state": list(state), "cu": cu, "pass": passed,
        })
        if not passed:
            failures.append(f"swap {n}: got ok={ok} code={code} state={state} want {want}")
            break

    def stats(xs):
        if not xs:
            return {}
        ordered = sorted(xs)
        n = len(ordered)
        return {
            "count": n,
            "mean": round(sum(ordered) / n, 4),
            "min": ordered[0],
            "p95": ordered[min(n - 1, int(round(0.95 * (n - 1))))],
            "max": ordered[-1],
        }

    receipt = {
        "schema": "crust/draft-amm-anchor-client/v1",
        "scope": (
            "in-repo unchanged Anchor-client encoding against the Crust draft AMM ELF; "
            "solders LiteSVM; synthetic fixtures; no deploy"
        ),
        "independent_harness": INDEPENDENT_HARNESS,
        "solders_version": __version__,
        "program_id_in_harness": SPEC_PROGRAM_ID,
        "elf_bytes": len(image),
        "elf_sha256": sha,
        "idl": str(IDL_PATH.relative_to(REPO)),
        "client_rule": "tags derived from original Anchor names; candidate IDL unused",
        "discriminators": tags,
        "discriminator_u64_from_preimage": {
            "global:init": discriminator_u64("global:init"),
            "global:swap_x_for_y": discriminator_u64("global:swap_x_for_y"),
            "global:swap_y_for_x": discriminator_u64("global:swap_y_for_x"),
            "account:Pool": discriminator_u64("account:Pool"),
        },
        "errors": {"constraint_zero": 2013, "slippage": 6000, "zero_amount": 6001, "no_liquidity": 6002},
        "controls_pass": sum(c["pass"] for c in controls),
        "controls_total": len(controls),
        "unknown_discriminator_refused": bogus_pass,
        "swaps_pass": sum(s["pass"] for s in swaps),
        "swaps_total": len(swaps),
        "swap_cu": stats(swap_cu),
        "all_pass": not failures,
    }
    if out_receipt:
        Path(out_receipt).write_text(json.dumps(receipt, indent=1) + "\n", encoding="utf-8")
    return receipt, failures


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--receipt", type=Path)
    args = parser.parse_args()
    receipt, failures = run_anchor_client_replay(args.receipt)
    print(json.dumps(receipt, indent=1))
    for item in failures:
        print("FAIL:", item)
    if failures:
        raise SystemExit(1)
    print(
        f"\nOK: {receipt['controls_pass']}/{receipt['controls_total']} controls, "
        f"{receipt['swaps_pass']}/{receipt['swaps_total']} swaps, "
        f"mean {receipt['swap_cu']['mean']} CU/swap"
    )


if __name__ == "__main__":
    main()
