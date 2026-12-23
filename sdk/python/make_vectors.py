"""Write sdk/vectors: what each example sent to the local Solana VM, and what the VM answered.

The TypeScript SDK must build the same instructions and read the same accounts. Tests also run this
file and compare.

    crust python sdk/python/make_vectors.py [--check]
"""
import importlib
import json
from pathlib import Path
import sys

HERE = Path(__file__).resolve().parent
sys.path[0:0] = [str(HERE), str(HERE / "examples")]
VECTORS = HERE.parent / "vectors"
EXAMPLES = {"payments": "Deal", "token_accounting": "Deal", "agent_policy": "Budget"}


def vector(example: str) -> dict:
    vm = importlib.import_module(example).run(say=lambda *_: None)
    app, account = vm.app, EXAMPLES[example]
    names = {bytes(i["discriminator"]): i["name"] for i in app.idl["instructions"]}
    sent = []
    for instructions, result in vm.history:
        for i in instructions:
            ours = i.program_id == app.program_id
            sent.append({
                "name": names[i.data[:8]] if ours else "create", "program_id": i.program_id, "data": i.data.hex(),
                "accounts": [{"address": a.address, "signer": a.signer, "writable": a.writable} for a in i.accounts],
                "code": (result.code or 0) if ours else None, "error": result.error if ours else None})
    holder = vm.address({"payments": "deal", "token_accounting": "deal", "agent_policy": "budget"}[example])
    fields = {name: str(n + 1) if typ == "u64" else vm.address(name) for n, (name, typ) in enumerate(app._fields[account])}
    raw = app._tags[account] + b"".join(int(v).to_bytes(8, "little") if v.isdigit() else _raw(v) for v in fields.values())
    return {"schema": "crust/sdk-vector/v1", "example": example, "program_id": app.program_id, "idl": app.idl,
            "account": {"type": account, "space": app.space(account), "reserve": str(app.reserve(account)),
                        "holder": holder, "authority": app.authority(holder), "data": raw.hex(), "fields": fields},
            "sent": sent}


def _raw(text):
    from crust_sdk import address_bytes
    return address_bytes(text)


def main(check=False) -> int:
    stale = []
    for example in EXAMPLES:
        text, path = json.dumps(vector(example), indent=1) + "\n", VECTORS / f"{example}.json"
        if check:
            stale += [] if path.is_file() and path.read_text(encoding="utf-8") == text else [path.name]
        else:
            path.write_text(text, encoding="utf-8")
    print("out of date: " + ", ".join(stale) if stale else "vectors are up to date" if check else "vectors written")
    return 1 if stale else 0


if __name__ == "__main__":
    raise SystemExit(main("--check" in sys.argv))
