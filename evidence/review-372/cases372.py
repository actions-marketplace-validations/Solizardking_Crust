"""Uncovered-case checks for the Bitcoin policy model (issue #372 review).

Run from the repository root at the pinned commit, with an official Bitcoin
Core binary:

    python3 evidence/review-372/cases372.py --bitcoind /path/to/bitcoind \
        --out evidence/review-372/results.json

It starts its own private regtest node (no connections, worthless coins,
deterministic test keys from bitcoin.core_check) and asks Core about spends
that bitcoin/core_check.py cannot build: other sighash types (BIP 143),
multi-input transactions, a wait of 1000 blocks actually aged, non-minimal
branch selectors, a non-empty CHECKMULTISIG dummy (BIP 147), sequence
disable/type flags (BIP 68/112), a version-3 transaction, and a near-limit
policy. Each case records the expected verdict, Core's consensus verdict
(generateblock without submitting the block), Core's relay verdict
(testmempoolaccept), the transaction id, and what the Lean model says by its
definitions in bitcoin/BitcoinPolicy.lean (the model is not re-run here;
`chk` is taken as "Core's signature check accepts this signature for this
key and this spend", exactly as the theory states it).

Exit status is non-zero if any case differs from its expected verdict.
"""
import argparse
import hashlib
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from bitcoin import core_check as cc
from bitcoin import policy as compiler

VALUE, FEE, ANYONE = cc.VALUE, cc.FEE, cc.ANYONE
ALL, NONE, SINGLE, ACP = 0x01, 0x02, 0x03, 0x80
ZERO32 = b"\0" * 32


def digest143(inputs, index, code, outputs, version, sighash):
    """BIP 143 signature hash for any sighash type.

    inputs: list of (outpoint, sequence). core_check.digest is the special
    case of one input and SIGHASH_ALL.
    """
    base, anyone = sighash & 0x1F, bool(sighash & ACP)
    hash_prevouts = ZERO32 if anyone else cc.twice(b"".join(c for c, _ in inputs))
    if anyone or base in (NONE, SINGLE):
        hash_sequence = ZERO32
    else:
        hash_sequence = cc.twice(b"".join(cc.le(s, 4) for _, s in inputs))
    if base == ALL:
        hash_outputs = cc.twice(b"".join(outputs))
    elif base == SINGLE and index < len(outputs):
        hash_outputs = cc.twice(outputs[index])
    else:  # SIGHASH_NONE, or SINGLE with no output at this index
        hash_outputs = ZERO32
    coin, sequence = inputs[index]
    return cc.twice(cc.le(version, 4) + hash_prevouts + hash_sequence + coin
                    + cc.sized(code) + cc.le(VALUE, 8) + cc.le(sequence, 4)
                    + hash_outputs + cc.le(0, 4) + cc.le(sighash, 4))


def sign_as(secret, digest, sighash):
    return cc.sign(secret, digest)[:-1] + bytes([sighash])  # core_check.sign appends SIGHASH_ALL


