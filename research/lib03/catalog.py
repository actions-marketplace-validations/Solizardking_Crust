"""LIB-03 host: catalog validation plus fictional typed examples.

Compiled natively: adapters.crust helpers, through the repository
interpreter and the generated-Python backend, checked against an
independent plain-Python reference.
Interface-only: the IDL metadata in catalog.json (provenance, version,
hash, interface counts). No IDL content is copied, no client is
generated, and no live account is decoded.
Unsupported: execution, quoting, routing, live discovery. See README.
"""
import json
import struct
from pathlib import Path

from compiler.codegen_py import generate_python
from compiler.interp import call, load_module

HERE = Path(__file__).parent
SOURCE = (HERE / "adapters.crust").read_text(encoding="utf-8")
MODULE = load_module(SOURCE)
GENERATED_PYTHON = generate_python(MODULE, {})
CATALOG = json.loads((HERE / "catalog.json").read_text(encoding="utf-8"))


def native(name, *args):
    return call(MODULE, name, *args)


def generated():
    namespace = {}
    exec(GENERATED_PYTHON, namespace)
    return lambda name, *args: namespace[name](*args)


def reference_pack(venue, fee_bps, spacing, decimals):
    if not (1 <= venue <= 4 and fee_bps <= 10000 and spacing <= 10000 and decimals <= 18):
        raise ValueError("record out of range")
    return venue | (fee_bps << 8) | (spacing << 24) | (decimals << 40)


def reference_unpack(packed):
    return (
        packed & 0xFF,
        (packed >> 8) & 0xFFFF,
        (packed >> 24) & 0xFFFF,
        packed >> 40,
    )


# Original fictional display examples, one per catalog venue. Fee,
# spacing, and decimals values are invented for display/serialization
# demonstration; they are not live pool values from any protocol.
EXAMPLES = [
    {"venue_code": 1, "label": "fictional-cpmm-pair", "fee_bps": 25, "spacing": 0, "decimals": 6},
    {"venue_code": 2, "label": "fictional-clmm-pair", "fee_bps": 5, "spacing": 10, "decimals": 9},
    {"venue_code": 3, "label": "fictional-whirlpool-pair", "fee_bps": 30, "spacing": 64, "decimals": 6},
    {"venue_code": 4, "label": "fictional-dlmm-pair", "fee_bps": 10, "spacing": 25, "decimals": 9},
]


def validate_catalog(catalog=CATALOG):
    codes = [e["venue_code"] for e in catalog["entries"]]
    if codes != [1, 2, 3, 4]:
        raise ValueError("venue codes must be 1..4 in order")
    for entry in catalog["entries"]:
        for field in ("protocol", "program_id", "idl_version", "idl_source_commit",
                      "idl_sha256", "instructions", "accounts", "support"):
            if not entry.get(field):
                raise ValueError(f"missing {field}")
        if entry["support"] != "interface-only":
            raise ValueError("catalog entries are interface-only")
        if len(entry["idl_sha256"]) != 64:
            raise ValueError("idl_sha256 must be a SHA-256 hex digest")
    return True


def run_example(example, run=native):
    venue = example["venue_code"]
    packed = run("pack_record", venue, example["fee_bps"], example["spacing"], example["decimals"])
    unpacked = (
        run("unpack_venue", packed),
        run("unpack_fee_bps", packed),
        run("unpack_spacing", packed),
        run("unpack_decimals", packed),
    )
    return {
        "label": example["label"],
        "venue_code": venue,
        "packed": packed,
        "packed_le_hex": struct.pack("<Q", packed).hex(),
        "unpacked": list(unpacked),
        "fee_ppm": run("fee_ppm", example["fee_bps"]),
        "concentrated": run("is_concentrated_venue", venue),
        "display": (
            f"{example['label']}: venue={venue} fee={example['fee_bps']}bps "
            f"spacing={example['spacing']} decimals={example['decimals']}"
        ),
    }
