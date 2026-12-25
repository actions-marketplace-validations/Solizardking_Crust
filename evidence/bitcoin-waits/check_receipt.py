#!/usr/bin/env python3
"""Static check of wait-comparison.json. Python 3 standard library only."""
import hashlib, json, sys
from pathlib import Path

LABELS = ("on time", "one block early", "claims one block less", "disable bit set",
          "time unit instead of blocks", "transaction version 1")
OPS = {0x00: "OP_0", 0x63: "OP_IF", 0x67: "OP_ELSE", 0x68: "OP_ENDIF", 0x75: "OP_DROP",
       0xAC: "OP_CHECKSIG", 0xAE: "OP_CHECKMULTISIG", 0xB2: "OP_CHECKSEQUENCEVERIFY"}
OPS.update({0x50 + i: f"OP_{i}" for i in range(1, 17)})

def minimal_number(n):
    if n == 0:
        return b"\x00"
    if 1 <= n <= 16:
        return bytes([0x50 + n])
    v, out = abs(n), bytearray()
    while v:
        out.append(v & 0xFF)
        v >>= 8
    if out[-1] & 0x80:
        out.append(0x80 if n < 0 else 0x00)
    elif n < 0:
        out[-1] |= 0x80
    return bytes([len(out)]) + bytes(out)

def decode(script):
    i, items = 0, []
    while i < len(script):
        op = script[i]
        if 1 <= op <= 75:
            data = script[i + 1:i + 1 + op]
            if len(data) != op:
                items.append(("bad", op, data))
                return items
            items.append(("push", op, data))
            i += 1 + op
        elif op in (0x4C, 0x4D, 0x4E):
            items.append(("pushdata", op, b""))
            return items
        else:
            items.append(("op", op, b""))
            i += 1
    return items

def show(items):
    out = []
    for kind, op, data in items:
        if kind == "push":
            out.append(f"push{op}:{data.hex()}")
        elif kind == "op":
            out.append(OPS.get(op, f"0x{op:02x}"))
        else:
            out.append(kind)
    return " ".join(out)

def num_value(item):
    kind, op, data = item
    if kind == "op" and op == 0x00:
        return 0
    if kind == "op" and 0x51 <= op <= 0x60:
        return op - 0x50
    if kind == "push" and data:
        v = int.from_bytes(data, "little")
        if data[-1] & 0x80:
            v -= 1 << (8 * len(data))
        return v
    return None

def is_op(item, code):
    return item[0] == "op" and item[1] == code

def is_push33(item):
    return item[0] == "push" and item[1] == 33 and len(item[2]) == 33

