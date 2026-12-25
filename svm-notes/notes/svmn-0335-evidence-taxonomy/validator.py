#!/usr/bin/env python3
"""Strict, deterministic claim-index validator for SVMN-0335 (stdlib only).

Validates citation integrity and evidence-class discipline for a JSON claim
index without executing any command referenced in the index and without
network access.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import math
import re
import sys
from pathlib import Path, PurePosixPath
from typing import Any

SCHEMA_ID = "crust/svm-claim-index/v1"
EXPECTED_NOTE_ID = "SVMN-0335"
HEX40 = re.compile(r"^[0-9a-f]{40}$")
HEX64 = re.compile(r"^[0-9a-f]{64}$")
POINTER_INDEX = re.compile(r"^(?:0|[1-9][0-9]*)$")

TOP_FIELDS = frozenset(
    {
        "schema",
        "note_id",
        "pinned_revision",
        "generated_from",
        "claims",
        "unresolved",
    }
)
CLAIM_FIELDS = frozenset(
    {
        "id",
        "statement",
        "evidence_class",
        "scope",
        "source",
        "verification",
        "limitations",
    }
)
SCOPE_FIELDS = frozenset({"includes", "does_not_establish"})
SOURCE_FIELDS = frozenset(
    {"kind", "pinned_revision", "path", "sha256", "locator", "expected"}
)
VERIFICATION_FIELDS = frozenset(
    {
        "citation_status",
        "replay_status",
        "replay_command",
        "checker",
        "checker_result",
    }
)
UNRESOLVED_FIELDS = frozenset({"id", "related_claim", "reason"})
JSON_POINTER_LOCATOR_FIELDS = frozenset({"type", "pointer"})
LINE_RANGE_LOCATOR_FIELDS = frozenset({"type", "start", "end"})
LINE_RANGE_EXPECTED_FIELDS = frozenset({"contains"})

CLASS_TO_KIND = {
    "model": "model-checker-result",
    "compiled-program": "compiled-program-receipt",
    "fixture": "fixture-result",
    "author-reported": "author-report",
}
EVIDENCE_CLASSES = tuple(sorted(CLASS_TO_KIND.keys()))
CITATION_STATUSES = frozenset({"supports", "mismatch", "unverifiable"})
REPLAY_STATUSES = frozenset({"replayed_pass", "not_run", "failed"})


class StrictJSONError(ValueError):
    """Raised when a JSON document violates strict parsing rules."""


def _is_int(value: Any) -> bool:
    return isinstance(value, int) and not isinstance(value, bool)


def _is_nonempty_str(value: Any) -> bool:
    return isinstance(value, str) and bool(value.strip())


def _json_equal(actual: Any, expected: Any) -> bool:
    if type(actual) is not type(expected):
        return False
    if isinstance(actual, dict):
        if actual.keys() != expected.keys():
            return False
        return all(_json_equal(actual[k], expected[k]) for k in actual)
    if isinstance(actual, list):
        if len(actual) != len(expected):
            return False
        return all(_json_equal(a, b) for a, b in zip(actual, expected))
    return actual == expected


def _no_duplicate_keys(pairs: list[tuple[str, Any]]) -> dict[str, Any]:
    obj: dict[str, Any] = {}
    for key, value in pairs:
        if key in obj:
            raise StrictJSONError(f"duplicate JSON key: {key!r}")
        obj[key] = value
    return obj


def _reject_non_finite(token: str) -> Any:
    raise StrictJSONError(f"non-finite JSON number token: {token}")


def _parse_finite_float(token: str) -> float:
    value = float(token)
    if not math.isfinite(value):
        raise StrictJSONError(f"non-finite JSON float: {token}")
    return value


def load_strict_json(raw: bytes) -> Any:
    try:
        text = raw.decode("utf-8")
    except UnicodeDecodeError as exc:
        raise StrictJSONError(f"invalid UTF-8: {exc}") from exc
    try:
        return json.loads(
            text,
            object_pairs_hook=_no_duplicate_keys,
            parse_constant=_reject_non_finite,
            parse_float=_parse_finite_float,
        )
    except StrictJSONError:
        raise
    except json.JSONDecodeError as exc:
        raise StrictJSONError(f"malformed JSON: {exc.msg} (line {exc.lineno}, col {exc.colno})") from exc


def resolve_json_pointer(doc: Any, pointer: str) -> Any:
    if pointer == "":
        return doc
    if not pointer.startswith("/"):
        raise ValueError("JSON pointer must be empty or start with '/'")
    current = doc
    for raw_token in pointer[1:].split("/"):
        if re.search(r"~(?![01])", raw_token):
            raise ValueError(f"invalid escape in JSON pointer token: {raw_token!r}")
        token = raw_token.replace("~1", "/").replace("~0", "~")
        if isinstance(current, dict):
            if token not in current:
                raise KeyError(f"missing JSON object key {token!r} at pointer {pointer!r}")
            current = current[token]
        elif isinstance(current, list):
            if not POINTER_INDEX.fullmatch(token):
                raise ValueError(f"invalid JSON array index {token!r} at pointer {pointer!r}")
            idx = int(token)
            if idx >= len(current):
                raise IndexError(f"JSON array index {idx} out of range at pointer {pointer!r}")
            current = current[idx]
        else:
            raise TypeError(f"cannot traverse into {type(current).__name__} at pointer {pointer!r}")
    return current


def _split_lines_strict(text: str) -> list[str]:
    """Split text strictly on CRLF, LF, or CR, ignoring other Unicode line breaks."""
    if text == "":
        return []
    lines = re.split(r"\r\n|\n|\r", text)
    if lines and lines[-1] == "":
        lines.pop()
    return lines


def _format_index_label(index_path: Path, resolved_root: Path) -> str:
    try:
        resolved_index = index_path.resolve()
    except (OSError, RuntimeError) as exc:
        raise OSError(f"cannot resolve index path {index_path}: {exc}") from exc
    if resolved_index.is_relative_to(resolved_root):
        return resolved_index.relative_to(resolved_root).as_posix()
    return index_path.name


def _empty_result(index_label: str) -> dict[str, Any]:
    return {
        "index": index_label,
        "valid": False,
        "claims_checked": 0,
        "errors": [],
        "classes": {name: 0 for name in EVIDENCE_CLASSES},
    }


def _check_closed_fields(
    obj: dict[str, Any],
    allowed: frozenset[str],
    context: str,
    claim_id: str | None,
    add_error,
) -> None:
    for key in sorted(allowed - obj.keys()):
        add_error(claim_id, "missing_field", f"{context} missing required field {key!r}")
    for key in sorted(obj.keys() - allowed):
        add_error(claim_id, "unknown_field", f"{context} contains unknown field {key!r}")


def _resolve_repo_path(repo_root: Path, rel_path: str) -> Path:
    if "\x00" in rel_path or "\\" in rel_path:
        raise ValueError("source.path must use POSIX separators without NUL bytes")
    posix = PurePosixPath(rel_path)
    if posix.is_absolute() or rel_path.startswith("/"):
        raise ValueError("source.path must be repo-relative, not absolute")
    if not posix.parts or any(part in ("..", ".", "") for part in rel_path.split("/")):
        raise ValueError("source.path must not contain empty, '.', or '..' segments")
    try:
        root_resolved = repo_root.resolve()
    except (OSError, RuntimeError) as exc:
        raise ValueError(f"cannot resolve repo root {repo_root}: {exc}") from exc
    try:
        candidate = (root_resolved / Path(*posix.parts)).resolve()
    except (OSError, RuntimeError) as exc:
        raise ValueError(f"cannot resolve source.path {rel_path!r}: {exc}") from exc
    if not candidate.is_relative_to(root_resolved):
        raise ValueError("source.path escapes repository root")
    return candidate


def validate_index(index_path: Path, repo_root: Path) -> tuple[dict[str, Any], int]:
    """Validate an index file against repo_root.

    Returns (result_dict, exit_code) where exit_code is 0 (valid), 1 (validation
    errors), or 2 (usage/IO error).
    """
    if not repo_root.is_dir():
        raise OSError(f"repo root is not a directory: {repo_root}")
    try:
        resolved_root = repo_root.resolve()
    except (OSError, RuntimeError) as exc:
        raise OSError(f"cannot resolve repo root {repo_root}: {exc}") from exc
    raw = index_path.read_bytes()
    index_label = _format_index_label(index_path, resolved_root)
    result = _empty_result(index_label)
    errors: list[dict[str, Any]] = []

    def add_error(claim_id: str | None, code: str, message: str) -> None:
        errors.append({"claim_id": claim_id, "code": code, "message": message})

    def finalize() -> tuple[dict[str, Any], int]:
        errors.sort(key=lambda e: (e["claim_id"] or "", e["code"], e["message"]))
        result["errors"] = errors
        result["valid"] = len(errors) == 0
        return result, (0 if result["valid"] else 1)

    try:
        data = load_strict_json(raw)
    except StrictJSONError as exc:
        add_error(None, "invalid_json", str(exc))
        return finalize()

    if not isinstance(data, dict):
        add_error(None, "invalid_type", "index root must be a JSON object")
        return finalize()

    _check_closed_fields(data, TOP_FIELDS, "index", None, add_error)

    if "schema" in data and data["schema"] != SCHEMA_ID:
        add_error(None, "invalid_schema", f"expected schema {SCHEMA_ID!r}, got {data['schema']!r}")

    note_id = data.get("note_id")
    if "note_id" in data and note_id != EXPECTED_NOTE_ID:
        add_error(None, "invalid_note_id", f"expected note_id {EXPECTED_NOTE_ID!r}, got {note_id!r}")

    top_pin = data.get("pinned_revision")
    top_pin_valid = isinstance(top_pin, str) and bool(HEX40.fullmatch(top_pin))
    if "pinned_revision" in data and not top_pin_valid:
        add_error(
            None,
            "invalid_pin",
            "top-level pinned_revision must be 40 lowercase hex characters",
        )

    if "generated_from" in data and not _is_nonempty_str(data["generated_from"]):
        add_error(None, "invalid_value", "generated_from must be a non-empty string")

    claims = data.get("claims")
    if "claims" in data and (not isinstance(claims, list) or len(claims) == 0):
        add_error(None, "invalid_value", "claims must be a non-empty array")
        claims = []
    elif not isinstance(claims, list):
        claims = []

    unresolved = data.get("unresolved")
    if "unresolved" in data and not isinstance(unresolved, list):
        add_error(None, "invalid_type", "unresolved must be an array")
        unresolved = []
    elif not isinstance(unresolved, list):
        unresolved = []

    # First pass over claim ids for cross-reference validation.
    seen_claim_ids: set[str] = set()
    claim_id_list: list[str | None] = []
    for idx, claim in enumerate(claims):
        if not isinstance(claim, dict):
            claim_id_list.append(None)
            continue
        raw_id = claim.get("id")
        if isinstance(raw_id, str) and raw_id.strip():
            cid = raw_id
            if cid in seen_claim_ids:
                add_error(cid, "duplicate_claim_id", f"duplicate claim id {cid!r}")
            seen_claim_ids.add(cid)
            claim_id_list.append(cid)
        else:
            claim_id_list.append(f"<claims[{idx}]>")

    # Validate unresolved entries first so we know which claims are cross-referenced.
    unresolved_claims: set[str] = set()
    seen_unresolved_ids: set[str] = set()
    for idx, entry in enumerate(unresolved):
        ctx = f"unresolved[{idx}]"
        if not isinstance(entry, dict):
            add_error(None, "invalid_type", f"{ctx} must be a JSON object")
            continue
        rel = entry.get("related_claim")
        err_cid = rel if isinstance(rel, str) and rel.strip() else None
        _check_closed_fields(entry, UNRESOLVED_FIELDS, ctx, err_cid, add_error)
        uid = entry.get("id")
        if "id" in entry:
            if not _is_nonempty_str(uid):
                add_error(err_cid, "invalid_value", f"{ctx}.id must be a non-empty string")
            elif uid in seen_unresolved_ids:
                add_error(err_cid, "duplicate_unresolved_id", f"duplicate unresolved id {uid!r}")
            else:
                seen_unresolved_ids.add(uid)
        if "related_claim" in entry:
            if not _is_nonempty_str(rel):
                add_error(None, "invalid_value", f"{ctx}.related_claim must be a non-empty string")
            elif rel not in seen_claim_ids:
                add_error(rel, "unknown_related_claim", f"{ctx}.related_claim {rel!r} does not match any claim id")
            else:
                unresolved_claims.add(rel)
        if "reason" in entry and not _is_nonempty_str(entry["reason"]):
            add_error(err_cid, "invalid_value", f"{ctx}.reason must be a non-empty string")

    file_bytes_cache: dict[Path, bytes] = {}
    json_doc_cache: dict[Path, Any] = {}
    text_lines_cache: dict[Path, list[str] | UnicodeDecodeError] = {}

    class_counts = {name: 0 for name in EVIDENCE_CLASSES}
    result["claims_checked"] = len(claims)

    for idx, claim in enumerate(claims):
        cid = claim_id_list[idx]
        ctx = f"claims[{idx}]"
        if not isinstance(claim, dict):
            add_error(cid, "invalid_type", f"{ctx} must be a JSON object")
            continue

        _check_closed_fields(claim, CLAIM_FIELDS, ctx, cid, add_error)

        if "id" in claim:
            raw_id = claim["id"]
            if not _is_nonempty_str(raw_id):
                add_error(cid, "invalid_value", f"{ctx}.id must be a non-empty string")
            elif not re.fullmatch(rf"{re.escape(EXPECTED_NOTE_ID)}-C[0-9]{{2,}}", raw_id):
                add_error(cid, "invalid_claim_id", f"{ctx}.id {raw_id!r} must match {EXPECTED_NOTE_ID}-C##")

        if "statement" in claim and not _is_nonempty_str(claim["statement"]):
            add_error(cid, "invalid_value", f"{ctx}.statement must be a non-empty string")

        ev_class = claim.get("evidence_class")
        ev_class_valid = isinstance(ev_class, str) and ev_class in CLASS_TO_KIND
        if "evidence_class" in claim:
            if not ev_class_valid:
                add_error(
                    cid,
                    "invalid_evidence_class",
                    f"unknown evidence_class {ev_class!r}; expected one of {list(EVIDENCE_CLASSES)}",
                )
            else:
                class_counts[ev_class] += 1

        scope = claim.get("scope")
        if "scope" in claim:
            if not isinstance(scope, dict):
                add_error(cid, "invalid_type", f"{ctx}.scope must be a JSON object")
            else:
                _check_closed_fields(scope, SCOPE_FIELDS, f"{ctx}.scope", cid, add_error)
                for field in sorted(SCOPE_FIELDS):
                    if field in scope and not _is_nonempty_str(scope[field]):
                        add_error(cid, "invalid_value", f"{ctx}.scope.{field} must be a non-empty string")

        limitations = claim.get("limitations")
        has_limitation_reason = False
        if "limitations" in claim:
            if not isinstance(limitations, list):
                add_error(cid, "invalid_type", f"{ctx}.limitations must be an array")
            else:
                for lidx, item in enumerate(limitations):
                    if not _is_nonempty_str(item):
                        add_error(
                            cid,
                            "invalid_value",
                            f"{ctx}.limitations[{lidx}] must be a non-empty string",
                        )
                    else:
                        has_limitation_reason = True

        # Source checks
        source = claim.get("source")
        resolved_node: Any = None
        node_resolved = False
        expected_obj: dict[str, Any] | None = None
        locator_type: str | None = None

        if "source" in claim:
            if not isinstance(source, dict):
                add_error(cid, "invalid_type", f"{ctx}.source must be a JSON object")
            else:
                _check_closed_fields(source, SOURCE_FIELDS, f"{ctx}.source", cid, add_error)

                kind = source.get("kind")
                if "kind" in source:
                    if not _is_nonempty_str(kind):
                        add_error(cid, "invalid_value", f"{ctx}.source.kind must be a non-empty string")
                    elif ev_class_valid and kind != CLASS_TO_KIND[ev_class]:
                        add_error(
                            cid,
                            "kind_class_mismatch",
                            f"evidence_class {ev_class!r} requires source.kind "
                            f"{CLASS_TO_KIND[ev_class]!r}, got {kind!r}",
                        )

                src_pin = source.get("pinned_revision")
                if "pinned_revision" in source:
                    if not isinstance(src_pin, str) or not HEX40.fullmatch(src_pin):
                        add_error(
                            cid,
                            "invalid_pin",
                            f"{ctx}.source.pinned_revision must be 40 lowercase hex characters",
                        )
                    elif top_pin_valid and src_pin != top_pin:
                        add_error(
                            cid,
                            "pin_mismatch",
                            f"source.pinned_revision {src_pin!r} does not match top-level {top_pin!r}",
                        )

                rel_path = source.get("path")
                target_file: Path | None = None
                file_bytes: bytes | None = None
                if "path" in source:
                    if not _is_nonempty_str(rel_path):
                        add_error(cid, "invalid_value", f"{ctx}.source.path must be a non-empty string")
                    else:
                        try:
                            candidate = _resolve_repo_path(resolved_root, rel_path)
                        except ValueError as exc:
                            add_error(cid, "invalid_source_path", str(exc))
                        else:
                            try:
                                is_file = candidate.is_file()
                            except OSError as exc:
                                add_error(
                                    cid,
                                    "invalid_source_path",
                                    f"cannot inspect source.path {rel_path!r}: {exc}",
                                )
                            else:
                                if not is_file:
                                    add_error(cid, "source_missing", f"cited file does not exist: {rel_path}")
                                else:
                                    target_file = candidate
                                    if candidate not in file_bytes_cache:
                                        file_bytes_cache[candidate] = candidate.read_bytes()
                                    file_bytes = file_bytes_cache[candidate]

                sha = source.get("sha256")
                if "sha256" in source:
                    if not isinstance(sha, str) or not HEX64.fullmatch(sha):
                        add_error(cid, "invalid_sha256", f"{ctx}.source.sha256 must be 64 lowercase hex characters")
                    elif file_bytes is not None:
                        actual_sha = hashlib.sha256(file_bytes).hexdigest()
                        if actual_sha != sha:
                            add_error(
                                cid,
                                "sha256_mismatch",
                                f"source sha256 mismatch for {rel_path}: expected {sha}, got {actual_sha}",
                            )

                expected = source.get("expected")
                if "expected" in source:
                    if not isinstance(expected, dict) or len(expected) == 0:
                        add_error(cid, "invalid_value", f"{ctx}.source.expected must be a non-empty JSON object")
                    else:
                        expected_obj = expected

                locator = source.get("locator")
                if "locator" in source:
                    if not isinstance(locator, dict):
                        add_error(cid, "invalid_type", f"{ctx}.source.locator must be a JSON object")
                    else:
                        ltype = locator.get("type")
                        if ltype == "json_pointer":
                            locator_type = "json_pointer"
                            _check_closed_fields(
                                locator,
                                JSON_POINTER_LOCATOR_FIELDS,
                                f"{ctx}.source.locator",
                                cid,
                                add_error,
                            )
                            pointer = locator.get("pointer")
                            if "pointer" in locator and not isinstance(pointer, str):
                                add_error(cid, "invalid_type", f"{ctx}.source.locator.pointer must be a string")
                            elif "pointer" in locator and target_file is not None and file_bytes is not None:
                                if target_file not in json_doc_cache:
                                    try:
                                        json_doc_cache[target_file] = load_strict_json(file_bytes)
                                    except StrictJSONError as exc:
                                        json_doc_cache[target_file] = exc
                                cached = json_doc_cache[target_file]
                                if isinstance(cached, StrictJSONError):
                                    add_error(
                                        cid,
                                        "cited_json_invalid",
                                        f"cited JSON file {rel_path} failed strict parse: {cached}",
                                    )
                                else:
                                    try:
                                        resolved_node = resolve_json_pointer(cached, pointer)
                                        node_resolved = True
                                    except (ValueError, KeyError, IndexError, TypeError) as exc:
                                        add_error(cid, "locator_error", f"cannot resolve pointer {pointer!r}: {exc}")

                            if node_resolved and expected_obj is not None:
                                if not isinstance(resolved_node, dict):
                                    add_error(
                                        cid,
                                        "locator_type_error",
                                        f"pointer {pointer!r} resolved to {type(resolved_node).__name__}, "
                                        "expected object for field matching",
                                    )
                                else:
                                    for ekey in sorted(expected_obj.keys()):
                                        want = expected_obj[ekey]
                                        if ekey not in resolved_node:
                                            add_error(
                                                cid,
                                                "expected_mismatch",
                                                f"field {ekey!r} missing at pointer {pointer!r}",
                                            )
                                        elif not _json_equal(resolved_node[ekey], want):
                                            add_error(
                                                cid,
                                                "expected_mismatch",
                                                f"field {ekey!r} at pointer {pointer!r} expected "
                                                f"{json.dumps(want, sort_keys=True)}, got "
                                                f"{json.dumps(resolved_node[ekey], sort_keys=True)}",
                                            )

                        elif ltype == "line_range":
                            locator_type = "line_range"
                            _check_closed_fields(
                                locator,
                                LINE_RANGE_LOCATOR_FIELDS,
                                f"{ctx}.source.locator",
                                cid,
                                add_error,
                            )
                            start = locator.get("start")
                            end = locator.get("end")
                            range_ok = True
                            if "start" in locator and (not _is_int(start) or start < 1):
                                add_error(cid, "invalid_value", f"{ctx}.source.locator.start must be an integer >= 1")
                                range_ok = False
                            if "end" in locator and (not _is_int(end) or end < 1):
                                add_error(cid, "invalid_value", f"{ctx}.source.locator.end must be an integer >= 1")
                                range_ok = False
                            if range_ok and "start" in locator and "end" in locator and end < start:
                                add_error(cid, "invalid_value", f"{ctx}.source.locator.end must be >= start")
                                range_ok = False

                            if expected_obj is not None:
                                _check_closed_fields(
                                    expected_obj,
                                    LINE_RANGE_EXPECTED_FIELDS,
                                    f"{ctx}.source.expected",
                                    cid,
                                    add_error,
                                )
                                contains = expected_obj.get("contains")
                                if "contains" in expected_obj:
                                    if (
                                        not isinstance(contains, list)
                                        or len(contains) == 0
                                        or not all(_is_nonempty_str(s) for s in contains)
                                    ):
                                        add_error(
                                            cid,
                                            "invalid_value",
                                            f"{ctx}.source.expected.contains must be a non-empty list of non-empty strings",
                                        )
                                        contains = None
                                else:
                                    contains = None
                            else:
                                contains = None

                            if range_ok and "start" in locator and "end" in locator and target_file is not None and file_bytes is not None:
                                if target_file not in text_lines_cache:
                                    try:
                                        text_lines_cache[target_file] = _split_lines_strict(file_bytes.decode("utf-8"))
                                    except UnicodeDecodeError as exc:
                                        text_lines_cache[target_file] = exc
                                cached_lines = text_lines_cache[target_file]
                                if isinstance(cached_lines, UnicodeDecodeError):
                                    add_error(
                                        cid,
                                        "cited_text_invalid",
                                        f"cited file {rel_path} is not valid UTF-8: {cached_lines}",
                                    )
                                elif end > len(cached_lines):
                                    add_error(
                                        cid,
                                        "locator_error",
                                        f"line_range {start}-{end} exceeds file length ({len(cached_lines)} lines)",
                                    )
                                elif contains is not None:
                                    snippet = "\n".join(cached_lines[start - 1 : end])
                                    for needle in contains:
                                        if needle not in snippet:
                                            add_error(
                                                cid,
                                                "expected_mismatch",
                                                f"substring {needle!r} not found in {rel_path}:{start}-{end}",
                                            )
                        else:
                            add_error(
                                cid,
                                "invalid_locator_type",
                                f"locator.type must be 'json_pointer' or 'line_range', got {ltype!r}",
                            )

        # Class-specific source rules
        if ev_class == "compiled-program":
            if locator_type != "json_pointer":
                add_error(
                    cid,
                    "compiled_program_locator",
                    "compiled-program claims must use a json_pointer locator",
                )
            if node_resolved:
                if not isinstance(resolved_node, dict):
                    add_error(
                        cid,
                        "compiled_program_node",
                        "compiled-program cited JSON node must be an object containing elf_sha256 and status",
                    )
                else:
                    node_elf = resolved_node.get("elf_sha256")
                    node_status = resolved_node.get("status")
                    if not isinstance(node_elf, str) or not HEX64.fullmatch(node_elf):
                        add_error(
                            cid,
                            "compiled_program_elf_missing",
                            "compiled-program cited JSON node must contain 64-hex lowercase elf_sha256",
                        )
                    if not _is_nonempty_str(node_status):
                        add_error(
                            cid,
                            "compiled_program_status_missing",
                            "compiled-program cited JSON node must contain non-empty status",
                        )
            if expected_obj is not None:
                for req in ("program", "status", "elf_sha256"):
                    if req not in expected_obj:
                        add_error(
                            cid,
                            "compiled_program_expected_missing",
                            f"compiled-program source.expected must pin {req!r}",
                        )
                if "program" in expected_obj and not _is_nonempty_str(expected_obj["program"]):
                    add_error(cid, "invalid_value", "compiled-program expected.program must be a non-empty string")
                if "status" in expected_obj and not _is_nonempty_str(expected_obj["status"]):
                    add_error(cid, "invalid_value", "compiled-program expected.status must be a non-empty string")
                if "elf_sha256" in expected_obj and (
                    not isinstance(expected_obj["elf_sha256"], str)
                    or not HEX64.fullmatch(expected_obj["elf_sha256"])
                ):
                    add_error(
                        cid,
                        "invalid_sha256",
                        "compiled-program expected.elf_sha256 must be 64 lowercase hex characters",
                    )

        # Verification checks
        verification = claim.get("verification")
        if "verification" in claim:
            if not isinstance(verification, dict):
                add_error(cid, "invalid_type", f"{ctx}.verification must be a JSON object")
            else:
                _check_closed_fields(verification, VERIFICATION_FIELDS, f"{ctx}.verification", cid, add_error)

                cit_status = verification.get("citation_status")
                if "citation_status" in verification:
                    if not isinstance(cit_status, str) or cit_status not in CITATION_STATUSES:
                        add_error(
                            cid,
                            "invalid_citation_status",
                            f"citation_status must be one of {sorted(CITATION_STATUSES)}, got {cit_status!r}",
                        )
                    elif cit_status in ("mismatch", "unverifiable"):
                        add_error(
                            cid,
                            "citation_not_supports",
                            f"valid index requires citation_status 'supports', got {cit_status!r}",
                        )
                        if cid not in unresolved_claims:
                            add_error(
                                cid,
                                "unresolved_missing",
                                f"claim with citation_status {cit_status!r} must be referenced in unresolved[]",
                            )

                rep_status = verification.get("replay_status")
                rep_cmd = verification.get("replay_command")
                checker = verification.get("checker")
                checker_result = verification.get("checker_result")

                if "replay_command" in verification and rep_cmd is not None and not _is_nonempty_str(rep_cmd):
                    add_error(cid, "invalid_value", "verification.replay_command must be null or a non-empty string")
                if "checker" in verification and checker is not None and not _is_nonempty_str(checker):
                    add_error(cid, "invalid_value", "verification.checker must be null or a non-empty string")
                if (
                    "checker_result" in verification
                    and checker_result is not None
                    and not _is_nonempty_str(checker_result)
                ):
                    add_error(cid, "invalid_value", "verification.checker_result must be null or a non-empty string")

                if "replay_status" in verification:
                    if not isinstance(rep_status, str) or rep_status not in REPLAY_STATUSES:
                        add_error(
                            cid,
                            "invalid_replay_status",
                            f"replay_status must be one of {sorted(REPLAY_STATUSES)}, got {rep_status!r}",
                        )
                    else:
                        if rep_status == "replayed_pass" and not _is_nonempty_str(rep_cmd):
                            add_error(
                                cid,
                                "replay_command_required",
                                "replay_status 'replayed_pass' requires a non-empty replay_command",
                            )
                        if rep_status in ("not_run", "failed") and not (
                            has_limitation_reason or cid in unresolved_claims
                        ):
                            add_error(
                                cid,
                                "replay_reason_required",
                                f"replay_status {rep_status!r} requires a reason in limitations or unresolved[]",
                            )

                if ev_class == "model":
                    if not _is_nonempty_str(checker):
                        add_error(cid, "model_checker_required", "model claims require non-null checker")
                    if not _is_nonempty_str(checker_result):
                        add_error(
                            cid,
                            "model_checker_result_required",
                            "model claims require non-null checker_result",
                        )

                if ev_class == "author-reported":
                    if rep_status == "replayed_pass":
                        add_error(
                            cid,
                            "author_reported_replayed",
                            "author-reported claims must not have replay_status 'replayed_pass'",
                        )
                    if rep_cmd is not None:
                        add_error(
                            cid,
                            "author_reported_replay_command",
                            "author-reported claims must have replay_command set to null",
                        )

    result["classes"] = class_counts
    return finalize()


def main(argv: list[str] | None = None) -> int:
    default_dir = Path(__file__).resolve().parent
    parser = argparse.ArgumentParser(
        description="Validate an SVMN-0335 claim index against pinned repository files."
    )
    parser.add_argument(
        "index",
        nargs="?",
        default=str(default_dir / "claims.json"),
        help="Path to claim index JSON (default: claims.json beside validator.py)",
    )
    parser.add_argument(
        "--repo-root",
        default=str(default_dir.parents[2]),
        help="Repository root directory (default: ../../.. from validator.py)",
    )
    try:
        args = parser.parse_args(argv)
    except SystemExit as exc:
        code = exc.code if isinstance(exc.code, int) else 2
        return 0 if code == 0 else 2

    index_path = Path(args.index)
    repo_root = Path(args.repo_root)
    try:
        result, code = validate_index(index_path, repo_root)
    except OSError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2

    print(json.dumps(result, indent=2, sort_keys=True))
    return code


if __name__ == "__main__":
    raise SystemExit(main())
