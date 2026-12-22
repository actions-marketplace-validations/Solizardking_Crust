"""Scheme tracks: run pinned vectors against each implementation.

Each track returns one result document per scheme. A case is counted
``passed`` only when the implementation was actually called on it and its
answer matched the vector; ``skipped`` cases carry the reason; an
implementation that could not be run is ``not-run`` with the reason and no
counts. Nothing is marked passed by default.
"""
from __future__ import annotations

import hashlib
import platform
import sys
from collections import Counter, defaultdict

from . import RESULT_SCHEMA, SUITE_VERSION, EVIDENCE_CLASS, EVIDENCE_NOTE, DISCLAIMER
from . import falcon_round3
from . import vectors as V
from .impls import CryptographyMLDSA, RustHarness, Unavailable

MAX_LISTED_FAILURES = 50

PREHASH_SKIP = {
    "cryptography": "HashML-DSA (pre-hash) is not exposed by the cryptography API",
    "rust:ml-dsa": "HashML-DSA (pre-hash) is not exposed by ml-dsa 0.1.2",
    "rust:slh-dsa": "HashSLH-DSA (pre-hash) is not exposed by slh-dsa 0.2.0",
}


def _b(h):
    return bytes.fromhex(h) if h else b""


class Tally:
    """Per-implementation counts, by mode and by check."""

    def __init__(self):
        self.modes = defaultdict(Counter)
        self.params = set()
        self.skip_reasons = Counter()
        self.failures = []

    def add(self, mode, outcome, *, ps=None, vector=None, tc=None, detail=None):
        self.modes[mode][outcome] += 1
        if ps:
            self.params.add(ps)
        if outcome in ("skipped", "incompatible") and detail:
            self.skip_reasons[f"{mode}: {detail}"] += 1
        if outcome == "failed":
            self.failures.append({"vector": vector, "tcId": tc, "mode": mode,
                                  "parameterSet": ps, "detail": detail})

    def summary(self) -> dict:
        totals = Counter()
        for c in self.modes.values():
            totals.update(c)
        keys = ["passed", "failed", "skipped"]
        if totals.get("incompatible"):
            keys.append("incompatible")
        return {
            "parameter_sets": sorted(self.params),
            "totals": {k: totals.get(k, 0) for k in keys},
            "by_mode": {m: {k: c.get(k, 0) for k in keys}
                        for m, c in sorted(self.modes.items())},
            "skip_reasons": dict(sorted(self.skip_reasons.items())),
            "failures": self.failures[:MAX_LISTED_FAILURES],
            "failures_truncated": max(0, len(self.failures) - MAX_LISTED_FAILURES),
        }


def _impl_record(describe: dict, tally: Tally | None, *, checks: dict, reason=None) -> dict:
    rec = dict(describe)
    if tally is None:
        rec.update({"status": "not-run", "reason": reason,
                    "totals": {"passed": 0, "failed": 0, "skipped": 0}})
        return rec
    s = tally.summary()
    ran = s["totals"]["passed"] + s["totals"]["failed"]
    if ran:
        rec["status"] = "failed" if s["totals"]["failed"] else "passed"
    elif s["totals"].get("incompatible"):
        rec["status"] = "incompatible"
        rec["reason"] = reason or "the library rejected the vector encodings as outside its format"
    else:
        rec["status"] = "not-run"
        rec["reason"] = reason or "every applicable case was skipped"
    rec["checks"] = checks
    rec.update(s)
    return rec


def _iface(group, test):
    if group.get("signatureInterface") == "internal":
        return "mu" if group.get("externalMu") or "mu" in test else "internal"
    if group.get("preHash") == "preHash":
        return None
    return "external"


# ------------------------------------------------------------------ ML-DSA

ML_DSA_CHECKS_PY = {
    "keyGen": "ML-DSA.KeyGen_internal(seed): encoded public key must equal the vector pk "
              "(the API exposes only the seed form of the private key, so sk is not compared)",
    "sigVer": "ML-DSA.Verify on (pk, message, context, signature) must match testPassed; "
              "internal-interface cases reach Verify_internal through verify_mu with "
              "mu = H(H(pk)||M) computed by the runner",
    "sigGen": "not run: the API cannot import an expanded FIPS 204 private key and signs "
              "only hedged with its own randomness, so vector signatures cannot be reproduced",
    "sigGen-verify-expected": "the vector's expected signature from each sigGen case must "
                              "verify under the vector pk (a verification check, not sigGen)",
}
ML_DSA_CHECKS_RS = {
    "keyGen": "KeyGen_internal(seed): pk and expanded sk must equal the vector bytes",
    "sigGen": "Sign (external/pure with context), Sign_internal, or external-mu signing, "
              "deterministic or with the vector rnd: signature must equal the vector bytes",
    "sigVer": "Verify / Verify_internal / verify_mu result must match testPassed",
}


