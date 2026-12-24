"""Rehearse Crust developer policies using public fixtures and a local SVM."""
import argparse
import hashlib
import json
from pathlib import Path
import tempfile

from compiler import interp
from compiler.codegen_py import generate_python
from compiler.parser import parse_source
from compiler.typecheck import check_module
from crustcli.pq import payload_for, verify
from native.token_lifecycle import build, replay

ROOT = Path(__file__).resolve().parents[1]
EXAMPLES = ROOT / "examples/solana-practice"
EDGENET = "AE5oKD8UMTERYvmqBFaUepp6YFXUHzaeZfsxm4swKqFC"
CLAWD = "BjbvUdJLreJzCfVEQZHi3D4QttNyp3P5mNXEvHw56kBP"
MAX = 2**64 - 1
SDK_POLICY_SHA256 = "5fccdb6289894d6c06b645842a101d715409c8aa1399b924b7c012806ac7aae6"


def require(ok, why):
    if not ok:
        raise ValueError(why)


def digest(data):
    return hashlib.sha256(data).hexdigest()


def policy_checks(source, sdk_source=None):
    raw = source.read_text(encoding="utf-8")
    parsed = parse_source(raw)
    generated = generate_python(parsed, check_module(parsed))
    module = interp.load_module(raw)
    namespace = {}
    exec(compile(generated, str(source), "exec"), namespace)
    sdk = None
    if sdk_source is not None:
        sdk_bytes = sdk_source.read_bytes()
        require(digest(sdk_bytes) == SDK_POLICY_SHA256, "SDK policy source does not match reviewed pin")
        sdk = interp.load_module(sdk_bytes.decode("utf-8"))
    scenarios = [
        ("token", "cap boundary", "token_mint_allowed", (90, 100, 10), True),
        ("token", "over cap", "token_mint_allowed", (90, 100, 11), False),
        ("token", "corrupt supply", "token_mint_allowed", (101, 100, 1), False),
        ("nft", "issue one", "nft_issue_allowed", (0, 1, 0, True), True),
        ("nft", "already issued", "nft_issue_allowed", (1, 1, 0, True), False),
        ("nft", "wrong issuer", "nft_issue_allowed", (0, 1, 0, False), False),
        ("nft", "nonzero decimals", "nft_issue_allowed", (0, 1, 1, True), False),
        ("agent", "within budget", "agent_action_allowed", (3, 3, 50, 50, True, True), True),
        ("agent", "over budget", "agent_action_allowed", (4, 3, 50, 50, True, True), False),
        ("agent", "expired", "agent_action_allowed", (3, 3, 51, 50, True, True), False),
        ("agent", "inactive", "agent_action_allowed", (3, 3, 50, 50, False, True), False),
        ("agent", "wrong authority", "agent_action_allowed", (3, 3, 50, 50, True, False), False),
        ("perps", "rounded-up margin", "perps_open_allowed", (11, 101, 1000, True), True),
        ("perps", "insufficient margin", "perps_open_allowed", (10, 101, 1000, True), False),
        ("perps", "stale oracle", "perps_open_allowed", (11, 101, 1000, False), False),
        ("perps", "wide math boundary", "perps_open_allowed", (MAX, MAX, 10000, True), True),
        ("perps", "invalid rate", "perps_open_allowed", (MAX, MAX, 10001, True), False),
        ("sdk", "Bunkr size fixture", "sdk_fixture_allowed", (EDGENET, 3906, "offline"), True),
        ("sdk", "exact size limit", "sdk_fixture_allowed", (EDGENET, 8192, "fixture"), True),
        ("sdk", "oversize", "sdk_fixture_allowed", (EDGENET, 8193, "fixture"), False),
        ("sdk", "unknown genesis", "sdk_fixture_allowed", ("wrong", 100, "fixture"), False),
        ("sdk", "not live TX", "sdk_fixture_allowed", (EDGENET, 100, "live"), False),
        ("sdk", "Clawd fixture", "sdk_fixture_allowed", (CLAWD, 100, "fixture"), True),
        ("sdk", "zero size", "sdk_fixture_allowed", (CLAWD, 0, "fixture"), False),
    ]
    for mask in range(8):
        bits = tuple(bool(mask & (1 << i)) for i in range(3))
        scenarios.append(("bunker_model", str(mask), "bunker_evidence_complete", bits, all(bits)))
    checked = []
    for lane, name, fn, args, expected in scenarios:
        interpreted = interp.call(module, fn, *args)
        compiled = namespace[fn](*args)
        require(interpreted is expected and compiled is expected, f"{lane}: {name}")
        if lane == "sdk" and sdk is not None:
            require(interp.call(sdk, "validate_tx_policy", *args) is expected, f"SDK mismatch: {name}")
        checked.append({"lane": lane, "case": name, "accepted": expected})
    return checked, digest(generated.encode())


