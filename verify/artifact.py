"""Offline verification of an sBPF ELF against an ABI profile.

``verify_artifact`` hashes the image, optionally replays concrete vectors in
LiteSVM, optionally asks the symbolic engine for a proof, and returns a
deterministic JSON receipt.  Missing optional dependencies are recorded as
status, never treated as a proof.  The receipt states the proof-scope
boundary in full: a ``proved`` verdict covers only the modelled sBPF subset
and the declared ABI shape.
"""
from __future__ import annotations

from dataclasses import replace
import hashlib
import json
import struct
from pathlib import Path

from verify.abi import AbiError, elf_text
from verify.profiles import resolve_profile

SCHEMA = "crust/verify-artifact/v1"
VECTOR_SCHEMA = "crust/replay-vectors/v1"
EDGE = (0, 1, 2, 127, 255, 256, 65535, 1 << 31, 1 << 32, (1 << 63), (1 << 64) - 2, (1 << 64) - 1)

SCOPE = {
    "object": "ELF executable text, not the compiler or the source language",
    "model": "verify/sbpf.py subset: 64-bit ALU, unsigned and signed jumps, "
             "8-byte and 1-byte loads, 8-byte stores, internal calls",
    "input": "canonical aligned Solana ABI for the declared account and instruction layout",
    "not_modelled": [
        "compute units",
        "syscalls other than the modelled instruction subset",
        "CPI and sysvar accounts",
        "duplicate-account aliases",
        "account realloc above the declared data length",
        "the Solana runtime loader, fees, and consensus",
        "source-to-bytecode correspondence",
    ],
    "unknown_means": "not decided; never a proof",
    "proved_means": "no modelled input of the declared ABI disagrees with the specification",
}


def receipt_bytes(receipt):
    return (json.dumps(receipt, indent=2, sort_keys=True, ensure_ascii=True) + "\n").encode("utf-8")


def _sha256(data):
    return hashlib.sha256(data).hexdigest()


def _words_from_hex(data_hex, word_count):
    raw = bytes.fromhex(data_hex) if data_hex else b""
    raw = raw + b"\0" * (8 * word_count - len(raw))
    return [struct.unpack_from("<Q", raw, 8 * i)[0] for i in range(word_count)]


def _hex_from_words(words, data_len):
    raw = b"".join(struct.pack("<Q", w & ((1 << 64) - 1)) for w in words)
    return raw[:data_len].hex()


def load_vectors(path, layout):
    if path is None:
        return default_vectors(layout)
    raw = json.loads(Path(path).read_text(encoding="utf-8"))
    if not isinstance(raw, dict) or raw.get("schema", VECTOR_SCHEMA) != VECTOR_SCHEMA:
        raise AbiError("replay vectors must be a crust/replay-vectors/v1 object")
    cases = raw.get("cases")
    if not isinstance(cases, list) or not cases:
        raise AbiError("replay vectors need a non-empty cases list")
    out = []
    for i, case in enumerate(cases):
        if not isinstance(case, dict):
            raise AbiError(f"vectors.cases[{i}] must be an object")
        ix_hex = case.get("instruction_hex", "")
        ix = bytes.fromhex(ix_hex)
        if len(ix) != layout.instruction.length:
            raise AbiError(f"vectors.cases[{i}] instruction length does not match the ABI")
        accounts = case.get("accounts") or []
        if len(accounts) != len(layout.accounts):
            raise AbiError(f"vectors.cases[{i}] account count does not match the ABI")
        packed = []
        for j, (acct, spec) in enumerate(zip(layout.accounts, accounts)):
            data_hex = spec.get("data_hex", "")
            data = bytes.fromhex(data_hex)
            if len(data) != acct.data_len:
                raise AbiError(f"vectors.cases[{i}].accounts[{j}] data length does not match the ABI")
            packed.append({
                "data": data,
                "lamports": spec.get("lamports", acct.lamports),
                "signer": spec.get("signer", acct.signer),
                "writable": spec.get("writable", acct.writable),
            })
        out.append({
            "name": case.get("name") or f"case-{i}",
            "instruction": ix,
            "accounts": packed,
            "expect": case.get("expect"),
        })
    return out


def default_vectors(layout):
    """Deterministic smoke vectors derived only from the ABI shape."""
    cases = []
    seeds = [0, 1, EDGE[-1]]
    for n, seed in enumerate(seeds):
        accounts = []
        for acct in layout.accounts:
            word = seed if acct.word_count else 0
            data = b"".join(struct.pack("<Q", word if i == 0 else 0) for i in range(acct.word_count))
            accounts.append({
                "data": data[:acct.data_len],
                "lamports": acct.lamports,
                "signer": acct.signer,
                "writable": acct.writable,
            })
        ix = bytearray(layout.instruction.length)
        if layout.instruction.opcode_value is not None and layout.instruction.opcode_offset is not None:
            off = layout.instruction.opcode_offset
            if layout.instruction.opcode_size == 8 and off + 8 <= len(ix):
                struct.pack_into("<Q", ix, off, layout.instruction.opcode_value)
            elif off < len(ix):
                ix[off] = layout.instruction.opcode_value & 0xFF
        if layout.instruction.discriminator_hex:
            disc = bytes.fromhex(layout.instruction.discriminator_hex)
            ix[:len(disc)] = disc
        # Fill remaining aligned words with the seed so cases differ.
        start = 0
        if layout.instruction.opcode_offset == 0 and layout.instruction.opcode_size == 8:
            start = 8
        for off in range(start, len(ix) - 7, 8):
            if ix[off:off + 8] == b"\0" * 8:
                struct.pack_into("<Q", ix, off, seed)
        cases.append({
            "name": f"default-{n}",
            "instruction": bytes(ix),
            "accounts": accounts,
            "expect": None,
        })
    return cases


