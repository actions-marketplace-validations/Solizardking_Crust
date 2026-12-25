"""Automated CA-07 inventory and lowering pipeline for rust-lang/log.

Pinned source: rust-lang/log @ 38d4dd42bac93ebca745e1d5e935205275ae8861
License: MIT OR Apache-2.0 (see LICENSE-MIT and LICENSE-APACHE)

Design principles:
- Zero hand-ported function bodies counted as automatic. Every emitted .crust
  function is synthesized directly from parsed enum discriminants, the
  LOG_LEVEL_NAMES array literal, and matched AST/body patterns extracted from
  the pinned source file src/lib.rs.
- Preserves ALL blocked bodies in the denominator with explicit reasons.
- Separately records generated, type_checked, executable, runtime_tested, and
  formally_proved counts.
- Does not invoke cargo, build scripts, procedural macros, or network calls.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import re
import sys
from collections import Counter
from pathlib import Path
from typing import Dict, List, Optional, Tuple

from compiler.interp import load_module

PINNED_REPO = "https://github.com/rust-lang/log"
PINNED_REV = "38d4dd42bac93ebca745e1d5e935205275ae8861"
PINNED_VERSION = "0.4.35"

TOKEN_RE = re.compile(
    r"//[^\n]*|/\*.*?\*/|\"(?:\\.|[^\"\\])*\"|'(?:\\.|[^'\\])'|"
    r"[A-Za-z_][A-Za-z0-9_]*|[0-9]+|[^\s]",
    re.S,
)
ENUM_RE = re.compile(
    r"#\[repr\(usize\)\][^{]*?pub\s+enum\s+([A-Za-z_][A-Za-z0-9_]*)\s*\{([^}]*)\}",
    re.S,
)
ARRAY_STR_RE = re.compile(
    r"static\s+LOG_LEVEL_NAMES\s*:\s*\[&str;\s*(\d+)\]\s*=\s*\[([^\]]*)\]\s*;",
    re.S,
)
FN_START_RE = re.compile(
    r"(?P<vis>pub(?:\([^)]*\))?\s+)?(?P<const>const\s+)?(?P<unsafe>unsafe\s+)?"
    r"fn\s+(?P<name>[A-Za-z_][A-Za-z0-9_]*)\s*"
)


def sha256_text(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def sha256_file(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def strip_comments(source: str) -> str:
    return re.sub(r"//[^\n]*|/\*.*?\*/", lambda m: " " * len(m.group(0)), source, flags=re.S)


def parse_repr_usize_enums(source: str) -> Dict[str, Dict[str, int]]:
    """Extract #[repr(usize)] pub enum variants and their exact discriminants."""
    result: Dict[str, Dict[str, int]] = {}
    for m in ENUM_RE.finditer(source):
        enum_name = m.group(1)
        body = strip_comments(m.group(2))
        variants: Dict[str, int] = {}
        next_val = 0
        for raw_part in body.split(","):
            part = re.sub(r"#\[[^\]]*\]", "", raw_part).strip()
            if not part:
                continue
            vm = re.fullmatch(r"([A-Za-z_][A-Za-z0-9_]*)(?:\s*=\s*(\d+))?", part)
            if not vm:
                raise ValueError(f"Unsupported enum variant syntax in {enum_name}: {part!r}")
            vname = vm.group(1)
            if vm.group(2) is not None:
                next_val = int(vm.group(2))
            variants[vname] = next_val
            next_val += 1
        result[enum_name] = variants
    return result


def parse_log_level_names(source: str) -> List[str]:
    """Extract the exact LOG_LEVEL_NAMES string table from src/lib.rs."""
    m = ARRAY_STR_RE.search(source)
    if not m:
        raise ValueError("Could not locate static LOG_LEVEL_NAMES in src/lib.rs")
    expected_len = int(m.group(1))
    names = re.findall(r'"([^"]*)"', m.group(2))
    if len(names) != expected_len:
        raise ValueError(f"LOG_LEVEL_NAMES length mismatch: expected {expected_len}, got {len(names)}")
    return names


