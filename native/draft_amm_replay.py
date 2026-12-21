"""Verify the sbpf-draft-amm image against the 0tx replay spec in LiteSVM.

Builds the image from native/examples/draft_amm.crust, loads it into an
in-process solders LiteSVM, runs the seven control cases and the 100-swap
xorshift sequence, and checks every result (Ok/Custom code and the full
24-byte pool) against native/draft_amm_reference.py. Reports per-swap compute
units and writes a receipt (JSON + CSV). No network, no keys, no deploy:
synthetic fixtures only.

PRNG: classic xorshift64 (shifts 13/7/17), seeded at 42. Compute units
are measured for each swap and can vary with the emitted code and inputs.
"""
import argparse
import csv
import hashlib
import json
import re
import struct
from pathlib import Path

from compiler.sbpf_draft_amm import compile_draft_amm
import native.draft_amm_reference as ref

ROOT = Path(__file__).resolve().parent
SPEC_PROGRAM_ID = "FCuEXpfr8X3b4RukatCvYejbzgVGbKxFzwvV3rkRfAXy"
MASK64 = (1 << 64) - 1


def _custom_code(failed):
    """Extract InstructionError::Custom(n) from a FailedTransactionMetadata."""
    try:
        err = failed.err()
    except TypeError:
        err = failed.err
    m = re.search(r"Custom\((\d+)\)", str(err))
    return int(m.group(1)) if m else None


def _units(meta):
    u = meta.compute_units_consumed
    return u() if callable(u) else u


