"""Read-only Imperial x Crust schema and evidence lookup. No live API, accounts, or orders."""
from __future__ import annotations

from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
PACK = ROOT / "research" / "imperial-crust" / "python"


def tools():
    def tool(name, desc, props, required):
        return {
            "name": name,
            "description": desc,
            "inputSchema": {
                "type": "object",
                "properties": props,
                "required": required,
                "additionalProperties": False,
            },
            "annotations": {"readOnlyHint": True, "openWorldHint": False},
        }

    schema_id = {"type": "string", "minLength": 1, "maxLength": 64}
    lane = {"type": "string", "enum": ["IMP-01", "IMP-02", "IMP-03", "IMP-04", "IMP-05"]}
    return [
        tool(
            "crust_imp_schema",
            "Return a bundled fictional Imperial-research fixture schema and its freshness. Not a live Imperial API schema.",
            {"schema_id": schema_id},
            ["schema_id"],
        ),
        tool(
            "crust_imp_evidence",
            "Return bundled paper-only evidence for one IMP lane. No accounts, wallets, routing, or orders.",
            {"lane": lane},
            ["lane"],
        ),
    ]


def _catalog():
    if str(PACK) not in sys.path:
        sys.path.insert(0, str(PACK))
    import mcp_catalog
    return mcp_catalog


def call(name, args):
    catalog = _catalog()
    if name == "crust_imp_schema":
        return catalog.schema_lookup(args["schema_id"])
    if name == "crust_imp_evidence":
        return catalog.evidence_lookup(args["lane"])
    raise ValueError("Unknown Imperial research preview tool.")
