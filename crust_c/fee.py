"""The saturating fee-split profile.

    if (bps > 10000u) { return (unsigned __int128)amount << 64; }
    uint64_t share = (uint64_t)((unsigned __int128)amount * bps / 10000u);
    uint64_t rest = amount - share;
    return ((unsigned __int128)share << 64) | rest;

Both parameters are uint64_t and the amount comes first.  The subset has no
pointers or structs, so the two outputs share one unsigned __int128: the share
is the high 64 bits and the remainder the low 64 bits.  Above 10000 basis
points the share saturates at the amount.

The lowered body must equal the template node for node, types included, so any
other spelling that changes the arithmetic is refused.  One nearby mistake is
recognized so it can be refuted by a witness: the remainder computed as its own
rounded-down share.  The Lean text uses fixed names, so nothing from the C
source or the spec reaches it except the numbers of a counterexample.
"""

from .errors import CError
from .lean_emit import open_model

CAP = 10000                                                  # basis points in the whole amount
_REST = {
    "remainder": "wrapSub 64 amount (feeShare amount bps)",
    "floors_both": f"wrapMul 128 amount (wrapSub 64 {CAP} bps) / {CAP} % pow2 64",
}
OBLIGATIONS = {
    "remainder": ("product_fits", "share_capped", "exact_sum", "matches_spec"),
    "floors_both": ("exact_sum", "matches_spec"),
}
_DOMAIN = "(amount bps : Nat) (_ha : amount < 2 ^ 64) (_hb : bps < 2 ^ 64)"
_PRODUCT = f"{_DOMAIN} : wrapMul 128 amount bps = amount * bps"
_CAPPED = (f"{_DOMAIN} : ∃ r, feeSplit amount bps = some r ∧ r / 2 ^ 64 ≤ amount ∧ "
           f"({CAP} ≤ bps → r / 2 ^ 64 = amount)")
_SUM = f"{_DOMAIN} : ∃ r, feeSplit amount bps = some r ∧ r / 2 ^ 64 + r % 2 ^ 64 = amount"
_MATCHES = f"{_DOMAIN} : feeSplit amount bps = some (feeSplitSpec amount bps)"


def _var(name, typ="uint64"):
    return {"kind": "var", "name": name, "type": typ}


def _lit(value, typ):
    return {"kind": "lit", "value": value, "type": typ}


def _cast(typ, expr):
    return {"kind": "cast", "type": typ, "expr": expr}


def _bin(op, left, right, typ):
    return {"kind": "binop", "op": op, "left": left, "right": right, "type": typ}


def _high(name):
    return _bin("shl", _cast("uint128", _var(name)), _lit(64, "int32"), "uint128")


def _portion(amount, rate):
    """(uint64_t)((unsigned __int128)amount * rate / 10000)"""
    product = _bin("mul", _cast("uint128", _var(amount)), _cast("uint128", rate), "uint128")
    return _cast("uint64", _bin("div", product, _lit(CAP, "uint128"), "uint128"))


def _body(amount, bps, share, rest, form) -> list:
    if form == "remainder":
        second = _bin("sub", _var(amount), _var(share), "uint64")
    else:
        second = _portion(amount, _bin("sub", _lit(CAP, "uint64"), _var(bps), "uint64"))
    return [
        {"kind": "if", "cond": _bin("gt", _var(bps), _lit(CAP, "uint64"), "int32"),
         "then": [{"kind": "return", "expr": _high(amount)}], "else": []},
        {"kind": "decl", "name": share, "type": "uint64", "init": _portion(amount, _var(bps))},
        {"kind": "decl", "name": rest, "type": "uint64", "init": second},
        {"kind": "return", "expr": _bin("or", _high(share), _cast("uint128", _var(rest)), "uint128")},
    ]


def _equal(node, want) -> bool:
    """Exact comparison. A source line, or a cast C would insert anyway, changes no value."""
    if isinstance(want, dict):
        return (isinstance(node, dict) and set(node) - {"line", "explicit"} == set(want)
                and all(_equal(node[key], value) for key, value in want.items()))
    if isinstance(want, list):
        return isinstance(node, list) and len(node) == len(want) and all(map(_equal, node, want))
    return node == want