def main():
    path = Path(sys.argv[1]) if len(sys.argv) > 1 else Path("bitcoin/wait-comparison.json")
    devs = []
    def dev(policy, spend, field, expected, actual):
        devs.append((policy, spend, field, expected, actual))
    try:
        doc = json.loads(path.read_text(encoding="utf-8"))
    except Exception as e:
        print(f"INVALID JSON: {e}")
        return 2

    header = {k: v for k, v in doc.items() if k != "policies"}
    print("HEADER " + json.dumps(header, ensure_ascii=False))
    policies = doc.get("policies")
    if not isinstance(policies, list):
        print("DEVIATION policy=- spend=- field=policies expected='list' actual=" + repr(policies))
        return 1
    n_sp = sum(len(p.get("spends") or []) for p in policies)
    hdr = header.get("spends")
    print(f"TOTALS policies={len(policies)} spends_counted={n_sp} header_spends={hdr} match={n_sp == hdr}")
    if n_sp != hdr:
        dev("-", "-", "header.spends", n_sp, hdr)

    print("POLICIES")
    time_reasons = []
    for p in policies:
        name, wait, spends = p.get("name"), p.get("wait"), p.get("spends") or []
        try:
            raw = bytes.fromhex(p.get("witness_script", ""))
            digest = hashlib.sha256(raw).hexdigest()
        except Exception as e:
            raw, digest = b"", f"error:{e}"
        match = digest == p.get("witness_script_sha256")
        if not match:
            dev(name, "-", "witness_script_sha256", digest, p.get("witness_script_sha256"))
        items = decode(raw)
        family = isinstance(name, str) and name.startswith("family")
        if family:
            struct_ok = (
                len(items) == 14
                and is_op(items[0], 0x63) and is_op(items[1], 0x52)
                and all(is_push33(items[j]) for j in (2, 3, 4))
                and is_op(items[5], 0x53) and is_op(items[6], 0xAE) and is_op(items[7], 0x67)
                and is_op(items[9], 0xB2) and is_op(items[10], 0x75)
                and is_push33(items[11]) and is_op(items[12], 0xAC) and is_op(items[13], 0x68)
            )
            got = num_value(items[8]) if len(items) > 8 else None
            if got != wait:
                dev(name, "-", "family.wait_push", wait, got)
            if not struct_ok:
                dev(name, "-", "family.structure",
                    "OP_IF OP_2 <3x33> OP_3 OP_CHECKMULTISIG OP_ELSE <wait> OP_CSV OP_DROP <33> OP_CHECKSIG OP_ENDIF",
                    show(items))
            verdict = f"family decoded={show(items)} wait_push={got} structure_ok={struct_ok}"
        else:
            expect = minimal_number(wait) + bytes([0xB2, 0x75, 0x21]) if isinstance(wait, int) else b""
            ok = bool(expect) and raw.startswith(expect) and len(raw) == len(expect) + 33 + 1 and raw[-1] == 0xAC
            if not ok:
                dev(name, "-", "witness_script", (expect.hex() + "<33 bytes>ac") if expect else "minimal wait script", raw.hex())
            verdict = ("match" if ok else "MISMATCH") + " decoded=" + show(items)
        print(f"  name={name!r} wait={wait} spends={len(spends)} sha256_match={match} script={verdict}")
        if not isinstance(wait, int):
            dev(name, "-", "wait", "int", wait)
            continue
        N = wait
        by = {}
        for s in spends:
            lab = s.get("name")
            if lab in by:
                dev(name, lab, "duplicate", "one row", "more than one")
            by.setdefault(lab, []).append(s)
            if lab not in LABELS:
                dev(name, lab, "spend.name", "known label", lab)
        for lab in LABELS:
            if lab == "one block early" and N == 1:
                if lab in by:
                    dev(name, lab, "presence", "absent when N=1", "present")
            elif lab not in by:
                dev(name, lab, "presence", "present", "absent")

        def eq(lab, field, expected):
            rows = by.get(lab)
            if not rows:
                return
            actual = rows[0].get(field)
            if actual != expected:
                dev(name, lab, field, expected, actual)

        def refuse(lab, field):
            rows = by.get(lab)
            if not rows:
                return
            actual = rows[0].get(field)
            if field == "core":
                if actual in (None, "accepted"):
                    dev(name, lab, "core", "refuse (not accepted)", actual)
            elif actual != "rejected":
                dev(name, lab, "lean", "rejected", actual)

        eq("on time", "age", N); eq("on time", "version", 2); eq("on time", "sequence", N)
        eq("on time", "core", "accepted"); eq("on time", "lean", "accepted")
        if N != 1:
            eq("one block early", "age", N - 1); eq("one block early", "version", 2)
            eq("one block early", "sequence", N); eq("one block early", "core", "non-BIP68-final")
            eq("one block early", "lean", "accepted")
        eq("claims one block less", "age", N); eq("claims one block less", "version", 2)
        eq("claims one block less", "sequence", N - 1)
        refuse("claims one block less", "core"); refuse("claims one block less", "lean")
        eq("disable bit set", "age", N); eq("disable bit set", "version", 2)
        eq("disable bit set", "sequence", (1 << 31) + N)
        refuse("disable bit set", "core"); refuse("disable bit set", "lean")
        eq("time unit instead of blocks", "age", N); eq("time unit instead of blocks", "version", 2)
        eq("time unit instead of blocks", "sequence", (1 << 22) + N)
        refuse("time unit instead of blocks", "core"); refuse("time unit instead of blocks", "lean")
        if by.get("time unit instead of blocks"):
            time_reasons.append((name, N, by["time unit instead of blocks"][0].get("core")))
        eq("transaction version 1", "age", N); eq("transaction version 1", "version", 1)
        eq("transaction version 1", "sequence", N)
        refuse("transaction version 1", "core"); refuse("transaction version 1", "lean")

    print("TIME_UNIT_CORE_REASONS")
    for name, N, reason in time_reasons:
        print(f"  policy={name!r} wait={N} core={reason!r}")
    print(f"DEVIATIONS {len(devs)}")
    for policy, spend, field, expected, actual in devs:
        print(f"DEVIATION policy={policy!r} spend={spend!r} field={field} expected={expected!r} actual={actual!r}")
    return 1 if devs else 0

if __name__ == "__main__":
    sys.exit(main())
