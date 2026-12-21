"""Run TypeScript-generated instruction bytes and account metas on LiteSVM."""
import json
from pathlib import Path
import subprocess
import sys

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
from native.token_quickstart import demo


def instruction(pid, src, dst, source_state):
    proc = subprocess.run(["node", str(Path(__file__).with_name("fixture.mjs")), pid, src, dst,
                           source_state.hex()], check=True, capture_output=True, text=True, timeout=20)
    return json.loads(proc.stdout)


if __name__ == "__main__":
    _, receipt = demo(external_instruction=instruction)
    baseline = json.loads((ROOT / "native/receipts/ctc1-quickstart.json").read_text())
    if receipt != baseline:
        raise SystemExit("Generated client differs from the native reference receipt")
    print(json.dumps(receipt, indent=2))