def run_ml_dsa(manifest, *, full=False, rust=None, rust_error=None, py=None, py_error=None):
    files = {m: V.entry(manifest, f"ML-DSA-{m}-FIPS204") for m in ("keyGen", "sigGen", "sigVer")}
    docs = {m: V.load(item, full=full) for m, item in files.items()}
    impls = []

    # -- cryptography
    if py is None:
        impls.append(_impl_record({"name": "cryptography", "language": "python"}, None,
                                  checks=ML_DSA_CHECKS_PY, reason=py_error))
    else:
        t = Tally()
        for g in docs["keyGen"]["testGroups"]:
            ps = g["parameterSet"]
            for tc in g["tests"]:
                got = py.keygen_pk(ps, _b(tc["seed"]))
                ok = got == _b(tc["pk"])
                t.add("keyGen", "passed" if ok else "failed", ps=ps, vector=files["keyGen"]["id"],
                      tc=tc["tcId"], detail=None if ok else "public key mismatch")
        for g in docs["sigGen"]["testGroups"]:
            ps = g["parameterSet"]
            for tc in g["tests"]:
                t.add("sigGen", "skipped", ps=ps, detail="expanded-sk import / deterministic signing not exposed")
                iface = _iface(g, tc)
                if iface is None:
                    t.add("sigGen-verify-expected", "skipped", ps=ps, detail=PREHASH_SKIP["cryptography"])
                    continue
                msg = _b(tc.get("mu") if iface == "mu" else tc.get("message"))
                ok = py.verify(ps, iface, _b(tc["pk"]), msg, _b(tc.get("context")), _b(tc["signature"]))
                t.add("sigGen-verify-expected", "passed" if ok else "failed", ps=ps,
                      vector=files["sigGen"]["id"], tc=tc["tcId"],
                      detail=None if ok else f"{iface}: expected signature rejected")
        for g in docs["sigVer"]["testGroups"]:
            ps = g["parameterSet"]
            for tc in g["tests"]:
                iface = _iface(g, tc)
                if iface is None:
                    t.add("sigVer", "skipped", ps=ps, detail=PREHASH_SKIP["cryptography"])
                    continue
                msg = _b(tc.get("mu") if iface == "mu" else tc.get("message"))
                got = py.verify(ps, iface, _b(tc["pk"]), msg, _b(tc.get("context")), _b(tc["signature"]))
                ok = got == bool(tc["testPassed"])
                t.add("sigVer", "passed" if ok else "failed", ps=ps, vector=files["sigVer"]["id"],
                      tc=tc["tcId"], detail=None if ok else
                      f"{iface}: verify={got}, expected {tc['testPassed']} ({tc.get('reason')})")
        impls.append(_impl_record(py.describe(), t, checks=ML_DSA_CHECKS_PY))

    # -- rust ml-dsa
    if rust is None:
        impls.append(_impl_record({"name": "rust:ml-dsa", "language": "rust",
                                   "crates": {"ml-dsa": "0.1.2"}}, None,
                                  checks=ML_DSA_CHECKS_RS, reason=rust_error))
    else:
        t, reqs, expect = Tally(), [], {}
        for g in docs["keyGen"]["testGroups"]:
            for tc in g["tests"]:
                rid = f"kg{tc['tcId']}"
                reqs.append((rid, "MLDSA_KEYGEN", g["parameterSet"], _b(tc["seed"])))
                expect[rid] = ("keyGen", g["parameterSet"], tc, [tc["pk"].upper(), tc["sk"].upper()])
        for g in docs["sigGen"]["testGroups"]:
            for tc in g["tests"]:
                iface = _iface(g, tc)
                if iface is None:
                    t.add("sigGen", "skipped", ps=g["parameterSet"], detail=PREHASH_SKIP["rust:ml-dsa"])
                    continue
                rid = f"sg{tc['tcId']}"
                msg = tc.get("mu") if iface == "mu" else tc.get("message")
                rnd = "" if g.get("deterministic") else tc["rnd"]
                reqs.append((rid, "MLDSA_SIGN", g["parameterSet"], iface, _b(tc["sk"]), _b(msg),
                             _b(tc.get("context")), _b(rnd)))
                expect[rid] = ("sigGen", g["parameterSet"], tc, [tc["signature"].upper()])
        for g in docs["sigVer"]["testGroups"]:
            for tc in g["tests"]:
                iface = _iface(g, tc)
                if iface is None:
                    t.add("sigVer", "skipped", ps=g["parameterSet"], detail=PREHASH_SKIP["rust:ml-dsa"])
                    continue
                rid = f"sv{tc['tcId']}"
                msg = tc.get("mu") if iface == "mu" else tc.get("message")
                reqs.append((rid, "MLDSA_VERIFY", g["parameterSet"], iface, _b(tc["pk"]), _b(msg),
                             _b(tc.get("context")), _b(tc["signature"])))
                expect[rid] = ("sigVer", g["parameterSet"], tc, ["1" if tc["testPassed"] else "0"])
        _score(t, rust.call(reqs), expect, files)
        d = rust.describe()
        d["name"] = "rust:ml-dsa"
        d["crates"] = {"ml-dsa": d["crates"]["ml-dsa"]}
        impls.append(_impl_record(d, t, checks=ML_DSA_CHECKS_RS))

    return _document("ML-DSA", "FIPS 204", files.values(), impls, full, manifest)


