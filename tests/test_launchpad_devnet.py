"""The Devnet launchpad: what it may change, what it refuses, and the live runner against a stand-in for the network."""
import base64
import contextlib
import hashlib
import io
import json
import os
import unittest
from importlib.util import find_spec
from pathlib import Path
from unittest import mock

from crustcli.solana_ops import GENESIS

HERE = Path(__file__).resolve().parents[1] / "examples/launchpad"
HAS_VM = bool(find_spec("solders"))
# Set to a Devnet build of the verifier to also run the post-quantum steps.
VERIFIER = os.environ.get("CRUST_DEVNET_VERIFIER")


class FakeDevnet:
    """Answers the RPC methods the live runner uses, from a local VM."""

    def __init__(self, vm, programs, payer, sol, genesis=GENESIS["devnet"]):
        self.vm, self.programs, self.genesis, self.done = vm, programs, genesis, {}
        vm.airdrop(payer, sol * 10**9)

    def __call__(self, method, params=(), tries=6):
        from solders.pubkey import Pubkey
        from solders.transaction import Transaction
        if method == "getGenesisHash":
            return self.genesis
        if method == "getVersion":
            return {"solana-core": "test"}
        if method in ("getSlot", "getBlockHeight"):
            return 1
        if method == "getMinimumBalanceForRentExemption":
            return self.vm.minimum_balance_for_rent_exemption(params[0])
        if method == "getLatestBlockhash":
            self.vm.expire_blockhash()
            return {"value": {"blockhash": str(self.vm.latest_blockhash()), "lastValidBlockHeight": 10}}
        if method == "getBalance":
            return {"value": self.vm.get_balance(Pubkey.from_string(params[0])) or 0}
        if method == "getAccountInfo":
            return {"value": self.account(params)}
        if method == "sendTransaction":
            tx = Transaction.from_bytes(base64.b64decode(params[0]))
            self.done[str(tx.signatures[0])] = self.vm.send_transaction(tx)
            return str(tx.signatures[0])
        if method == "getSignatureStatuses":
            return {"value": [{"confirmationStatus": "confirmed"} for _ in params[0]]}
        if method == "getTransaction":
            return {"meta": self.meta(self.done[params[0]])}
        raise AssertionError(f"unexpected request {method} {params}")

    def account(self, params):
        from solders.pubkey import Pubkey
        key, where = params[0], (params[1:] or [{}])[0].get("dataSlice")
        if key in self.programs:  # an upgradeable program: a pointer to the account that holds its bytes
            data = b"\2\0\0\0" + hashlib.sha256(key.encode()).digest()
        else:
            held = {str(Pubkey(hashlib.sha256(k.encode()).digest())): elf for k, elf in self.programs.items()}
            if key in held:
                data = b"\3\0\0\0" + (7).to_bytes(8, "little") + bytes(33) + held[key] + bytes(64)
            else:
                found = self.vm.get_account(Pubkey.from_string(key))
                if not found:
                    return None
                return {"data": [base64.b64encode(bytes(found.data)).decode()], "lamports": found.lamports}
        if where:
            data = data[where["offset"]:where["offset"] + where["length"]]
        return {"data": [base64.b64encode(data).decode()], "lamports": 1}

    @staticmethod
    def meta(result):
        if not hasattr(result, "err"):
            return {"err": None, "computeUnitsConsumed": result.compute_units_consumed()}
        error = result.err()
        inner = getattr(error, "err", error)
        inner = inner() if callable(inner) else inner
        code = getattr(inner, "code", None)
        return {"err": {"InstructionError": [0, {"Custom": code} if code is not None else repr(inner)]},
                "computeUnitsConsumed": result.meta().compute_units_consumed()}