def run_replay(out_receipt=None, out_csv=None):
    from solders.account import Account
    from solders.instruction import AccountMeta, Instruction
    from solders.keypair import Keypair
    from solders.litesvm import LiteSVM
    from solders.pubkey import Pubkey
    from solders.transaction import Transaction
    from solders.transaction_metadata import TransactionMetadata
    from solders import __version__

    image = compile_draft_amm((ROOT / "examples/draft_amm.crust").read_text(encoding="utf-8"))
    sha = hashlib.sha256(image).hexdigest()

    vm = LiteSVM()
    payer = Keypair.from_seed(bytes(range(32)))
    vm.airdrop(payer.pubkey(), 10**12)
    pid = Pubkey.from_string(SPEC_PROGRAM_ID)
    key = Pubkey.from_bytes(bytes([7]) * 32)
    vm.add_program(pid, image)

    def pack(t):
        return struct.pack("<3Q", *t)

    def set_pool(state):
        vm.set_account(key, Account(10_000_000, pack(state), pid))

    def send(ix_tuple):
        vm.expire_blockhash()
        ix = Instruction(pid, pack(ix_tuple), [AccountMeta(key, False, True)])
        r = vm.send_transaction(
            Transaction.new_signed_with_payer([ix], payer.pubkey(), [payer], vm.latest_blockhash()))
        ok = isinstance(r, TransactionMetadata)
        state = struct.unpack("<3Q", bytes(vm.get_account(key).data))
        if ok:
            return True, None, state, _units(r)
        return False, _custom_code(r), state, _units(r.meta() if callable(r.meta) else r.meta)

    results = {"controls": [], "swaps": []}
    failures = []

    # --- seven controls -------------------------------------------------
    for label, start, ix, expect, _reset in ref.control_cases():
        set_pool(start)
        ok, code, state, cu = send(ix)
        try:
            want = ("ok", ref.process(start, ix))
        except ref.Reject as rj:
            want = ("err", rj.code)
        got = ("ok", state) if ok else ("err", code)
        # On a successful init/swap the on-chain pool must equal the oracle;
        # on a rejection the pool is left at ``start``.
        state_ok = (state == want[1]) if want[0] == "ok" else (state == start)
        passed = (got[0] == want[0]) and (got[1] == want[1] if want[0] == "err" else state_ok)
        results["controls"].append(
            {"label": label, "ok": ok, "custom": code, "state": list(state),
             "expect": [want[0], list(want[1]) if want[0] == "ok" else want[1]],
             "cu": cu, "pass": passed})
        if not passed:
            failures.append(f"control: {label} -> got {got} want {want} state={state}")

    # --- 100-swap xorshift sequence ------------------------------------
    pool = (ref.POOL_HEADER, 500_000, 500_000)
    set_pool(pool)
    gen = ref.xorshift64(42)
    swap_cu = []
    for i in range(100):
        tag = ref.SWAP_X_FOR_Y if i % 2 == 0 else ref.SWAP_Y_FOR_X
        reserve_in = pool[1] if tag == ref.SWAP_X_FOR_Y else pool[2]
        seed = next(gen)
        amount = 1 + seed % max(1, reserve_in // 10)
        min_out = ref.quote_only(pool, tag, amount)   # exact quote -> never slippage
        ok, code, state, cu = send((tag, amount, min_out))
        want = ref.process(pool, (tag, amount, min_out))
        passed = ok and state == want
        swap_cu.append(cu)
        results["swaps"].append(
            {"i": i, "tag": "x->y" if tag == ref.SWAP_X_FOR_Y else "y->x",
             "amount": amount, "min_out": min_out, "ok": ok, "custom": code,
             "state": list(state), "cu": cu, "pass": passed})
        if not passed:
            failures.append(f"swap {i}: got ok={ok} code={code} state={state} want={want}")
            break
        pool = want

    def stats(xs):
        s = sorted(xs)
        n = len(s)
        return {"count": n, "mean": round(sum(s) / n, 4), "min": s[0],
                "p95": s[min(n - 1, int(round(0.95 * (n - 1))))], "max": s[-1]} if n else {}

    receipt = {
        "schema": "crust/draft-amm-replay/v1",
        "scope": "local LiteSVM replay of the 0tx fixture spec; synthetic data, no deploy",
        "lowering": "source-driven kernels; fixed Solana ABI adapter",
        "solders_version": __version__,
        "program_id_in_harness": SPEC_PROGRAM_ID,
        "elf_bytes": len(image),
        "elf_sha256": sha,
        "abi": {"account": "24B [kind,x,y] LE u64", "instruction": "24B [tag,arg1,arg2] LE u64"},
        "discriminators": {"init": ref.INIT, "swap_x_for_y": ref.SWAP_X_FOR_Y,
                           "swap_y_for_x": ref.SWAP_Y_FOR_X, "pool_header": ref.POOL_HEADER},
        "errors": {"already_init": ref.ERR_ALREADY_INIT, "slippage": ref.ERR_SLIPPAGE,
                   "zero_input": ref.ERR_ZERO_INPUT, "no_liquidity": ref.ERR_NO_LIQUIDITY},
        "prng": "xorshift64 shifts 13/7/17, seed=42, one draw per swap",
        "controls_pass": sum(c["pass"] for c in results["controls"]),
        "controls_total": len(results["controls"]),
        "swaps_pass": sum(s["pass"] for s in results["swaps"]),
        "swaps_total": len(results["swaps"]),
        "swap_cu": stats(swap_cu),
        "all_pass": not failures,
    }

    if out_csv:
        with open(out_csv, "w", newline="") as f:
            w = csv.writer(f)
            w.writerow(["i", "tag", "amount", "min_out", "ok", "custom", "kind", "x", "y", "cu"])
            for s in results["swaps"]:
                w.writerow([s["i"], s["tag"], s["amount"], s["min_out"], s["ok"],
                            s["custom"], *s["state"], s["cu"]])
    if out_receipt:
        Path(out_receipt).write_text(json.dumps(receipt, indent=1) + "\n", encoding="utf-8")

    return receipt, failures


def main():
    p = argparse.ArgumentParser()
    p.add_argument("--receipt", type=Path)
    p.add_argument("--csv", type=Path)
    args = p.parse_args()
    receipt, failures = run_replay(args.receipt, args.csv)
    print(json.dumps(receipt, indent=1))
    for f in failures:
        print("FAIL:", f)
    if failures:
        raise SystemExit(1)
    print(f"\nOK: {receipt['controls_pass']}/{receipt['controls_total']} controls, "
          f"{receipt['swaps_pass']}/{receipt['swaps_total']} swaps, "
          f"mean {receipt['swap_cu']['mean']} CU/swap")


if __name__ == "__main__":
    main()
