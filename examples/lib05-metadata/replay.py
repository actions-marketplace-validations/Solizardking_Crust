"""Offline LIB-05 example. Run from a reviewed Crust checkout."""
import hashlib
from itertools import product
import json
from pathlib import Path
import sys

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parents[1]))
from compiler import interp, ir
from compiler.codegen_py import generate_python
from compiler.parser import parse_source
from compiler.typecheck import check_module
from compiler.version import __version__, compiler_sha256

MAX = (1 << 64) - 1
LABEL = ("name", "symbol", "uri")


def require(ok, detail):
    if not ok:
        raise ValueError(detail)


def fields(record, keys):
    require(type(record) is dict and set(record) == set(keys), "unexpected fields")
    require(all(type(record[k]) is str for k in keys), "expected strings")
    return tuple(record[k] for k in keys)


def units(call, row):
    amount = row["supply"]
    places = row.get("decimals", 0)
    for n in (amount, places):
        require(type(n) is int and 0 <= n <= MAX, "expected u64")
    kind = call("scale_kind", "decimals" in row, places)
    if kind == "unknown":
        return None
    # Collect low digits first, including a units digit even for zero.
    digits = []
    while amount or len(digits) <= places:
        digits.append(call("last_digit", amount))
        amount = call("drop_place", amount)
    if kind == "fractional":
        digits.insert(places, ".")
    return "".join(reversed(digits))


def catalog(call, rows):
    result = {}
    for row in rows:
        mint, *label = fields(row["token"], ("mint", *LABEL))
        repeated = any(call("same_mint", mint, key) for key in result)
        require(call("mint_allowed", mint, repeated), "empty or repeated mint")
        launch = fields(row["launch"], LABEL) if "launch" in row else ("", "", "")
        status = call("launch_label", "launch" in row, *label, *launch)
        model = row.get("model", {"complete": False, "migrated": False})
        require(type(model) is dict and set(model) == {"complete", "migrated"}
                and all(type(v) is bool for v in model.values()), "expected flags")
        stage = call("model_stage", "model" in row, model["complete"], model["migrated"])
        result[mint] = dict(mint=mint, symbol=label[1], launch=status,
                            stage=stage, units=units(call, row))
    return result


def compare_scalars(call):
    counts = {}

    def compare(fn, expected, *args):
        actual = call(fn, *args)
        require(type(actual) is type(expected) and actual == expected,
                (fn, args, actual, expected))
        counts[fn] = counts.get(fn, 0) + 1

    flags = (False, True)
    for left, right in product(("", "A", "a"), repeat=2):
        compare("same_mint", bool(left) and left == right, left, right)
    for mint, repeated in product(("", "A"), flags):
        compare("mint_allowed", bool(mint) and not repeated, mint, repeated)

    label = ("Amber", "INK", "urn:demo:a")
    for present in flags:
        for other in product(*[(value, "") for value in label]):
            expected = "match" if label == other else "different"
            compare("launch_label", expected if present else "unavailable",
                    present, *label, *other)
    stages = {(False, False): "in progress", (True, False): "complete",
              (True, True): "migrated"}
    for complete, migrated in product(flags, repeat=2):
        compare("model_stage", "unavailable", False, complete, migrated)
        if (complete, migrated) in stages:  # The fourth case must trap below.
            compare("model_stage", stages[complete, migrated], True, complete, migrated)

    for places in range(256):
        compare("scale_kind", "whole" if places == 0 else "fractional", True, places)
    for placeholder in (0, MAX):
        compare("scale_kind", "unknown", False, placeholder)
    for amount in (*range(20), 105, 2**53 + 1, MAX):
        quotient, digit = divmod(amount, 10)
        compare("drop_place", quotient, amount)
        compare("last_digit", str(digit), amount)
    return counts


def check(call, trap, rows):
    comparisons = compare_scalars(call)
    observed = catalog(call, rows)
    require(list(observed.values()) == [row["expected"] for row in rows],
            "display fixture mismatch")
    # Independent oracle: insert the point directly into the base-ten string.
    checks = 0
    for amount in (0, 1, 10, 105, 2**53 + 1, MAX):
        for places in range(256):
            digits = str(amount).zfill(places + 1)
            expected = (digits[:-places] + "." + digits[-places:]) if places else digits
            actual = units(call, dict(supply=amount, decimals=places))
            require(actual == expected, (amount, places, actual, expected))
            checks += 1

    first = rows[0]
    for key in LABEL:
        changed = dict(first, launch={**first["launch"], key: "changed"})
        require(catalog(call, [changed])[first["token"]["mint"]]["launch"] == "different",
                "ignored launch " + key)
    invalid = [
        ([dict(first, launch=None)], ValueError, "unexpected fields"),
        ([dict(first, model=None)], ValueError, "expected flags"),
        ([dict(first, model={"complete": False, "migrated": True})],
         trap, "migration before completion"),
        ([dict(first, model={"complete": 1, "migrated": True})], ValueError, "expected flags"),
        ([first, first], ValueError, "empty or repeated mint"),
        ([dict(first, token={**first["token"], "mint": ""})], ValueError, "empty or repeated mint"),
        ([dict(first, decimals=256)], trap, "outside u8"),
        ([dict(first, decimals=None)], ValueError, "expected u64"),
        ([dict(first, decimals=False)], ValueError, "expected u64"),
        ([dict(first, supply=MAX + 1)], ValueError, "expected u64"),
        ([dict(first, supply=-1)], ValueError, "expected u64"),
        ([dict(first, launch={"symbol": "INK"})], ValueError, "unexpected fields"),
    ]
    for bad, error, message in invalid:
        try:
            catalog(call, bad)
        except error as exc:
            require(str(exc) == message, str(exc))
        else:
            raise ValueError("accepted invalid fixture: " + message)
    return dict(display=observed, scalar_checks=comparisons,
                scale_checks=checks, label_mutations=len(LABEL),
                rejected=len(invalid))


def digest(data):
    return hashlib.sha256(data).hexdigest()


def replay():
    source = (HERE / "metadata.crust").read_bytes()
    fixtures = (HERE / "fixtures.json").read_bytes()
    rows = json.loads(fixtures)
    module = parse_source(source.decode("utf-8"))
    protections = check_module(module)
    typed = ir.dumps(ir.lower_module(module, protections))
    generated = generate_python(module, protections)
    # Only the compiler output for the adjacent reviewed function module runs.
    ns = {"__name__": "lib05", "__builtins__": {
        "__build_class__": __build_class__, "Exception": Exception}}
    exec(compile(generated, "<lib05>", "exec"), ns)
    reference = check(lambda fn, *args: interp.call(module, fn, *args), interp.CrustTrap, rows)
    compiled = check(lambda fn, *args: ns[fn](*args), ns["CrustTrap"], rows)
    require(reference == compiled, "backend mismatch")
    require(set(reference["scalar_checks"]) == {item.name for item in module.items},
            "missing function comparison")
    return {
        "schema": "lib05/2", "crust": __version__,
        "checked_functions": [item.name for item in module.items],
        "bytes": {"ir": len(typed.encode()), "python": len(generated.encode())},
        "sha256": {"compiler": compiler_sha256(), "metadata.crust": digest(source),
                   "fixtures.json": digest(fixtures), "replay.py": digest(Path(__file__).read_bytes()),
                   "ir": digest(typed.encode()), "python": digest(generated.encode())},
        "passed": ["interpreter", "generated Python"], "per_backend": reference,
        "not_run": ["wire codecs", "program execution", "network"],
    }


if __name__ == "__main__":
    print(json.dumps(replay(), sort_keys=True, indent=2))
