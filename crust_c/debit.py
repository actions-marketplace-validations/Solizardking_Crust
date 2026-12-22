"""The capped accounting debit profile.

    if (amount > balance) { return balance; }
    return balance - amount;

Both parameters are uint64_t and the balance comes first.  The return value is
the balance after the call.  A refusal returns the old balance, so a caller
that must tell a refusal from a zero debit has to compare the inputs itself.

Universal proofs are emitted only for the exact shape above (``balance <
amount`` is the same test).  Two nearby mistakes are recognized so they can be
refuted by a witness: no guard, and ``>=`` in place of ``>``.  The Lean text
uses fixed names, so nothing from the C source or the spec reaches it except
the numbers of a counterexample.
"""

from .errors import CError
from .lean_emit import open_model

_FORMS = {
    "guarded": "if amount > balance then balance else wrapSub 64 balance amount",
    "refuses_exact": "if amount ≥ balance then balance else wrapSub 64 balance amount",
    "unguarded": "wrapSub 64 balance amount",
}
_DOMAIN = "(balance amount : Nat) (_hb : balance < 2 ^ 64) (_ha : amount < 2 ^ 64)"
_MATCHES = f"{_DOMAIN} : debit balance amount = debit_spec balance amount"


def _var(expr, name):
    return expr["kind"] == "var" and expr["name"] == name


def _is(expr, op, left, right):
    return (expr["kind"] == "binop" and expr["op"] == op
            and _var(expr["left"], left) and _var(expr["right"], right))


def match_debit(ir: dict, function: str):
    """Return a pattern dict, or None when the function is not this shape."""
    fn = next((f for f in ir["functions"] if f["name"] == function), None)
    if fn is None or [p["type"] for p in fn["params"]] != ["uint64"] * 2 \
            or fn["return_type"] != "uint64":
        return None
    balance, amount = (p["name"] for p in fn["params"])
    body = fn["body"]
    if not body or body[-1]["kind"] != "return" or not _is(body[-1]["expr"], "sub", balance, amount):
        return None
    if len(body) == 1:
        form = "unguarded"
    elif len(body) == 2 and body[0]["kind"] == "if" and not body[0]["else"]:
        cond, then = body[0]["cond"], body[0]["then"]
        if len(then) != 1 or then[0]["kind"] != "return" or not _var(then[0]["expr"], balance):
            return None
        if _is(cond, "gt", amount, balance) or _is(cond, "lt", balance, amount):
            form = "guarded"
        elif _is(cond, "ge", amount, balance) or _is(cond, "le", balance, amount):
            form = "refuses_exact"
        else:
            return None
    else:
        return None
    return {"function": function, "balance": balance, "amount": amount, "form": form}


def spec_matches_debit(spec: dict, pattern: dict) -> bool:
    """The spec must be the whole-domain debit with overdraft refusal."""
    balance, amount = ("id", pattern["balance"]), ("id", pattern["amount"])
    return (
        spec["result_ast"] == ("bin", "-", balance, amount)
        and spec["refusal_asts"] in (
            (("cmp", ">", amount, balance), balance), (("cmp", "<", balance, amount), balance))
        and not spec["precondition_asts"] and not spec["safe_region_asts"]
    )


def missing_boundaries(pattern: dict, inputs: list) -> list:
    """Boundary cases with a nonzero balance that no witness covers."""
    pairs = [(row[pattern["balance"]], row[pattern["amount"]]) for row in inputs]
    pairs = [(b, a) for b, a in pairs if b > 0]
    want = {
        "amount zero": any(a == 0 for _, a in pairs),
        "amount equal to the balance": any(a == b for b, a in pairs),
        "amount one above the balance": any(a == b + 1 for b, a in pairs),
    }
    return [name for name, covered in want.items() if not covered]


def _proofs() -> str:
    return f"""
theorem debit_success {_DOMAIN}
    (h : amount ≤ balance) : debit balance amount + amount = balance := by
  unfold debit
  rw [ite_eq_right (Nat.not_lt.mpr h), wrapSub_eq_sub balance amount _hb h]
  exact Nat.sub_add_cancel h

theorem debit_refusal {_DOMAIN}
    (h : balance < amount) : debit balance amount = balance := by
  unfold debit
  exact ite_eq_left h

theorem debit_matches_spec {_MATCHES} := by
  unfold debit debit_spec
  by_cases h : amount > balance
  · rw [ite_eq_left h, ite_eq_left h]
  · rw [ite_eq_right h, ite_eq_right h]
    exact wrapSub_eq_sub balance amount _hb (Nat.le_of_not_lt h)
"""


def _records(pattern: dict, counter) -> list:
    if pattern["form"] != "guarded":
        args, c_out, spec_out = counter
        b, a = args[pattern["balance"]], args[pattern["amount"]]
        return [{
            "name": "matches_spec",
            "kind": "spec_match",
            "theorem": "debit_counterexample",
            "statement": (f": debit {b} {a} = {c_out} ∧ debit_spec {b} {a} = {spec_out} ∧ "
                          f"debit {b} {a} ≠ debit_spec {b} {a}"),
            "claim": _MATCHES,
        }]
    rows = (
        ("success_debits", "debit_success",
         f"{_DOMAIN} (h : amount ≤ balance) : debit balance amount + amount = balance"),
        ("refusal_unchanged", "debit_refusal",
         f"{_DOMAIN} (h : balance < amount) : debit balance amount = balance"),
        ("matches_spec", "debit_matches_spec", _MATCHES),
    )
    return [{"name": name, "kind": "spec_match", "theorem": theorem,
             "statement": text, "claim": text} for name, theorem, text in rows]


def build_debit(pattern: dict, counter=None) -> tuple[str, list]:
    if (pattern["form"] == "guarded") != (counter is None):
        raise CError("a debit refutation needs a counterexample and a proof has none", 1, 1)
    records = _records(pattern, counter)
    parts = [open_model() + "\n".join((
        "def debit (balance amount : Nat) : Nat :=",
        f"  {_FORMS[pattern['form']]}",
        "",
        "/-- Mathematical result. Natural subtraction is exact in the else branch. -/",
        "def debit_spec (balance amount : Nat) : Nat :=",
        "  if amount > balance then balance else balance - amount",
        ""))]
    if counter is None:
        parts.append(_proofs())
    else:
        parts.append(f"\ntheorem debit_counterexample {records[0]['statement']} := by\n  decide\n")
    parts += [f"#print axioms {r['theorem']}" for r in records]
    return "\n".join(parts + ["end Crust.CInt", ""]), records
