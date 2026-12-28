"""Replay the fictional DEFAI-05 plan in LiteSVM with signature checks disabled.

No keypair is created. Every local test transaction carries only a zeroed
placeholder signature because LiteSVM's signature verification is disabled.
Nothing is sent to a Solana RPC endpoint or any network.
"""
from __future__ import annotations

import hashlib
import json
import os
from pathlib import Path
import struct
import sys

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[2]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "sdk" / "python"))

from solders.account import Account
from solders.hash import Hash
from solders.instruction import AccountMeta as RawAccountMeta
from solders.instruction import Instruction as RawInstruction
from solders.litesvm import LiteSVM
from solders.message import Message
from solders.pubkey import Pubkey
from solders.signature import Signature
from solders.transaction import Transaction
from solders.transaction_metadata import TransactionMetadata

from crust_sdk.app import App, address, address_bytes


REPO = ROOT
PROJECT = HERE.parent
LOCK = json.loads((PROJECT / "cluster-lock.json").read_text(encoding="utf-8"))
WALLET = json.loads((PROJECT / "wallet-fixture.json").read_text(encoding="utf-8"))
FEE = json.loads((PROJECT / "fee-fixture.json").read_text(encoding="utf-8"))
EXAMPLE = json.loads((PROJECT / "fixtures" / "example-plan.json").read_text(encoding="utf-8"))
BUILD = PROJECT / "proof-build"
SOURCE_PATH = PROJECT / "stake_plan.crust"
ELF_PATH = BUILD / "defai05_stake_plan.so"
IDL_PATH = BUILD / "defai05_stake_plan.idl.json"
PROOF_PATH = BUILD / "defai05_stake_plan.proof.json"
U64_MAX = (1 << 64) - 1