def _score(t: Tally, replies: dict, expect: dict, files: dict):
    for rid, (mode, ps, tc, want) in expect.items():
        reply = replies.get(rid)
        vector = files[mode]["id"] if mode in files else None
        if reply is None:
            t.add(mode, "failed", ps=ps, vector=vector, tc=tc["tcId"], detail="no reply from harness")
            continue
        status, *fields = reply
        if status != "OK":
            t.add(mode, "failed", ps=ps, vector=vector, tc=tc["tcId"],
                  detail=f"library error: {' '.join(fields)[:200]}")
            continue
        got = [f.upper() for f in fields[:len(want)]]
        ok = got == want
        detail = None
        if not ok:
            if mode == "sigVer":
                detail = f"verify={got[0]}, expected {want[0]} ({tc.get('reason')})"
            elif mode == "keyGen":
                names = ["pk", "sk"]
                detail = "mismatch: " + ",".join(n for n, a, b in zip(names, got, want) if a != b)
            else:
                detail = "signature mismatch"
        t.add(mode, "passed" if ok else "failed", ps=ps, vector=vector, tc=tc["tcId"], detail=detail)


# ------------------------------------------------------------------ SLH-DSA

SLH_CHECKS_RS = {
    "keyGen": "slh_keygen_internal(skSeed, skPrf, pkSeed): pk and sk must equal the vector bytes",
    "sigGen": "slh_sign (external/pure with context) or slh_sign_internal, deterministic or "
              "with the vector additionalRandomness: signature must equal the vector bytes",
    "sigVer": "slh_verify / slh_verify_internal result must match testPassed",
}


