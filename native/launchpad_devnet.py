#!/usr/bin/env python3
"""Prepare the launchpad for Solana Devnet and rehearse it locally. No key, no network, no transaction.

    python3 -m native.launchpad_devnet --verifier PATH [--verifier-address ADDRESS] [--out-dir DIR]

The launchpad accepts verdicts from one verifier address, so Devnet needs its own copy of the source. This writes
that copy with ADDRESS in it, compiles it, and runs the whole walk in LiteSVM against the Devnet verifier, with
signatures made for Devnet. ADDRESS is public: never pass a key or a key file. Without it, a made-up address that
nobody holds a key for is used, which is only good for the rehearsal. See examples/launchpad/DEVNET.md.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import re
from pathlib import Path

from compiler.program import address_bytes
from crustcli.solana_ops import GENESIS, _b58encode

from .launchpad_replay import SOURCE, Failed, seed
from .launchpad_walk import World, run

# Graduation needs at least 6.1 SOL raised. The EdgeNet walk raises 85, which no Devnet faucet gives out.
TARGET, FILL = 61 * 10**8, 6 * 10**9
VERDICT = re.compile(r'account Verdict from "([^"]*)"')
RECEIPT = SOURCE.parent / "pq-verifier/receipts/devnet.json"
REHEARSAL = _b58encode(seed("devnet rehearsal: nobody holds this key"))


def devnet_source(address):
    """launchpad.crust with only the verifier's address changed."""
    try:
        raw = address_bytes(address)
    except Exception:
        raw = None
    if not raw or len(raw) != 32:
        raise Failed("the verifier address is not a Solana address")
    source, count = VERDICT.subn(f'account Verdict from "{address}"', SOURCE.read_text(encoding="utf-8"))
    if count != 1:
        raise Failed("launchpad.crust must name the verifier exactly once")
    check_source(source)
    return source


def check_source(source):
    """Refuse anything but launchpad.crust with another verifier address."""
    original = SOURCE.read_text(encoding="utf-8")
    if VERDICT.sub("", source) != VERDICT.sub("", original):
        raise Failed("this source is not launchpad.crust with another verifier address")
    if VERDICT.findall(source) == VERDICT.findall(original):
        raise Failed("this source names the EdgeNet verifier, whose key was thrown away")


def check_verifier(elf):
    want = json.loads(RECEIPT.read_text(encoding="utf-8"))
    if want["genesis"] != GENESIS["devnet"] or hashlib.sha256(elf).hexdigest() != want["sha256"]:
        raise Failed("the verifier is not the pinned Devnet build")


class DevnetWorld(World):
    genesis, target, fill = GENESIS["devnet"], TARGET, FILL


def rehearse(verifier, address=REHEARSAL):
    """(source, ELF, receipt) for a launchpad that trusts the verifier at ``address``."""
    check_verifier(verifier)
    source = devnet_source(address)
    world = DevnetWorld(verifier, source)
    row = run(verifier, world, source)
    row.update(schema="crust/launchpad-devnet-rehearsal/v1", intended_network="solana-devnet", verifier_address=address,
               rehearsal_address=address == REHEARSAL, target_lamports=TARGET,
               program_bytes={"launchpad": len(world.build.elf), "verifier": len(verifier)})
    return source, world.build.elf, row


def main():
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--verifier", required=True, help="crust_launch_verifier.so, built for Devnet")
    ap.add_argument("--verifier-address", default=REHEARSAL, help="the public address the verifier will have")
    ap.add_argument("--out-dir")
    args = ap.parse_args()
    try:
        source, elf, row = rehearse(Path(args.verifier).read_bytes(), args.verifier_address)
    except Failed as error:
        raise SystemExit(f"stopped: {error}") from None
    if args.out_dir:
        out = Path(args.out_dir)
        out.mkdir(parents=True, exist_ok=True)
        (out / "launchpad.crust").write_text(source, encoding="utf-8")
        (out / "launchpad.so").write_bytes(elf)
        (out / "rehearsal.json").write_text(json.dumps(row, indent=1) + "\n", encoding="utf-8")
    print(f"{row['passed']} steps passed, {row['refused']} attacks refused, locally. Nothing was deployed.")
    print(f"launchpad {row['elf_sha256']}\nverifier  {row['verifier_sha256']}")
    if row["rehearsal_address"]:
        print("This used a made-up verifier address. Do not deploy it: pass --verifier-address first.")


if __name__ == "__main__":
    main()
