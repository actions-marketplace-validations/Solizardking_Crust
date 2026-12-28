"""Replay all lifecycle cases on an isolated, stock Agave test validator."""
import argparse
import base64
import hashlib
import json
from pathlib import Path
import re
import struct
import subprocess
import tempfile
import time
import urllib.request

from solders.account import Account
from solders.hash import Hash
from solders.keypair import Keypair
from solders.pubkey import Pubkey

from native.token_lifecycle import build, replay

PIN = "b47a59494be324c71f6ddfa15d54e76e1d00f21e576dd361f3122a61108673a3"
LOADER = Pubkey.from_string("BPFLoaderUpgradeab1e11111111111111111111111")
FINAL = {"commitment": "finalized"}
CONFIRMED = {"commitment": "confirmed"}
FINALITY_TIMEOUT = 150


class Loopback:
    def __init__(self, port):
        self.url = f"http://127.0.0.1:{port}"
        self.client = urllib.request.build_opener(urllib.request.ProxyHandler({}), NoRedirect())
        self.signatures = []
        self.blockhash = None

    def call(self, method, *params):
        req = urllib.request.Request(self.url, json.dumps(dict(jsonrpc="2.0", id=1,
                                     method=method, params=params)).encode(),
                                     {"Content-Type": "application/json"})
        with self.client.open(req, timeout=8) as f:
            reply = json.load(f)
        if "error" in reply:
            raise RuntimeError((method, reply["error"]))
        return reply["result"]

    def get_account(self, key):
        val = self.call("getAccountInfo", str(key), dict(FINAL, encoding="base64"))["value"]
        if val is None:
            return None
        return Account(val["lamports"], base64.b64decode(val["data"][0], validate=True),
                       Pubkey.from_string(val["owner"]), val["executable"], val["rentEpoch"])

    def minimum_balance_for_rent_exemption(self, size):
        return self.call("getMinimumBalanceForRentExemption", size, FINAL)

    def expire_blockhash(self):
        deadline = time.monotonic() + 20
        while time.monotonic() < deadline:
            new = Hash.from_string(self.call("getLatestBlockhash", CONFIRMED)["value"]["blockhash"])
            if new != self.blockhash:
                self.blockhash = new
                return
            time.sleep(0.25)
        raise RuntimeError("validator did not produce a fresh confirmed blockhash")

    def latest_blockhash(self):
        return self.blockhash

    def send_transaction(self, tx):
        sig = self.call("sendTransaction", base64.b64encode(bytes(tx)).decode(),
                        dict(encoding="base64", skipPreflight=True, preflightCommitment="confirmed", maxRetries=20))
        if sig != str(tx.signatures[0]):
            raise RuntimeError("RPC returned a different signature")
        deadline = time.monotonic() + FINALITY_TIMEOUT
        status = None
        while time.monotonic() < deadline:
            status = self.call("getSignatureStatuses", [sig])["value"][0]
            if status and status["confirmationStatus"] == "finalized":
                self.signatures.append(dict(signature=sig, slot=status["slot"], err=status["err"]))
                return status
            time.sleep(0.4)
        confirmed = self.call("getSlot", CONFIRMED)
        finalized = self.call("getSlot", FINAL)
        raise RuntimeError(f"local transaction did not finalize: {sig}; "
                           f"status={status!r}; confirmed_slot={confirmed}; "
                           f"finalized_slot={finalized}")


class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--agave-version", choices=("4.3.2", "4.5.2"), default="4.3.2")
    p.add_argument("--validator", type=Path, required=True)
    p.add_argument("--log-dir", type=Path, required=True)
    p.add_argument("--rpc-port", type=int, default=18899)
    args = p.parse_args()
    validator, logs = args.validator.expanduser().resolve(), args.log_dir.resolve()
    if not 1024 <= args.rpc_port <= 65534:
        p.error("use an unprivileged port below 65535")
    if not validator.is_file():
        p.error("pass the official solana-test-validator executable")
    version = subprocess.check_output([str(validator), "--version"], text=True, timeout=10)
    if not re.match(r"solana-test-validator " + re.escape(args.agave_version) + r"\s", version):
        p.error("expected the selected official Agave test validator")
    elf = build()
    if hashlib.sha256(elf).hexdigest() != PIN:
        p.error("lifecycle ELF drift; nothing started")
    payer, pid = Keypair(), Keypair().pubkey()
    vm = Loopback(args.rpc_port)
    logs.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix="ctc1-agave-", dir=logs) as temp:
        root = Path(temp)
        so = root/"lifecycle.so"
        so.write_bytes(elf)
        with (logs/(root.name+".log")).open("x") as log:
            child = subprocess.Popen([str(validator), "--ledger", str(root/"ledger"),
                "--bind-address", "127.0.0.1", "--rpc-port", str(args.rpc_port),
                "--faucet-port", "19900", "--dynamic-port-range", "20000-20100",
                "--mint", str(payer.pubkey()), "--bpf-program", str(pid), str(so)],
                cwd=root, stdout=log, stderr=subprocess.STDOUT)
            try:
                for _ in range(150):
                    if child.poll() is not None:
                        raise RuntimeError("validator exited; see its log")
                    try:
                        if (vm.call("getHealth") == "ok" and vm.call("getSlot", FINAL) > 0
                                and vm.get_account(payer.pubkey())):
                            break
                    except (OSError, RuntimeError):
                        pass
                    time.sleep(1)
                else:
                    raise RuntimeError("validator not healthy")
                rpc_version = vm.call("getVersion")
                if rpc_version.get("solana-core") != args.agave_version:
                    raise RuntimeError("validator RPC version mismatch")
                data, _ = Pubkey.find_program_address([bytes(pid)], LOADER)
                program, programdata = vm.get_account(pid), vm.get_account(data)
                if (not program or program.owner != LOADER or not program.executable or
                    program.data != struct.pack("<I", 2) + bytes(data) or not programdata or
                    programdata.owner != LOADER or programdata.executable or
                    programdata.data[:4] != struct.pack("<I", 3) or programdata.data[45:] != elf):
                    raise RuntimeError("local validator did not load exact ELF")
                receipt = replay(elf, session=(vm,pid,payer))
                print(json.dumps(dict(schema="crust/ctc1-lifecycle-agave/v1", local_only=True,
                    devnet=False, agave=rpc_version, program_id=str(pid), elf_sha256=PIN,
                    elf_bytes=len(elf), exact_programdata_match=True,
                    token_accounts_injected=False, **receipt, transactions=vm.signatures), indent=2))
            finally:
                child.terminate()
                try:
                    child.wait(timeout=8)
                except subprocess.TimeoutExpired:
                    child.kill()
                    child.wait()
                inner = root/"ledger"/"validator.log"
                if inner.is_file():
                    with inner.open() as f:
                        log.write(f.read()[-131072:])


if __name__ == "__main__":
    main()
