"""CA-06 inventory v3: deterministic Rust function inventory (no rustc needed).

`probe` subcommand: extract every `fn` body from a pinned Rust tree.
`selftest` subcommand: run the same scanner on a synthetic file that exercises
the edge cases (nested blocks, braces in strings/comments/chars, cfg gates,
trait default bodies, generics, method receivers) and print the result.
"""

import hashlib
import json
import re
import sys
from pathlib import Path

SCAN_DIRS = [
    "src",
    "regex-syntax/src",
    "regex-automata/src",
    "regex-lite/src",
    "regex-capi/src",
]

IDENT_RE = re.compile(r"[A-Za-z_][A-Za-z0-9_]*")


def mask(text: str) -> str:
    """Replace comments/strings/char-literals with spaces, length preserved."""
    out = []
    i, n = 0, len(text)
    while i < n:
        c = text[i]
        if c == "/" and i + 1 < n and text[i + 1] == "/":
            j = text.find("\n", i)
            j = n if j < 0 else j
            out.append(" " * (j - i))
            i = j
            continue
        if c == "/" and i + 1 < n and text[i + 1] == "*":
            j = text.find("*/", i + 2)
            j = n if j < 0 else j + 2
            out.append(" " * (j - i))
            i = j
            continue
        if c == '"':
            j = i + 1
            while j < n:
                if text[j] == "\\":
                    j += 2
                    continue
                if text[j] == '"':
                    j += 1
                    break
                j += 1
            out.append(" " * (j - i))
            i = j
            continue
        if c == "'":
            m = re.match(r"'(?:\\.|[^'\\])'", text[i:i + 8])
            if m:
                out.append(" " * m.end())
                i += m.end()
                continue
        out.append(c)
        i += 1
    return "".join(out)


def brace_end(m: str, open_idx: int) -> int:
    d = 0
    for i in range(open_idx, len(m)):
        if m[i] == "{":
            d += 1
        elif m[i] == "}":
            d -= 1
            if d == 0:
                return i
    return -1


def line_of(text: str, pos: int) -> int:
    return text.count("\n", 0, pos) + 1


def find_body_or_semi(m: str, k: int):
    """From after `fn <name>`, find the `{` opening the body at modifier depth 0.
    Returns (open_idx, sig_end) or (-1, pos_of_semi) for declarations."""
    n = len(m)
    p = k
    # skip generics <...> and params (...) and return type by tracking depth of ()[]<>
    angle = 0
    paren = 0
    while p < n:
        ch = m[p]
        if ch == "<":
            angle += 1
        elif ch == ">":
            # could be `->` arrow; treat a '>' after '-' as not closing generics
            if angle > 0 and not (p > 0 and m[p - 1] == "-"):
                angle -= 1
        elif ch == "(":
            paren += 1
        elif ch == ")":
            paren -= 1
        elif ch == "{" and angle <= 0 and paren <= 0:
            return p, p
        elif ch == ";" and angle <= 0 and paren <= 0:
            return -1, p
        p += 1
    return -1, n


def scan_file(rel: str, text: str):
    m = mask(text)
    n = len(m)
    # test module regions
    test_ranges = []
    for mo in re.finditer(r"#\[cfg\(test\)\]\s*mod\s+\w+\s*\{", m):
        op = m.index("{", mo.end() - 1)
        e = brace_end(m, op)
        if e > 0:
            test_ranges.append((op, e))

    def in_test(pos: int) -> bool:
        return any(a <= pos <= b for a, b in test_ranges)

    entries = []
    for mo in re.finditer(r"\bfn\b", m):
        pos = mo.start()
        if pos > 0 and (m[pos - 1].isalnum() or m[pos - 1] == "_"):
            continue
        k = mo.end()
        while k < n and m[k].isspace():
            k += 1
        nm = IDENT_RE.match(m, k)
        if not nm:
            continue
        name = nm.group(0)
        body_open, sig_end = find_body_or_semi(m, nm.end())
        if body_open < 0:
            entries.append({
                "file": rel, "line": line_of(text, pos), "name": name,
                "kind": "trait-decl", "ctx": "", "flags": [],
                "sig": " ".join(text[pos:sig_end].split())[:200],
                "body": "", "body_sha256": None,
            })
            continue
        close = brace_end(m, body_open)
        if close < 0:
            continue
        ctx, ctx_kind = context_at(m, pos)
        attrs = attrs_before(m, pos)
        flags = []
        if in_test(pos):
            flags.append("test")
        if any(re.search(r"cfg\s*\(\s*test\s*\)", a) for a in attrs):
            flags.append("test")
        if any("cfg" in a for a in attrs) and "test" not in flags:
            flags.append("cfg-gated")
        kind = {"impl": "inherent", "trait": "trait-default", "mod": "top-level", "file": "top-level"}[ctx_kind]
        body = text[body_open:close + 1]
        entries.append({
            "file": rel, "line": line_of(text, pos), "name": name, "kind": kind,
            "ctx": ctx, "flags": flags,
            "sig": " ".join(text[pos:body_open].split())[:240],
            "body": body,
            "body_sha256": hashlib.sha256(body.encode("utf-8")).hexdigest(),
        })
    return entries


