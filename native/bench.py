"""One-command LiteSVM comparison of sBPF ELFs that share an ABI.

Follows native/PERFORMANCE.md: same runtime, identical inputs, full
observable behavior before any CU claim, whole ELF bytes, accepted and
rejected CU separately, and exact artifact hashes. Comparison ELFs are
optional; committed receipts from a different VM are recorded as
external evidence and are not mixed into the same-VM table.
"""
from __future__ import annotations

import hashlib
import json
import re
from pathlib import Path

from compiler.anchor_idl import parse_idl
from compiler.idl_export import manifest_to_anchor_idl, manifest_to_codama
from compiler.sbpf_draft_amm import compile_draft_amm
from compiler.sbpf_schedule_b import compile_schedule_b
from verify.cu_report import analyze_elf
import native.draft_amm_reference as draft_ref
import native.schedule_b_reference as schedule_ref

ROOT = Path(__file__).resolve().parent
REPO = ROOT.parent
SCHEMA = "crust/bench-receipt/v1"
DEMOS = ("draft-amm", "schedule-b")


class BenchError(ValueError):
    """The bench request is malformed or a comparison ELF disagrees."""


def _sha(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def _custom_code(failed):
    try:
        err = failed.err()
    except TypeError:
        err = failed.err
    match = re.search(r"Custom\((\d+)\)", str(err))
    return int(match.group(1)) if match else None


def _units(meta):
    units = meta.compute_units_consumed
    return units() if callable(units) else units


def _stats(xs):
    if not xs:
        return {"count": 0}
    ordered = sorted(xs)
    n = len(ordered)
    return {
        "count": n,
        "mean": round(sum(ordered) / n, 4),
        "min": ordered[0],
        "p95": ordered[min(n - 1, int(round(0.95 * (n - 1))))],
        "max": ordered[-1],
    }


def elf_identity(image: bytes, path: str | None = None) -> dict:
    report = analyze_elf(image, path=path)
    return {
        "path": path,
        "elf_bytes": len(image),
        "elf_sha256": _sha(image),
        "instruction_count": report["instruction_count"],
        "text_bytes": report["text_bytes"],
        "sbpf_version": report["sbpf_version"],
    }


def _require_solders():
    try:
        from solders import __version__
        return __version__
    except ImportError as exc:
        raise BenchError(
            "crust bench needs solders; pip install --only-binary=:all: "
            "-r native/requirements-replay.txt"
        ) from exc


def _vm_program(image: bytes, program_id: str):
    from solders.keypair import Keypair
    from solders.litesvm import LiteSVM
    from solders.pubkey import Pubkey

    vm = LiteSVM()
    payer = Keypair.from_seed(bytes(range(32)))
    vm.airdrop(payer.pubkey(), 10**12)
    pid = Pubkey.from_string(program_id)
    vm.add_program(pid, image)
    return vm, payer, pid


def replay_draft_amm(image: bytes) -> dict:
    from solders.account import Account
    from solders.instruction import AccountMeta, Instruction
    from solders.pubkey import Pubkey
    from solders.transaction import Transaction
    from solders.transaction_metadata import TransactionMetadata

    program_id = "FCuEXpfr8X3b4RukatCvYejbzgVGbKxFzwvV3rkRfAXy"
    vm, payer, pid = _vm_program(image, program_id)
    key = Pubkey.from_bytes(bytes([7]) * 32)

    def pack(words):
        import struct
        return struct.pack("<3Q", *words)

    def set_pool(state):
        vm.set_account(key, Account(10_000_000, pack(state), pid))

    def send(ix_tuple):
        vm.expire_blockhash()
        ix = Instruction(pid, pack(ix_tuple), [AccountMeta(key, False, True)])
        result = vm.send_transaction(
            Transaction.new_signed_with_payer([ix], payer.pubkey(), [payer], vm.latest_blockhash()))
        state = __import__("struct").unpack("<3Q", bytes(vm.get_account(key).data))
        if isinstance(result, TransactionMetadata):
            return True, None, state, _units(result)
        meta = result.meta() if callable(result.meta) else result.meta
        return False, _custom_code(result), state, _units(meta)

    cases = []
    accepted, rejected = [], []
    failures = []
    for label, start, ix, expect, _reset in draft_ref.control_cases():
        set_pool(start)
        ok, code, state, cu = send(ix)
        try:
            want = ("ok", draft_ref.process(start, ix))
        except draft_ref.Reject as err:
            want = ("err", err.code)
        got = ("ok", state) if ok else ("err", code)
        state_ok = (state == want[1]) if want[0] == "ok" else (state == start)
        passed = got[0] == want[0] and (got[1] == want[1] if want[0] == "err" else state_ok)
        cases.append({
            "label": label, "ok": ok, "custom": code, "cu": cu,
            "accepted": ok, "pass": passed, "state": list(state),
        })
        (accepted if ok else rejected).append(cu)
        if not passed:
            failures.append(f"control {label}: got {got} want {want}")

    pool = (draft_ref.POOL_HEADER, 500_000, 500_000)
    set_pool(pool)
    gen = draft_ref.xorshift64(42)
    for i in range(100):
        tag = draft_ref.SWAP_X_FOR_Y if i % 2 == 0 else draft_ref.SWAP_Y_FOR_X
        reserve_in = pool[1] if tag == draft_ref.SWAP_X_FOR_Y else pool[2]
        seed = next(gen)
        amount = 1 + seed % max(1, reserve_in // 10)
        min_out = draft_ref.quote_only(pool, tag, amount)
        ok, code, state, cu = send((tag, amount, min_out))
        want = draft_ref.process(pool, (tag, amount, min_out))
        passed = ok and state == want
        cases.append({
            "label": f"swap-{i}", "ok": ok, "custom": code, "cu": cu,
            "accepted": ok, "pass": passed, "state": list(state),
        })
        (accepted if ok else rejected).append(cu)
        if not passed:
            failures.append(f"swap {i}: ok={ok} code={code} state={state} want={want}")
            break
        pool = want

    return {
        "cases": cases,
        "accepted_cu": _stats(accepted),
        "rejected_cu": _stats(rejected),
        "failures": failures,
        "all_pass": not failures,
        "behavior": [(c["label"], c["ok"], c["custom"], tuple(c["state"])) for c in cases],
    }


def replay_schedule_b(image: bytes) -> dict:
    from native.schedule_b_replay import run_replay
    receipt, failures = run_replay(image)
    cases = []
    accepted, rejected = [], []
    for row in receipt["cases"]:
        cases.append({
            "label": f"gross-{row['gross']}",
            "ok": row["ok"],
            "custom": row["custom"],
            "cu": row["cu"],
            "accepted": row["ok"],
            "pass": row["pass"],
            "state": [row["total"], row["creator"], row["protocol"]],
        })
        (accepted if row["ok"] else rejected).append(row["cu"])
    if receipt["rejected_cu"].get("count"):
        # unknown-discriminator reject is included in rejected_cu
        pass
    return {
        "cases": cases,
        "accepted_cu": receipt["accepted_cu"],
        "rejected_cu": receipt["rejected_cu"],
        "failures": failures,
        "all_pass": receipt["all_pass"],
        "behavior": [(c["label"], c["ok"], c["custom"], tuple(c["state"])) for c in cases],
        "unknown_discriminator_rejected": receipt["unknown_discriminator_rejected"],
        "formula": receipt["formula"],
    }


def _compile_demo(demo: str) -> tuple[bytes, dict, str]:
    if demo == "draft-amm":
        source = (REPO / "native/examples/draft_amm.crust").read_text(encoding="utf-8")
        image = compile_draft_amm(source)
        idl = json.loads((REPO / "fixtures/anchor/draft_amm.idl.json").read_text(encoding="utf-8"))
        return image, parse_idl(idl).to_manifest(), "native/examples/draft_amm.crust"
    if demo == "schedule-b":
        source = (REPO / "native/examples/schedule_b.crust").read_text(encoding="utf-8")
        image = compile_schedule_b(source)
        return image, parse_idl(schedule_ref.schedule_b_idl()).to_manifest(), "native/examples/schedule_b.crust"
    raise BenchError(f"unknown demo {demo!r}; use {', '.join(DEMOS)} or --manifest")


def _replay(demo: str, image: bytes) -> dict:
    if demo == "draft-amm":
        return replay_draft_amm(image)
    if demo == "schedule-b":
        return replay_schedule_b(image)
    raise BenchError(f"no replay harness for demo {demo!r}")


def _external_receipts(demo: str) -> list[dict]:
    if demo != "draft-amm":
        return []
    path = REPO / "native/receipts/draft-amm-802.json"
    if not path.is_file():
        return []
    data = json.loads(path.read_text(encoding="utf-8"))
    return [{
        "label": "Rootbit v3.5 candidate / Crust 802-swap CSV",
        "path": "native/receipts/draft-amm-802.json",
        "rerun": False,
        "same_vm": False,
        "note": (
            "Rootbit CU in this receipt were measured by 0sumTX on LiteSVM 0.13.1. "
            "They are not a same-VM comparison with this bench run."
        ),
        "committed_crust_elf_sha256": data.get("elf_sha256"),
        "committed_crust_elf_bytes": data.get("elf_bytes"),
    }]


def run_bench(demo: str, against: dict[str, Path] | None = None,
              manifest_path: Path | None = None) -> dict:
    solders_version = _require_solders()
    against = against or {}
    if manifest_path is not None:
        spec = json.loads(manifest_path.read_text(encoding="utf-8"))
        demo = spec.get("demo") or demo
        for name, path in (spec.get("against") or {}).items():
            against[name] = Path(path)
        crust_elf = spec.get("crust_elf")
    else:
        crust_elf = None

    if crust_elf:
        image = Path(crust_elf).read_bytes()
        source = spec.get("source") if manifest_path else None
        abi = None
        if spec.get("abi"):
            from compiler.abi_manifest import load_manifest
            abi = load_manifest(Path(spec["abi"]))
        else:
            _, abi, source = _compile_demo(demo)
    else:
        image, abi, source = _compile_demo(demo)

    programs = [("crust", image, source)]
    for name, path in against.items():
        programs.append((name, Path(path).read_bytes(), str(path)))

    rows = []
    baseline_behavior = None
    mismatches = []
    for name, elf, origin in programs:
        identity = elf_identity(elf, origin)
        replay = _replay(demo, elf)
        if baseline_behavior is None:
            baseline_behavior = replay["behavior"]
        elif replay["behavior"] != baseline_behavior:
            mismatches.append(name)
        rows.append({
            "name": name,
            "framework": name,
            **identity,
            "accepted_cu": replay["accepted_cu"],
            "rejected_cu": replay["rejected_cu"],
            "all_pass": replay["all_pass"],
            "failures": replay["failures"],
            "cases": len(replay["cases"]),
        })

    comparable = not mismatches and all(row["all_pass"] for row in rows)
    receipt = {
        "schema": SCHEMA,
        "scope": (
            "local solders LiteSVM comparison of sBPF ELFs that share one ABI; "
            "synthetic fixtures; no deploy"
        ),
        "rules": "native/PERFORMANCE.md",
        "demo": demo,
        "solders_version": solders_version,
        "source": source,
        "abi_program": abi["program"] if abi else None,
        "programs": rows,
        "same_vm_comparable": comparable,
        "behavior_mismatches": mismatches,
        "external_receipts": _external_receipts(demo),
        "exports": {
            "anchor": manifest_to_anchor_idl(abi) if abi else None,
            "codama_kind": "rootNode",
        },
        "claim": (
            "CU figures in programs[] were measured on this run's pinned LiteSVM. "
            "external_receipts[] were not re-run here."
        ),
    }
    if abi:
        receipt["anchor_idl"] = manifest_to_anchor_idl(abi)
        receipt["codama"] = manifest_to_codama(abi)
    return receipt


def markdown_table(receipt: dict) -> str:
    lines = [
        f"# crust bench `{receipt['demo']}`",
        "",
        f"Runtime: solders {receipt['solders_version']} LiteSVM. "
        "Same ABI, identical inputs. Accepted and rejected CU are separate.",
        "",
        "| Program | ELF bytes | SHA-256 | Instructions | Cases | Accepted CU (mean / min / max) | Rejected CU (mean / min / max) | Pass |",
        "| --- | ---: | --- | ---: | ---: | --- | --- | --- |",
    ]
    for row in receipt["programs"]:
        acc = row["accepted_cu"]
        rej = row["rejected_cu"]
        acc_s = (
            f"{acc.get('mean', '—')} / {acc.get('min', '—')} / {acc.get('max', '—')}"
            if acc.get("count") else "—"
        )
        rej_s = (
            f"{rej.get('mean', '—')} / {rej.get('min', '—')} / {rej.get('max', '—')}"
            if rej.get("count") else "—"
        )
        sha = row["elf_sha256"]
        lines.append(
            f"| {row['name']} | {row['elf_bytes']} | `{sha}` | {row['instruction_count']} | "
            f"{row['cases']} | {acc_s} | {rej_s} | {'yes' if row['all_pass'] else 'no'} |"
        )
    lines.append("")
    if receipt.get("same_vm_comparable") and len(receipt["programs"]) > 1:
        lines.append("Same-VM behavior matched on every compared ELF.")
    elif receipt.get("same_vm_comparable"):
        lines.append("Replay matched the demo oracle on this VM.")
    elif receipt.get("behavior_mismatches"):
        lines.append(
            "Behavior mismatch: " + ", ".join(receipt["behavior_mismatches"])
            + ". CU is not compared across different behaviors."
        )
    if receipt.get("external_receipts"):
        lines.append("")
        lines.append("External receipts (not re-run on this VM):")
        for item in receipt["external_receipts"]:
            lines.append(f"- {item['label']}: {item['note']}")
    lines.append("")
    lines.append(receipt["claim"])
    lines.append("")
    return "\n".join(lines)


def dumps(receipt: dict) -> str:
    slim = dict(receipt)
    # Keep the receipt readable: IDL/Codama stay available but the table is the summary.
    return json.dumps(slim, indent=2, ensure_ascii=True) + "\n"