def run_slh_dsa(manifest, *, full=False, rust=None, rust_error=None):
    files = {m: V.entry(manifest, f"SLH-DSA-{m}-FIPS205") for m in ("keyGen", "sigGen", "sigVer")}
    docs = {m: V.load(item, full=full) for m, item in files.items()}
    impls = [_impl_record({"name": "cryptography", "language": "python"}, None, checks={},
                          reason="cryptography (the only PQ provider pinned in requirements-pq.txt) "
                                 "has no SLH-DSA API, and Crust's Python code does not use SLH-DSA")]
    if rust is None:
        impls.append(_impl_record({"name": "rust:slh-dsa", "language": "rust",
                                   "crates": {"slh-dsa": "0.2.0"}}, None,
                                  checks=SLH_CHECKS_RS, reason=rust_error))
    else:
        t, reqs, expect = Tally(), [], {}
        for g in docs["keyGen"]["testGroups"]:
            for tc in g["tests"]:
                rid = f"kg{tc['tcId']}"
                reqs.append((rid, "SLH_KEYGEN", g["parameterSet"], _b(tc["skSeed"]),
                             _b(tc["skPrf"]), _b(tc["pkSeed"])))
                expect[rid] = ("keyGen", g["parameterSet"], tc, [tc["pk"].upper(), tc["sk"].upper()])
        for mode, op in (("sigGen", "SLH_SIGN"), ("sigVer", "SLH_VERIFY")):
            for g in docs[mode]["testGroups"]:
                for tc in g["tests"]:
                    iface = _iface(g, tc)
                    if iface is None:
                        t.add(mode, "skipped", ps=g["parameterSet"], detail=PREHASH_SKIP["rust:slh-dsa"])
                        continue
                    rid = f"{mode}{tc['tcId']}"
                    if mode == "sigGen":
                        rnd = "" if g.get("deterministic") else tc.get("additionalRandomness", "")
                        reqs.append((rid, op, g["parameterSet"], iface, _b(tc["sk"]),
                                     _b(tc["message"]), _b(tc.get("context")), _b(rnd)))
                        expect[rid] = (mode, g["parameterSet"], tc, [tc["signature"].upper()])
                    else:
                        reqs.append((rid, op, g["parameterSet"], iface, _b(tc["pk"]),
                                     _b(tc["message"]), _b(tc.get("context")), _b(tc["signature"])))
                        expect[rid] = (mode, g["parameterSet"], tc, ["1" if tc["testPassed"] else "0"])
        _score(t, rust.call(reqs), expect, files)
        d = rust.describe()
        d["name"] = "rust:slh-dsa"
        d["crates"] = {"slh-dsa": d["crates"]["slh-dsa"]}
        impls.append(_impl_record(d, t, checks=SLH_CHECKS_RS))
    return _document("SLH-DSA", "FIPS 205", files.values(), impls, full, manifest)


# ------------------------------------------------------------------ Falcon

FALCON_SIG_VERIFY_SKIP = (
    "fn-dsa 0.4.0 implements the FN-DSA draft message hashing "
    "(hash_to_point(nonce || mu), mu = SHAKE256(SHAKE256(pk) || 0x00 || len(ctx) || ctx || M)), "
    "while Falcon round-3 KAT signatures hash SHAKE256(nonce || M); the crate exposes no "
    "round-3 compatibility mode (and its key/signature encodings also differ), so KAT "
    "signatures cannot be checked through its public API")

FALCON_CHECKS_RS = {
    "pk-decode": "fn-dsa-vrfy VerifyingKey512::decode accepts the KAT public key",
    "pk-from-sk": "fn-dsa SigningKey512::decode of the KAT private key (fn-dsa form: KAT sk || "
                  "SHAKE256(KAT pk, 64)) recomputes G and h and re-encodes exactly the KAT public key",
    "kat-signature-verify": "not run: " + FALCON_SIG_VERIFY_SKIP,
    "sign-verify-on-kat-keys": "derived interop check, not a KAT match: fn-dsa signs the KAT "
                               "message with the KAT private key (deterministic seeded RNG), "
                               "fn-dsa-vrfy accepts it under the KAT public key and rejects it "
                               "for the message with one bit flipped",
}


FALCON_INCOMPATIBLE = (
    "fn-dsa 0.4.0 is Pornin's pre-standard 'best guess' FN-DSA (its README: keys and "
    "signatures are NOT backward compatible and will change again with the FIPS 206 draft). "
    "Its verifying-key and signing-key encodings differ from Falcon round-3 (e.g. "
    "little-endian 14-bit packing of h), so it rejects the round-3 KAT keys at decode. "
    "This is a format incompatibility, not a measured conformance failure; there is no "
    "official vector set in fn-dsa 0.4.0's format.")


def _score_falcon(t: Tally, replies: dict, expect: dict, vector: str):
    """Like _score, but a decode refusal is 'incompatible', not 'failed'."""
    for rid, (mode, ps, tc, want) in expect.items():
        status, *fields = replies.get(rid, ["ERR", "no reply from harness"])
        if mode == "pk-decode":
            if fields[:1] == ["1"]:
                t.add(mode, "passed", ps=ps)
            else:
                t.add(mode, "incompatible", ps=ps, detail="KAT public key rejected by VerifyingKey512::decode")
            continue
        if status != "OK":
            msg = " ".join(fields)
            if "did not decode" in msg:
                t.add(mode, "incompatible", ps=ps, detail=f"KAT key rejected at decode ({msg})")
            else:
                t.add(mode, "failed", ps=ps, vector=vector, tc=tc["tcId"], detail=f"library error: {msg[:200]}")
            continue
        got = [f.upper() for f in fields[:len(want)]]
        ok = got == want
        t.add(mode, "passed" if ok else "failed", ps=ps, vector=vector, tc=tc["tcId"],
              detail=None if ok else f"{mode}: got {[g[:16] for g in got]} expected {[w[:16] for w in want]}")


