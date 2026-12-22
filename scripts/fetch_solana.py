"""Download the pinned Agave release, check its SHA-256 and unpack only the named tools.

    python3 scripts/fetch_solana.py DEST [TOOL ...]
"""
import hashlib
import sys
import tarfile
import tempfile
import urllib.request

VERSION = "4.3.2"  # Crust emits sBPF v3, which CLIs before 4.x refuse to deploy
URL = f"https://github.com/anza-xyz/agave/releases/download/v{VERSION}/solana-release-x86_64-unknown-linux-gnu.tar.bz2"
SHA256 = "5c9599d7fa397375df69d58e8d4f550ee45463dd6d1ecad9e5a1f053ce8e0933"


def main(dest, *tools):
    with tempfile.TemporaryFile() as out:
        digest = hashlib.sha256()
        with urllib.request.urlopen(URL, timeout=120) as response:
            while chunk := response.read(1 << 20):
                digest.update(chunk)
                out.write(chunk)
        if digest.hexdigest() != SHA256:
            raise SystemExit(f"Agave {VERSION}: SHA-256 is {digest.hexdigest()}, expected {SHA256}. Nothing was unpacked.")
        out.seek(0)
        with tarfile.open(fileobj=out) as archive:
            for tool in tools or ("solana", "solana-keygen"):
                member = archive.getmember(f"solana-release/bin/{tool}")
                member.name, member.mode = tool, 0o755
                archive.extract(member, dest, filter="data")
    print(f"Agave {VERSION}: SHA-256 matches, unpacked to {dest}")


if __name__ == "__main__":
    main(*sys.argv[1:])