def sha256(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def lock_words() -> list[int]:
    values = [LOCK[f"genesisHashWord{i}"] for i in range(4)]
    if any(not isinstance(value, str) or not value.isdecimal() for value in values):
        raise ValueError("cluster lock does not contain four canonical genesis words")
    decoded = 0
    alphabet = "123456789ABCDEFGHJKLMNPQRSTUVWXYZabcdefghijkmnopqrstuvwxyz"
    for character in LOCK["genesisHash"]:
        decoded = decoded * 58 + alphabet.index(character)
    raw = decoded.to_bytes(32, "big")
    expected = [int.from_bytes(raw[i:i + 8], "big") for i in range(0, 32, 8)]
    parsed = [int(value) for value in values]
    if parsed != expected:
        raise ValueError("cluster lock genesis hash words do not reconstruct the pinned hash")
    return parsed


def u64(value, label: str) -> int:
    if type(value) is not int or not 0 <= value <= U64_MAX:
        raise ValueError(f"{label} is not a u64 integer")
    return value


def account_data(idl: dict, values: dict) -> bytes:
    """Encode only the synthetic program-owned StakePlan fixture."""
    account = next(item for item in idl["accounts"] if item["name"] == "StakePlan")
    layout = next(item for item in idl["types"] if item["name"] == "StakePlan")
    data = bytearray(bytes(account["discriminator"]))
    for field in layout["type"]["fields"]:
        name, kind = field["name"], field["type"]
        if name not in values:
            raise ValueError(f"missing synthetic account field {name}")
        value = values[name]
        if kind == "u64":
            data.extend(struct.pack("<Q", u64(value, name)))
        elif kind == "pubkey":
            data.extend(address_bytes(value))
        else:
            raise ValueError(f"unsupported StakePlan field type {kind!r}")
    return bytes(data)


class LocalReplay:
    def __init__(self):
        source = SOURCE_PATH.read_bytes()
        elf = ELF_PATH.read_bytes()
        proof = json.loads(PROOF_PATH.read_text(encoding="utf-8"))
        idl = json.loads(IDL_PATH.read_text(encoding="utf-8"))
        if sha256(source) != proof["source_sha256"]:
            raise ValueError("proof receipt source hash does not match stake_plan.crust")
        if sha256(elf) != proof["elf_sha256"] or len(elf) != proof["elf_bytes"]:
            raise ValueError("proof receipt ELF hash/length does not match the program bytes")
        if proof["status"] != "proved" or proof["bytes"]["status"] != "proved":
            raise ValueError("refusing to replay an unproved program")
        if any(row["status"] != "proved" for row in proof["rules"]):
            raise ValueError("refusing to replay a program with an unproved rule")

        self.proof = proof
        self.idl = idl
        self.words = lock_words()
        self.app = App(idl, address(hashlib.sha256(b"DEFAI-05 local-only program id").digest()))
        self.svm = LiteSVM().with_sigverify(False)
        self.program_key = Pubkey.from_string(self.app.program_id)
        self.svm.add_program(self.program_key, elf)

        # A deterministic public key is used only as a local VM fee-payer
        # address. No Keypair or secret key is created, and no transaction is
        # cryptographically signed. Placeholder signature bytes are all zero.
        self.payer = Pubkey.from_bytes(hashlib.sha256(b"DEFAI-05 local dummy payer").digest())
        self.svm.airdrop(self.payer, 10**12)
        self.plan_address = address(hashlib.sha256(b"DEFAI-05 synthetic StakePlan account").digest())
        self.plan_key = Pubkey.from_string(self.plan_address)
        self.max_total = int(EXAMPLE["limits"]["maxTotalLamports"])
        self.max_fees = int(EXAMPLE["limits"]["maxFeeLamports"])
        self.fee_unit = int(FEE["feeLamportsPerPlannedAction"])

        values = {
            "cluster_tag": LOCK["clusterTag"],
            "genesis_hash_word_0": self.words[0],
            "genesis_hash_word_1": self.words[1],
            "genesis_hash_word_2": self.words[2],
            "genesis_hash_word_3": self.words[3],
            "stake_program_id": LOCK["stakeProgramId"],
            "wallet_fixture_id": WALLET["fixtureId"],
            "action_count": 0,
            "total_lamports": 0,
            "fee_lamports": 0,
            "preview_fee_lamports": 0,
            "max_total_lamports": self.max_total,
            "max_fee_lamports": self.max_fees,
            "sealed": 0,
        }
        data = account_data(idl, values)
        reserve = self.app.reserve("StakePlan")
        self.svm.set_account(self.plan_key, Account(reserve, data, self.program_key, False, 0))
        self.rows = []

    def state(self) -> dict:
        found = self.svm.get_account(self.plan_key)
        if found is None:
            raise RuntimeError("synthetic StakePlan account disappeared")
        return self.app.decode("StakePlan", bytes(found.data))

    def account_bytes(self) -> bytes:
        found = self.svm.get_account(self.plan_key)
        if found is None:
            raise RuntimeError("synthetic StakePlan account disappeared")
        return bytes(found.data)

    def send(self, name: str, args: dict, label: str, expect_ok: bool, expected_code: int | None = None):
        before = self.account_bytes()
        instruction = self.app.instruction(name, {"plan": self.plan_address}, args)
        raw_instruction = RawInstruction(
            Pubkey.from_string(instruction.program_id),
            instruction.data,
            [RawAccountMeta(Pubkey.from_string(row.address), row.signer, row.writable)
             for row in instruction.accounts],
        )
        message = Message.new_with_blockhash([raw_instruction], self.payer, self.svm.latest_blockhash())
        placeholders = [Signature.default()] * message.header.num_required_signatures
        if any(any(bytes(signature)) for signature in placeholders):
            raise RuntimeError("the local LiteSVM placeholder signature is not zeroed")
        transaction = Transaction.populate(message, placeholders)
        outcome = self.svm.send_transaction(transaction)
        ok = isinstance(outcome, TransactionMetadata)
        state_after = self.state()
        unchanged = self.account_bytes() == before
        code = None
        message_text = None
        compute_units = None
        logs = []
        if ok:
            compute_units = outcome.compute_units_consumed()
            logs = list(outcome.logs())
        else:
            failed = outcome.err()
            code = getattr(getattr(failed, "err", None), "code", None)
            message_text = str(failed)
            try:
                meta = outcome.meta()
                compute_units = meta.compute_units_consumed()
                logs = list(meta.logs())
            except Exception:
                pass
        if ok is not expect_ok:
            raise AssertionError(f"{label}: expected {'accept' if expect_ok else 'reject'}, got {ok}: {message_text}")
        if not ok and not unchanged:
            raise AssertionError(f"{label}: account bytes changed after a rejected instruction")
        if expected_code is not None and code != expected_code:
            raise AssertionError(f"{label}: expected error {expected_code}, got {code}: {message_text}")
        row = {
            "case": label,
            "instruction": name,
            "verdict": "accepted" if ok else "rejected",
            "error_code": code,
            "error": message_text,
            "state_after": state_after,
            "account_bytes_unchanged_on_rejection": unchanged if not ok else None,
            "compute_units": compute_units,
            "zero_placeholder_signatures": len(placeholders),
            "signature_verification_enabled": False,
            "logs": logs,
        }
        self.rows.append(row)
        return state_after

    def open_args(self, *, cluster=None, words=None, max_total=None, max_fees=None):
        words = self.words if words is None else words
        return {
            "cluster_tag": LOCK["clusterTag"] if cluster is None else cluster,
            "genesis_hash_word_0": words[0],
            "genesis_hash_word_1": words[1],
            "genesis_hash_word_2": words[2],
            "genesis_hash_word_3": words[3],
            "stake_program_id": LOCK["stakeProgramId"],
            "wallet_fixture_id": WALLET["fixtureId"],
            "max_total_lamports": self.max_total if max_total is None else max_total,
            "max_fee_lamports": self.max_fees if max_fees is None else max_fees,
        }

    def append_args(self, kind, amount, fee, cumulative, *, ack=1, words=None, cluster=1,
                    stake_program_id=None, wallet_fixture_id=1):
        words = self.words if words is None else words
        return {
            "cluster_tag": cluster,
            "genesis_hash_word_0": words[0],
            "genesis_hash_word_1": words[1],
            "genesis_hash_word_2": words[2],
            "genesis_hash_word_3": words[3],
            "stake_program_id": LOCK["stakeProgramId"] if stake_program_id is None else stake_program_id,
            "wallet_fixture_id": wallet_fixture_id,
            "action_kind": kind,
            "amount_lamports": amount,
            "fee_lamports": fee,
            "previewed_action_fee_lamports": fee,
            "previewed_fee_total_lamports": cumulative,
            "preview_acknowledged": ack,
        }

    def run(self) -> dict:
        # Wrong cluster/hash/caps are rejected before the valid local open.
        wrong_word = self.words.copy()
        wrong_word[2] ^= 1
        self.send("open_plan", self.open_args(cluster=2), "open rejects non-Devnet cluster tag", False)
        self.send("open_plan", self.open_args(words=wrong_word), "open rejects mismatched genesis word", False)
        self.send("open_plan", self.open_args(max_total=self.max_total - 1), "open rejects wrong plan cap", False)

        # Open is intentionally read-only over a pre-populated synthetic record.
        initial = self.send("open_plan", self.open_args(), "open validates pinned synthetic plan", True)
        if initial["sealed"] != 0 or initial["action_count"] != 0:
            raise AssertionError("open_plan unexpectedly modified the plan")

        # Negative action cases must leave account bytes unchanged.
        self.send("append_action", self.append_args(1, 0, self.fee_unit, self.fee_unit),
                  "append rejects zero amount", False)
        self.send("append_action", self.append_args(9, 1, self.fee_unit, self.fee_unit),
                  "append rejects unknown action code", False)
        self.send("append_action", self.append_args(1, 1, self.fee_unit, self.fee_unit, ack=0),
                  "append rejects missing human acknowledgement", False)
        self.send("append_action", self.append_args(1, 1, self.fee_unit, self.fee_unit + 1),
                  "append rejects cumulative preview mismatch", False)
        self.send("append_action", self.append_args(1, 1, self.fee_unit, self.fee_unit,
                                                      words=wrong_word),
                  "append rejects mismatched genesis word", False)
        self.send("append_action", self.append_args(1, self.max_total + 1, self.fee_unit, self.fee_unit),
                  "append rejects amount over configured cap", False)
        self.send("append_action", self.append_args(1, 1, self.max_fees + 1, self.max_fees + 1),
                  "append rejects fee over configured cap", False)
        wrong_program = address(hashlib.sha256(b"wrong stake program").digest())
        self.send("append_action", self.append_args(1, 1, self.fee_unit, self.fee_unit,
                                                      stake_program_id=wrong_program),
                  "append rejects changed Stake Program ID", False)
        self.send("append_action", self.append_args(1, 1, self.fee_unit, self.fee_unit,
                                                      wallet_fixture_id=2),
                  "append rejects non-synthetic wallet ID", False)

        total_amount = 0
        total_fee = 0
        for action in EXAMPLE["actions"]:
            total_amount += int(action["amountLamports"])
            total_fee += int(action["feeLamports"])
            args = self.append_args(
                action["actionKind"], int(action["amountLamports"]),
                int(action["feeLamports"]), int(action["previewedFeeTotalLamports"]),
                ack=1,
            )
            current = self.send("append_action", args, f"append accepts example {action['type']}", True)
            if current["total_lamports"] != total_amount or current["fee_lamports"] != total_fee:
                raise AssertionError("LiteSVM state differs from the independent integer reference model")
            if current["preview_fee_lamports"] != total_fee:
                raise AssertionError("preview fee state differs from the independent reference model")

        self.send("seal_plan", {"preview_acknowledged": 0}, "seal rejects missing final review acknowledgement", False)
        sealed = self.send("seal_plan", {"preview_acknowledged": 1}, "seal accepts reviewed plan", True)
        if sealed["sealed"] != 1 or sealed["total_lamports"] != total_amount or sealed["fee_lamports"] != total_fee:
            raise AssertionError("sealed state does not preserve the independent reference totals")
        self.send("append_action", self.append_args(1, 1, self.fee_unit, total_fee + self.fee_unit),
                  "append rejects changes after sealing", False)

        return {
            "schema": "crust/defai05-litesvm-replay/v1",
            "scope": "local LiteSVM mock only; no RPC; no devnet; no live account; no network broadcast",
            "source_sha256": self.proof["source_sha256"],
            "elf_sha256": self.proof["elf_sha256"],
            "elf_bytes": self.proof["elf_bytes"],
            "proof_status": self.proof["status"],
            "proof_rules": len(self.proof["rules"]),
            "proof_rules_all_proved": all(item["status"] == "proved" for item in self.proof["rules"]),
            "runtime": "LiteSVM via solders 0.29.0",
            "signature_verification_enabled": False,
            "signature_generation_performed": False,
            "real_keypair_created": False,
            "zeroed_placeholder_signatures_only": True,
            "actions_in_exported_example": [row["type"] for row in EXAMPLE["actions"]],
            "reference_totals": {
                "total_action_amount_lamports": str(total_amount),
                "total_illustrative_fee_lamports": str(total_fee),
                "amount_semantics": "sum of planned action amounts, not a net stake balance",
            },
            "cases": self.rows,
            "limitations": [
                "LiteSVM signature verification is disabled; zeroed placeholder signatures are used only by the local emulator.",
                "This checks program guards and account-state transitions, not cryptographic wallet signatures.",
                "No live Devnet cluster, RPC endpoint, real wallet, keys, funds, stake activation, epochs, rent, or rewards are involved.",
                "The fee is a fixed synthetic fixture, not a current Solana fee quote.",
            ],
        }


def main() -> int:
    try:
        replay = LocalReplay().run()
    except Exception as exc:
        print(f"LiteSVM REPLAY FAILED: {type(exc).__name__}: {exc}", file=sys.stderr)
        return 1
    out = PROJECT / "refusal-replay.json"
    out.write_text(json.dumps(replay, indent=2) + "\n", encoding="utf-8", newline="\n")
    print(f"LiteSVM REPLAY OK: {len(replay['cases'])} cases; "
          f"{sum(row['verdict'] == 'accepted' for row in replay['cases'])} accepted; "
          f"{sum(row['verdict'] == 'rejected' for row in replay['cases'])} rejected; "
          "zeroed placeholder signatures; signature verification disabled.")
    print(f"Evidence: {out.relative_to(REPO)}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
