"""Replay the exact ELF on a newly launched, loopback-only Agave validator."""
import argparse
import base64
import hashlib
import json
import os
from pathlib import Path
import random
import re
import socket
import struct
import subprocess
import tempfile
import time
import urllib.error
import urllib.request

PIN = "584fc5e5b9f58f9c58af1e13a44e0c3601194346b172a7ac8377ceb351fcd147"


def rpc(port, method, *params):
    if method not in {"getHealth", "getVersion", "getGenesisHash", "getAccountInfo",
                      "getLatestBlockhash", "simulateTransaction"}:
        raise ValueError("unexpected RPC method")
    req = urllib.request.Request(
        f"http://127.0.0.1:{port}", json.dumps({"jsonrpc": "2.0", "id": 1,
            "method": method, "params": params}).encode(),
        {"Content-Type": "application/json"})
    opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
    with opener.open(req, timeout=8) as response:
        reply = json.load(response)
    if "error" in reply:
        raise RuntimeError(f"{method}: {reply['error']}")
    return reply["result"]


def fixtures():
    top = (1 << 64) - 1
    values = [(100, 30, 70), (100, 101, 0), (100, 30, 71), (0, 0, 0),
              (0, 1, 0), (top, top, 0), (top, 0, top), (top, 1, top - 1)]
    rng = random.Random(316)
    for _ in range(64):
        b = rng.getrandbits(64)
        a = rng.randrange(b + 1)
        values.extend([(b, a, b - a), (b, a, (b - a + 1) & top)])
    return [(struct.pack("<QQQ", b, a, z), a <= b and b - a == z)
            for b, a, z in values] + [(bytes(n), False) for n in (0, 8, 23, 25, 32)]


def main():
    p = argparse.ArgumentParser()
    p.add_argument("--agave-version", choices=("4.3.2", "4.5.2"), default="4.3.2")
    p.add_argument("--validator", required=True)
    p.add_argument("--elf", type=Path, required=True)
    p.add_argument("--rpc-port", type=int, default=18899)
    p.add_argument("--log-dir", type=Path, required=True)
    a = p.parse_args()
    if not a.validator.strip():
        p.error("--validator is empty: install the selected official Agave version on a supported host and pass its executable path")
    validator = Path(a.validator).expanduser().resolve()
    if not validator.is_file() or not os.access(validator, os.X_OK):
        p.error(f"--validator is not an executable file: {validator}")
    elf, logs = a.elf.resolve(), a.log_dir.resolve()
    image = elf.read_bytes()
    if hashlib.sha256(image).hexdigest() != PIN:
        raise SystemExit("Wrong reference ELF; nothing started")
    try:
        version = subprocess.check_output([str(validator), "--version"], text=True, timeout=10)
    except (OSError, subprocess.SubprocessError) as exc:
        p.error(f"could not run --validator: {exc}")
    if not re.match(r"solana-test-validator " + re.escape(a.agave_version) + r"\s", version):
        raise SystemExit("Expected the selected official Agave test validator")
    from solders.hash import Hash
    from solders.instruction import Instruction
    from solders.message import Message
    from solders.pubkey import Pubkey
    from solders.transaction import Transaction
    port = a.rpc_port
    if not 1024 <= port <= 65534:
        raise SystemExit("Choose an unprivileged RPC port with an adjacent websocket port")
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", port))
    # Public keys suffice to seed local genesis and simulate unsigned messages.
    payer, program = Pubkey.new_unique(), Pubkey.new_unique()
    logs.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix="crust-agave-", dir=logs) as tmp:
        root = Path(tmp)
        logname = logs / ("validator-" + root.name + ".log")
        with logname.open("w", encoding="utf-8") as log:
            child = subprocess.Popen([str(validator), "--ledger", str(root / "ledger"),
                "--bind-address", "127.0.0.1", "--rpc-port", str(port),
                "--faucet-port", "19900", "--dynamic-port-range", "20000-20100",
                "--mint", str(payer), "--bpf-program", str(program), str(elf)],
                cwd=root, stdout=log, stderr=subprocess.STDOUT)
            try:
                for _ in range(60):
                    if child.poll() is not None:
                        raise RuntimeError(f"validator exited; see {logname}")
                    try:
                        if rpc(port, "getHealth") == "ok":
                            break
                    except (OSError, RuntimeError):
                        pass
                    time.sleep(1)
                else:
                    raise RuntimeError(f"health timed out; see {logname}")
                version_rpc = rpc(port, "getVersion")
                if version_rpc.get("solana-core") != a.agave_version:
                    raise RuntimeError("unexpected local RPC version")
                genesis = rpc(port, "getGenesisHash")
                loader = Pubkey.from_string("BPFLoaderUpgradeab1e11111111111111111111111")
                programdata, _ = Pubkey.find_program_address([bytes(program)], loader)
                acc = rpc(port, "getAccountInfo", str(program), {"encoding": "base64"})["value"]
                if (not acc or not acc["executable"] or acc["owner"] != str(loader)
                        or base64.b64decode(acc["data"][0], validate=True)
                        != struct.pack("<I", 2) + bytes(programdata)):
                    raise RuntimeError("unexpected genesis Program account")
                payload = rpc(port, "getAccountInfo", str(programdata), {"encoding": "base64"})["value"]
                if not payload or payload["executable"] or payload["owner"] != str(loader):
                    raise RuntimeError("unexpected genesis ProgramData account")
                raw = base64.b64decode(payload["data"][0], validate=True)
                if len(raw) < 45 or raw[:4] != struct.pack("<I", 3) or raw[45:] != image:
                    raise RuntimeError("genesis ProgramData does not contain the exact ELF")
                cases = fixtures()
                max_units = 0
                for idx, (data, accept) in enumerate(cases):
                    bh = Hash.from_string(rpc(port, "getLatestBlockhash")["value"]["blockhash"])
                    message = Message.new_with_blockhash([Instruction(program, data, [])], payer, bh)
                    tx = Transaction.new_unsigned(message)
                    result = rpc(port, "simulateTransaction", base64.b64encode(bytes(tx)).decode(),
                                 {"encoding": "base64", "sigVerify": False})["value"]
                    expected = None if accept else {"InstructionError": [0, {"Custom": 1}]}
                    if result["err"] != expected:
                        raise RuntimeError(f"case {idx}: expected {expected}, got {result['err']}")
                    max_units = max(max_units, result.get("unitsConsumed") or 0)
                print(json.dumps({"schema": "crust/agave-replay/v1", "agave": version_rpc,
                    "genesis": genesis, "elf_sha256": PIN, "cases": len(cases),
                    "matched": len(cases), "max_units_consumed": max_units,
                    "mode": "unsigned-loopback-simulation"}, indent=2))
            finally:
                # Keep the validator's diagnostics without retaining its entire ledger.
                validator_log = root / "ledger" / "validator.log"
                child.terminate()
                try:
                    child.wait(timeout=8)
                except subprocess.TimeoutExpired:
                    child.kill()
                    child.wait()
                if validator_log.is_file():
                    with logname.open("ab") as dest, validator_log.open("rb") as src:
                        src.seek(max(0, validator_log.stat().st_size - 128 * 1024))
                        dest.write(src.read())


if __name__ == "__main__":
    main()
