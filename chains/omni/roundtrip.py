"""Crustacean fixture transport: an offline mesh, not an authenticated network adapter.

Every chain runs an inbox compiled from the same `chain omni;` admission rule.
A frame carries the source and destination chain, the emitter and receiver
identities, a sequence number and a u64 value. The transport verdict is a
fixture input: no light client, bridge, signature or RPC is involved.
"""
from dataclasses import dataclass
from itertools import permutations
from pathlib import Path
import struct

from compiler import ast_nodes as A
from compiler.interp import call
from compiler.spec import check_spec, parse_spec_source

# Fixture-local identifiers, not Wormhole or CAIP chain IDs.
ETHEREUM, SOLANA, BITCOIN, ZCASH, CARDANO = 1, 2, 3, 4, 5
NAMES = {SOLANA: "solana", BITCOIN: "bitcoin", ETHEREUM: "ethereum", ZCASH: "zcash", CARDANO: "cardano"}
# Synthetic identities shaped like each chain's native width, left-padded to 32 bytes:
# a 32-byte account key, an x-only Taproot key, a 20-byte address, a 32-byte shielded
# receiver tag and a 28-byte payment key hash.
PARTICIPANTS = {
    SOLANA: b"S" * 32,
    BITCOIN: b"B" * 32,
    ETHEREUM: b"\0" * 12 + b"E" * 20,
    ZCASH: b"Z" * 32,
    CARDANO: b"\0" * 4 + b"C" * 28,
}
FORMAT = struct.Struct(">4sBB32s32sQQ")
MAGIC = b"CR01"


@dataclass(frozen=True)
class Message:
    source: int
    destination: int
    emitter: bytes
    receiver: bytes
    sequence: int
    value: int

    def encode(self):
        return FORMAT.pack(MAGIC, self.source, self.destination, self.emitter,
                           self.receiver, self.sequence, self.value)

    @classmethod
    def decode(cls, data):
        if type(data) is not bytes or len(data) != FORMAT.size:
            raise ValueError("invalid fixture frame length")
        magic, source, destination, emitter, receiver, sequence, value = FORMAT.unpack(data)
        if (magic != MAGIC or source not in PARTICIPANTS or destination not in PARTICIPANTS
                or source == destination or sequence == 0):
            raise ValueError("invalid fixture frame header")
        return cls(source, destination, emitter, receiver, sequence, value)


def frame(source, destination, sequence, value):
    return Message(source, destination, PARTICIPANTS[source], PARTICIPANTS[destination],
                   sequence, value).encode()


class OfflineInbox:
    def __init__(self, chain, spec_path):
        spec = check_spec(parse_spec_source(Path(spec_path).read_text(encoding="utf-8")))
        if spec.chain != NAMES[chain]:
            raise ValueError("wrong compiled model for inbox")
        self.rules = A.Module(items=spec.helpers)
        self.chain = chain
        self.consumed = set()
        self.inbox = []

    def receive(self, raw, *, fixture_verdict):
        if type(fixture_verdict) is not bool:
            raise ValueError("fixture verdict must be Boolean")
        msg = Message.decode(raw)
        replay_key = (msg.source, msg.emitter, msg.sequence)
        allowed = call(self.rules, "admit", fixture_verdict,
                       msg.emitter == PARTICIPANTS[msg.source],
                       msg.destination == self.chain and msg.receiver == PARTICIPANTS[self.chain],
                       replay_key in self.consumed)
        if allowed is True:
            self.consumed.add(replay_key)
            self.inbox.append((msg.source, msg.value))
        return allowed


def inboxes(bundle):
    root = Path(bundle)
    return {c: OfflineInbox(c, root/name/"message.crust") for c, name in NAMES.items()}


def run_demo(bundle):
    boxes = inboxes(bundle)
    sol, eth = boxes[SOLANA], boxes[ETHEREUM]
    outbound, ack = frame(SOLANA, ETHEREUM, 1, 42), frame(ETHEREUM, SOLANA, 1, 42)
    if eth.receive(outbound, fixture_verdict=False):
        raise RuntimeError("unverified message accepted")
    if not eth.receive(outbound, fixture_verdict=True):
        raise RuntimeError("valid outbound fixture rejected")
    if eth.receive(outbound, fixture_verdict=True):
        raise RuntimeError("replay accepted")
    if not sol.receive(ack, fixture_verdict=True):
        raise RuntimeError("valid acknowledgement rejected")
    # The mesh: every ordered pair of the five chains, one fresh sequence each.
    delivered = refused = 0
    for seq, (src, dst) in enumerate(permutations(sorted(NAMES), 2), start=2):
        raw = frame(src, dst, seq, 1000 * src + dst)
        for chain, box in boxes.items():
            ok = box.receive(raw, fixture_verdict=True)
            if ok != (chain == dst):
                raise RuntimeError(f"{NAMES[src]}->{NAMES[dst]} misrouted at {NAMES[chain]}")
            delivered += ok
            refused += not ok
        if boxes[dst].receive(raw, fixture_verdict=True):
            raise RuntimeError("mesh replay accepted")
    # A ring carries one value Solana -> Bitcoin -> Ethereum -> Zcash -> Cardano -> Solana.
    ring, value = [SOLANA, BITCOIN, ETHEREUM, ZCASH, CARDANO, SOLANA], 7
    for hop, (src, dst) in enumerate(zip(ring, ring[1:]), start=100):
        if not boxes[dst].receive(frame(src, dst, hop, value), fixture_verdict=True):
            raise RuntimeError("ring hop rejected")
        value = boxes[dst].inbox[-1][1] + 1
    return {"mode": "offline-fixture", "protocol": "crustacean/fixture-v1", "wire_bytes": len(outbound),
            "chains": [NAMES[c] for c in sorted(NAMES)],
            "solana_to_ethereum": [v for s, v in eth.inbox if s == SOLANA][:1],
            "ethereum_to_solana": [v for s, v in sol.inbox if s == ETHEREUM][:1],
            "mesh_pairs": delivered, "misroutes_refused": refused, "ring_value": value - 1,
            "replay_rejected": True, "on_chain": False}


if __name__ == "__main__":
    import argparse
    import json
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("bundle", type=Path)
    print(json.dumps(run_demo(p.parse_args().bundle), sort_keys=True))
