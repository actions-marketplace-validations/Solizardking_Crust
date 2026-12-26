#!/usr/bin/env python3
"""Automatic lowering of a documented subset of dtolnay/itoa to Crust.

Reads the pinned itoa source (never executes it, never runs its build
scripts or macros), inventories the active function bodies for the pinned
profile, and generates `itoa.crust` plus `inventory.json`.

Pinned profile: x86_64-unknown-linux-gnu, default features (no `no-panic`),
target_pointer_width = 64. Macro-generated bodies are counted per expansion
that is active on this profile; the generic `enc_16lsd` counts once.

Lowering rules (the documented subset). A body is generated only if one of
these rules applies; everything else stays in the denominator as blocked
with a reason. No hand-ported body is counted as automatic: every generated
Crust function is emitted by this program from constants and structure
extracted from the pinned source, and generation fails closed if an
expected source pattern is absent.

R1 pure-arithmetic: a free function over u32/u64 with `let` bindings,
   integer arithmetic (+ - * / %), shifts rewritten as division by a power
   of two (Crust has no shift operator), `debug_assert!` rewritten as
   Crust `assert`, and a tuple return split into one Crust function per
   component (Crust has no tuples). Applies to: divmod100.
R2 fmt-offset skeleton: the `Unsigned::fmt` template body with the unsafe
   buffer writes removed (Crust has no arrays, pointers or string
   operations beyond equality), the `while` loop rewritten as recursion,
   casts erased, and `buf.len()` / the input value made explicit
   parameters. What remains is exactly the offset arithmetic that decides
   the output length. Applies to: fmt for u8/u16/u32/u64.
R3 write-offset: the `Sealed::write` bodies with the slice-to-str
   conversion removed and the `Unsigned::fmt` result made an explicit
   parameter; the remaining offset arithmetic (including the sign byte)
   is emitted verbatim. Applies to: write for u8/u16/u32/u64, i8/i16/i32/
   i64, and the isize/usize delegations on a 64-bit target.

Blocked reasons are recorded per body in inventory.json. In particular the
actual digit bytes are NOT generated: Crust cannot express the buffer
writes, so this lowering covers integer formatting *bounds and offsets*,
not the produced string. Formally proved count is zero.

Translation classes (kept separate; never summed as full translations):
- full supported-domain body lowering: divmod100 only (1 body).
- partial arithmetic projection: the 14 fmt/write bodies, whose offset
  arithmetic is lowered while buffer/digit writes are removed. Useful
  scope-specific work, not full function translations.
- blocked: 11 bodies, kept in the 26-body denominator.

The inventory is pinned source/template-derived, not rustc-derived: bodies
are enumerated from the pinned source structure and macro invocation lists,
each with its stable source location (file, template/body line range, macro
invocation line where applicable) and a SHA-256 of the exact source span.
"""

import argparse
import hashlib
import json
import re
import sys
from pathlib import Path

PINNED_COMMIT = "9339ca99a43c550b5ee36e2afe524d1c90413461"

# MAX_STR_LEN per the source formulas:
#   unsigned: MAX.ilog10() + 1 ; signed: MAX.ilog10() + 2
TYPE_MAX = {
    "u8": 2**8 - 1, "u16": 2**16 - 1, "u32": 2**32 - 1, "u64": 2**64 - 1,
    "u128": 2**128 - 1,
    "i8": 2**7 - 1, "i16": 2**15 - 1, "i32": 2**31 - 1, "i64": 2**63 - 1,
    "i128": 2**127 - 1,
}


def ilog10(n):
    return len(str(n)) - 1


def max_str_len(t):
    if t.startswith("u"):
        return ilog10(TYPE_MAX[t]) + 1
    return ilog10(TYPE_MAX[t]) + 2


def require(cond, msg):
    if not cond:
        raise SystemExit(f"lowering failed closed: {msg}")