def match_fee(ir: dict, function: str):
    """Return a pattern dict, or None when the function is not this shape."""
    fn = next((f for f in ir["functions"] if f["name"] == function), None)
    if fn is None or [p["type"] for p in fn["params"]] != ["uint64"] * 2 \
            or fn["return_type"] != "uint128" or len(fn["body"]) != 4:
        return None
    amount, bps = (p["name"] for p in fn["params"])
    share, rest = (stmt.get("name") for stmt in fn["body"][1:3])
    for form in _REST:
        if _equal(fn["body"], _body(amount, bps, share, rest, form)):
            return {"function": function, "amount": amount, "bps": bps, "form": form}
    return None


def spec_matches_fee(spec: dict, pattern: dict) -> bool:
    """The spec must be the whole-domain split, with the share capped at the amount."""
    amount, bps, cap = ("id", pattern["amount"]), ("id", pattern["bps"]), ("num", CAP)
    high = ("bin", "^", ("num", 2), ("num", 64))
    share = ("bin", "/", ("bin", "*", amount, bps), cap)
    return (
        spec["result_ast"] == ("bin", "+", ("bin", "*", share, high), ("bin", "-", amount, share))
        and spec["refusal_asts"] == (("cmp", ">", bps, cap), ("bin", "*", amount, high))
        and not spec["precondition_asts"] and not spec["safe_region_asts"]
    )


def missing_boundaries(pattern: dict, inputs: list) -> list:
    """Boundary cases with a nonzero amount that no witness covers."""
    pairs = [(row[pattern["amount"]], row[pattern["bps"]]) for row in inputs]
    pairs = [(a, b) for a, b in pairs if a > 0]
    want = {
        "a share that rounds down": any(b < CAP and a * b % CAP for a, b in pairs),
        f"{CAP} basis points": any(b == CAP for _, b in pairs),
        f"{CAP + 1} basis points": any(b == CAP + 1 for _, b in pairs),
    }
    return [name for name, covered in want.items() if not covered]


def _proofs() -> str:
    return f"""
theorem fee_share_eq {_DOMAIN}
    (h : bps ≤ {CAP}) : feeShare amount bps = amount * bps / {CAP} := by
  unfold feeShare wrapMul pow2
  rw [Nat.mod_eq_of_lt (mul_u64_lt_u128 amount bps _ha _hb),
      Nat.mod_eq_of_lt (Nat.lt_of_le_of_lt (fee_le_of bps {CAP} amount h) _ha)]

theorem fee_high (high : Nat) (h : high < 2 ^ 64) :
    uShl? 128 high 64 = some (high * 2 ^ 64) := by
  unfold uShl? pow2
  rw [ite_eq_left (by decide : 64 < 128), Nat.mod_eq_of_lt (by omega : high * 2 ^ 64 < 2 ^ 128)]

theorem fee_or (high low : Nat) (h : low < 2 ^ 64) :
    high * 2 ^ 64 ||| low = high * 2 ^ 64 + low := by
  rw [← Nat.shiftLeft_eq, Nat.shiftLeft_add_eq_or_of_lt h]

theorem fee_product_fits {_PRODUCT} := by
  unfold wrapMul pow2
  exact Nat.mod_eq_of_lt (mul_u64_lt_u128 amount bps _ha _hb)

theorem fee_split_matches_spec {_MATCHES} := by
  unfold feeSplit feeSplitSpec
  by_cases h : bps > {CAP}
  · rw [ite_eq_left h, ite_eq_left h]
    exact fee_high amount _ha
  · have hle : amount * bps / {CAP} ≤ amount := fee_le_of bps {CAP} amount (Nat.le_of_not_lt h)
    have hrest : amount - amount * bps / {CAP} < 2 ^ 64 := Nat.lt_of_le_of_lt (Nat.sub_le _ _) _ha
    rw [ite_eq_right h, ite_eq_right h]
    unfold feeRest
    rw [fee_share_eq amount bps _ha _hb (Nat.le_of_not_lt h),
        wrapSub_eq_sub amount (amount * bps / {CAP}) _ha hle,
        fee_high _ (Nat.lt_of_le_of_lt hle _ha)]
    exact congrArg some (fee_or _ _ hrest)

theorem fee_spec_outputs {_DOMAIN} :
    feeSplitSpec amount bps / 2 ^ 64 ≤ amount ∧
    ({CAP} ≤ bps → feeSplitSpec amount bps / 2 ^ 64 = amount) ∧
    feeSplitSpec amount bps / 2 ^ 64 + feeSplitSpec amount bps % 2 ^ 64 = amount := by
  unfold feeSplitSpec
  by_cases h : bps > {CAP}
  · rw [ite_eq_left h]
    omega
  · have hle : amount * bps / {CAP} ≤ amount := fee_le_of bps {CAP} amount (Nat.le_of_not_lt h)
    have hall : {CAP} ≤ bps → amount * bps / {CAP} = amount := by
      intro hge
      rw [Nat.le_antisymm (Nat.le_of_not_lt h) hge]
      exact Nat.mul_div_cancel amount (by decide)
    rw [ite_eq_right h]
    omega

theorem fee_share_capped {_CAPPED} := by
  have h := fee_spec_outputs amount bps _ha _hb
  exact ⟨_, fee_split_matches_spec amount bps _ha _hb, h.1, h.2.1⟩

theorem fee_exact_sum {_SUM} := by
  have h := fee_spec_outputs amount bps _ha _hb
  exact ⟨_, fee_split_matches_spec amount bps _ha _hb, h.2.2⟩
"""


