"""Emit Lean 4 obligation artifacts for the uint64 quote pattern.

The pattern is the straight-line body

    net = amount - amount * NUM / DEN
    return (net * reserve_out) / (reserve_in + net)

either entirely in uint64, or with the product and the sum widened to
unsigned __int128. Universal proofs are emitted only for the widened
form. The narrow form is refuted by a concrete counterexample proved
with `decide`.
"""

from pathlib import Path

from .canon import sha256_text
from .errors import CError

MODEL_PATH = Path(__file__).resolve().parent.parent / "native" / "CIntModel.lean"


def model_text() -> str:
    return MODEL_PATH.read_text(encoding="utf-8")


def model_sha256() -> str:
    return sha256_text(model_text())


def _lit(expr):
    if isinstance(expr, dict) and expr.get("kind") == "lit":
        return int(expr["value"])
    return None


def _var(expr, name):
    return isinstance(expr, dict) and expr.get("kind") == "var" and expr.get("name") == name


def _cast_u128(expr, name):
    return (
        isinstance(expr, dict)
        and expr.get("kind") == "cast"
        and expr.get("type") == "uint128"
        and _var(expr.get("expr"), name)
    )


def _fee_parts(expr, amount: str):
    """Return (num, den) if expr is amount - amount * num / den."""
    if not isinstance(expr, dict) or expr.get("kind") != "binop" or expr.get("op") != "sub":
        return None
    if not _var(expr["left"], amount):
        return None
    div = expr["right"]
    if div.get("kind") != "binop" or div.get("op") != "div":
        return None
    mul = div["left"]
    den = _lit(div["right"])
    if mul.get("kind") != "binop" or mul.get("op") != "mul" or den is None:
        return None
    if not _var(mul["left"], amount):
        return None
    num = _lit(mul["right"])
    if num is None or num <= 0 or den <= 0 or num > den:
        return None
    return num, den


def _narrow_quote(expr, net, rin, rout) -> bool:
    if expr.get("kind") != "binop" or expr.get("op") != "div" or expr.get("type") != "uint64":
        return False
    mul, add = expr["left"], expr["right"]
    if mul.get("kind") != "binop" or mul.get("op") != "mul":
        return False
    if add.get("kind") != "binop" or add.get("op") != "add":
        return False
    return (
        _var(mul["left"], net) and _var(mul["right"], rout)
        and _var(add["left"], rin) and _var(add["right"], net)
    )


def _wide_quote(expr, net, rin, rout) -> bool:
    if expr.get("kind") != "cast" or expr.get("type") != "uint64":
        return False
    inner = expr["expr"]
    if inner.get("kind") != "binop" or inner.get("op") != "div" or inner.get("type") != "uint128":
        return False
    mul, add = inner["left"], inner["right"]
    if mul.get("kind") != "binop" or mul.get("op") != "mul":
        return False
    if add.get("kind") != "binop" or add.get("op") != "add":
        return False
    return (
        _cast_u128(mul["left"], net) and _cast_u128(mul["right"], rout)
        and _cast_u128(add["left"], rin) and _cast_u128(add["right"], net)
    )


def match_quote(ir: dict, function: str):
    """Return a pattern dict, or None when the function is not this shape."""
    fn = next((f for f in ir["functions"] if f["name"] == function), None)
    if fn is None or len(fn["params"]) != 3 or fn["return_type"] != "uint64":
        return None
    if any(p["type"] != "uint64" for p in fn["params"]):
        return None
    body = fn["body"]
    if len(body) != 2 or body[0]["kind"] != "decl" or body[1]["kind"] != "return":
        return None
    if "init" not in body[0] or body[0]["type"] != "uint64":
        return None
    amount, rin, rout = (p["name"] for p in fn["params"])
    net = body[0]["name"]
    fee = _fee_parts(body[0]["init"], amount)
    if fee is None:
        return None
    expr = body[1]["expr"]
    if _narrow_quote(expr, net, rin, rout):
        form = "narrow"
    elif _wide_quote(expr, net, rin, rout):
        form = "wide"
    else:
        return None
    return {
        "function": function,
        "amount": amount,
        "rin": rin,
        "rout": rout,
        "net": net,
        "num": fee[0],
        "den": fee[1],
        "form": form,
    }