def build_tx(inputs, outputs, witnesses, version=2):
    """Segwit transaction. inputs: [(outpoint, sequence)], witnesses per input."""
    vin = cc.size(len(inputs)) + b"".join(c + b"\0" + cc.le(s, 4) for c, s in inputs)
    vout = cc.size(len(outputs)) + b"".join(outputs)
    stripped = cc.le(version, 4) + vin + vout + cc.le(0, 4)
    full = (cc.le(version, 4) + b"\0\1" + vin + vout
            + b"".join(cc.size(len(w)) + b"".join(map(cc.sized, w)) for w in witnesses)
            + cc.le(0, 4))
    txid = cc.twice(stripped)[::-1].hex()
    return full, (txid, cc.twice(full)[::-1].hex())  # txid, wtxid


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--bitcoind", required=True)
    parser.add_argument("--out", type=Path)
    args = parser.parse_args()

    sources = {
        "single": "bitcoin policy single;\nkey owner;\nspend now { signed by owner; }\n",
        "vault1000": ("bitcoin policy vault1000;\nkey owner;\nkey backup;\n"
                      "spend now { signed by owner; }\n"
                      "spend recover { signed by backup; after 1000 blocks; }\n"),
        "multi": ("bitcoin policy multi;\nkey a;\nkey b;\nkey c;\n"
                  "spend m { signed by 2 of (a, b, c); }\n"),
        "choice": ("bitcoin policy choice;\nkey owner;\nkey backup;\n"
                   "spend first { signed by owner; }\nspend second { signed by backup; }\n"),
        "big": ("bitcoin policy big;\n" + "".join(f"key k{i};\n" for i in range(15))
                + "".join(f"spend w{w} {{ signed by 1 of ({', '.join(f'k{i}' for i in range(15))}); }}\n"
                          for w in range(6))),
    }
    built = {name: cc.prepare(src)[0] for name, src in sources.items()}
    pol = {name: b[0] for name, b in built.items()}
    code = {name: b[1] for name, b in built.items()}
    sec = {name: b[2] for name, b in built.items()}

    core = cc.Core(args.bitcoind)
    rows = []
    try:
        core.next = 1
        core.mine(110)
        # a 16-of-16 script built directly: the compiler refuses more than 15 keys
        raw16_keys = {f"m{i}": cc.public(cc.secret(f"m{i}")) for i in range(16)}
        raw16 = compiler._code(compiler.Way("raw", tuple(raw16_keys), 16, 0), raw16_keys)
        names = ["single", "single", "vault1000", "multi", "choice", "big"]
        coins = cc.fund(core, [code[n] for n in names] + [raw16])
        coin = dict(zip(["single1", "single2", "vault", "multi", "choice", "big", "raw16"], coins))
        fund_height = core("getblockcount")

        def record(case, what, tx, ids, expect, model, expect_relay=None):
            said = core.verdict(tx)
            relay = core("testmempoolaccept", [tx.hex()], 0)[0]
            row = {"case": case, "what": what, "height": core("getblockcount"),
                   "txid": ids[0], "wtxid": ids[1], "expected": expect,
                   "core_consensus": "accepted" if said == "accepted" else "rejected",
                   "core_reason": None if said == "accepted" else cc.reason(said),
                   "core_relay_allowed": relay["allowed"],
                   "core_relay_reason": relay.get("reject-reason"),
                   "model": model}
            row["pass"] = row["core_consensus"] == expect and (
                expect_relay is None or relay["allowed"] == expect_relay)
            rows.append(row)
            print(f"{case}: expected {expect}, consensus {row['core_consensus']}"
                  f" ({row['core_reason']}), relay {relay['allowed']}"
                  f" ({relay.get('reject-reason')}), pass={row['pass']}")

        standard = b"\0\x20" + hashlib.sha256(ANYONE).digest()  # P2WSH, so relay rules apply to the spend itself
        out1 = cc.output(VALUE - FEE, standard)
        out2 = cc.output(VALUE // 2, b"\0\x14" + hashlib.sha256(b"someone else").digest()[:20])
        out_big = cc.output(2 * VALUE - FEE, standard)
        seq = 0xFFFFFFFD

        def one(name, coin_name, who, sighash, outputs, version=2, sequence=seq,
                witness_tail=None, way=None, dummy=None):
            inputs = [(coin[coin_name], sequence)]
            sig = sign_as(sec[name][who], digest143(inputs, 0, code[name], outputs, version, sighash), sighash)
            items = compiler.witness(pol[name], way or pol[name].ways[0].name, [sig], code[name])
            if dummy is not None:
                items[0] = dummy
            if witness_tail is not None:  # replace branch selector (second from top)
                items[-2] = witness_tail
            return build_tx(inputs, outputs, [items], version), sig

        # --- sighash types (BIP 143): core_check only ever signs SIGHASH_ALL
        (tx, txid), sig_none = one("single", "single1", "owner", NONE, [out1])
        record("C01", "SIGHASH_NONE signature, output as signed", tx, txid, "accepted",
               "accepts: Spend has no sighash field, chk(owner) is true", True)
        tx, txid = build_tx([(coin["single1"], seq)], [out2],
                            [compiler.witness(pol["single"], "now", [sig_none], code["single"])])
        record("C02", "same SIGHASH_NONE signature, output value and destination substituted",
               tx, txid, "accepted",
               "accepts, identically: the model cannot tell the two spends apart", True)
        (tx, txid), _ = one("single", "single1", "owner", ALL, [out1])
        tx, txid = build_tx([(coin["single1"], seq)], [out2],
                            [compiler.witness(pol["single"], "now",
                                              [sign_as(sec["single"]["owner"],
                                                       digest143([(coin["single1"], seq)], 0,
                                                                 code["single"], [out1], 2, ALL), ALL)],
                                              code["single"])])
        record("C03", "control: SIGHASH_ALL signature, output substituted", tx, txid, "rejected",
               "rejects only if chk is read as bound to this exact spend", False)
        (tx, txid), _ = one("single", "single1", "owner", SINGLE, [out1])
        record("C04", "SIGHASH_SINGLE with a matching output", tx, txid, "accepted",
               "accepts: sighash type not represented", True)

        def two(who1, sighash1, who2, sighash2, outputs):
            inputs = [(coin["single1"], seq), (coin["single2"], seq)]
            wits = []
            for i, (who, sh) in enumerate([(who1, sighash1), (who2, sighash2)]):
                sig = sign_as(cc.secret(who),
                              digest143(inputs, i, code["single"], outputs, 2, sh), sh)
                wits.append(compiler.witness(pol["single"], "now", [sig], code["single"]))
            return build_tx(inputs, outputs, wits)

        tx, txid = two("owner", ALL, "owner", SINGLE, [out_big])
        record("C05", "two inputs, second SIGHASH_SINGLE with no output at its index "
                      "(BIP 143 hashes zero bytes for the outputs)", tx, txid, "accepted",
               "no multi-input notion: each input's script accepts on its own", True)
        (tx, txid), sig_acp = one("single", "single1", "owner", ALL | ACP, [out1])
        record("C06a", "SIGHASH_ALL|ANYONECANPAY, one input", tx, txid, "accepted",
               "accepts: sighash type not represented", True)
        inputs = [(coin["single1"], seq), (coin["single2"], seq)]
        sig2 = sign_as(sec["single"]["owner"],
                       digest143(inputs, 1, code["single"], [out1], 2, ALL), ALL)
        tx, txid = build_tx(inputs, [out1],
                            [compiler.witness(pol["single"], "now", [sig_acp], code["single"]),
                             compiler.witness(pol["single"], "now", [sig2], code["single"])])
        record("C06b", "the C06a ANYONECANPAY signature reused after a second input was added",
               tx, txid, "accepted", "accepts, identically to C06a", True)

        # --- multi-input
        tx, txid = two("owner", ALL, "owner", ALL, [out_big])
        record("C07", "two inputs, both coins the same policy, both signed by owner",
               tx, txid, "accepted", "each input accepts separately; the model has no joint statement", True)
        tx, txid = two("owner", ALL, "backup", ALL, [out_big])
        record("C08", "two inputs, second signed by backup, who is not in the policy",
               tx, txid, "rejected", "second input rejects: chk(backup signature, owner key) is false", False)

        # --- CHECKMULTISIG dummy and signature order (BIP 147)
        def multi_case(sigs, dummy):
            inputs = [(coin["multi"], seq)]
            signed = [sign_as(sec["multi"][k],
                              digest143(inputs, 0, code["multi"], [out1], 2, ALL), ALL) for k in sigs]
            items = compiler.witness(pol["multi"], "m", signed, code["multi"])
            items[0] = dummy
            return build_tx(inputs, [out1], [items])

        tx, txid = multi_case(["a", "b"], b"")
        record("C09", "control: 2-of-3, empty dummy element", tx, txid, "accepted",
               "accepts: step checkMultiSig requires the dummy to be []", True)
        tx, txid = multi_case(["a", "b"], b"\x01")
        record("C10", "2-of-3, non-empty dummy element (BIP 147 NULLDUMMY)", tx, txid, "rejected",
               "rejects: dummy must be [] (BitcoinPolicy.lean step, checkMultiSig)", False)
        tx, txid = multi_case(["b", "a"], b"")
        record("C11", "2-of-3, signatures in the wrong order", tx, txid, "rejected",
               "rejects: multi walks the keys once, order matters", False)

        # --- branch selector encodings (truthy / MINIMALIF)
        (tx, txid), _ = one("choice", "choice", "backup", ALL, [out1], way="second",
                            witness_tail=b"\x80")
        record("C12", "selector is minus zero (0x80), backup way", tx, txid, "accepted",
               "accepts: truthy [128] is false, so the second way is picked", False)
        (tx, txid), _ = one("choice", "choice", "owner", ALL, [out1], way="first",
                            witness_tail=b"\x01\x00")
        record("C13", "selector is non-minimal true (0x0100), owner way", tx, txid, "accepted",
               "accepts: truthy [1, 0] is true", False)
        (tx, txid), _ = one("choice", "choice", "owner", ALL, [out1], way="first",
                            witness_tail=b"\x02")
        record("C14", "selector is 0x02, owner way", tx, txid, "accepted",
               "accepts: truthy [2] is true", False)

        # --- near-limit policy: 6 ways of 1-of-15
        (tx, txid), _ = one("big", "big", "k0", ALL, [out1], way="w0")
        record("C15", f"6 ways of 1-of-15, {len(code['big'])}-byte witness script, first way",
               tx, txid, "accepted", "accepts; Compiled size bound is 3600 bytes", True)

        # --- stack element size and the 15-key limit: consensus vs relay
        (tx, txid), _ = one("choice", "choice", "owner", ALL, [out1], way="first",
                            witness_tail=b"\x01" + b"\0" * 519)
        record("C16", "selector is a 520-byte truthy element, owner way", tx, txid, "accepted",
               "accepts: truthy has no length limit in the model", False)
        (tx, txid), _ = one("choice", "choice", "owner", ALL, [out1], way="first",
                            witness_tail=b"\x01" + b"\0" * 520)
        record("C17", "selector is a 521-byte truthy element, owner way", tx, txid, "rejected",
               "accepts in the model: the 520-byte element limit is not represented", False)
        inputs = [(coin["raw16"], seq)]
        sigs = [sign_as(cc.secret(f"m{i}"), digest143(inputs, 0, raw16, [out1], 2, ALL), ALL)
                for i in range(16)]
        tx, txid = build_tx(inputs, [out1], [[b""] + sigs + [raw16]])
        record("C18", "16-of-16 CHECKMULTISIG (compiler and Way.Good cap keys at 15)",
               tx, txid, "accepted",
               "outside the theorems: Way.Good requires at most 15 keys", True)

        # --- a wait of 1000 blocks, actually aged (published runs aged at most 256)
        core.mine(998)  # next block is the coin's 999th
        (tx, txid), _ = one("vault1000", "vault", "backup", ALL, [out1], sequence=1000, way="recover")
        record("C19", "wait 1000, spend in the coin's 999th block", tx, txid, "rejected",
               "csvOk is true (sequence claims 1000); only BIP 68 enforcement refuses", False)
        core.mine(1)  # next block is the coin's 1000th
        (tx, txid), _ = one("vault1000", "vault", "backup", ALL, [out1], sequence=1000, way="recover")
        record("C20", "wait 1000, spend in the coin's 1000th block", tx, txid, "accepted",
               "accepts: csvOk true and the age is real", True)
        (tx, txid), _ = one("vault1000", "vault", "backup", ALL, [out1],
                            sequence=1000 | (1 << 31), way="recover")
        record("C21", "sequence disable flag set (bit 31) with CSV operand 1000", tx, txid, "rejected",
               "rejects: csvOk requires the disable flag clear", False)
        (tx, txid), _ = one("vault1000", "vault", "backup", ALL, [out1],
                            sequence=1000 | (1 << 22), way="recover")
        record("C22", "sequence type flag set (bit 22, time-based) with block-based CSV operand 1000",
               tx, txid, "rejected", "rejects: csvOk requires the type flags to match", False)
        (tx, txid), _ = one("vault1000", "vault", "backup", ALL, [out1], version=3,
                            sequence=1000, way="recover")
        record("C23", "version 3 transaction, wait 1000 met", tx, txid, "accepted",
               "accepts: csvOk requires version at least 2, no upper bound", True)
        (tx, txid), _ = one("vault1000", "vault", "backup", ALL, [out1], sequence=1001, way="recover")
        record("C24", "sequence claims 1001 while the coin is 1000 blocks old", tx, txid, "rejected",
               "csvOk true; safe needs the Enforced hypothesis, which is false here", False)
        (tx, txid), _ = one("vault1000", "vault", "backup", ALL, [out1], version=1,
                            sequence=1000, way="recover")
        record("C25", "control: version 1 transaction, wait 1000 met", tx, txid, "rejected",
               "rejects: csvOk requires version at least 2 (BIP 112)", False)
        version = core.version
    finally:
        core.close()

    # --- size / opcode-count limits over the whole policy space (no Core needed)
    dummy_keys = {f"k{i}": bytes([2]) + i.to_bytes(32, "big") for i in range(15)}
    combos = []
    for ways in range(1, 9):
        for keys in range(1, 16):
            for wait in (0, 65535):
                policy = compiler.Policy("p", tuple(dummy_keys)[:keys], tuple(
                    compiler.Way(f"w{w}", tuple(dummy_keys)[:keys], 1, wait) for w in range(ways)))
                # script() refuses oversize; measure the bytes directly instead
                out = b""
                for way in policy.ways[:-1]:
                    out += bytes([compiler.IF]) + compiler._code(way, dummy_keys) + bytes([compiler.ELSE])
                out += compiler._code(policy.ways[-1], dummy_keys) + bytes([compiler.ENDIF]) * (ways - 1)
                ops = 3 * (ways - 1) + sum(1 + 2 * bool(w.blocks) + len(w.keys) for w in policy.ways)
                combos.append({"ways": ways, "keys_per_way": keys, "wait": wait,
                               "script_bytes": len(out), "op_count": ops,
                               "within_limits": len(out) <= compiler.MAX_SCRIPT and ops <= compiler.MAX_OPS})
    within = [c for c in combos if c["within_limits"]]
    limits = {
        "max_script": compiler.MAX_SCRIPT, "max_ops": compiler.MAX_OPS,
        "largest_script_within_limits": max(c["script_bytes"] for c in within),
        "largest_op_count_within_limits": max(c["op_count"] for c in within),
        "examples": [c for c in combos if (c["ways"], c["keys_per_way"], c["wait"]) in
                     {(6, 15, 0), (7, 15, 0), (8, 13, 0), (8, 15, 65535)}],
    }
    print(json.dumps(limits, indent=2))

    summary = {"schema": "crust/bitcoin-review-372-cases/v1", "network": "regtest",
               "bitcoin_core": version,
               "bitcoind_sha256": hashlib.sha256(Path(args.bitcoind).read_bytes()).hexdigest(),
               "fund_height": fund_height, "cases": rows, "limits": limits,
               "passed": sum(r["pass"] for r in rows), "total": len(rows)}
    text = json.dumps(summary, indent=2) + "\n"
    if args.out:
        args.out.write_text(text, encoding="utf-8")
    print(f"{summary['passed']}/{summary['total']} cases as expected")
    return 0 if summary["passed"] == summary["total"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