def _records(pattern: dict, counter) -> list:
    if pattern["form"] == "remainder":
        rows = [("product_fits", "fee_product_fits", _PRODUCT, _PRODUCT),
                ("share_capped", "fee_share_capped", _CAPPED, _CAPPED),
                ("exact_sum", "fee_exact_sum", _SUM, _SUM),
                ("matches_spec", "fee_split_matches_spec", _MATCHES, _MATCHES)]
    else:
        args, c_out, spec_out = counter
        a, b = args[pattern["amount"]], args[pattern["bps"]]
        got = f": feeSplit {a} {b} = some {c_out} ∧ "
        rows = [("exact_sum", "fee_sum_counterexample",
                 f"{got}{c_out} / 2 ^ 64 + {c_out} % 2 ^ 64 ≠ {a}", _SUM),
                ("matches_spec", "fee_split_counterexample",
                 f"{got}feeSplitSpec {a} {b} = {spec_out} ∧ "
                 f"feeSplit {a} {b} ≠ some (feeSplitSpec {a} {b})", _MATCHES)]
    return [{"name": name, "kind": "spec_match", "theorem": theorem,
             "statement": statement, "claim": claim} for name, theorem, statement, claim in rows]


def build_fee(pattern: dict, counter=None) -> tuple[str, list]:
    if (pattern["form"] == "remainder") != (counter is None):
        raise CError("a fee-split refutation needs a counterexample and a proof has none", 1, 1)
    records = _records(pattern, counter)
    parts = [open_model() + "\n".join((
        "def feeShare (amount bps : Nat) : Nat :=",
        f"  wrapMul 128 amount bps / {CAP} % pow2 64",
        "",
        "def feeRest (amount bps : Nat) : Nat :=",
        f"  {_REST[pattern['form']]}",
        "",
        "/-- The share is the high 64 bits of the result and the remainder the low 64 bits. -/",
        "def feeSplit (amount bps : Nat) : Option Nat :=",
        f"  if bps > {CAP} then uShl? 128 amount 64",
        "  else (uShl? 128 (feeShare amount bps) 64).map (· ||| feeRest amount bps)",
        "",
        "/-- Mathematical result. Natural subtraction is exact in the else branch. -/",
        "def feeSplitSpec (amount bps : Nat) : Nat :=",
        f"  if bps > {CAP} then amount * 2 ^ 64",
        f"  else amount * bps / {CAP} * 2 ^ 64 + (amount - amount * bps / {CAP})",
        ""))]
    if counter is None:
        parts.append(_proofs())
    else:
        parts += [f"\ntheorem {r['theorem']} {r['statement']} := by\n  decide\n" for r in records]
    parts += [f"#print axioms {r['theorem']}" for r in records]
    return "\n".join(parts + ["end Crust.CInt", ""]), records
