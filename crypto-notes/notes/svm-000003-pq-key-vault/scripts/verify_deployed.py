#!/usr/bin/env python3
"""Compare a deployed program with a local ELF. Read-only: no key, nothing sent.

    python3 scripts/verify_deployed.py CLUSTER PROGRAM_ID ELF [--final]

Exits 0 only if the RPC serves CLUSTER, the bytes at finalized commitment are
exactly ELF (then zero padding), and, with --final, nobody can upgrade it.
CLUSTER is mainnet-beta or devnet; RPC_URL overrides the public endpoint.
"""
import base64
import hashlib
import json
import os
import sys
import urllib.request

CLUSTERS = {
    "mainnet-beta": ("https://api.mainnet-beta.solana.com", "5eykt4UsFv8P8NJdTREpY1vzqKqZKvdpKuc147dw2N9d"),
    "devnet": ("https://api.devnet.solana.com", "EtWTRABZaYq6iMfeYKouRu166VU2xqa1wcaWoxPkrZBG"),
}
LOADER = "BPFLoaderUpgradeab1e11111111111111111111111"
B58 = "123456789ABCDEFGHJKLMNPQRSTUVWXYZabcdefghijkmnopqrstuvwxyz"


def b58(data):
    n, out = int.from_bytes(data, "big"), ""
    while n:
        n, i = divmod(n, 58)
        out = B58[i] + out
    return "1" * (len(data) - len(data.lstrip(b"\0"))) + out


def main():
    args = [a for a in sys.argv[1:] if a != "--final"]
    if len(args) != 3 or args[0] not in CLUSTERS:
        sys.exit(__doc__)
    cluster, program, path = args
    url, genesis = CLUSTERS[cluster]
    url = os.environ.get("RPC_URL") or url

    def rpc(method, params):
        body = json.dumps({"jsonrpc": "2.0", "id": 1, "method": method, "params": params}).encode()
        req = urllib.request.Request(url, body, {"content-type": "application/json"})
        with urllib.request.urlopen(req, timeout=30) as r:
            return json.load(r)["result"]

    def account(address):
        r = rpc("getAccountInfo", [address, {"encoding": "base64", "commitment": "finalized"}])
        if r["value"] is None:
            sys.exit(f"FAIL: no account at {address}")
        return r["value"]["owner"], base64.b64decode(r["value"]["data"][0]), r["context"]["slot"]

    with open(path, "rb") as f:
        elf = f.read()
    if rpc("getGenesisHash", []) != genesis:
        sys.exit(f"FAIL: the RPC does not serve {cluster}")
    owner, data, _ = account(program)
    if owner != LOADER or data[:4] != b"\2\0\0\0":
        sys.exit("FAIL: not an upgradeable-loader program")
    _, data, slot = account(b58(data[4:36]))
    deployed, authority = data[45:], b58(data[13:45]) if data[12] else None
    print(f"{cluster} {program} at slot {slot}")
    print(f"  local ELF   {hashlib.sha256(elf).hexdigest()} ({len(elf)} bytes)")
    print(f"  authority   {authority or 'none: immutable'}")
    if deployed[:len(elf)] != elf or any(deployed[len(elf):]):
        sys.exit("FAIL: the deployed bytes differ")
    print("  deployed bytes match")
    if "--final" in sys.argv and authority:
        sys.exit("FAIL: the program can still be upgraded")


if __name__ == "__main__":
    main()
