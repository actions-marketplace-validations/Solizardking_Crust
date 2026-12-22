"""Build a local payout candidate with caller-supplied public addresses."""
import argparse
import hashlib
import json
from pathlib import Path

from compiler.errors import CompileError
from compiler.sbpf_token import compile_token
from compiler.sbpf_vault import compile_vault_candidate

PIN = "3dcd429c04de41885be6747ee3b79aa0c55a5a2dd14e0aae2d3753dea1f20793"
ROOT = Path(__file__).resolve().parents[1]


def main():
    from solders.pubkey import Pubkey

    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--controller", required=True)
    parser.add_argument("--token-program", required=True)
    parser.add_argument("--counter", required=True)
    parser.add_argument("--program-id", help="the address this ELF will run at; "
                        "embeds the vault address and bump instead of searching at run time")
    parser.add_argument("--out", type=Path, required=True)
    args = parser.parse_args()
    try:
        pubkeys = {name: bytes(Pubkey.from_string(getattr(args, arg))) for name, arg in (
            ("controller", "controller"), ("token", "token_program"), ("counter", "counter")
        )}
        if args.program_id:
            pubkeys["program"] = bytes(Pubkey.from_string(args.program_id))
        artifact = compile_vault_candidate((ROOT / "native/examples/token_vault.crust").read_text(),
                                           **pubkeys)
        token = compile_token((ROOT / "stdlib/token.crust").read_text())
        if hashlib.sha256(token).hexdigest() != PIN:
            parser.error("CTC1 transfer ELF changed")
        with args.out.open("xb") as f:
            f.write(artifact)
    except (CompileError, ValueError, OSError) as exc:
        parser.error(str(exc))
    extra = {"pinned_program_id": args.program_id} if args.program_id else {}
    print(json.dumps(dict(**extra, schema="crust/ctc1-vault-candidate/v1", deployed=False,
                          candidate_only=True, executable_refinement_proved=False,
                          token_cells_initialized=False, token_elf_sha256=PIN,
                          vault_elf_sha256=hashlib.sha256(artifact).hexdigest(),
                          vault_elf_bytes=len(artifact)), sort_keys=True))


if __name__ == "__main__":
    main()