def extract_fn_body(src, header_regex):
    m = re.search(header_regex, src)
    require(m, f"pattern not found: {header_regex}")
    start = src.index("{", m.end() - 1)
    depth = 0
    for i in range(start, len(src)):
        if src[i] == "{":
            depth += 1
        elif src[i] == "}":
            depth -= 1
            if depth == 0:
                return src[start + 1:i]
    raise SystemExit("unbalanced braces")


def fn_span(src, header_regex, nth=0):
    """(start_line, end_line, exact_text) for a fn header through its close."""
    matches = list(re.finditer(header_regex, src))
    require(len(matches) > nth, f"pattern not found: {header_regex} [{nth}]")
    m = matches[nth]
    start = src.index("{", m.end() - 1)
    depth = 0
    for i in range(start, len(src)):
        if src[i] == "{":
            depth += 1
        elif src[i] == "}":
            depth -= 1
            if depth == 0:
                text = src[m.start():i + 1]
                return (src.count("\n", 0, m.start()) + 1,
                        src.count("\n", 0, i) + 1, text)
    raise SystemExit("unbalanced braces")


def source_ref(src, header_regex, file="src/lib.rs", invocation=None, nth=0):
    a, b, text = fn_span(src, header_regex, nth)
    ref = {"file": file, "body_lines": [a, b]}
    digest_text = text
    if invocation is not None:
        m = re.search(invocation, src)
        require(m, f"invocation not found: {invocation}")
        ref["invocation_line"] = src.count("\n", 0, m.start()) + 1
        digest_text = text + "\n" + m.group(0)
    ref["span_sha256"] = hashlib.sha256(digest_text.encode()).hexdigest()
    return ref


def source_ref_nth(src, header_regex, nth, invocation=None):
    return source_ref(src, header_regex, invocation=invocation, nth=nth)