def _classify(hdr: str):
    hm = re.search(r"\b(impl|trait|mod)\b", hdr)
    if hm:
        tail = hdr[hm.end():].strip()
        ids = IDENT_RE.findall(tail)
        return hm.group(1), (ids[-1] if ids else "")
    return "other", ""


def context_at(m: str, pos: int):
    stack = []
    i = 0
    while i < pos:
        c = m[i]
        if c == "{":
            hdr = m[max(0, i - 400):i]
            cut = max(hdr.rfind(";"), hdr.rfind("{"), hdr.rfind("}"))
            hdr = hdr[cut + 1:].strip()
            kind, name = _classify(hdr)
            stack.append((kind, name))
        elif c == "}":
            if stack:
                stack.pop()
        i += 1
    for kind, name in reversed(stack):
        if kind in ("impl", "trait", "mod"):
            return name, kind
    return "", "file"


def attrs_before(m: str, pos: int):
    window = m[max(0, pos - 600):pos]
    cut = max(window.rfind(";"), window.rfind("{"), window.rfind("}"))
    seg = window[cut + 1:]
    return ["#[" + a.group(1) + "]" for a in re.finditer(r"#\[([^\]]*)\]", seg)]


# ---------------------------------------------------------------- probe
def probe(root: Path, out_path: Path):
    entries = []
    files = []
    for d in SCAN_DIRS:
        files += sorted((root / d).rglob("*.rs"))
    for p in files:
        rel = str(p.relative_to(root))
        text = p.read_text(encoding="utf-8", errors="replace")
        entries += scan_file(rel, text)
    active = [e for e in entries if e["kind"] != "trait-decl"
              and "test" not in e["flags"] and "cfg-gated" not in e["flags"]]
    counts = {
        "rust_files_scanned": len(files),
        "fn_tokens": len(entries),
        "trait_decl_no_body": sum(1 for e in entries if e["kind"] == "trait-decl"),
        "test_bodies": sum(1 for e in entries if "test" in e["flags"]),
        "cfg_gated_bodies": sum(1 for e in entries if "cfg-gated" in e["flags"]),
        "active_bodies": len(active),
        "active_by_kind": {k: sum(1 for e in active if e["kind"] == k)
                           for k in ("top-level", "inherent", "trait-default")},
    }
    out_path.write_text(json.dumps({"counts": counts, "entries": entries}, ensure_ascii=False), encoding="utf-8")
    print(json.dumps(counts, indent=2))


# ---------------------------------------------------------------- selftest
EDGE = r'''
// a comment with { and fn
fn a(x: u64) -> bool {
    if x > 0 { let s = "a } b"; true } else { false }
}

fn b(s: &str) -> bool {
    let c = '}';
    s.len() > 0 && c != '{'
}

pub(crate) fn c<T: IntoIterator<Item = u8>>(t: T) -> usize {
    let v: Vec<u8> = t.into_iter().collect();
    v.len()
}

trait T {
    fn no_body(&self) -> bool;
    fn default_body(&self) -> bool { true }
}

impl T for u8 {
    fn no_body(&self) -> bool { *self == 0 }
}

struct S;

impl S {
    fn method(&self, x: u32) -> u32 {
        match x { 1 => 10, _ => 20 }
    }
}

#[cfg(feature = "unicode")]
fn gated() -> bool { true }

#[cfg(test)]
mod tests {
    #[test]
    fn t1() { assert!(true); }
}

fn after_tests() -> u64 { 42 }
'''


def selftest():
    entries = scan_file("edge.rs", EDGE)
    for e in entries:
        print(f'{e["line"]:3} {e["name"]:14} {e["kind"]:14} {",".join(e["flags"]):10} ctx={e["ctx"]!r} body_sha={str(e["body_sha256"])[:8]}')
    active = [e for e in entries if e["kind"] != "trait-decl" and "test" not in e["flags"] and "cfg-gated" not in e["flags"]]
    names = [e["name"] for e in active]
    assert names == ["a", "b", "c", "default_body", "no_body", "method", "after_tests"], names
    by = {e["name"]: e for e in entries}
    assert mask(by["a"]["body"]).count("{") == mask(by["a"]["body"]).count("}")
    assert mask(by["b"]["body"]).count("{") == mask(by["b"]["body"]).count("}")
    assert by["c"]["kind"] == "top-level", by["c"]
    assert by["default_body"]["kind"] == "trait-default"
    assert by["no_body"]["kind"] == "inherent"
    assert by["method"]["kind"] == "inherent"
    assert by["gated"]["flags"] == ["cfg-gated"], by["gated"]
    assert by["t1"]["flags"] == ["test"]
    assert by["after_tests"]["kind"] == "top-level"
    print("selftest ok: active =", len(active))


if __name__ == "__main__":
    cmd = sys.argv[1]
    if cmd == "probe":
        probe(Path(sys.argv[2]), Path(sys.argv[3]))
    elif cmd == "selftest":
        selftest()
    else:
        print("usage: inventory.py probe <root> <out.json> | selftest")
