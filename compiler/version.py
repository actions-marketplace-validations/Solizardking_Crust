"""The one place the Crust version is written, and what identifies the toolchain in a receipt."""
from __future__ import annotations

from functools import lru_cache
import hashlib
from importlib import metadata
from pathlib import Path

__version__ = "0.1.0"
# The solver that release proofs are made with. native/requirements-install.lock pins the same one.
Z3_VERSION = "5.5.0"


@lru_cache(maxsize=1)
def compiler_sha256() -> str | None:
    """One hash over every compiler source file, by name and content. None in a packaged binary."""
    folder = Path(__file__).resolve().parent
    files = sorted(folder.rglob("*.py"))
    if not files:
        return None
    total = hashlib.sha256()
    for path in files:
        total.update(b"compiler/" + path.relative_to(folder).as_posix().encode() + b"\0"
                     + hashlib.sha256(path.read_bytes()).digest())
    return total.hexdigest()


def z3_version() -> str | None:
    try:
        return ".".join(metadata.version("z3-solver").split(".")[:3])
    except metadata.PackageNotFoundError:
        return None


def toolchain() -> dict:
    return {"crust": __version__, "compiler_sha256": compiler_sha256(), "z3": z3_version()}