def _net_math_src(p) -> str:
    a, num, den = p["amount"], p["num"], p["den"]
    return f"({a} - {a} * {num} / {den})"


def _hyps(p, include_rout: bool, extra: str = "") -> str:
    a, ri, ro = p["amount"], p["rin"], p["rout"]
    parts = [
        f"({a} {ri} {ro} : Nat)",
        f"(ha : {a} < 2 ^ 64)",
        f"(hri : {ri} < 2 ^ 64)",
    ]
    if include_rout:
        parts.append(f"(hro : {ro} < 2 ^ 64)")
    parts.append(f"(hfee : {a} * {p['num']} < 2 ^ 64)")
    if extra:
        parts.append(extra)
    parts.append(f"(hden : {ri} + netMath {a} ≠ 0)")
    return " ".join(parts)


def _defs(p, form: str) -> str:
    a, ri, ro = p["amount"], p["rin"], p["rout"]
    num, den = p["num"], p["den"]
    lines = [
        f"def netU64 ({a} : Nat) : Nat :=",
        f"  wrapSub 64 ({a} % pow2 64) (wrapMul 64 {a} {num} / {den})",
        "",
        f"def netMath ({a} : Nat) : Nat := {a} - {a} * {num} / {den}",
        "",
        f"def quoteBuggy ({a} {ri} {ro} : Nat) : Option Nat :=",
        f"  if wrapAdd 64 {ri} (netU64 {a}) = 0 then none",
        f"  else some (wrapMul 64 (netU64 {a}) {ro} / wrapAdd 64 {ri} (netU64 {a}))",
        "",
        f"def quoteMath ({a} {ri} {ro} : Nat) : Option Nat :=",
        f"  if {ri} + netMath {a} = 0 then none",
        f"  else some (netMath {a} * {ro} / ({ri} + netMath {a}))",
        "",
    ]
    if form == "wide":
        lines += [
            f"def quoteFixed ({a} {ri} {ro} : Nat) : Option Nat :=",
            f"  if wrapAdd 128 {ri} (netU64 {a}) = 0 then none",
            f"  else some ((wrapMul 128 (netU64 {a}) {ro} / wrapAdd 128 {ri} (netU64 {a})) % pow2 64)",
            "",
            "def swap_quote := quoteFixed",
            "def swap_quote_buggy := quoteBuggy",
            "def swap_quote_spec := quoteMath",
            "",
        ]
    else:
        lines += [
            "def swap_quote := quoteBuggy",
            "def swap_quote_spec := quoteMath",
            "",
        ]
    return "\n".join(lines)


def _net_eq_proof(p) -> str:
    a, num, den = p["amount"], p["num"], p["den"]
    return f"""
theorem netU64_eq ({a} : Nat) (ha : {a} < 2 ^ 64) (hfee : {a} * {num} < 2 ^ 64) :
    netU64 {a} = netMath {a} := by
  unfold netU64 netMath wrapMul pow2
  rw [Nat.mod_eq_of_lt hfee, Nat.mod_eq_of_lt ha]
  exact wrapSub_eq_sub {a} ({a} * {num} / {den}) ha (fee_le_of {num} {den} {a} (by decide))
"""