FALCON_CHECKS_REF = {
    "kat-signature-verify": "falcon_round3.verify accepts each KAT signature for its message and key",
    "kat-tampered-message": "falcon_round3.verify refuses the same signature for the message with "
                            "one bit flipped",
}

FALCON_SCHEME = falcon_round3.SCHEME
FN_DSA_SCHEME = "fn-dsa-draft-0.4.0"


def _score_reference(kats, vector: str) -> Tally:
    t = Tally()
    for k in kats:
        parts = V.split_falcon_sm(_b(k["sm"]), k["mlen"])
        msg = parts["msg"]
        flipped = bytes([msg[0] ^ 1]) + msg[1:]
        for mode, m, want in (("kat-signature-verify", msg, True), ("kat-tampered-message", flipped, False)):
            try:
                got = falcon_round3.verify(_b(k["pk"]), m, parts["nonce"], parts["esig"])
            except falcon_round3.FormatError as exc:
                got = str(exc)
            t.add(mode, "passed" if got is want else "failed", ps="Falcon-512", vector=vector,
                  tc=k["count"], detail=None if got is want else f"got {got!r}, expected {want}")
    return t


def run_falcon(manifest, *, full=False, rust=None, rust_error=None):
    item = V.entry(manifest, "falcon512-round3-KAT")
    kats = V.load(item, full=full)
    impls = [_impl_record({"name": "python:falcon_round3", "language": "python",
                           "version": SUITE_VERSION, "scheme": FALCON_SCHEME, "role": "reference verifier, not shipped"},
                          _score_reference(kats, item["id"]), checks=FALCON_CHECKS_REF)]
    if rust is None:
        impls.append(_impl_record({"name": "rust:fn-dsa", "language": "rust",
                                   "crates": {"fn-dsa": "0.4.0", "fn-dsa-vrfy": "0.4.0"}}, None,
                                  checks=FALCON_CHECKS_RS, reason=rust_error))
    else:
        t, reqs, expect = Tally(), [], {}
        files = {m: item for m in ("pk-decode", "pk-from-sk", "sign-verify-on-kat-keys")}
        for k in kats:
            c = k["count"]
            pk, sk = _b(k["pk"]), _b(k["sk"])
            V.split_falcon_sm(_b(k["sm"]), k["mlen"])  # structural sanity of the KAT record
            fn_sk = sk + hashlib.shake_256(pk).digest(64)
            tc = {"tcId": c}
            reqs.append((f"d{c}", "FALCON_PK_DECODE", pk))
            expect[f"d{c}"] = ("pk-decode", "Falcon-512", tc, ["1"])
            reqs.append((f"k{c}", "FALCON_PK_FROM_SK", fn_sk))
            expect[f"k{c}"] = ("pk-from-sk", "Falcon-512", tc, [k["pk"].upper()])
            reqs.append((f"s{c}", "FALCON_SIGN_VERIFY", fn_sk, pk, _b(k["msg"]), c.to_bytes(4, "big")))
            expect[f"s{c}"] = ("sign-verify-on-kat-keys", "Falcon-512", tc, ["1", "1"])
            t.add("kat-signature-verify", "skipped", ps="Falcon-512",
                  detail="fn-dsa 0.4.0 message hashing and encodings differ from round-3; no compat mode")
        _score_falcon(t, rust.call(reqs), expect, item["id"])
        d = rust.describe()
        d["name"] = "rust:fn-dsa"
        d["crates"] = {"fn-dsa": d["crates"]["fn-dsa"], "fn-dsa-vrfy": d["crates"]["fn-dsa-vrfy"]}
        impls.append(_impl_record(d, t, checks=FALCON_CHECKS_RS, reason=FALCON_INCOMPATIBLE
                                  if not t.summary()["totals"]["passed"] else None))
    doc = _document("Falcon", "Falcon round-3 (NIST PQC round 3); not FIPS 206", [item], impls,
                    full, manifest)
    doc["scheme_version"] = FALCON_SCHEME
    doc["fn_dsa_fips206"] = manifest["fn_dsa_fips206"]
    doc["format_probe"] = falcon_pk_format_probe(kats)
    return doc