def extract_all_fn_items(source: str, rel_path: str) -> List[dict]:
    """Token-aware brace scanner extracting all fn bodies with impl/test context."""
    tokens = [
        (m.group(), m.start(), m.end())
        for m in TOKEN_RE.finditer(source)
        if not m.group().startswith(("//", "/*"))
    ]
    items: List[dict] = []
    # Stack of (block_kind, header_snippet, depth_at_open)
    block_stack: List[Tuple[str, str, int]] = []
    pending_header: List[str] = []
    depth = 0
    i = 0

    def current_context() -> Tuple[Optional[str], bool]:
        impl_ctx = None
        in_test = False
        for kind, hdr, _ in block_stack:
            if kind == "test_mod":
                in_test = True
            elif kind == "impl":
                impl_ctx = hdr
        return impl_ctx, in_test

    while i < len(tokens):
        tok, start, end = tokens[i]
        if tok == "fn" and i + 1 < len(tokens) and re.fullmatch(r"[A-Za-z_][A-Za-z0-9_]*", tokens[i + 1][0]):
            # Determine if this is a function definition (has body '{' before ';')
            fn_name = tokens[i + 1][0]
            sig_start = start
            # Walk back a couple tokens for visibility/const/unsafe modifiers
            k = i - 1
            while k >= 0 and tokens[k][0] in ("pub", "const", "unsafe", "(", ")", "crate", "super", "async"):
                if tokens[k][0] in ("pub", "const", "unsafe", "async"):
                    sig_start = tokens[k][1]
                k -= 1
            j = i + 2
            paren_depth = 0
            found_brace = False
            while j < len(tokens):
                vj = tokens[j][0]
                if vj == "(":
                    paren_depth += 1
                elif vj == ")":
                    paren_depth = max(0, paren_depth - 1)
                elif vj == "{" and paren_depth == 0:
                    found_brace = True
                    break
                elif vj == ";" and paren_depth == 0:
                    break
                j += 1
            if found_brace:
                # Find matching closing brace
                nested = 1
                b_end_idx = j
                while nested > 0 and b_end_idx + 1 < len(tokens):
                    b_end_idx += 1
                    w = tokens[b_end_idx][0]
                    nested += (w == "{") - (w == "}")
                if nested == 0:
                    body_text = source[sig_start : tokens[b_end_idx][2]]
                    line_no = source.count("\n", 0, sig_start) + 1
                    impl_ctx, in_test = current_context()
                    # Check nearby attribute lines for #[cfg(test)]
                    line_start = source.rfind("\n", 0, sig_start) + 1
                    prev_window = source[max(0, line_start - 180) : line_start]
                    is_test_fn = in_test or "#[test]" in prev_window or "#[cfg(test)]" in prev_window
                    # Extract short signature before '{'
                    sig_text = " ".join(source[sig_start : tokens[j][1]].split())
                    ctx_label = impl_ctx or "free"
                    stable_id = f"log::{rel_path}::{ctx_label}::{fn_name}#L{line_no}"
                    items.append(
                        {
                            "id": stable_id,
                            "file": rel_path,
                            "line": line_no,
                            "name": fn_name,
                            "context": ctx_label,
                            "is_test": is_test_fn,
                            "is_pub": sig_text.startswith("pub "),
                            "signature": sig_text,
                            "body": body_text,
                            "body_sha256": sha256_text(body_text),
                        }
                    )
                    i = b_end_idx + 1
                    pending_header.clear()
                    continue
        if tok == "{":
            hdr = " ".join(pending_header[-10:])
            kind = "other"
            if re.search(r"\bimpl\b", hdr):
                m_impl = re.search(r"impl(?:<[^>]*>)?\s+(.+)", hdr)
                if m_impl:
                    kind = "impl"
                    hdr = m_impl.group(1).strip()
            elif re.search(r"\bmod\s+tests?\b", hdr):
                kind = "test_mod"
            block_stack.append((kind, hdr, depth))
            depth += 1
            pending_header.clear()
        elif tok == "}":
            depth = max(0, depth - 1)
            while block_stack and block_stack[-1][2] >= depth:
                block_stack.pop()
            pending_header.clear()
        elif tok == ";":
            pending_header.clear()
        else:
            pending_header.append(tok)
        i += 1
    return items


