"""Implementations under test, and how each one is reached.

* ``cryptography`` (Python): the provider pinned in ``requirements-pq.txt``
  that Crust's ML-DSA-44 code uses (``pq_shield.py``, ``pq_registry.py``,
  ``crustcli/pq.py``, ``shield_edgenet.py``). It is only run when the
  installed version equals the pin.
* ``rust`` harness: ``conformance/pq/rust`` links the exact crate versions
  bunker-mode / clawd-wallet pin (RustCrypto ``ml-dsa`` 0.1.2, ``slh-dsa``
  0.2.0, Pornin ``fn-dsa`` / ``fn-dsa-vrfy`` 0.4.0) and is built with cargo
  when cargo is available.

Neither class decides pass or fail; they only return what the library said.
"""
from __future__ import annotations

import os
import re
import shutil
import subprocess
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
RUST_DIR = Path(__file__).resolve().parent / "rust"
REQUIREMENTS_PQ = ROOT / "requirements-pq.txt"

BUNKER_MODE_PINS = {
    "repo": "https://github.com/Solizardking/bunker-mode",
    "commit": "323067a54389c5009a6b0805c9bc0228d0184648",
    "crates": {"ml-dsa": "0.1.2", "slh-dsa": "0.2.0", "fn-dsa": "0.4.0", "fn-dsa-vrfy": "0.4.0"},
}


class Unavailable(Exception):
    """The implementation cannot be run here; the message says why."""


# ------------------------------------------------------------------ cryptography

def pinned_cryptography_version(path: Path = REQUIREMENTS_PQ) -> str | None:
    if not path.exists():
        return None
    for line in path.read_text().splitlines():
        m = re.match(r"\s*cryptography\s*==\s*([^\s#;]+)", line)
        if m:
            return m.group(1)
    return None


class CryptographyMLDSA:
    name = "cryptography"
    language = "python"
    used_by = ["pq_shield.py", "pq_registry.py", "crustcli/pq.py", "shield_edgenet.py"]

    def __init__(self, allow_unpinned: bool = False):
        self.pin = pinned_cryptography_version()
        try:
            import cryptography
            from cryptography.hazmat.primitives.asymmetric import mldsa
        except ImportError as exc:
            raise Unavailable(
                f"cryptography with ML-DSA is not importable ({exc}); "
                f"install requirements-pq.txt (cryptography=={self.pin})") from exc
        self.version = cryptography.__version__
        if self.pin and self.version != self.pin and not allow_unpinned:
            raise Unavailable(
                f"installed cryptography {self.version} is not the pinned {self.pin} "
                "from requirements-pq.txt")
        self.mldsa = mldsa
        from cryptography.exceptions import InvalidSignature, UnsupportedAlgorithm
        self.InvalidSignature = InvalidSignature
        try:
            mldsa.MLDSA44PrivateKey.generate()
        except UnsupportedAlgorithm as exc:
            raise Unavailable(f"cryptography {self.version} backend lacks ML-DSA: {exc}") from exc
        try:
            from cryptography.hazmat.backends.openssl import backend
            self.backend = backend.openssl_version_text()
        except Exception:  # pragma: no cover - informational only
            self.backend = "unknown"

    def describe(self) -> dict:
        return {"name": self.name, "language": self.language, "version": self.version,
                "pinned": self.pin, "pin_source": "requirements-pq.txt",
                "backend": self.backend, "used_by": self.used_by}

    def _classes(self, ps):
        digits = ps.split("-")[-1]
        return (getattr(self.mldsa, f"MLDSA{digits}PrivateKey"),
                getattr(self.mldsa, f"MLDSA{digits}PublicKey"))

    def keygen_pk(self, ps, seed: bytes) -> bytes:
        priv, _ = self._classes(ps)
        return priv.from_seed_bytes(seed).public_key().public_bytes_raw()

    def verify(self, ps, iface, pk, msg, ctx, sig) -> bool:
        _, pub = self._classes(ps)
        try:
            key = pub.from_public_bytes(pk)
        except ValueError:
            return False
        try:
            if iface == "external":
                key.verify(sig, msg, ctx if ctx else None)
            elif iface == "mu":
                key.verify_mu(sig, msg)
            elif iface == "internal":
                key.verify_mu(sig, internal_mu(pk, msg))
            else:
                raise ValueError(iface)
            return True
        except self.InvalidSignature:
            return False
        except ValueError:
            # wrong-length signature etc.: the library refused it
            return False


def internal_mu(pk: bytes, msg: bytes) -> bytes:
    """FIPS 204 Algorithm 7/8 step: mu = H(H(pk, 64) || M', 64), M' = M.

    Used only to reach ML-DSA.Verify_internal through an API that takes mu;
    the signature check itself is still the library's.
    """
    import hashlib
    tr = hashlib.shake_256(pk).digest(64)
    return hashlib.shake_256(tr + msg).digest(64)


