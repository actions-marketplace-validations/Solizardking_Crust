"""LIB-02 native receipt: type-check stdlib/solana_types.crust and compare
the Crust interpreter and the generated Python backend against the
independent Python reference in solana_spl_types.py, on ordinary inputs.

Run from a Crust checkout:
    python3 research/lib-02-solana-spl-types/verify_native.py
    ./crust check stdlib/solana_types.crust
    ./crust compile --target python stdlib/solana_types.crust

AI-assisted (Muse), disclosed in the PR; results reproduced locally.
"""
import argparse
import pathlib
import sys

HERE = pathlib.Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import solana_spl_types as ref  # noqa: E402


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--repo-root", default=str(HERE.parents[1]))
    ap.add_argument("--source", default=None)
    args = ap.parse_args()
    root = pathlib.Path(args.repo_root).resolve()
    source_path = pathlib.Path(args.source) if args.source else root / "stdlib" / "solana_types.crust"
    sys.path.insert(0, str(root))
    from compiler.codegen_py import generate_python
    from compiler.interp import CrustTrap, call, load_module

    source = source_path.read_text()
    module = load_module(source)  # parse + type-check; raises on error
    print(f"type-check: ok ({source_path.name}, {len(source)} bytes)")
    gen = {}
    exec(generate_python(module, {}), gen)  # generated Python backend
    print("generated python backend: ok")

    cases = []  # (fn, args, independent-reference expected)
    cases += [("lamports_per_sol", (), ref.LAMPORTS_PER_SOL),
              ("spl_mint_len", (), ref.MINT_LEN),
              ("spl_token_account_len", (), ref.TOKEN_ACCOUNT_LEN),
              ("pubkey_len", (), ref.PUBKEY_LEN)]
    for lamports in (0, 1, 999_999_999, 1_000_000_000, 1_500_000_000, ref.U64_MAX):
        cases.append(("sol_whole", (lamports,), lamports // ref.LAMPORTS_PER_SOL))
        cases.append(("sol_remainder_lamports", (lamports,), lamports % ref.LAMPORTS_PER_SOL))
    for sol in (0, 1, 2, 18_446_744_073):
        cases.append(("lamports_from_sol_whole", (sol,), sol * ref.LAMPORTS_PER_SOL))
    for d in (0, 6, 9, 18, 19, 255, 256):
        cases.append(("is_display_decimals", (d,), d <= 18))          # display subset
        cases.append(("is_valid_spl_decimals", (d,), d <= 18))        # legacy alias
        cases.append(("is_spl_decimals_u8_field", (d,), d <= 255))    # full u8 field

    for name, fn_args, expected in cases:
        interp = call(module, name, *fn_args)
        backend = gen[name](*fn_args)
        assert interp == expected == backend, (name, fn_args, interp, backend, expected)
        print(f"{name}{fn_args} = {expected} (interp == generated == reference)")

    # Checked-arithmetic trap must agree in interpreter and generated backend.
    for label, run in (("interp", lambda: call(module, "lamports_from_sol_whole", 18_446_744_074)),
                       ("generated", lambda: gen["lamports_from_sol_whole"](18_446_744_074))):
        try:
            run()
        except (CrustTrap, gen["CrustTrap"]):
            print(f"lamports_from_sol_whole(18446744074) traps in {label}: ok")
        else:
            raise AssertionError(f"expected trap in {label}")
    print(f"ALL {len(cases)} comparisons + 2 trap checks passed")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