def falcon_pk_format_probe(kats) -> dict:
    """Stdlib evidence for the encoding explanation (not an implementation check).

    Unpacks each KAT public key two ways: Falcon round-3 (14-bit big-endian
    bit packing) and the little-endian 14-bit packing fn-dsa 0.4.0 decodes.
    """
    q, valid_be, le_out_of_range = 12289, 0, 0
    for k in kats:
        pk = _b(k["pk"])
        logn = pk[0] & 0x0F
        n, body = 1 << logn, pk[1:]
        be, le = int.from_bytes(body, "big"), int.from_bytes(body, "little")
        nbits = 8 * len(body)
        cbe = [(be >> (nbits - 14 * (i + 1))) & 0x3FFF for i in range(n)]
        cle = [(le >> (14 * i)) & 0x3FFF for i in range(n)]
        valid_be += all(c < q for c in cbe)
        le_out_of_range += any(c >= q for c in cle)
    return {
        "kat_public_keys": len(kats),
        "valid_under_round3_big_endian_packing": valid_be,
        "with_coefficients_ge_q_under_little_endian_packing": le_out_of_range,
        "note": "informational stdlib unpacking only; explains why fn-dsa 0.4.0 rejects the keys",
    }


# ------------------------------------------------------------------ fn-dsa 0.4.0

FN_DSA_CHECKS = {
    "self-consistency": "fn-dsa 0.4.0 generates a key and signs; fn-dsa-vrfy 0.4.0 accepts the "
                        "signature and refuses it for a changed message. A library agreeing with "
                        "itself, not conformance to a standard",
    "refuses-round3-key": "fn-dsa-vrfy 0.4.0 refuses each round-3 KAT public key at decode",
    "round3-refuses-fn-dsa-key": "the round-3 reference verifier refuses each fn-dsa 0.4.0 public key "
                                 "at decode, although both are 897 bytes with the same header byte",
    "round3-refuses-fn-dsa-signature": "the round-3 reference verifier refuses each fn-dsa 0.4.0 "
                                       "signature under a round-3 KAT key",
}
FN_DSA_CASES = 20


def run_fn_dsa(manifest, *, full=False, rust=None, rust_error=None):
    """The draft format's own track. It can never be ``passed``: there is nothing official to pass."""
    item = V.entry(manifest, "falcon512-round3-KAT")
    kats = V.load(item, full=full)
    crates = {"fn-dsa": "0.4.0", "fn-dsa-vrfy": "0.4.0"}
    base = {"name": "rust:fn-dsa", "language": "rust", "scheme": FN_DSA_SCHEME, "crates": crates}
    if rust is None:
        impl = _impl_record(base, None, checks=FN_DSA_CHECKS, reason=rust_error)
    else:
        t = Tally()
        reqs = [(f"g{i}", "FNDSA_KEYGEN_SIGN_VERIFY", i.to_bytes(4, "big"), b"crust fn-dsa track %d" % i)
                for i in range(FN_DSA_CASES)]
        reqs += [(f"d{k['count']}", "FALCON_PK_DECODE", _b(k["pk"])) for k in kats]
        replies = rust.call(reqs)

        def score(mode, ok, tc, detail):
            t.add(mode, "passed" if ok else "failed", ps="FN-DSA-512", vector="generated", tc=tc,
                  detail=None if ok else detail)

        for i in range(FN_DSA_CASES):
            status, *f = replies.get(f"g{i}", ["ERR", "no reply from harness"])
            score("self-consistency", status == "OK" and f[2:4] == ["1", "1"], i, " ".join(f)[:200])
            if status != "OK":
                continue
            pk, sig = _b(f[0]), _b(f[1])
            score("round3-refuses-fn-dsa-key", _round3_refuses(pk, b"m", sig), i, "accepted")
            score("round3-refuses-fn-dsa-signature",
                  _round3_refuses(_b(kats[i % len(kats)]["pk"]), b"crust fn-dsa track %d" % i, sig), i,
                  "accepted")
        for k in kats:
            reply = replies.get(f"d{k['count']}", ["ERR"])
            score("refuses-round3-key", reply == ["OK", "0"], k["count"], f"reply {reply[:2]}")
        impl = _impl_record(base, t, checks=FN_DSA_CHECKS)
    doc = _document("FN-DSA", "none yet: fn-dsa 0.4.0's pre-standard format", [], [impl], full, manifest)
    doc["scheme_version"] = FN_DSA_SCHEME
    doc["checks_status"] = doc["status"]
    doc["status"] = "failed" if doc["status"] == "failed" else "pending-standard"
    doc["status_rule"] = ("pending-standard = FIPS 206 is not final and has no official vectors, so this "
                          "track reports self-consistency and cross-format refusals only and is never "
                          "'passed'; checks_status says whether those checks ran and held")
    doc["fn_dsa_fips206"] = manifest["fn_dsa_fips206"]
    return doc