def inventory(src, u128_src):
    """Enumerate active bodies on the pinned profile from source structure."""
    bodies = []

    def add(name, kind, status, reason=None, rule=None, source=None):
        cls = ("full_lowering" if rule == "R1" else
               "partial_projection" if status == "generated" else "blocked")
        bodies.append({"id": name, "kind": kind, "status": status,
                       "translation_class": cls,
                       "rule": rule, "blocked_reason": reason,
                       "source": source})

    # Plain impls on Buffer.
    for name, reason, header in [
        ("Buffer::default", "constructs Buffer struct (MaybeUninit array)",
         r"fn default\(\) -> Buffer"),
        ("Clone::clone for Buffer", "constructs Buffer struct (MaybeUninit array)",
         r"fn clone\(&self\) -> Self"),
        ("Buffer::new", "constructs Buffer struct (MaybeUninit array)",
         r"pub fn new\(\) -> Buffer"),
        ("Buffer::format", "generic over Integer trait; unsafe pointer cast; returns &str",
         r"pub fn format<I: Integer>\(&mut self, i: I\) -> &str"),
    ]:
        add(name, "impl", "blocked", reason, source=source_ref(src, header))

    # impl_Integer! expansions, parsed from the invocation list.
    pairs = re.findall(r"impl_Integer!\((i\d+), (u\d+)\);", src)
    require(len(pairs) == 5, f"expected 5 impl_Integer! invocations, got {pairs}")
    # Template bodies inside macro_rules! impl_Integer (unsigned, then signed).
    write_templates = re.findall(
        r"fn write\(self, buf: &mut Self::Buffer\) -> &str", src)
    require(len(write_templates) == 4, "expected trait decl + 3 write templates")
    for signed, unsigned in pairs:
        inv = rf"impl_Integer!\({signed}, {unsigned}\);"
        # nth occurrence: trait decl is 0th, unsigned template 1st, signed 2nd.
        u_src = source_ref_nth(src, r"fn write\(self, buf: &mut Self::Buffer\) -> &str", 1, inv)
        s_src = source_ref_nth(src, r"fn write\(self, buf: &mut Self::Buffer\) -> &str", 2, inv)
        if unsigned == "u128":
            add(f"Sealed::write for {unsigned}", "macro-expansion", "blocked",
                "u128 exceeds Crust u64; buffer slice conversion", source=u_src)
            add(f"Sealed::write for {signed}", "macro-expansion", "blocked",
                "i128/u128 exceeds Crust u64; buffer slice conversion", source=s_src)
        else:
            add(f"Sealed::write for {unsigned}", "macro-expansion", "generated",
                rule="R3", source=u_src)
            add(f"Sealed::write for {signed}", "macro-expansion", "generated",
                rule="R3", source=s_src)

    # impl_Integer_size! : only target_pointer_width = 64 is active.
    size_invs = re.findall(
        r'impl_Integer_size!\((\w+) as (\w+) #\[cfg\(target_pointer_width = "(\d+)"\)\]\);', src)
    require(len(size_invs) == 6, f"expected 6 size invocations, got {size_invs}")
    for t, prim, width in size_invs:
        if width == "64":
            inv = rf'impl_Integer_size!\({t} as {prim} #\[cfg\(target_pointer_width = "64"\)\]\);'
            add(f"Sealed::write for {t} (as {prim})", "macro-expansion",
                "generated", rule="R3",
                source=source_ref_nth(
                    src, r"fn write\(self, buf: &mut Self::Buffer\) -> &str", 3, inv))

    add("divmod100", "free-fn", "generated", rule="R1",
        source=source_ref(src, r"fn divmod100\(value: u32\) -> \(u32, u32\)"))
    add("slice_buffer_to_str", "free-fn", "blocked",
        "unsafe MaybeUninit slice to &str conversion; no Crust equivalent",
        source=source_ref(src, r"unsafe fn slice_buffer_to_str\([^)]*\) -> &str"))

    unsigned_types = re.findall(r"impl_Unsigned!\((u\d+)\);", src)
    require(unsigned_types == ["u8", "u16", "u32", "u64"],
            f"unexpected impl_Unsigned! list {unsigned_types}")
    for t in unsigned_types:
        add(f"Unsigned::fmt for {t}", "macro-expansion", "generated", rule="R2",
            source=source_ref_nth(
                src, r"fn fmt\(self, buf: &mut Self::Buffer\) -> usize", 1,
                rf"impl_Unsigned!\({t}\);"))
    add("Unsigned::fmt for u128", "impl", "blocked",
        "u128 exceeds Crust u64; buffer writes",
        source=source_ref_nth(
            src, r"fn fmt\(self, buf: &mut Self::Buffer\) -> usize", 2))
    add("enc_16lsd", "free-fn", "blocked",
        "writes digit bytes into buffer; no numeric return value to lower",
        source=source_ref(src, r"fn enc_16lsd<const OFFSET: usize>\([^)]*\)"))
    add("div_rem_1e16", "free-fn", "blocked", "u128 exceeds Crust u64",
        source=source_ref(src, r"fn div_rem_1e16\(n: u128\) -> \(u128, u64\)"))
    require("fn mulhi" in u128_src, "mulhi not found in u128_ext.rs")
    add("u128_ext::mulhi", "free-fn", "blocked", "u128 exceeds Crust u64",
        source=source_ref(u128_src, r"pub\(crate\) fn mulhi\(x: u128, y: u128\) -> u128",
                          file="src/u128_ext.rs"))
    return bodies


def gen_divmod100(src):
    body = extract_fn_body(src, r"fn divmod100\(value: u32\) -> \(u32, u32\)")
    m = re.search(r"debug_assert!\(value < ([\d_]+)\);", body)
    require(m, "divmod100 debug_assert bound not found")
    bound = int(m.group(1).replace("_", ""))
    m = re.search(r"const EXP: u32 = (\d+);", body)
    require(m, "divmod100 EXP not found")
    exp = int(m.group(1))
    m = re.search(r"const SIG: u32 = \(1 << EXP\) / (\d+) \+ 1;", body)
    require(m, "divmod100 SIG formula not found")
    divisor = int(m.group(1))
    sig = (1 << exp) // divisor + 1
    require("let div = (value * SIG) >> EXP;" in body, "divmod100 div expr changed")
    require(f"(div, value - div * {divisor})" in body, "divmod100 tuple return changed")
    shift_div = 1 << exp
    return f"""// R1 from divmod100: tuple return split; >> {exp} rewritten as / {shift_div};
// debug_assert bound rewritten as assert. SIG = (1 << {exp}) / {divisor} + 1 = {sig}.
fn divmod100_div(value: u64) -> u64 {{
    assert(value < {bound});
    (value * {sig}) / {shift_div}
}}

fn divmod100_rem(value: u64) -> u64 {{
    assert(value < {bound});
    value - divmod100_div(value) * {divisor}
}}
"""


