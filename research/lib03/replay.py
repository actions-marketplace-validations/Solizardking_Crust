"""Deterministic LIB-03 receipt. No network, no live data."""
import hashlib
import json

from .catalog import (
    CATALOG,
    EXAMPLES,
    GENERATED_PYTHON,
    SOURCE,
    generated,
    native,
    reference_pack,
    reference_unpack,
    run_example,
    validate_catalog,
)

BASE_COMMIT = "6a8217fbbb3b2ce4ff1dffd0f6ee31006a5a2163"


def report():
    validate_catalog()
    backend = generated()
    examples = []
    for example in EXAMPLES:
        expected_packed = reference_pack(
            example["venue_code"], example["fee_bps"], example["spacing"], example["decimals"]
        )
        results = [run_example(example, run) for run in (native, backend)]
        if results[0] != results[1]:
            raise ValueError("variant mismatch")
        result = results[0]
        if result["packed"] != expected_packed:
            raise ValueError("reference pack mismatch")
        if tuple(result["unpacked"]) != reference_unpack(expected_packed):
            raise ValueError("reference unpack mismatch")
        examples.append(result)

    # Negative controls: out-of-range records must be refused.
    refused = {}
    for name, args in {
        "unknown_venue": (5, 25, 0, 6),
        "fee_over_10000_bps": (1, 10001, 0, 6),
        "decimals_over_18": (1, 25, 0, 19),
    }.items():
        try:
            native("pack_record", *args)
            refused[name] = False
        except Exception:
            refused[name] = True
    if not all(refused.values()):
        raise ValueError("a negative control was not refused")

    catalog_canonical = json.dumps(CATALOG, sort_keys=True, separators=(",", ":"))
    return {
        "slot": "LIB-03",
        "issue": 1006,
        "base_commit": BASE_COMMIT,
        "crust_source_sha256_lf": hashlib.sha256(SOURCE.encode()).hexdigest(),
        "crust_source_bytes": len(SOURCE.encode()),
        "generated_python_bytes": len(GENERATED_PYTHON.encode()),
        "catalog_sha256_canonical": hashlib.sha256(catalog_canonical.encode()).hexdigest(),
        "catalog_entries": [
            {
                "venue_code": e["venue_code"],
                "protocol": e["protocol"],
                "program_name": e["program_name"],
                "idl_version": e["idl_version"],
                "idl_sha256": e["idl_sha256"],
                "instructions": e["instructions"],
                "accounts": e["accounts"],
                "support": e["support"],
            }
            for e in CATALOG["entries"]
        ],
        "examples": examples,
        "negative_controls_refused": refused,
        "compiled_natively": "adapters.crust pack/unpack/fee/display helpers via interpreter and generated Python",
        "interface_only": "IDL metadata catalog; no client generation, no live account decoding",
        "unsupported": CATALOG["unsupported"],
    }


if __name__ == "__main__":
    print(json.dumps(report(), sort_keys=True, indent=2))
