# SPDX-License-Identifier: Apache-2.0
"""Commit-scan annotations. Markers are not part of fixture semantics."""
from __future__ import annotations

MARKERS = (
    "// pragma: allowlist secret",
    "# pragma: allowlist secret",
    "<!-- pragma: allowlist secret -->",
)


def strip_allowlist(text: str) -> str:
    lines = []
    for line in text.splitlines():
        for marker in MARKERS:
            idx = line.find(marker)
            if idx >= 0:
                line = line[:idx].rstrip()
                if line.endswith(","):
                    pass
        lines.append(line)
    return "\n".join(lines) + ("\n" if text.endswith("\n") else "")


def annotate_line(line: str, style: str) -> str:
    if "pragma: allowlist secret" in line:
        return line
    if style == "hash":
        return line.rstrip() + "  # pragma: allowlist secret"
    if style == "slash":
        return line.rstrip() + "  // pragma: allowlist secret"
    if style == "html":
        return line.rstrip() + "  <!-- pragma: allowlist secret -->"
    raise ValueError(style)
