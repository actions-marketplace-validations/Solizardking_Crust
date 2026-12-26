#!/usr/bin/env python3
"""Check evidence records against the shared schema and the files they name.

    python3 scripts/check_evidence.py                 every record in evidence/records/
    python3 scripts/check_evidence.py FILE [FILE...]  only these
    python3 scripts/check_evidence.py --hash          refresh the artifact hashes

Beyond the schema: each artifact exists in this repository with the stated SHA-256, a
signature result names its exact profile, and a result that claims to have been checked
names the command and the files. A valid record is a description, not a verdict.
"""
import hashlib
import json
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SCHEMA = json.loads((ROOT / "evidence/evidence-v1.schema.json").read_text())
KNOWN = {"$schema", "$id", "title", "description", "type", "additionalProperties", "required", "properties", "const",
         "enum", "pattern", "minLength", "maxLength", "minItems", "maxItems", "items"}
TYPES = {"object": dict, "array": list, "string": str}


def problems(value, schema, where="record"):
    """The small part of JSON Schema that this schema uses. An unknown keyword is an error, never ignored."""
    if set(schema) - KNOWN:
        raise ValueError(f"the checker does not know {sorted(set(schema) - KNOWN)}")
    if "type" in schema and not isinstance(value, TYPES[schema["type"]]):
        return [f"{where}: expected {schema['type']}"]
    if "const" in schema and (value != schema["const"] or type(value) is not type(schema["const"])):
        return [f"{where}: must be {json.dumps(schema['const'])}"]
    if "enum" in schema and value not in schema["enum"]:
        return [f"{where}: {value!r} is not one of {schema['enum']}"]
    out = []
    if isinstance(value, str):
        if not schema.get("minLength", 0) <= len(value) <= schema.get("maxLength", len(value)):
            out.append(f"{where}: wrong length")
        if "pattern" in schema and not re.fullmatch(schema["pattern"].strip("^$"), value):
            out.append(f"{where}: does not match {schema['pattern']}")
    elif isinstance(value, list):
        if not schema.get("minItems", 0) <= len(value) <= schema.get("maxItems", len(value)):
            out.append(f"{where}: wrong number of entries")
        for i, item in enumerate(value):
            out += problems(item, schema["items"], f"{where}[{i}]")
    elif isinstance(value, dict):
        fields = schema["properties"]
        out += [f"{where}: missing {k}" for k in schema["required"] if k not in value]
        out += [f"{where}: unknown field {k}" for k in value if k not in fields]
        for k in value:
            if k in fields:
                out += problems(value[k], fields[k], f"{where}.{k}")
    return out


def check(record, root=ROOT):
    out = problems(record, SCHEMA)
    if out:
        return out
    for i, e in enumerate(record["evidence"]):
        where = f"evidence[{i}]"
        if (e["kind"] == "signature_conformance") != ("signature_profile" in e):
            out.append(f"{where}: a signature result, and only that, names its signature_profile")
        if e["status"] in ("local_checked", "independently_reviewed") and not (e["artifacts"] and e.get("command")):
            out.append(f"{where}: a checked result needs the command and the files")
        if (e["kind"] == "rpc_receipt") != (e["network"] == "devnet"):
            out.append(f"{where}: devnet evidence is an rpc_receipt, and nothing else is")
        for a in e["artifacts"]:
            path = (root / a["path"]).resolve()
            if not path.is_relative_to(root) or not path.is_file():
                out.append(f"{where}: no file {a['path']}")
            elif hashlib.sha256(path.read_bytes()).hexdigest() != a["sha256"]:
                out.append(f"{where}: {a['path']} has a different SHA-256")
    return out


def main(argv):
    refresh = "--hash" in argv
    files = [Path(a) for a in argv if a != "--hash"] or sorted((ROOT / "evidence/records").glob("*.json"))
    bad = 0
    for path in files:
        record = json.loads(path.read_text())
        if refresh:
            for e in record["evidence"]:
                for a in e["artifacts"]:
                    a["sha256"] = hashlib.sha256((ROOT / a["path"]).read_bytes()).hexdigest()
            path.write_text(json.dumps(record, indent=2) + "\n", encoding="utf-8", newline="\n")
        found = check(record)
        bad += bool(found)
        print(f"{path.name}: {'ok' if not found else 'FAILED'}")
        for line in found:
            print(f"  {line}")
    return 1 if bad or not files else 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