def _model_case(image, layout, case):
    from verify.sbpf import execute_layout
    accounts = [
        _words_from_hex(acct["data"].hex(), spec.word_count)
        for acct, spec in zip(case["accounts"], layout.accounts)
    ]
    case_layout = replace(
        layout,
        accounts=tuple(
            replace(
                spec,
                signer=acct["signer"],
                writable=acct["writable"],
                lamports=acct["lamports"],
            )
            for spec, acct in zip(layout.accounts, case["accounts"])
        ),
    )
    ix_words = None
    if layout.instruction.length % 8 == 0:
        ix_words = [
            struct.unpack_from("<Q", case["instruction"], 8 * i)[0]
            for i in range(layout.instruction.length // 8)
        ]
        ok, post = execute_layout(image, case_layout, ix_words, accounts)
    else:
        ok, post = execute_layout(image, case_layout, case["instruction"], accounts)
    return {
        "accepted": ok,
        "accounts": [
            _hex_from_words(words, acct.data_len)
            for words, acct in zip(post, layout.accounts)
        ],
    }


def _litesvm_available():
    try:
        import solders  # noqa: F401
        from solders.litesvm import LiteSVM  # noqa: F401
        return True, getattr(solders, "__version__", "unknown")
    except ImportError as exc:
        return False, str(exc)


def replay_cases(image, layout, cases):
    available, detail = _litesvm_available()
    if not available:
        return {
            "status": "unavailable",
            "reason": "solders/LiteSVM is not installed",
            "detail": detail,
            "cases": [],
        }
    from solders.account import Account
    from solders.instruction import AccountMeta, Instruction
    from solders.keypair import Keypair
    from solders.litesvm import LiteSVM
    from solders.pubkey import Pubkey
    from solders.transaction import Transaction
    from solders.transaction_metadata import TransactionMetadata

    vm = LiteSVM()
    payer = Keypair.from_seed(bytes(range(32)))
    funded = vm.airdrop(payer.pubkey(), 10**12)
    if not isinstance(funded, TransactionMetadata):
        return {"status": "unavailable", "reason": "LiteSVM fixture funding failed", "cases": []}
    program = Pubkey.from_bytes(layout.program_id)
    try:
        vm.add_program(program, image)
    except Exception as exc:
        return {"status": "failed", "reason": f"LiteSVM rejected the ELF: {exc}", "cases": []}

    rows = []
    failed = False
    model_mismatch = False
    for case in cases:
        # LiteSVM needs rent-exempt accounts; the model must see the same balance.
        case = {**case, "accounts": [
            {**acct, "lamports": max(
                acct["lamports"], vm.minimum_balance_for_rent_exemption(max(spec.data_len, 1)))}
            for spec, acct in zip(layout.accounts, case["accounts"])
        ]}
        metas = []
        keys = []
        signers = [payer]
        for i, (acct_abi, acct) in enumerate(zip(layout.accounts, case["accounts"])):
            key = Keypair.from_seed(bytes([i + 1]) * 32)
            keys.append(key)
            owner = program if acct_abi.owner_is_program else Pubkey.default()
            vm.set_account(key.pubkey(), Account(acct["lamports"], acct["data"], owner))
            metas.append(AccountMeta(key.pubkey(), acct["signer"], acct["writable"]))
            if acct["signer"]:
                signers.append(key)
        vm.expire_blockhash()
        tx = Transaction.new_signed_with_payer(
            [Instruction(program, case["instruction"], metas)],
            payer.pubkey(), signers, vm.latest_blockhash())
        outcome = vm.send_transaction(tx)
        accepted = isinstance(outcome, TransactionMetadata)
        post = []
        for key, acct_abi in zip(keys, layout.accounts):
            info = vm.get_account(key.pubkey())
            post.append(bytes(info.data)[:acct_abi.data_len].hex() if info is not None else "")
        row = {
            "name": case["name"],
            "instruction_hex": case["instruction"].hex(),
            "accepted": accepted,
            "accounts": post,
            "error": None if accepted else str(getattr(outcome, "err", lambda: outcome)()),
        }
        expect = case.get("expect")
        if expect is not None:
            want_ok = bool(expect.get("ok", expect.get("accepted")))
            row["expected_accepted"] = want_ok
            if want_ok != accepted:
                failed = True
                row["mismatch"] = "accept bit"
            elif want_ok and expect.get("accounts"):
                want_accounts = [a.get("data_hex", a) if isinstance(a, dict) else a
                                 for a in expect["accounts"]]
                if want_accounts != post:
                    failed = True
                    row["mismatch"] = "post-state"
        try:
            model = _model_case(image, layout, case)
            row["model_accepted"] = model["accepted"]
            row["model_accounts"] = model["accounts"]
            if model["accepted"] != accepted or (accepted and model["accounts"] != post):
                model_mismatch = True
                row["model_mismatch"] = True
        except Exception as exc:
            row["model_status"] = "unavailable"
            row["model_reason"] = str(exc)
        rows.append(row)
    status = "failed" if failed or model_mismatch else "passed"
    result = {"status": status, "runtime": f"LiteSVM / solders {detail}", "cases": rows}
    if failed:
        result["reason"] = "a replay vector did not match its expected outcome"
    elif model_mismatch:
        result["reason"] = "the sBPF model disagreed with LiteSVM on a replay vector"
    return result


def _z3_available():
    try:
        import z3
        return True, z3.get_version_string()
    except ImportError as exc:
        return False, str(exc)


def symbolic_check(image, layout, spec, timeout_ms, opcode):
    available, detail = _z3_available()
    if not available:
        return {"status": "unknown", "reason": "z3-solver is not installed", "detail": detail}
    if spec is None:
        return {"status": "unknown",
                "reason": "no specification supplied; symbolic verification was not attempted"}
    from verify.sbpf import prove_layout
    result = prove_layout(image, layout, spec, timeout_ms=timeout_ms, opcode=opcode,
                          unknown_opcode=False)
    verdict = {
        "status": result["status"],
        "paths": result.get("paths", 0),
        "accepting": result.get("accepting", 0),
        "rejecting": result.get("rejecting", 0),
        "solver": f"z3 {detail}",
        "timeout_ms": timeout_ms,
    }
    if result["status"] == "unknown":
        verdict["reason"] = result.get("reason") or "solver returned unknown"
    if result["status"] == "counterexample":
        verdict["counterexample"] = result["counterexample"]
        verdict["reason"] = "the model found an input on which the ELF and the specification disagree"
    return verdict


def verify_artifact(elf_path, abi, spec=None, vectors=None, opcode=None, crust_spec=None,
                    timeout_ms=60_000, replay=True, symbolic=True):
    path = Path(elf_path)
    image = path.read_bytes()
    try:
        elf_text(image)
    except AbiError:
        raise
    layout, spec_fn, spec_name = resolve_profile(abi, spec=spec, opcode=opcode, crust_spec=crust_spec)
    cases = load_vectors(vectors, layout) if replay else []
    receipt = {
        "schema": SCHEMA,
        "elf_path": path.name,
        "elf_bytes": len(image),
        "elf_sha256": _sha256(image),
        "abi": layout.to_dict(),
        "specification": spec_name,
        "opcode": opcode if opcode is not None else layout.instruction.opcode_value,
        "scope": SCOPE,
        "claim": None,
    }
    if replay:
        receipt["replay"] = replay_cases(image, layout, cases)
    else:
        receipt["replay"] = {"status": "skipped", "reason": "replay disabled", "cases": []}
    if symbolic:
        receipt["symbolic"] = symbolic_check(image, layout, spec_fn, timeout_ms, opcode)
    else:
        receipt["symbolic"] = {"status": "unknown", "reason": "symbolic verification disabled"}

    replay_status = receipt["replay"]["status"]
    symbolic_status = receipt["symbolic"]["status"]
    if symbolic_status == "proved" and replay_status in ("passed", "unavailable", "skipped"):
        receipt["claim"] = (
            "symbolic verdict proved for the declared ABI and specification; "
            "see scope for the modelled boundary"
        )
        if replay_status != "passed":
            receipt["claim"] += f"; LiteSVM replay was {replay_status}"
    elif symbolic_status == "counterexample":
        receipt["claim"] = "counterexample: the ELF disagrees with the specification on a modelled input"
    elif replay_status == "passed" and symbolic_status == "unknown":
        receipt["claim"] = (
            "LiteSVM replay of the recorded vectors passed; symbolic verification is unknown "
            "and is not a proof"
        )
    elif replay_status == "failed":
        receipt["claim"] = "replay failed; the artifact is not accepted"
    else:
        receipt["claim"] = (
            f"no proof: replay is {replay_status}, symbolic verification is {symbolic_status}"
        )
    receipt["bytecode_verified"] = symbolic_status == "proved"
    receipt["on_chain_verified"] = False
    return receipt


def verdict_exit_code(receipt, require_proved=False):
    if receipt["replay"]["status"] == "failed" or receipt["symbolic"]["status"] == "counterexample":
        return 3
    if require_proved and receipt["symbolic"]["status"] != "proved":
        return 3
    if receipt["symbolic"]["status"] == "unknown" and receipt["replay"]["status"] not in (
            "passed", "skipped", "unavailable"):
        return 3
    return 0