def _round3_refuses(pk: bytes, msg: bytes, sig: bytes) -> bool:
    """fn-dsa signatures are header, 40-byte nonce, body; try the body under every round-3 framing."""
    nonce, body = sig[1:41], sig[41:]
    for esig in (sig[:1] + body, bytes([falcon_round3.SIG_HEADER]) + body,
                 bytes([falcon_round3.SIG_HEADER]) + body.rstrip(b"\0")):
        try:
            if falcon_round3.verify(pk, msg, nonce, esig):
                return False
        except falcon_round3.FormatError:
            pass
    return True


# ------------------------------------------------------------------ document

def _document(scheme, standard, items, impls, full, manifest) -> dict:
    ran = [i for i in impls if i["status"] in ("passed", "failed")]
    if not ran and any(i["status"] == "incompatible" for i in impls):
        status = "incompatible"
    elif not ran:
        status = "not-run"
    elif any(i["status"] == "failed" for i in ran):
        status = "failed"
    else:
        status = "passed"
    return {
        "schema": RESULT_SCHEMA,
        "suite_version": SUITE_VERSION,
        "scheme": scheme,
        "standard": standard,
        "evidence_class": EVIDENCE_CLASS,
        "evidence_note": EVIDENCE_NOTE,
        "status": status,
        "status_rule": "passed = at least one implementation ran and every case it ran matched; "
                       "failed = any case mismatched; incompatible = an implementation ran but rejected the "
                       "vector encodings as outside its format, so no conformance claim either way; "
                       "not-run = no implementation ran",
        "vector_set": "full" if full else "subset",
        "vectors": [{
            "id": it["id"], "mode": it["mode"], "publisher": it["publisher"],
            "source_url": it["upstream"]["url"],
            "source_sha256": it["upstream"]["sha256"],
            **({"archive_member": it["upstream"]["archive_member"],
                "archive_member_sha256": it["upstream"]["member_sha256"]}
               if "archive_member" in it["upstream"] else {}),
            "source_test_cases": it["upstream"]["test_cases"],
            "file_used": (V.full_path(it).name if full else it["subset"]["file"]),
            "file_used_sha256": (V.upstream_file_sha256(it) if full else it["subset"]["sha256"]),
            "test_cases_used": (it["upstream"]["test_cases"] if full else it["subset"]["test_cases"]),
            **({} if full else {"selection_rule": it["subset"]["rule"]}),
        } for it in items],
        "implementations": impls,
        "environment": {"python": platform.python_version(), "platform": sys.platform,
                        "machine": platform.machine()},
        "disclaimer": DISCLAIMER,
    }


def run_all(schemes, *, full=False, rust_bin=None, use_rust=True, allow_unpinned=False):
    manifest = V.load_manifest()
    rust = rust_error = py = py_error = None
    if use_rust or rust_bin:
        try:
            rust = RustHarness(binary=rust_bin, build=use_rust)
        except Unavailable as exc:
            rust_error = str(exc)
    else:
        rust_error = "rust harness disabled (--no-rust)"
    if "ml-dsa" in schemes:
        try:
            py = CryptographyMLDSA(allow_unpinned=allow_unpinned)
        except Unavailable as exc:
            py_error = str(exc)
    out = {}
    if "ml-dsa" in schemes:
        out["ml-dsa"] = run_ml_dsa(manifest, full=full, rust=rust, rust_error=rust_error,
                                   py=py, py_error=py_error)
    if "slh-dsa" in schemes:
        out["slh-dsa"] = run_slh_dsa(manifest, full=full, rust=rust, rust_error=rust_error)
    if "falcon" in schemes:
        out["falcon"] = run_falcon(manifest, full=full, rust=rust, rust_error=rust_error)
    if "fn-dsa" in schemes:
        out["fn-dsa"] = run_fn_dsa(manifest, full=full, rust=rust, rust_error=rust_error)
    return out
