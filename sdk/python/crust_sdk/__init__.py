"""Crust SDK for Python: build a program, prove its rules, talk to it and run it locally.

    from crust_sdk import App, LocalVm, build, prove

Guide: sdk/README.md. Nothing here holds a key, signs, or contacts a network.
"""
from pathlib import Path
import sys

_ROOT = Path(__file__).resolve().parents[3]
if (_ROOT / "compiler/program.py").is_file() and str(_ROOT) not in sys.path:
    sys.path.insert(0, str(_ROOT))

from compiler.errors import CompileError  # noqa: E402
from compiler.version import __version__  # noqa: E402

from .app import SYSTEM_PROGRAM, TOKEN_PROGRAM, AccountMeta, App, Instruction, address, address_bytes  # noqa: E402
from .programs import Build, NotProved, build, check_receipt, prove  # noqa: E402
from .vm import LocalVm, Result  # noqa: E402

__all__ = ["App", "AccountMeta", "Build", "CompileError", "Instruction", "LocalVm", "NotProved", "Result",
           "SYSTEM_PROGRAM", "TOKEN_PROGRAM", "address", "address_bytes", "build", "check_receipt", "prove", "__version__"]
