"""Generate the dependency-free TypeScript codec from the CTC1 wire ABI."""
import argparse
import json
from pathlib import Path

HERE = Path(__file__).resolve().parent
parser = argparse.ArgumentParser(description=__doc__)
parser.add_argument("--check", action="store_true")
args = parser.parse_args()
abi = json.loads((HERE / "abi.json").read_text(encoding="utf-8"))
text = ("// Generated from abi.json by generate.py. Do not edit.\n"
        + "export const ABI = " + json.dumps(abi, indent=2) + " as const;\n\n"
        + (HERE / "codec.template").read_text(encoding="utf-8"))
target = HERE / "generated.ts"
if args.check:
    if not target.is_file() or target.read_text(encoding="utf-8") != text:
        raise SystemExit("Generated CTC1 client differs; run sdk/ctc1/generate.py")
else:
    target.write_text(text, encoding="utf-8")
