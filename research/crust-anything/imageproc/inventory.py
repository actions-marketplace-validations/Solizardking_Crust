"""Inventory named function bodies from two matching rustc 1.95.0 dumps.

Count each named body once after configuration and macro expansion, including
generics, private/inner functions and trait defaults. Exclude trait requirements,
closures, const/static initializers and derived methods. Keep user macros,
including distinct impls sharing a line. Export def paths without session-local
ids or checkout paths. Their impl ordinals depend on the pinned profile.
The parser relies on this rustc version's debug format and indentation.
"""

import re
from pathlib import Path


def _contexts(path):
    # HIR spans have syntax contexts but no AutomaticallyDerived attributes.
    # Join those contexts to rustc's expansion table (same crate + flags).
    text = path.read_text(encoding="utf-8")
    expansions = {
        key: (kind, name)
        for key, kind, name in re.findall(
            r'^([\w:{}]+): parent: .*kind: Macro\((Derive|Bang), "([^"]+)"\)$',
            text, re.M,
        )
    }
    contexts = {
        number: expansions[key]
        for number, key in re.findall(
            r"^#(\d+): parent: #\d+, outer_mark: \(([\w:{}]+),", text, re.M
        ) if key in expansions
    }
    derived = set(re.findall(r"#\[automatically_derived\s+/\*\s*\d+#(\d+)\s*\*/\]", text))
    if "\nSyntaxContexts:\n" not in text or not text.rstrip().endswith("*/"):
        raise ValueError("unrecognized rustc hygiene dump")
    if any(ctx not in contexts or contexts[ctx][0] != "Derive" for ctx in derived):
        raise ValueError("unresolved automatically_derived attribute")
    return contexts, derived


def _owners(path):
    # Keep one owner at a time. The full HIR includes every expression.
    block = []
    with path.open(encoding="utf-8") as stream:
        for line in stream:
            block.append(line)
            if line == "}\n":
                yield "".join(block)
                block.clear()
    if block:
        raise ValueError("truncated HIR owner")


_OWNER = re.compile(r"(DefId\(0:\d+ ~ (\w+)\[[0-9a-f]+\](.*?)\)) => OwnerNodes \{\n")
_SPAN = re.compile(r"^ {16}span: (?:.*/)?(src/[^:]+\.rs):(\d+):\d+: \d+:\d+ \(#(\d+)\),$", re.M)
# Item, impl method and trait default use three different BodyId wrappers.
_BODY = re.compile(
    r"^ {20}(?:body: |Provided\(\n +)?BodyId \{\n +hir_id: HirId\((DefId\(.+\))\.(\d+)\),$",
    re.M,
)


def inventory(path: Path) -> list[dict]:
    """Read hir-tree at path and expanded,hygiene in sibling hygiene.txt."""
    contexts, derived = _contexts(path.with_name("hygiene.txt"))
    rows = {}
    for block in _owners(path):
        header = _OWNER.match(block)
        if not header:
            raise ValueError("unexpected owner header")
        owner, crate, suffix = header.groups()
        decl = block.partition("\n    parents: ")[0]
        if not re.search(r"^ {16}kind: Fn(?: \{|\()$", decl, re.M):
            continue
        if "\n        node: TraitItem(" in decl and "\n                    Required(" in decl:
            continue
        spans = _SPAN.findall(decl)
        bodies = _BODY.findall(decl)
        if len(spans) != 1 or len(bodies) != 1:
            raise ValueError(f"missing or ambiguous function span/body: {owner}")
        ref, index = bodies[0]
        if ref != owner or f"\n        {index}: Body {{" not in block:
            raise ValueError(f"missing owner body: {owner}")
        file, line, ctx = spans[0]
        key = crate + suffix
        row = dict(id=key, name=key.rsplit("::", 1)[-1], file=file, line=int(line))
        if ctx != "0":
            if ctx not in contexts:
                raise ValueError(f"missing expansion context {ctx}: {owner}")
            kind, macro = contexts[ctx]
            if kind == "Derive" and ctx in derived:
                continue
            if kind != "Bang":
                raise ValueError(f"unrecognized expansion: {owner}")
            row["macro"] = macro
        if key in rows:
            raise ValueError(f"duplicate definition: {key}")
        rows[key] = row
    if not rows:
        raise ValueError("no function definitions")
    return [rows[key] for key in sorted(rows)]
