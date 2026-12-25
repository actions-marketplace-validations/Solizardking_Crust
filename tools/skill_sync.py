#!/usr/bin/env python3
"""CI sync gate for the duplicated agent skill docs.

    python3 tools/skill_sync.py                 # check, human-readable
    python3 tools/skill_sync.py --json-report   # check, report as JSON
    python3 tools/skill_sync.py --report-file skill-sync-report.json

The agent skill ships in two copies that must not drift apart:

  * SKILL.md       (repository root)
  * site/SKILL.md  (served from the site tree)

PR #345 had to update both copies by hand, and the farming MCP tool
index was later found missing from the skill entirely (the gap draft
PR #347 exists to restore). This gate fails (exit 1) when:

  * the two SKILL.md copies differ byte-for-byte;
  * any canonical MCP tool name is missing, in its backticked index
    form (`name`), from either copy.

The canonical tool-name list is derived from the repo itself, never
duplicated here: it is studio.toolchain.TOOL_NAMES, the public MCP
endpoint's own registry (the toolchain tools plus the farming
preview tools appended from studio.farm_preview). When a tool is
added to or removed from that registry, this gate starts requiring
or stops requiring its index entry in both skill copies.

site/llms.txt is deliberately NOT checked: it is a short link index
with its own structure, not a mirror of SKILL.md — PR #345 touched
it only to add one link line. No byte or section invariant between
llms.txt and SKILL.md exists in the repo, so there is nothing sound
to encode.

The hub tools (crust_hub_*) are also not in the per-name list: they
live in studio.hub.MCP_TOOLS, a separate directory service, and
SKILL.md covers them by their `crust_hub_` prefix plus the two write
tools by name. The per-name requirement tracks the toolchain
registry only.

Scope: this gate compares committed text files against the tool
registry. It says nothing about correctness — model-level, like
everything in this repo. Exit codes: 0 in sync, 1 drift or missing
index entry, 2 usage/environment errors (a copy or the registry is
unreadable). Standard library only.
"""
import argparse
import hashlib
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

COPIES = ("SKILL.md", "site/SKILL.md")


def canonical_tool_names():
    """The public MCP toolchain registry's tool names, sorted.

    Derived by importing studio.toolchain — the same module the MCP
    endpoint serves its tools/list from — so the gate can never drift
    from the registry it checks the docs against.
    """
    from studio import toolchain

    return sorted(toolchain.TOOL_NAMES)


def check(root, tool_names):
    """Compare the skill copies under `root`. Returns a report dict.

    `tool_names` is the canonical list every copy must index. Raises
    OSError if a copy cannot be read.
    """
    root = Path(root)
    blobs = {}
    for rel in COPIES:
        blobs[rel] = (root / rel).read_bytes()

    problems = []

    first, second = COPIES
    if blobs[first] != blobs[second]:
        problems.append(
            f"{first} and {second} differ "
            f"(sha256 {hashlib.sha256(blobs[first]).hexdigest()[:12]} vs "
            f"{hashlib.sha256(blobs[second]).hexdigest()[:12]}); "
            "the two skill copies must stay byte-identical"
        )

    for rel in COPIES:
        text = blobs[rel].decode("utf-8")
        for name in tool_names:
            if f"`{name}`" not in text:
                problems.append(
                    f"{rel} does not index `{name}` "
                    "(canonical MCP tool from studio.toolchain.TOOL_NAMES)"
                )

    return {
        "ok": not problems,
        "copies": list(COPIES),
        "tool_names": list(tool_names),
        "problems": problems,
    }


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--root", default=str(ROOT),
                        help="repository root to check (default: this repo)")
    parser.add_argument("--json-report", action="store_true",
                        help="print the report as JSON")
    parser.add_argument("--report-file",
                        help="also write the JSON report to this path")
    args = parser.parse_args(argv)

    try:
        tool_names = canonical_tool_names()
    except Exception as exc:  # registry unreadable: environment error
        print(f"skill_sync: cannot load studio.toolchain registry: {exc}",
              file=sys.stderr)
        return 2

    try:
        report = check(args.root, tool_names)
    except (OSError, UnicodeDecodeError) as exc:
        print(f"skill_sync: cannot read a skill copy: {exc}", file=sys.stderr)
        return 2

    if args.json_report or args.report_file:
        payload = json.dumps(report, indent=2, sort_keys=True)
        if args.json_report:
            print(payload)
        if args.report_file:
            Path(args.report_file).write_text(payload + "\n")
    else:
        if report["ok"]:
            print(f"skill docs in sync: {len(report['copies'])} copies "
                  f"byte-identical, {len(report['tool_names'])} canonical "
                  "tool names indexed in each")
        else:
            for problem in report["problems"]:
                print(f"FAIL: {problem}")
    return 0 if report["ok"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