class SourceTest(unittest.TestCase):
    def test_only_the_verifier_address_changes(self):
        from native.launchpad_devnet import REHEARSAL, devnet_source
        old, new = (HERE / "launchpad.crust").read_text(encoding="utf-8").splitlines(), devnet_source(REHEARSAL).splitlines()
        changed = [(a, b) for a, b in zip(old, new, strict=True) if a != b]
        self.assertEqual(len(changed), 1)
        self.assertIn(REHEARSAL, changed[0][1])

    def test_wrong_inputs_are_refused(self):
        from native.launchpad_devnet import REHEARSAL, check_source, check_verifier, devnet_source
        from native.launchpad_replay import Failed
        original = (HERE / "launchpad.crust").read_text(encoding="utf-8")
        cheaper = devnet_source(REHEARSAL).replace("curve.locked == 0", "curve.locked >= 0")
        for act in (lambda: devnet_source("nope"), lambda: check_source(original), lambda: check_source(cheaper),
                    lambda: check_verifier(b"another program")):
            with self.assertRaises(Failed):
                act()

    def test_the_rehearsal_receipt_is_about_these_bytes(self):
        from compiler.program_sbpf import compile_program
        from native.launchpad_devnet import REHEARSAL, TARGET, devnet_source
        row, source = json.loads((HERE / "results/devnet-rehearsal.json").read_text(encoding="utf-8")), devnet_source(REHEARSAL)
        self.assertEqual(row["source_sha256"], hashlib.sha256(source.encode()).hexdigest())
        self.assertEqual(row["elf_sha256"], hashlib.sha256(compile_program(source, optimize=True).elf).hexdigest())
        self.assertEqual(row["signed_for_genesis"], GENESIS["devnet"])
        built = json.loads((HERE / "pq-verifier/receipts/devnet.json").read_text(encoding="utf-8"))
        self.assertEqual(row["verifier_sha256"], built["sha256"])
        self.assertEqual((row["deployed"], row["network"], row["rehearsal_address"]), (False, "local", True))
        self.assertEqual((row["passed"], row["refused"], row["target_lamports"]), (18, 29, TARGET))


@unittest.skipUnless(HAS_VM, "needs solders")
class LiveRunnerTest(unittest.TestCase):
    def setUp(self):
        from solders.keypair import Keypair
        from native import launchpad_live as live
        from native import launchpad_walk
        from native.launchpad_devnet import DevnetWorld, REHEARSAL, devnet_source
        self.live, self.walk = live, launchpad_walk
        self.source, self.payer = devnet_source(REHEARSAL), Keypair.from_seed(b"p" * 32)
        elf = Path(VERIFIER).read_bytes() if VERIFIER else None
        local = DevnetWorld(elf, self.source)
        self.address = str(local.pk(local.id))
        self.net = FakeDevnet(local.vm, {self.address: local.build.elf, REHEARSAL: elf or b"verifier"}, self.payer.pubkey(), live.DEVNET_BUDGET)
        for patch in (mock.patch.object(live, "rpc", self.net), mock.patch.object(live, "network", "devnet"),
                      mock.patch.object(live.time, "sleep", lambda _: None)):
            patch.start()
            self.addCleanup(patch.stop)

    def test_the_walk_runs_on_a_faucet_budget(self):
        world = self.live.LiveWorld(self.address, self.payer, self.source)
        with contextlib.redirect_stdout(io.StringIO()):
            self.walk.walk(VERIFIER and Path(VERIFIER).read_bytes(), world)
        refused = sum(r["step"].startswith("refused") for r in world.rows)
        self.assertEqual((len(world.rows) - refused, refused), (18, 28) if VERIFIER else (15, 20))
        self.assertEqual(world.genesis, GENESIS["devnet"])

    def test_another_network_stops_the_run_before_any_transaction(self):
        from native.launchpad_replay import Failed
        self.net.genesis = GENESIS["mainnet-beta"]
        world = self.live.LiveWorld(self.address, self.payer, self.source)
        with self.assertRaisesRegex(Failed, "not the pinned Devnet"):
            world.wallet("alice")
        self.assertEqual(self.net.done, {})

    def test_no_funds_or_other_bytes_stop_the_run(self):
        from solders.keypair import Keypair
        from native.launchpad_replay import Failed
        self.net.programs[self.address] = b"another program"
        payer = Keypair.from_seed(hashlib.sha256(b"s" * 32 + b"payer").digest()).pubkey()
        with mock.patch.object(self.walk, "seed", self.walk.seed):
            with self.assertRaisesRegex(Failed, f"send 13 Devnet SOL to {payer} first"):
                self.live.run(b"s" * 32, self.address, b"verifier", self.source)
            self.net.vm.airdrop(payer, 13 * 10**9)
            with self.assertRaisesRegex(Failed, "on Devnet is not the build"):
                self.live.run(b"s" * 32, self.address, b"verifier", self.source)
        self.assertEqual(self.net.done, {})


if __name__ == "__main__":
    unittest.main()