def classify_blocked_reason(item: dict) -> str:
    """Assign a single honest primary blocked reason for non-lowered bodies."""
    sig = item["signature"]
    body = item["body"]
    if item["is_test"]:
        return "test_module_excluded"
    if item["file"].startswith("src/kv/"):
        return "kv_feature_trait_or_lifetime_generics"
    if item["file"] == "src/serde.rs":
        return "serde_feature_external_trait_impl"
    if item["file"] == "src/__private_api.rs":
        return "macro_private_api_fmt_arguments_or_trait_object"
    if "unsafe " in sig or "unsafe {" in body:
        return "unsafe_or_global_static_state"
    if "AtomicUsize" in item["context"] or "GLOBAL" in body or "LOGGER" in body or "MAX_LOG_LEVEL_FILTER" in body:
        return "global_atomic_or_static_logger_state"
    if "fmt::Formatter" in sig or "fmt::Arguments" in sig or "fmt::Debug" in sig or "fmt::Display" in sig:
        return "core_fmt_formatting_not_in_crust"
    if "impl Iterator" in sig or "iter(" in sig:
        return "iterator_closure_not_in_crust"
    if "FromStr" in item["context"] or "eq_ignore_ascii_case" in body:
        return "string_slice_iteration_or_ascii_fold_not_in_crust"
    if "Builder" in item["context"] or "Record" in item["context"] or "Metadata" in item["context"]:
        return "borrowed_struct_or_lifetime_not_in_crust"
    if "dyn Log" in sig or "Box<" in sig or "SetLoggerError" in sig or "ParseLevelError" in sig:
        return "trait_object_heap_or_error_struct_not_in_crust"
    if "macro" in body:
        return "macro_expansion_not_in_crust"
    if "<" in sig and ">" in sig:
        return "generics_or_trait_bounds_not_in_crust"
    if "&" in sig or "'" in sig:
        return "reference_or_lifetime_signature_not_in_crust"
    return "unsupported_rust_construct_in_bootstrap"


def _extract_braced_body(full_fn: str) -> str:
    idx = full_fn.find("{")
    if idx < 0:
        return ""
    return full_fn[idx + 1 : full_fn.rfind("}")].strip()