def gen_fmt_offsets(src):
    body = extract_fn_body(src, r"fn fmt\(self, buf: &mut Self::Buffer\) -> usize")
    # Constants that drive the offset skeleton, extracted not assumed.
    m = re.search(r"remain\s*>\s*(\d+)", body)
    require(m, "fmt quad threshold not found")
    quad_threshold = int(m.group(1))
    m = re.search(r"let scale: Self = ([\d_]+)", body)
    require(m, "fmt scale not found")
    scale = int(m.group(1).replace("_", ""))
    require("offset -= 4;" in body and "offset -= 2;" in body and "offset -= 1;" in body,
            "fmt offset decrements changed")
    m = re.search(r"if remain > (\d+) \{", body)
    require(m, "fmt pair threshold not found")
    pair_threshold = int(m.group(1))
    require("if remain != 0 || self == 0 {" in body, "fmt last-digit condition changed")
    require("let (last, pair) = divmod100(remain as u32);" in body,
            "fmt divmod100 pair step changed")

    out = []
    for t in ["u8", "u16", "u32", "u64"]:
        # mem::size_of::<Self>() > 1 is false only for u8: its quad loop is dead.
        tail = f"""if remain > {pair_threshold} {{
        fmt_offset_{t}_last(value, divmod100_div(remain), offset - 2)
    }} else {{
        fmt_offset_{t}_last(value, remain, offset)
    }}"""
        if t != "u8":
            tail = f"""if remain > {quad_threshold} {{
        fmt_offset_{t}_loop(value, remain / {scale}, offset - 4)
    }} else {{
        {tail}
    }}"""
        out.append(f"""// R2 from Unsigned::fmt for {t}: buffer writes removed, while -> recursion.
// buf_len is buf.len() (MAX_STR_LEN for {t} is {max_str_len(t)}); value is self.
fn fmt_offset_{t}(value: u64, buf_len: u64) -> u64 {{
    fmt_offset_{t}_loop(value, value, buf_len)
}}

fn fmt_offset_{t}_loop(value: u64, remain: u64, offset: u64) -> u64 {{
    {tail}
}}

fn fmt_offset_{t}_last(value: u64, remain: u64, offset: u64) -> u64 {{
    if remain != 0 || value == 0 {{
        offset - 1
    }} else {{
        offset
    }}
}}
""")
    return "\n".join(out)