def _wide_proofs(p) -> str:
    a, ri, ro = p["amount"], p["rin"], p["rout"]
    return f"""
theorem fixed_denom_nonzero ({a} {ri} : Nat)
    (ha : {a} < 2 ^ 64) (hri : {ri} < 2 ^ 64)
    (hfee : {a} * {p['num']} < 2 ^ 64)
    (hden : {ri} + netMath {a} ≠ 0) :
    wrapAdd 128 {ri} (netU64 {a}) ≠ 0 := by
  rw [netU64_eq {a} ha hfee]
  have hnetlt : netMath {a} < 2 ^ 64 :=
    Nat.lt_of_le_of_lt (Nat.sub_le {a} ({a} * {p['num']} / {p['den']})) ha
  unfold wrapAdd pow2
  rw [Nat.mod_eq_of_lt (add_u64_lt_u128 {ri} (netMath {a}) hri hnetlt)]
  exact hden

theorem swap_quote_division_defined {_hyps(p, False)} :
    swap_quote {a} {ri} {ro} ≠ none := by
  have hnz : wrapAdd 128 {ri} (netU64 {a}) ≠ 0 :=
    fixed_denom_nonzero {a} {ri} ha hri hfee hden
  unfold swap_quote quoteFixed
  intro h
  rw [ite_eq_right hnz] at h
  cases h

theorem swap_quote_matches_spec {_hyps(p, True)} :
    swap_quote {a} {ri} {ro} = swap_quote_spec {a} {ri} {ro} := by
  have hnet := netU64_eq {a} ha hfee
  unfold swap_quote swap_quote_spec quoteFixed quoteMath pow2
  rw [hnet]
  have hnetlt : netMath {a} < 2 ^ 64 :=
    Nat.lt_of_le_of_lt (Nat.sub_le {a} ({a} * {p['num']} / {p['den']})) ha
  have hprod : wrapMul 128 (netMath {a}) {ro} = netMath {a} * {ro} := by
    unfold wrapMul pow2
    exact Nat.mod_eq_of_lt (mul_u64_lt_u128 _ _ hnetlt hro)
  have hadd : wrapAdd 128 {ri} (netMath {a}) = {ri} + netMath {a} := by
    unfold wrapAdd pow2
    exact Nat.mod_eq_of_lt (add_u64_lt_u128 _ _ hri hnetlt)
  rw [hprod, hadd, ite_eq_right hden, ite_eq_right hden]
  exact congrArg some (Nat.mod_eq_of_lt
    (Nat.lt_of_le_of_lt (quote_le_rout (netMath {a}) {ri} {ro}) hro))

theorem swap_quote_safe_region_equiv {_hyps(p, True, f"(hprod : netMath {a} * {ro} < 2 ^ 64) (hsum : {ri} + netMath {a} < 2 ^ 64)")} :
    swap_quote_buggy {a} {ri} {ro} = swap_quote {a} {ri} {ro} := by
  have hnet := netU64_eq {a} ha hfee
  unfold swap_quote swap_quote_buggy quoteBuggy quoteFixed pow2
  rw [hnet]
  have hnetlt : netMath {a} < 2 ^ 64 :=
    Nat.lt_of_le_of_lt (Nat.sub_le {a} ({a} * {p['num']} / {p['den']})) ha
  unfold wrapMul wrapAdd pow2
  rw [Nat.mod_eq_of_lt hprod, Nat.mod_eq_of_lt hsum,
      Nat.mod_eq_of_lt (mul_u64_lt_u128 (netMath {a}) {ro} hnetlt hro),
      Nat.mod_eq_of_lt (add_u64_lt_u128 {ri} (netMath {a}) hri hnetlt),
      ite_eq_right hden, ite_eq_right hden]
  exact congrArg some (Nat.mod_eq_of_lt
    (Nat.lt_of_le_of_lt (quote_le_rout (netMath {a}) {ri} {ro}) hro)).symm
"""


def _counterexample(p, args: dict, c_out: int, spec_out: int) -> str:
    a, ri, ro = p["amount"], p["rin"], p["rout"]
    return f"""
theorem swap_quote_counterexample :
    swap_quote {args[a]} {args[ri]} {args[ro]} = some {c_out} ∧
    swap_quote_spec {args[a]} {args[ri]} {args[ro]} = some {spec_out} ∧
    swap_quote {args[a]} {args[ri]} {args[ro]} ≠
      swap_quote_spec {args[a]} {args[ri]} {args[ro]} := by
  decide
"""


