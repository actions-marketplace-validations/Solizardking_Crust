"""CLI handlers for `crust e2b` subcommands."""
from __future__ import annotations

import json
import sys


def cmd_e2b(args) -> int:
    try:
        if args.e2b_command == "status":
            from e2b_runtime.controller import e2b_status
            print(json.dumps(e2b_status(), indent=2))
            return 0
        if args.e2b_command == "build-template":
            from e2b_runtime.build_template import build_template
            if not args.confirm_build:
                print("crust e2b: pass --confirm-build to authorize building an E2B template", file=sys.stderr)
                return 2
            info = build_template(
                alias=args.alias,
                rev=args.rev,
                include_solana_cli=args.with_solana_cli,
            )
            print(json.dumps({"template_id": info.template_id, "alias": args.alias}, indent=2))
            return 0
        if args.e2b_command == "run":
            from e2b_runtime.run_sandbox import run_job_cli
            if not args.confirm_run:
                print("crust e2b: pass --confirm-run to authorize starting an E2B sandbox", file=sys.stderr)
                return 2
            receipt = run_job_cli(args.operation, args.template, args.out, args.source, args.target)
            print(json.dumps(receipt, indent=2))
            return 0
        if args.e2b_command == "computer":
            from e2b_runtime.computer import launch_crust_computer
            w, h = (int(x) for x in args.resolution.lower().split("x", 1))
            session = launch_crust_computer(
                resolution=(w, h),
                timeout=args.timeout,
                initial_url=args.url,
            )
            print(json.dumps(session.to_dict(), indent=2))
            return 0
    except ValueError as exc:
        print(f"crust e2b: {exc}", file=sys.stderr)
        return 2
    except Exception as exc:
        print(f"crust e2b: {exc}", file=sys.stderr)
        return 3
    return 2
