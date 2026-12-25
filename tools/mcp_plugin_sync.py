#!/usr/bin/env python3
"""CI parity gate for the portable MCP plugin (PR #350).

    python3 tools/mcp_plugin_sync.py                  # check, human-readable
    python3 tools/mcp_plugin_sync.py --check          # same, explicit
    python3 tools/mcp_plugin_sync.py --json-report    # check, report as JSON
    python3 tools/mcp_plugin_sync.py --report-file mcp-plugin-sync-report.json

PR #350 shipped a portable MCP plugin for the Crust MCP server:

  * plugins/crust/plugin.json  (the plugin manifest)
  * plugins/crust/mcp.json     (the MCP server manifest)
  * site/crust-mcp.json        (the same MCP manifest, served from the site)
  * plugins/crust/README.md    (the plugin's human-readable tool list)

The manifests point a client at https://crust.trade/mcp but do not
enumerate tools, so the README is the plugin's advertised tool list.
That list can drift from the server's registered tools exactly the
way the SKILL.md copies drifted before PR #380 added
tools/skill_sync.py for them. This gate fails (exit 1) when:

  * any canonical MCP tool name is missing, in its backticked form
    (`name`), from plugins/crust/README.md (server -> plugin drift);
  * any backticked `crust_*` name in plugins/crust/README.md is not a
    canonical tool name (plugin -> server drift: the plugin advertises
    a tool the server does not register);
  * plugins/crust/mcp.json and site/crust-mcp.json differ
    byte-for-byte (the two served copies of the MCP manifest).

The canonical tool-name list is derived from the repo itself, never
duplicated here: it is studio.toolchain.TOOL_NAMES, the public MCP
endpoint's own registry (the toolchain tools plus the farming preview
tools appended from studio.farm_preview) — the same registry
tools/skill_sync.py checks SKILL.md against.

The hub tools (crust_hub_*) are not in the per-name list, for the
same reason skill_sync.py excludes them: they live in
studio.hub.MCP_TOOLS, a separate directory service, and are not part
of the toolchain registry this plugin connects to.

There is deliberately no fix mode: plugins/crust/README.md is a
hand-written document, not a generated file, so there is nothing
safe to regenerate. Fix drift by editing the plugin side (manifest
or README) — never by changing server behaviour to match the plugin.

Scope: this gate compares committed text files against the tool
registry. It says nothing about correctness — model-level, like
everything in this repo. Exit codes: 0 in sync, 1 drift, 2
usage/environment errors (a plugin file or the registry is
unreadable). Standard library only.
"""
import argparse
import hashlib
import json
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

PLUGIN_README = "plugins/crust/README.md"
MCP_COPIES = ("plugins/crust/mcp.json", "site/crust-mcp.json")

# Backticked tool names in the plugin README: `crust_<word>`.
ADVERTISED_RE = re.compile(r"`(crust_[a-z0-9_]+)`")


def canonical_tool_names():
    """The public MCP toolchain registry's tool names, sorted.

    Derived by importing studio.toolchain — the same module the MCP
    endpoint serves its tools/list from — so the gate can never drift
    from the registry it checks the plugin against.
    """
    from studio import toolchain

    return sorted(toolchain.TOOL_NAMES)


def advertised_tool_names(text):
    """Tool names the plugin advertises: backticked `crust_*` names."""
    return sorted(set(ADVERTISED_RE.findall(text)))


def check(root, tool_names):
    """Compare the plugin under `root` against `tool_names`.

    Returns a report dict. Raises OSError if a plugin file cannot be
    read.
    """
    root = Path(root)
    readme_text = (root / PLUGIN_README).read_text(encoding="utf-8")
    advertised = advertised_tool_names(readme_text)

    problems = []

    for name in tool_names:
        if name not in advertised:
            problems.append(
                f"{PLUGIN_README} does not advertise `{name}` "
                "(canonical MCP tool from studio.toolchain.TOOL_NAMES)"
            )
    for name in advertised:
        if name not in tool_names:
            problems.append(
                f"{PLUGIN_README} advertises `{name}`, which is not a "
                "canonical MCP tool in studio.toolchain.TOOL_NAMES"
            )

    blobs = {}
    for rel in MCP_COPIES:
        blobs[rel] = (root / rel).read_bytes()
    first, second = MCP_COPIES
    if blobs[first] != blobs[second]:
        problems.append(
            f"{first} and {second} differ "
            f"(sha256 {hashlib.sha256(blobs[first]).hexdigest()[:12]} vs "
            f"{hashlib.sha256(blobs[second]).hexdigest()[:12]}); "
            "the two MCP manifest copies must stay byte-identical"
        )

    return {
        "ok": not problems,
        "plugin_readme": PLUGIN_README,
        "mcp_copies": list(MCP_COPIES),
        "tool_names": list(tool_names),
        "advertised_tool_names": advertised,
        "problems": problems,
    }


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--check", action="store_true",
                        help="check only (the default; there is no fix mode)")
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
        print(f"mcp_plugin_sync: cannot load studio.toolchain registry: {exc}",
              file=sys.stderr)
        return 2

    try:
        report = check(args.root, tool_names)
    except (OSError, UnicodeDecodeError) as exc:
        print(f"mcp_plugin_sync: cannot read a plugin file: {exc}",
              file=sys.stderr)
        return 2

    if args.json_report or args.report_file:
        payload = json.dumps(report, indent=2, sort_keys=True)
        if args.json_report:
            print(payload)
        if args.report_file:
            Path(args.report_file).write_text(payload + "\n")
    else:
        if report["ok"]:
            print(f"mcp plugin in sync: {len(report['tool_names'])} canonical "
                  f"tool names advertised in {PLUGIN_README}, "
                  f"{len(report['mcp_copies'])} MCP manifest copies "
                  "byte-identical")
        else:
            for problem in report["problems"]:
                print(f"FAIL: {problem}")
    return 0 if report["ok"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
