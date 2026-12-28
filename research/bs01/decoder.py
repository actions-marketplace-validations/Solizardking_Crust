"""Read-only host for BS-01. No account access or input file loader."""
from dataclasses import dataclass
from pathlib import Path

from compiler.interp import call, load_module

SOURCE = Path(__file__).with_name("snapshot.crust").read_text(encoding="utf-8")
MODULE = load_module(SOURCE)


def native(name, *args):
    return call(MODULE, name, *args)


@dataclass(frozen=True)
class Snapshot:
    epoch: int
    total_stake: int
    supermajority_index: int
    ag_slow_index: int
    ag_fast_index: int
    stakes: tuple[int, ...]
    addresses: tuple[bytes, ...]
    padding: int = 0


def decode(data: bytes, run=native) -> Snapshot:
    """Decode the layout only. Indices are retained verbatim."""
    if not isinstance(data, bytes):
        raise TypeError("expected immutable bytes")
    if len(data) < 24:
        raise ValueError("short header")
    n = run("le16", *data[16:18])
    end = run("used_bytes", n)
    if end > len(data):
        raise ValueError("short array region")
    if any(memoryview(data)[end:]):
        raise ValueError("nonzero padding")
    stakes, addresses = [], []
    for i in range(n):
        s = run("stake_offset", n, i)
        a = run("address_offset", n, i)
        stakes.append(run("le64", *data[s:s + 8]))
        addresses.append(data[a:a + 32])
    return Snapshot(
        run("le64", *data[:8]), run("le64", *data[8:16]),
        run("le16", *data[18:20]), run("le16", *data[20:22]),
        run("le16", *data[22:24]), tuple(stakes), tuple(addresses), len(data) - end,
    )


def check_fixture(x: Snapshot) -> None:
    """Optional local consistency checks, separate from wire decoding."""
    if not x.stakes and any((x.epoch, x.supermajority_index, x.ag_slow_index, x.ag_fast_index)):
        raise ValueError("expected zeroed skipped fixture")
    if sum(x.stakes) != x.total_stake or 0 in x.stakes:
        raise ValueError("invalid stake total or zero entry")
    if len(set(x.addresses)) != len(x.stakes):
        raise ValueError("duplicate address")
    keys = [(-stake, addr) for stake, addr in zip(x.stakes, x.addresses, strict=True)]
    if keys != sorted(keys):
        raise ValueError("noncanonical order")