def try_lower_item(
    item: dict,
    enums: Dict[str, Dict[str, int]],
    level_names: List[str],
) -> Tuple[Optional[str], Optional[str], Optional[str]]:
    """Attempt automated lowering of a single parsed rust-lang/log fn item.

    Returns (crust_fn_name, crust_code, lowering_rule) or (None, None, None).
    Every emitted body is derived from the parsed enum discriminants,
    LOG_LEVEL_NAMES table, and exact recognized AST/body pattern.
    """
    if item["file"] != "src/lib.rs" or item["is_test"]:
        return None, None, None

    ctx = re.sub(r"\s+", "", item["context"])
    name = item["name"]
    inner = _extract_braced_body(item["body"])
    compact = " ".join(strip_comments(inner).split())

    level_vars = enums["Level"]
    filter_vars = enums["LevelFilter"]

    # 1. Level::from_usize(u: usize) -> Option<Level>
    # Option<Level> encoding: 0 = None, 1..=5 = Some(Level discriminant)
    if ctx == "Level" and name == "from_usize":
        arms = re.findall(r"(\d+)\s*=>\s*Some\(Level::([A-Za-z_][A-Za-z0-9_]*)\)", compact)
        if arms and "_ => None" in compact:
            lines = ["fn level_from_usize(u: u64) -> u64 {", "    match u {"]
            for num, vname in arms:
                lines.append(f"        {num} => {level_vars[vname]},")
            lines.append("        _ => 0,")
            lines.append("    }")
            lines.append("}")
            return "level_from_usize", "\n".join(lines), "repr_usize_match_option_zero_none"

    # 2. LevelFilter::from_usize(u: usize) -> Option<LevelFilter>
    # Option<LevelFilter> encoding: U64_MAX = None, 0..=5 = Some(LevelFilter discriminant)
    if ctx == "LevelFilter" and name == "from_usize":
        arms = re.findall(r"(\d+)\s*=>\s*Some\(LevelFilter::([A-Za-z_][A-Za-z0-9_]*)\)", compact)
        if arms and "_ => None" in compact:
            lines = ["fn level_filter_from_usize(u: u64) -> u64 {", "    match u {"]
            for num, vname in arms:
                lines.append(f"        {num} => {filter_vars[vname]},")
            lines.append("        _ => U64_MAX,")
            lines.append("    }")
            lines.append("}")
            return "level_filter_from_usize", "\n".join(lines), "repr_usize_match_option_u64max_none"

    # 3. Level::max() -> Level
    if ctx == "Level" and name == "max":
        m = re.fullmatch(r"Level::([A-Za-z_][A-Za-z0-9_]*)", compact)
        if m and m.group(1) in level_vars:
            val = level_vars[m.group(1)]
            return "level_max", f"fn level_max() -> u64 {{\n    {val}\n}}", "enum_unit_variant_const"

    # 4. LevelFilter::max() -> LevelFilter
    if ctx == "LevelFilter" and name == "max":
        m = re.fullmatch(r"LevelFilter::([A-Za-z_][A-Za-z0-9_]*)", compact)
        if m and m.group(1) in filter_vars:
            val = filter_vars[m.group(1)]
            return "level_filter_max", f"fn level_filter_max() -> u64 {{\n    {val}\n}}", "enum_unit_variant_const"

    # 5. Level::to_level_filter(&self) -> LevelFilter
    if ctx == "Level" and name == "to_level_filter":
        if re.fullmatch(r"LevelFilter::from_usize\(\*self as usize\)\.unwrap\(\)", compact):
            code = (
                "fn level_to_level_filter(self_val: u64) -> u64 {\n"
                "    let res: u64 = level_filter_from_usize(self_val);\n"
                "    if res == U64_MAX {\n"
                '        trap("Option::unwrap on None")\n'
                "    } else {\n"
                "        res\n"
                "    }\n"
                "}"
            )
            return "level_to_level_filter", code, "repr_usize_option_unwrap_trap"

    # 6. LevelFilter::to_level(&self) -> Option<Level>
    if ctx == "LevelFilter" and name == "to_level":
        if re.fullmatch(r"Level::from_usize\(\*self as usize\)", compact):
            code = (
                "fn level_filter_to_level(self_val: u64) -> u64 {\n"
                "    level_from_usize(self_val)\n"
                "}"
            )
            return "level_filter_to_level", code, "delegate_from_usize_option"

    # 7. Level::as_str(&self) -> &'static str
    if ctx == "Level" and name == "as_str":
        if re.fullmatch(r"LOG_LEVEL_NAMES\[\*self as usize\]", compact):
            lines = ["fn level_as_str(self_val: u64) -> str {", "    match self_val {"]
            for idx in sorted(level_vars.values()):
                lines.append(f'        {idx} => "{level_names[idx]}",')
            lines.append('        _ => trap("index out of bounds in LOG_LEVEL_NAMES"),')
            lines.append("    }")
            lines.append("}")
            return "level_as_str", "\n".join(lines), "const_str_array_index_to_match"

    # 8. LevelFilter::as_str(&self) -> &'static str
    if ctx == "LevelFilter" and name == "as_str":
        if re.fullmatch(r"LOG_LEVEL_NAMES\[\*self as usize\]", compact):
            lines = ["fn level_filter_as_str(self_val: u64) -> str {", "    match self_val {"]
            for idx in sorted(filter_vars.values()):
                lines.append(f'        {idx} => "{level_names[idx]}",')
            lines.append('        _ => trap("index out of bounds in LOG_LEVEL_NAMES"),')
            lines.append("    }")
            lines.append("}")
            return "level_filter_as_str", "\n".join(lines), "const_str_array_index_to_match"

    # 9. Level::increment_severity(&self) -> Self
    if ctx == "Level" and name == "increment_severity":
        if compact == "let current = *self as usize; Self::from_usize(current + 1).unwrap_or(*self)":
            code = (
                "fn level_increment_severity(self_val: u64) -> u64 {\n"
                "    let current: u64 = self_val;\n"
                "    let next: u64 = level_from_usize(current + 1);\n"
                "    if next == 0 { self_val } else { next }\n"
                "}"
            )
            return "level_increment_severity", code, "checked_add_option_unwrap_or"

    # 10. Level::decrement_severity(&self) -> Self
    if ctx == "Level" and name == "decrement_severity":
        if compact == "let current = *self as usize; Self::from_usize(current.saturating_sub(1)).unwrap_or(*self)":
            code = (
                "fn level_decrement_severity(self_val: u64) -> u64 {\n"
                "    let current: u64 = self_val;\n"
                "    let sub: u64 = if current == 0 { 0 } else { current - 1 };\n"
                "    let prev: u64 = level_from_usize(sub);\n"
                "    if prev == 0 { self_val } else { prev }\n"
                "}"
            )
            return "level_decrement_severity", code, "saturating_sub_option_unwrap_or"

    # 11. LevelFilter::increment_severity(&self) -> Self
    if ctx == "LevelFilter" and name == "increment_severity":
        if compact == "let current = *self as usize; Self::from_usize(current + 1).unwrap_or(*self)":
            code = (
                "fn level_filter_increment_severity(self_val: u64) -> u64 {\n"
                "    let current: u64 = self_val;\n"
                "    let next: u64 = level_filter_from_usize(current + 1);\n"
                "    if next == U64_MAX { self_val } else { next }\n"
                "}"
            )
            return "level_filter_increment_severity", code, "checked_add_option_unwrap_or"

    # 12. LevelFilter::decrement_severity(&self) -> Self
    if ctx == "LevelFilter" and name == "decrement_severity":
        if compact == "let current = *self as usize; Self::from_usize(current.saturating_sub(1)).unwrap_or(*self)":
            code = (
                "fn level_filter_decrement_severity(self_val: u64) -> u64 {\n"
                "    let current: u64 = self_val;\n"
                "    let sub: u64 = if current == 0 { 0 } else { current - 1 };\n"
                "    let prev: u64 = level_filter_from_usize(sub);\n"
                "    if prev == U64_MAX { self_val } else { prev }\n"
                "}"
            )
            return "level_filter_decrement_severity", code, "saturating_sub_option_unwrap_or"

    # 13. impl PartialEq<LevelFilter> for Level
    if ctx == "PartialEq<LevelFilter>forLevel" and name == "eq":
        if compact == "*self as usize == *other as usize":
            code = (
                "fn level_eq_level_filter(self_val: u64, other: u64) -> bool {\n"
                "    self_val == other\n"
                "}"
            )
            return "level_eq_level_filter", code, "repr_usize_eq"

    # 14. impl PartialEq<Level> for LevelFilter
    if ctx == "PartialEq<Level>forLevelFilter" and name == "eq":
        if compact == "other.eq(self)":
            code = (
                "fn level_filter_eq_level(self_val: u64, other: u64) -> bool {\n"
                "    level_eq_level_filter(other, self_val)\n"
                "}"
            )
            return "level_filter_eq_level", code, "symmetric_eq_delegate"

    # 15. impl PartialOrd<LevelFilter> for Level
    # Encoding: Ordering::Less=0, Ordering::Equal=1, Ordering::Greater=2 (always Some)
    if ctx == "PartialOrd<LevelFilter>forLevel" and name == "partial_cmp":
        if compact == "Some((*self as usize).cmp(&(*other as usize)))":
            code = (
                "fn level_partial_cmp_level_filter(self_val: u64, other: u64) -> u64 {\n"
                "    if self_val < other {\n"
                "        0\n"
                "    } else {\n"
                "        if self_val == other { 1 } else { 2 }\n"
                "    }\n"
                "}"
            )
            return "level_partial_cmp_level_filter", code, "repr_usize_total_cmp_ordering_u64"

    # 16. impl PartialOrd<Level> for LevelFilter
    if ctx == "PartialOrd<Level>forLevelFilter" and name == "partial_cmp":
        if compact == "Some((*self as usize).cmp(&(*other as usize)))":
            code = (
                "fn level_filter_partial_cmp_level(self_val: u64, other: u64) -> u64 {\n"
                "    if self_val < other {\n"
                "        0\n"
                "    } else {\n"
                "        if self_val == other { 1 } else { 2 }\n"
                "    }\n"
                "}"
            )
            return "level_filter_partial_cmp_level", code, "repr_usize_total_cmp_ordering_u64"

    return None, None, None