def theorem_statements(p, form: str, counter=None) -> list:
    """Obligation records: name, kind, statement (text after the theorem name)."""
    a, ri, ro = p["amount"], p["rin"], p["rout"]
    if form == "narrow":
        if counter is None:
            return []
        args, c_out, spec_out = counter
        statement = (
            f": swap_quote {args[a]} {args[ri]} {args[ro]} = some {c_out} ∧ "
            f"swap_quote_spec {args[a]} {args[ri]} {args[ro]} = some {spec_out} ∧ "
            f"swap_quote {args[a]} {args[ri]} {args[ro]} ≠ "
            f"swap_quote_spec {args[a]} {args[ri]} {args[ro]}"
        )
        return [{
            "name": "matches_spec",
            "kind": "spec_match",
            "theorem": "swap_quote_counterexample",
            "statement": statement,
            "claim": (
                f"{_hyps(p, True)} : swap_quote {a} {ri} {ro} = "
                f"swap_quote_spec {a} {ri} {ro}"
            ),
        }]
    return [
        {
            "name": "division_defined",
            "kind": "ub_defined",
            "theorem": "swap_quote_division_defined",
            "statement": f"{_hyps(p, False)} : swap_quote {a} {ri} {ro} ≠ none",
            "claim": f"{_hyps(p, False)} : swap_quote {a} {ri} {ro} ≠ none",
        },
        {
            "name": "matches_spec",
            "kind": "spec_match",
            "theorem": "swap_quote_matches_spec",
            "statement": (
                f"{_hyps(p, True)} : swap_quote {a} {ri} {ro} = "
                f"swap_quote_spec {a} {ri} {ro}"
            ),
            "claim": (
                f"{_hyps(p, True)} : swap_quote {a} {ri} {ro} = "
                f"swap_quote_spec {a} {ri} {ro}"
            ),
        },
        {
            "name": "safe_region_equiv",
            "kind": "safe_region_equiv",
            "theorem": "swap_quote_safe_region_equiv",
            "statement": (
                f"{_hyps(p, True, f'(hprod : netMath {a} * {ro} < 2 ^ 64) (hsum : {ri} + netMath {a} < 2 ^ 64)')} : "
                f"swap_quote_buggy {a} {ri} {ro} = swap_quote {a} {ri} {ro}"
            ),
            "claim": (
                f"{_hyps(p, True, f'(hprod : netMath {a} * {ro} < 2 ^ 64) (hsum : {ri} + netMath {a} < 2 ^ 64)')} : "
                f"swap_quote_buggy {a} {ri} {ro} = swap_quote {a} {ri} {ro}"
            ),
        },
    ]


def open_model() -> str:
    """The Lean model with its namespace left open."""
    text = model_text()
    marker = "end Crust.CInt"
    if not text.rstrip().endswith(marker):
        raise CError("CIntModel.lean does not end with the expected namespace close", 1, 1)
    return text.rstrip()[: -len(marker)].rstrip() + "\n\n"


def lean_context(p, form: str) -> str:
    """Model definitions plus the generated quote functions, namespace left open."""
    return open_model() + _defs(p, form)


def build_artifact(p, form: str, counter=None) -> tuple[str, list]:
    context = lean_context(p, form)
    records = theorem_statements(p, form, counter)
    body = [context]
    if form == "wide":
        body.append(_net_eq_proof(p))
        body.append(_wide_proofs(p))
        names = [
            "netU64_eq", "fixed_denom_nonzero", "swap_quote_division_defined",
            "swap_quote_matches_spec", "swap_quote_safe_region_equiv",
        ]
    else:
        if counter is None:
            raise CError("narrow quote refutation needs a counterexample", 1, 1)
        body.append(_counterexample(p, *counter))
        names = ["swap_quote_counterexample"]
    for name in names:
        body.append(f"#print axioms {name}")
    body.append("end Crust.CInt")
    body.append("")
    return "\n".join(body), records


def spec_matches_pattern(spec: dict, pattern: dict) -> bool:
    """The spec result and the two preconditions must be the quote's math."""
    a, ri, ro = pattern["amount"], pattern["rin"], pattern["rout"]
    num, den = pattern["num"], pattern["den"]
    net = ("bin", "-", ("id", a), ("bin", "/", ("bin", "*", ("id", a), ("num", num)), ("num", den)))
    result = ("bin", "/", ("bin", "*", net, ("id", ro)), ("bin", "+", ("id", ri), net))
    fee = ("cmp", "<", ("bin", "*", ("id", a), ("num", num)), ("bin", "^", ("num", 2), ("num", 64)))
    denom = ("cmp", "!=", ("bin", "+", ("id", ri), net), ("num", 0))
    if spec["result_ast"] != result:
        return False
    if fee not in spec["precondition_asts"] or denom not in spec["precondition_asts"]:
        return False
    safe = spec.get("safe_region_asts") or []
    if pattern["form"] == "wide":
        prod = ("cmp", "<", ("bin", "*", net, ("id", ro)), ("bin", "^", ("num", 2), ("num", 64)))
        total = ("cmp", "<", ("bin", "+", ("id", ri), net), ("bin", "^", ("num", 2), ("num", 64)))
        if prod not in safe or total not in safe:
            return False
    return True
