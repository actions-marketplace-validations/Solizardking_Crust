"""Detached ML-DSA-44 demo and explicit, read-only EdgeNet identity probe."""
import argparse
import json
from urllib.request import Request, HTTPRedirectHandler, build_opener

ENDPOINT = "https://edgenet.solana.com"
GENESIS = "AE5oKD8UMTERYvmqBFaUepp6YFXUHzaeZfsxm4swKqFC"
DOMAIN = b"crust/shield/edgenet/detached-demo/v1\x00"
MAX_INTENT = 4096

def signing_bytes(intent):
    if type(intent) is not bytes or not 1 <= len(intent) <= MAX_INTENT:
        raise ValueError("intent must contain 1–4096 bytes")
    return DOMAIN + intent

def verify_detached(public_key, intent, signature):
    from cryptography.exceptions import InvalidSignature
    from cryptography.hazmat.primitives.asymmetric.mldsa import MLDSA44PublicKey
    message = signing_bytes(intent)
    if type(public_key) is not bytes or len(public_key) != 1312:
        return False
    if type(signature) is not bytes or len(signature) != 2420:
        return False
    try:
        MLDSA44PublicKey.from_public_bytes(public_key).verify(signature, message)
    except (InvalidSignature, ValueError):
        return False
    return True

class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None

def check_edgenet():
    body = b'{"jsonrpc":"2.0","id":1,"method":"getGenesisHash"}'
    req = Request(ENDPOINT, body, {"Content-Type":"application/json"})
    with build_opener(NoRedirect()).open(req, timeout=8) as resp:
        data = resp.read(8193)
    if len(data) > 8192:
        raise ValueError("oversized RPC response")
    result = json.loads(data)
    if (type(result) is not dict or result.get("jsonrpc") != "2.0"
        or type(result.get("id")) is not int or result["id"] != 1
        or "error" in result or result.get("result") != GENESIS):
        raise ValueError("EdgeNet RPC did not return the pinned genesis")
    return {"mode":"read_only_rpc", "genesis_matches":True,
            "genesis":GENESIS, "transaction_verified":False}

def run_demo():
    from cryptography.hazmat.primitives.asymmetric.mldsa import MLDSA44PrivateKey
    key = MLDSA44PrivateKey.generate()
    intent = b"synthetic:unlock:request-1"
    sig = key.sign(signing_bytes(intent))
    pub = key.public_key().public_bytes_raw()
    valid = verify_detached(pub,intent,sig)
    rejected = not verify_detached(pub,b"synthetic:unlock:request-2",sig)
    return {"mode":"local_detached_demo","algorithm":"ML-DSA-44",
            "valid_intent_verified":valid,"changed_intent_rejected":rejected,
            "transaction_verified":False,"settlement_authorized":False}

def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("command",choices=("demo","probe"))
    args = parser.parse_args()
    try:
        result = run_demo() if args.command == "demo" else check_edgenet()
        print(json.dumps(result, sort_keys=True))
        return 0 if args.command == "probe" or (
            result["valid_intent_verified"] and result["changed_intent_rejected"]) else 1
    except (ImportError, OSError, ValueError) as error:
        parser.exit(1, f"Shield: {error}\n")

if __name__ == "__main__":
    raise SystemExit(main())