# ------------------------------------------------------------------ rust harness

def find_cargo() -> str | None:
    found = shutil.which("cargo")
    if found:
        return found
    home = Path(os.environ.get("CARGO_HOME", Path.home() / ".cargo")) / "bin" / "cargo"
    return str(home) if home.exists() else None


def locked_versions(lock: Path = RUST_DIR / "Cargo.lock") -> dict:
    """Crate versions as resolved in the committed Cargo.lock."""
    out, name = {}, None
    if not lock.exists():
        return out
    for line in lock.read_text().splitlines():
        if line.startswith("name = "):
            name = line.split('"')[1]
        elif line.startswith("version = ") and name:
            out.setdefault(name, line.split('"')[1])
            name = None
    return out


class RustHarness:
    name = "rust"
    language = "rust"

    def __init__(self, binary: str | None = None, build: bool = True):
        self.lock = locked_versions()
        wanted = BUNKER_MODE_PINS["crates"]
        drift = {k: (self.lock.get(k), v) for k, v in wanted.items() if self.lock.get(k) != v}
        if drift:
            raise Unavailable(f"Cargo.lock does not match bunker-mode pins: {drift}")
        binary = binary or os.environ.get("CRUST_PQ_RUST_HARNESS")
        self.rustc = None
        if binary:
            self.binary = Path(binary)
            if not self.binary.exists():
                raise Unavailable(f"harness binary not found: {binary}")
            self.build_mode = "prebuilt binary from CRUST_PQ_RUST_HARNESS / --rust-bin"
        else:
            cargo = find_cargo()
            if not cargo:
                raise Unavailable("cargo not found on PATH or in ~/.cargo/bin")
            if not build:
                raise Unavailable("rust build disabled (--no-rust)")
            self.binary = self._build(cargo)
            self.build_mode = "cargo build --release --locked"
            try:
                rustc = Path(cargo).with_name("rustc")
                self.rustc = subprocess.run([str(rustc) if rustc.exists() else "rustc", "-V"],
                                            capture_output=True, text=True).stdout.strip()
            except OSError:
                pass
        reply = self.call([("v", "VERSION")])["v"]
        if reply[0] != "OK":
            raise Unavailable(f"harness did not answer VERSION: {reply}")
        self.reported = dict(f.split("=", 1) for f in reply[1:])

    def _build(self, cargo: str) -> Path:
        target = Path(os.environ.get("CRUST_PQ_CARGO_TARGET_DIR", RUST_DIR / "target"))
        env = dict(os.environ, CARGO_TARGET_DIR=str(target))
        proc = subprocess.run(
            [cargo, "build", "--release", "--locked", "--quiet",
             "--manifest-path", str(RUST_DIR / "Cargo.toml")],
            capture_output=True, text=True, env=env, timeout=1800)
        if proc.returncode != 0:
            tail = " ".join(proc.stderr.strip().splitlines()[-6:])[:600]
            raise Unavailable(f"cargo build failed: {tail}")
        exe = target / "release" / "crust-pq-conformance"
        if not exe.exists():
            raise Unavailable(f"cargo build produced no binary at {exe}")
        return exe

    def describe(self) -> dict:
        return {"name": self.name, "language": self.language,
                "crates": {k: self.lock.get(k) for k in BUNKER_MODE_PINS["crates"]},
                "harness_reported": self.reported,
                "pinned_by": {"repo": BUNKER_MODE_PINS["repo"],
                              "commit": BUNKER_MODE_PINS["commit"], "file": "Cargo.toml"},
                "used_by": ["bunker-mode (crates/bunker-pqc)", "clawd-wallet"],
                "harness": "conformance/pq/rust", "build": self.build_mode,
                "rustc": self.rustc}

    def call(self, requests) -> dict:
        """requests: iterable of (id, op, *fields); bytes fields are hex-encoded."""
        lines = []
        for req in requests:
            rid, op, *fields = req
            enc = [f.hex() if isinstance(f, (bytes, bytearray)) else str(f) for f in fields]
            lines.append("\t".join([str(rid), op, *enc]))
        proc = subprocess.run([str(self.binary)], input="\n".join(lines) + "\n",
                              capture_output=True, text=True, timeout=3600)
        if proc.returncode != 0:
            raise RuntimeError(f"harness exited {proc.returncode}: {proc.stderr[-400:]}")
        out = {}
        for line in proc.stdout.splitlines():
            rid, status, *rest = line.split("\t")
            out[rid] = [status, *rest]
        return out
