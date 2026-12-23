"""Build a program and prove its rules."""
from __future__ import annotations

from dataclasses import dataclass, field
import hashlib
import json
from pathlib import Path


class NotProved(Exception):
    """A rule can be broken, or the prover could not decide. ``receipt`` has every verdict."""

    def __init__(self, receipt: dict, text: str):
        super().__init__(text)
        self.receipt = receipt


@dataclass(frozen=True)
class Build:
    """A compiled program. ``receipt`` is None until ``prove`` made it."""
    name: str
    source: str = field(repr=False)
    elf: bytes = field(repr=False)
    idl: dict = field(repr=False)
    network: str = "both"
    receipt: dict | None = field(default=None, repr=False)

    @property
    def sha256(self) -> str:
        return hashlib.sha256(self.elf).hexdigest()

    def save(self, folder) -> list[Path]:
        """Write the same files as ``crust program --out-dir``: the .so, the IDL and, if proved, the receipt."""
        folder = Path(folder)
        folder.mkdir(parents=True, exist_ok=True)
        files = {f"{self.name}.so": self.elf, f"{self.name}.idl.json": _json(self.idl)}
        if self.receipt:
            files[f"{self.name}.proof.json"] = _json(self.receipt)
        for name, data in files.items():
            (folder / name).write_bytes(data)
        return [folder / name for name in files]


def _json(value) -> bytes:
    return (json.dumps(value, indent=2) + "\n").encode()


def _text(source) -> str:
    """Source text, or the contents of a Path."""
    return source.read_text(encoding="utf-8") if isinstance(source, Path) else source


def _compile(source, network):
    from compiler.program import idl
    from compiler.program_sbpf import compile_program
    made = compile_program(source, network)
    return made, Build(made.program.name, source, made.elf, idl(made.program), network)


def build(source: str | Path, network: str = "both") -> Build:
    """Compile. Raises CompileError with a line number. Proves nothing."""
    return _compile(_text(source), network)[1]


def prove(source: str | Path, network: str = "both") -> Build:
    """Compile and prove the bytes and every rule. Raises NotProved, so a returned build is a proved one."""
    from verify.program import prove_program, report
    source = _text(source)
    made, result = _compile(source, network)
    receipt = prove_program(source, made, network)
    if receipt["status"] != "proved":
        raise NotProved(receipt, report(receipt, f"{result.name}.crust"))
    return Build(result.name, source, result.elf, result.idl, network, receipt)


def check_receipt(source: str | Path, receipt: dict) -> list[str]:
    """Prove again and list every difference from the receipt. An empty list means it holds."""
    from verify.program import check_receipt as check
    return check(_text(source), receipt)
