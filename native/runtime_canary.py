"""Timed local checked-debit replay, not an interpreter-only benchmark."""
import hashlib
import json
import platform
import random
import statistics
import struct
import time
from pathlib import Path

from compiler.sbpf_canary import compile_sbpf

def measure(rounds=7, cases=256):
    import solders
    from solders.instruction import Instruction
    from solders.keypair import Keypair
    from solders.litesvm import LiteSVM
    from solders.pubkey import Pubkey
    from solders.transaction import Transaction
    from solders.transaction_metadata import SimulatedTransactionInfo, TransactionMetadata
    if solders.__version__ != "0.29.0":
        raise RuntimeError("Expected Solders 0.29.0")
    if not (1 <= rounds <= 30 and 1 <= cases <= 4096):
        raise ValueError("bounded local workload")
    source = Path("native/examples/checked_debit.crust").read_text()
    elf = compile_sbpf(source)
    rng = random.Random(316)
    vectors = []
    for i in range(cases):
        balance = rng.getrandbits(64)
        amount = rng.randrange(balance + 1)
        expected = balance - amount
        if i % 2:
            expected = (expected + 1) & ((1 << 64) - 1)
        vectors.append((struct.pack("<QQQ", balance, amount, expected), i % 2 == 0))
    vm, pid, payer = LiteSVM(), Pubkey.new_unique(), Keypair()
    vm.add_program(pid, elf)
    if not isinstance(vm.airdrop(payer.pubkey(), 1_000_000_000), TransactionMetadata):
        raise RuntimeError("local fixture funding failed")
    # Simulation is non-committing. Preparing transactions is outside the timer.
    txs = [(Transaction.new_signed_with_payer([Instruction(pid, data, [])],
             payer.pubkey(), [payer], vm.latest_blockhash()), want)
           for data, want in vectors]
    def replay():
        duration = 0
        cu = 0
        for tx, want in txs:
            start = time.perf_counter_ns()
            result = vm.simulate_transaction(tx)
            duration += time.perf_counter_ns() - start
            got = isinstance(result, SimulatedTransactionInfo)
            if got != want or (not got and "Custom(1)" not in str(result.err())):
                raise RuntimeError("unexpected canary outcome")
            cu += result.meta().compute_units_consumed()
        return duration, cu
    _, control_cu = replay()
    samples = []
    for _ in range(rounds):
        duration, cu = replay()
        if cu != control_cu:
            raise RuntimeError("CU changed between rounds")
        samples.append(duration)
    median_ns = statistics.median(samples)
    return {
        "schema": "crust/local-runtime-canary/v1",
        "scope": "LiteSVM simulation calls; includes runtime and Python binding; not VM-only",
        "runtime": "Solders " + solders.__version__,
        "host": platform.platform(),
        "architecture": platform.machine(),
        "elf_sha256": hashlib.sha256(elf).hexdigest(),
        "elf_bytes": len(elf),
        "seed": 316,
        "input_sha256": hashlib.sha256(b"".join(data for data, _ in vectors)).hexdigest(),
        "cases_per_round": cases,
        "warmup_rounds": 1,
        "timed_rounds": rounds,
        "matched_timed_cases": cases * rounds,
        "cu_per_round": control_cu,
        "raw_round_ns": samples,
        "median_round_ns": median_ns,
        "median_simulations_per_second": cases * 1e9 / median_ns,
        "broadcast": False,
        "interpreter_only": False,
        "rattlesnake_measured": False,
    }

if __name__ == "__main__":
    print(json.dumps(measure(), indent=2))
