"""Freeze the prover corpus: copy the chain example specs into
prover/corpus/, compile their obligations manifests, prove them with
the local Lean kernel ONLY (endpoint/aristotle environment scrubbed),
and pin every artifact in the corpus manifest.

    python3 -m prover.freeze

Exit 0 only when every corpus obligation proved locally; a freeze
that pinned an open receipt would be a false pin, so it fails.
"""
import os
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from chains import CHAINS
from compiler.codegen_lean import canonical_json, obligations_manifest
from compiler.spec import check_spec, parse_spec_source
from prover import corpus as corpus_mod
from prover.engine import prove_spec

EXAMPLES = {
    "solana": "solana_transfer.crust",
    "bitcoin": "bitcoin_spend.crust",
    "ethereum": "ethereum_call.crust",
    "zcash": "zcash_spend.crust",
    "cardano": "cardano_spend.crust",
}

_LOCAL_ONLY_ENV = {k: v for k, v in os.environ.items()
                   if k not in ("CRUST_PROVER_URL", "CRUST_PROVER_API_KEY",
                                "CRUST_ARISTOTLE_LIVE")}


def freeze(corpus_dir=corpus_mod.CORPUS_DIR) -> int:
    corpus_dir = Path(corpus_dir)
    specs_dir = corpus_dir / "specs"
    receipts_dir = corpus_dir / "receipts"
    specs_dir.mkdir(parents=True, exist_ok=True)
    receipts_dir.mkdir(parents=True, exist_ok=True)
    root = Path(__file__).resolve().parent.parent
    entries = []
    ok = True
    for chain in sorted(CHAINS):
        example = root / "chains" / "examples" / EXAMPLES[chain]
        source_text = example.read_text()
        spec = check_spec(parse_spec_source(source_text))
        spec_rel = f"specs/{EXAMPLES[chain]}"
        (corpus_dir / spec_rel).write_text(source_text)
        manifest = obligations_manifest(spec, source_text)
        ob_rel = f"specs/{spec.name}.obligations.json"
        (corpus_dir / ob_rel).write_bytes(canonical_json(manifest) + b"\n")
        receipt = prove_spec(corpus_dir / spec_rel, environ=_LOCAL_ONLY_ENV)
        receipt_rel = f"receipts/{spec.name}.receipt.json"
        (corpus_dir / receipt_rel).write_bytes(
            canonical_json(receipt) + b"\n")
        summary = receipt["summary"]
        print(f"{chain}: {summary['proved']}/{summary['total']} proved "
              f"(local kernel only)")
        if not summary["verified"]:
            ok = False
        entries.append({
            "chain": chain,
            "spec": spec.name,
            "spec_path": spec_rel,
            "spec_sha256": corpus_mod._sha_bytes(source_text.encode()),
            "obligations_path": ob_rel,
            "obligations_sha256": corpus_mod._sha_bytes(
                (corpus_dir / ob_rel).read_bytes()),
            "receipt_path": receipt_rel,
            "receipt_sha256": corpus_mod._sha_bytes(
                (corpus_dir / receipt_rel).read_bytes()),
        })
    manifest = corpus_mod.build_manifest(entries)
    (corpus_dir / "manifest.json").write_bytes(
        canonical_json(manifest) + b"\n")
    print(f"manifest_sha256: {manifest['manifest_sha256']}")
    return 0 if ok else 1


def main():
    return freeze()


if __name__ == "__main__":
    raise SystemExit(main())
