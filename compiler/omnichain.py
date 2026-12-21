"""Compile one portable model into a package per Crustacean chain.

Crustacean is Crust's cross-chain message layer: one `chain omni;` spec is
specialized to Solana, Bitcoin, Ethereum, Zcash and Cardano, each with its own
Lean execution model and identical obligation statements."""
import hashlib
from pathlib import Path

from chains import get_chain
from .codegen_lean import canonical_json, generate_module, obligations_manifest
from .errors import CompileError
from .lexer import tokenize
from .spec import check_spec, parse_spec_source

TARGETS = ("solana", "bitcoin", "ethereum", "zcash", "cardano")


def compile_omni(source, out):
    tokens = tokenize(source)
    if len(tokens) < 7 or tokens[0].text != "spec" or (
            [t.text for t in tokens[2:6]] != ["{", "chain", "omni", ";"]):
        raise CompileError("expected 'spec NAME { chain omni;'")
    token = tokens[4]
    lines = source.split("\n")
    start = sum(len(line)+1 for line in lines[:token.line-1]) + token.col - 1
    if source[start:start+4] != "omni":
        raise CompileError("could not locate the omnichain declaration")
    builds = {}
    for chain in TARGETS:
        specialized = source[:start] + chain + source[start+4:]
        spec = check_spec(parse_spec_source(specialized))
        model = generate_module(spec, get_chain(chain)).encode("utf-8")
        manifest = obligations_manifest(spec, specialized)
        builds[chain] = (specialized.encode("utf-8"), model, manifest)
    out = Path(out)
    # New directory only: no overwrites and no mixed evidence from prior builds.
    out.mkdir()
    report = {"schema":"crust/omnichain/v1", "fidelity":"model-level",
              "source_sha256":hashlib.sha256(source.encode()).hexdigest(),
              "targets":{}, "network_enabled":False, "native_bytecode":False}
    for chain, (target_source, model, manifest) in builds.items():
        payloads = {"message.crust":target_source, "model.lean":model,
                    "obligations.json":canonical_json(manifest)+b"\n"}
        folder = out / chain
        folder.mkdir()
        report["targets"][chain] = {}
        for name, data in payloads.items():
            (folder/name).write_bytes(data)
            report["targets"][chain][name] = hashlib.sha256(data).hexdigest()
    (out/"omnichain.json").write_bytes(canonical_json(report)+b"\n")
    return report