def gen_write_offsets(src):
    require("let offset = Unsigned::fmt(self, buf);" in src,
            "unsigned write body changed")
    require("let mut offset = Self::MAX_STR_LEN - $Unsigned::MAX_STR_LEN;" in src,
            "signed write base offset changed")
    require("if self < 0 {" in src and "offset -= 1;" in src,
            "signed write sign step changed")
    out = []
    for t in ["u8", "u16", "u32", "u64"]:
        out.append(f"""// R3 from Sealed::write for {t}: slice conversion removed;
// fmt_offset is the Unsigned::fmt result for the same value.
fn write_offset_{t}(fmt_offset: u64) -> u64 {{
    fmt_offset
}}
""")
    for signed, unsigned in [("i8", "u8"), ("i16", "u16"), ("i32", "u32"),
                             ("i64", "u64"), ("isize", "u64")]:
        base = max_str_len(signed if signed != "isize" else "i64") - max_str_len(unsigned)
        out.append(f"""// R3 from Sealed::write for {signed}: base offset MAX_STR_LEN diff = {base};
// fmt_offset is Unsigned::fmt(unsigned_abs) into the sub-buffer; negative is self < 0.
fn write_offset_{signed}(fmt_offset: u64, negative: bool) -> u64 {{
    if negative {{
        {base} + fmt_offset - 1
    }} else {{
        {base} + fmt_offset
    }}
}}
""")
    out.append("""// R3 from Sealed::write for usize (as u64 on 64-bit target): delegation.
fn write_offset_usize(fmt_offset: u64) -> u64 {
    fmt_offset
}
""")
    return "\n".join(out)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--itoa-src", required=True,
                    help="path to pinned itoa checkout (read-only)")
    ap.add_argument("--out-dir", default=str(Path(__file__).parent))
    args = ap.parse_args()
    root = Path(args.itoa_src)
    src = (root / "src/lib.rs").read_text()
    u128_src = (root / "src/u128_ext.rs").read_text()
    cargo = (root / "Cargo.toml").read_text()
    require('license = "MIT OR Apache-2.0"' in cargo, "license line changed")
    require("[dependencies]" in cargo, "dependencies section changed")

    bodies = inventory(src, u128_src)
    generated = [b for b in bodies if b["status"] == "generated"]
    blocked = [b for b in bodies if b["status"] == "blocked"]
    reasons = {}
    for b in blocked:
        reasons[b["blocked_reason"]] = reasons.get(b["blocked_reason"], 0) + 1

    crust = (
        "// Generated by lower.py from dtolnay/itoa @ " + PINNED_COMMIT + "\n"
        "// (MIT OR Apache-2.0; see README.md for attribution and scope).\n"
        "// Do not hand-edit: regenerate with lower.py. Offset/bounds subset\n"
        "// only; digit bytes are not expressible in Crust and are not claimed.\n\n"
        + gen_divmod100(src) + "\n"
        + gen_fmt_offsets(src) + "\n"
        + gen_write_offsets(src)
    )
    out = Path(args.out_dir)
    (out / "itoa.crust").write_text(crust)
    inv = {
        "crate": "dtolnay/itoa",
        "pinned_commit": PINNED_COMMIT,
        "version": re.search(r'version = "([^"]+)"', cargo).group(1),
        "license": "MIT OR Apache-2.0",
        "profile": {
            "target": "x86_64-unknown-linux-gnu",
            "target_pointer_width": 64,
            "features": "default (no-panic off)",
            "dependencies_active": [],
            "dev_dependencies_not_built": ["criterion (bench only)"],
        },
        "source_sha256": {
            "src/lib.rs": hashlib.sha256(src.encode()).hexdigest(),
            "src/u128_ext.rs": hashlib.sha256(u128_src.encode()).hexdigest(),
            "Cargo.toml": hashlib.sha256(cargo.encode()).hexdigest(),
        },
        "max_str_len": {t: max_str_len(t) for t in
                        ["u8", "u16", "u32", "u64", "u128",
                         "i8", "i16", "i32", "i64", "i128"]},
        "inventory_method": (
            "pinned source/template-derived (not rustc-derived): bodies "
            "enumerated from pinned source structure and macro invocation "
            "lists; per-body source location and span SHA-256 recorded"),
        "counts": {
            "active_bodies_denominator": len(bodies),
            "full_supported_domain_lowering": sum(
                1 for b in bodies if b["translation_class"] == "full_lowering"),
            "partial_arithmetic_projections": sum(
                1 for b in bodies
                if b["translation_class"] == "partial_projection"),
            "generated_total": len(generated),
            "blocked": len(blocked),
            "formally_proved": 0,
            "blocked_reason_counts": reasons,
        },
        "bodies": bodies,
    }
    (out / "inventory.json").write_text(json.dumps(inv, indent=2) + "\n")
    print(json.dumps(inv["counts"], indent=2))
    return 0


if __name__ == "__main__":
    sys.exit(main())
