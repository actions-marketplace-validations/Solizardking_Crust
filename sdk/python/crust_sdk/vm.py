"""Run a program in a Solana test VM on this machine. No network, wallet or real key.

The VM does not check signatures: an instruction's signers are simply taken as having signed, so
an attack is tried by passing the attacker's address where a signer goes.
"""
from __future__ import annotations

from dataclasses import dataclass
import hashlib
import struct

from .app import TOKEN_PROGRAM, App, Instruction, address, address_bytes
from .programs import Build


@dataclass(frozen=True)
class Result:
    ok: bool
    code: int | None                #: the program's error code, or None
    error: str | None               #: the reason in words, or None
    units: int                      #: compute units used
    logs: tuple[str, ...]


class LocalVm:
    def __init__(self, build: Build):
        try:
            from solders.keypair import Keypair
            from solders.litesvm import LiteSVM
            from solders.pubkey import Pubkey
        except ImportError:
            raise RuntimeError("LocalVm needs the pinned packages in native/requirements-install.lock") from None
        self.app = App(build.idl, self.address(build.name))
        self._vm = LiteSVM().with_sigverify(False)
        self._vm.add_program(Pubkey(address_bytes(self.app.program_id)), build.elf)
        self._fees = Keypair.from_seed(hashlib.sha256(b"crust local test fees").digest())     # test VM only
        self._vm.airdrop(self._fees.pubkey(), 10**12)
        self.history: list[tuple[tuple[Instruction, ...], Result]] = []

    @staticmethod
    def address(name: str) -> str:
        """A repeatable test address. Nobody has a key for it, so never send real funds to one."""
        return address(hashlib.sha256(b"crust local test " + name.encode()).digest())

    def wallet(self, name: str, lamports: int = 10 * 10**9) -> str:
        """A wallet with SOL. Every wallet starts at zero data, owned by the system program."""
        self._put(self.address(name), lamports, b"", "1" * 32)
        return self.address(name)

    def tokens(self, name: str, owner: str, amount: int = 0, mint: str = "mint") -> str:
        """An SPL token account."""
        data = (address_bytes(self.address(mint)) + address_bytes(owner) + struct.pack("<Q", amount)
                + bytes(36) + b"\x01" + bytes(56))
        self._put(self.address(name), 2_039_280, data, TOKEN_PROGRAM)
        return self.address(name)

    def _put(self, key, lamports, data, owner):
        from solders.account import Account
        from solders.pubkey import Pubkey
        self._vm.set_account(Pubkey(address_bytes(key)), Account(lamports, data, Pubkey(address_bytes(owner)), False, 0))

    def send(self, *instructions: Instruction) -> Result:
        """One transaction: all of it happens, or none of it."""
        from solders import instruction as raw
        from solders.message import Message
        from solders.pubkey import Pubkey
        from solders.transaction import Transaction
        from solders.transaction_metadata import TransactionMetadata
        key = lambda text: Pubkey(address_bytes(text))
        self._vm.expire_blockhash()
        message = Message.new_with_blockhash([raw.Instruction(key(i.program_id), i.data, [
            raw.AccountMeta(key(a.address), a.signer, a.writable) for a in i.accounts]) for i in instructions],
            self._fees.pubkey(), self._vm.latest_blockhash())
        signature = self._fees.sign_message(bytes(message))
        answer = self._vm.send_transaction(Transaction.populate(
            message, [signature] * message.header.num_required_signatures))
        ok = isinstance(answer, TransactionMetadata)
        meta, code, error = answer if ok else answer.meta(), None, None
        if not ok:
            code = getattr(getattr(answer.err(), "err", None), "code", None)
            at = getattr(answer.err(), "index", len(instructions) - 1)
            ours = code is not None and instructions[at].program_id == self.app.program_id
            error = self.app.explain(code) if ours else str(answer.err())
        result = Result(ok, code, error, meta.compute_units_consumed(), tuple(meta.logs()))
        self.history.append((instructions, result))
        return result

    def lamports(self, key: str) -> int:
        from solders.pubkey import Pubkey
        return self._vm.get_balance(Pubkey(address_bytes(key))) or 0

    def data(self, key: str) -> bytes:
        from solders.pubkey import Pubkey
        found = self._vm.get_account(Pubkey(address_bytes(key)))
        return bytes(found.data) if found else b""

    def read(self, account: str, key: str) -> dict:
        """The fields of one of the program's own accounts."""
        return self.app.decode(account, self.data(key))

    def token_amount(self, key: str) -> int:
        return struct.unpack_from("<Q", self.data(key), 64)[0]