def registry_checks(fixture):
    from solders.pubkey import Pubkey

    wallet = bytes.fromhex(fixture["sdk_wallet_hex"])
    rows = []
    for case in fixture["sdk_pdas"]:
        pid = Pubkey.from_string(case["program_id"])
        address, bump = Pubkey.find_program_address([b"registry", wallet], pid)
        require(str(address) == case["registry"] and bump == case["bump"], "SDK PDA vector differs")
        rows.append({"fixture_program_id": str(pid), "address": str(address), "bump": bump})
    shape = fixture["bunker_fixture"]
    expected = [("0x0101", 1312), ("0x0102", 1952), ("0x0201", 897), ("0x0301", 32)]
    require(shape["format"] == "solana-pq-key-registry/v1/keys" and
            shape["key_set"] == "0x0101=1,0x0102=1,0x0201=1,0x0301=1" and
            [(k["scheme_id"], k["bytes"]) for k in shape["keys"]] == expected and
            all(k["key_index"] == 0 and k["imported"] is True for k in shape["keys"]),
            "Bunker fixture metadata differs")
    return rows


def detached_attestation(elf):
    from cryptography.hazmat.primitives.asymmetric.mldsa import MLDSA44PrivateKey

    with tempfile.TemporaryDirectory(prefix="crust-practice-") as root:
        artifact, pub, sig = (Path(root) / name for name in ("token.so", "fixture.pub", "fixture.sig"))
        artifact.write_bytes(elf)
        statement, payload = payload_for(artifact, "solana-edgenet")
        key = MLDSA44PrivateKey.generate()
        pub.write_bytes(key.public_key().public_bytes_raw())
        sig.write_bytes(key.sign(payload))
        require(verify(statement, payload, pub, sig)["signature_verified"], "signed ELF rejected")
        wrong_scope = payload_for(artifact, "offline")
        require(not verify(*wrong_scope, pub, sig)["signature_verified"], "wrong scope accepted")
        artifact.write_bytes(elf + b"\0")
        changed = payload_for(artifact, "solana-edgenet")
        require(not verify(*changed, pub, sig)["signature_verified"], "changed ELF accepted")
    return {"algorithm": "ML-DSA-44", "artifact_sha256": statement["artifact_sha256"],
            "ephemeral_fixture_key": True, "valid_signature_verified": True,
            "wrong_scope_rejected": True, "changed_artifact_rejected": True}


def run(sdk_policy=None):
    fixture_bytes = (EXAMPLES / "fixtures.json").read_bytes()
    fixture = json.loads(fixture_bytes)
    policy = EXAMPLES / "developer.crust"
    scenarios, generated_sha = policy_checks(policy, sdk_policy)
    vectors = registry_checks(fixture)
    elf = build()
    require(build() == elf, "native lifecycle build was not deterministic")
    token = replay(elf)
    attestation = detached_attestation(elf)
    require(attestation["artifact_sha256"] == token["elf_sha256"], "ELF evidence does not agree")
    return {
        "schema": "crust/solana-developer-practice/v1", "local_only": True,
        "validator_replacement": False, "deployment": False, "broadcast": False,
        "live_pq": False, "custody": False, "kernel_proof_run": False,
        "source_sha256": digest(policy.read_bytes()), "fixture_sha256": digest(fixture_bytes),
        "generated_python_sha256": generated_sha,
        "sdk_revision": fixture["sdk_revision"], "bunker_revision": fixture["bunker_revision"],
        "sdk_policy_source_sha256": SDK_POLICY_SHA256 if sdk_policy else None,
        "policy_cases": scenarios, "sdk_pda_vectors": vectors,
        "bunker": {"scope": "public fixture key shape and modeled 3-of-3 flags",
                   "root_checked": False, "signature_suite_checked": False},
        "ctc1_lifecycle": token, "detached_artifact_attestation": attestation,
    }


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--out", type=Path, help="write a new receipt file")
    ap.add_argument("--sdk-policy", type=Path, help="compare a pinned SDK policy source checkout")
    options = ap.parse_args()
    try:
        body = json.dumps(run(options.sdk_policy), indent=2, sort_keys=True) + "\n"
        if options.out:
            with options.out.open("x", encoding="utf-8") as handle:
                handle.write(body)
        else:
            print(body, end="")
    except (ValueError, OSError, ImportError) as exc:
        ap.exit(2, f"Solana practice: {exc}\n")


if __name__ == "__main__":
    main()