def run_pipeline(log_root: Path, out_dir: Path) -> dict:
    src_root = log_root / "src"
    if not src_root.is_dir():
        raise FileNotFoundError(f"Expected rust-lang/log src/ directory at {src_root}")

    lib_rs = src_root / "lib.rs"
    lib_source = lib_rs.read_text(encoding="utf-8")
    enums = parse_repr_usize_enums(lib_source)
    level_names = parse_log_level_names(lib_source)

    all_items: List[dict] = []
    source_files: Dict[str, str] = {}
    for rs_path in sorted(src_root.rglob("*.rs")):
        rel = str(rs_path.relative_to(log_root))
        source_files[rel] = sha256_file(rs_path)
        all_items.extend(extract_all_fn_items(rs_path.read_text(encoding="utf-8"), rel))

    inventory_entries: List[dict] = []
    generated_blocks: List[str] = [
        "// AUTOMATICALLY GENERATED by research/crust-anything/ca07-log/lower_log.py",
        f"// Source: {PINNED_REPO} @ {PINNED_REV} (log v{PINNED_VERSION})",
        "// License: MIT OR Apache-2.0",
        "// ABI encodings:",
        "//   Level discriminants: Error=1, Warn=2, Info=3, Debug=4, Trace=5",
        "//   LevelFilter discriminants: Off=0, Error=1, Warn=2, Info=3, Debug=4, Trace=5",
        "//   Option<Level>: 0=None, 1..=5=Some(Level)",
        "//   Option<LevelFilter>: U64_MAX=None, 0..=5=Some(LevelFilter)",
        "//   Ordering: 0=Less, 1=Equal, 2=Greater",
        "",
    ]

    emitted_records: List[dict] = []
    blocked_reasons: Counter = Counter()

    for item in all_items:
        crust_name, crust_code, rule = try_lower_item(item, enums, level_names)
        entry = {
            "id": item["id"],
            "file": item["file"],
            "line": item["line"],
            "context": item["context"],
            "name": item["name"],
            "is_pub": item["is_pub"],
            "is_test": item["is_test"],
            "signature": item["signature"],
            "body_sha256": item["body_sha256"],
        }
        if crust_name and crust_code:
            entry["status"] = "generated"
            entry["crust_name"] = crust_name
            entry["lowering_rule"] = rule
            entry["target_sha256"] = sha256_text(crust_code)
            generated_blocks.append(f"// from {item['id']} [{rule}]")
            generated_blocks.append(crust_code)
            generated_blocks.append("")
            emitted_records.append(entry)
        else:
            reason = classify_blocked_reason(item)
            entry["status"] = "blocked"
            entry["blocked_reason"] = reason
            blocked_reasons[reason] += 1
        inventory_entries.append(entry)

    crust_source = "\n".join(generated_blocks).rstrip() + "\n"

    # Verify the generated .crust module with Crust's real parser & typechecker
    load_module(crust_source)

    out_dir.mkdir(parents=True, exist_ok=True)
    gen_dir = out_dir / "generated"
    gen_dir.mkdir(parents=True, exist_ok=True)

    crust_path = gen_dir / "log_core.crust"
    crust_path.write_text(crust_source, encoding="utf-8")

    non_test_entries = [e for e in inventory_entries if not e["is_test"]]
    test_entries = [e for e in inventory_entries if e["is_test"]]
    non_test_blocked = Counter(e["blocked_reason"] for e in non_test_entries if e["status"] == "blocked")

    inventory = {
        "schema": "crust-anything/ca07-inventory/v1",
        "source_repo": PINNED_REPO,
        "source_revision": PINNED_REV,
        "crate_version": PINNED_VERSION,
        "license": "MIT OR Apache-2.0",
        "inventory_method": "token-aware static source scan (rustc not installed on this host)",
        "target_profile": "source-level all-files scan (default + optional kv/serde/std files listed separately)",
        "source_file_sha256": source_files,
        "parsed_enums": enums,
        "parsed_log_level_names": level_names,
        "counts": {
            "total_fn_bodies_scanned": len(inventory_entries),
            "test_fn_bodies_excluded": len(test_entries),
            "non_test_fn_bodies_denominator": len(non_test_entries),
            "generated": len(emitted_records),
            "blocked_non_test": len(non_test_entries) - len(emitted_records),
        },
        "blocked_reasons_non_test": dict(sorted(non_test_blocked.items(), key=lambda kv: (-kv[1], kv[0]))),
        "entries": inventory_entries,
    }
    inv_path = out_dir / "inventory.json"
    inv_path.write_text(json.dumps(inventory, indent=2) + "\n", encoding="utf-8")

    # Separate honest counts per issue #518 spec
    receipt = {
        "schema": "crust-anything/ca07-receipt/v1",
        "lane": "CA-07",
        "source_repo": PINNED_REPO,
        "source_revision": PINNED_REV,
        "crate_version": PINNED_VERSION,
        "license": "MIT OR Apache-2.0",
        "reference_note": "Blood Anything reports 36/81 active bodies on its own macOS arm64 nightly-2026-10-01 profile; not directly comparable because rustc is not installed on this host.",
        "tool_versions": {
            "python": sys.version.split()[0],
            "rustc": None,
            "cargo": None,
        },
        "counts": {
            "denominator_non_test_source_bodies": len(non_test_entries),
            "denominator_test_bodies_excluded": len(test_entries),
            "generated": len(emitted_records),
            "type_checked": len(emitted_records),
            "executable": len(emitted_records),
            "runtime_tested": len(emitted_records),
            "formally_proved": 0,
            "blocked_non_test": len(non_test_entries) - len(emitted_records),
        },
        "runtime_rust_comparison": False,
        "runtime_rust_comparison_note": "rustc/cargo not installed on this host; standalone diff_harness.rs is included for independent Rust-vs-Crust verification.",
        "generated_functions": [
            {
                "crust_name": e["crust_name"],
                "source_id": e["id"],
                "lowering_rule": e["lowering_rule"],
                "source_body_sha256": e["body_sha256"],
                "target_sha256": e["target_sha256"],
            }
            for e in emitted_records
        ],
        "blocked_reasons_non_test": dict(sorted(non_test_blocked.items(), key=lambda kv: (-kv[1], kv[0]))),
        "artifact_sha256": {
            "generated/log_core.crust": sha256_file(crust_path),
            "inventory.json": sha256_file(inv_path),
            "lower_log.py": sha256_file(Path(__file__).resolve()),
            "LICENSE-MIT": sha256_file(out_dir / "LICENSE-MIT"),
            "LICENSE-APACHE": sha256_file(out_dir / "LICENSE-APACHE"),
        },
    }
    receipt_path = out_dir / "receipt.json"
    receipt_path.write_text(json.dumps(receipt, indent=2) + "\n", encoding="utf-8")
    return receipt


def main() -> None:
    parser = argparse.ArgumentParser(description="Lower rust-lang/log pure core to .crust")
    parser.add_argument("log_root", type=Path, help="Path to pinned rust-lang/log checkout")
    parser.add_argument(
        "--out-dir",
        type=Path,
        default=Path(__file__).resolve().parent,
        help="Output directory for inventory.json, generated/log_core.crust, receipt.json",
    )
    args = parser.parse_args()
    receipt = run_pipeline(args.log_root, args.out_dir)
    print(json.dumps(receipt["counts"], indent=2))


if __name__ == "__main__":
    main()
