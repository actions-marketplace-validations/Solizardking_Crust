"""Build and smoke-test a CLI archive on this machine; never publish."""
import argparse
import hashlib
from importlib.metadata import distribution
import os
import platform
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import zipfile

ROOT = Path(__file__).resolve().parents[1]


def main():
    p = argparse.ArgumentParser()
    p.add_argument("--target", required=True)
    p.add_argument("--out", type=Path, default=ROOT / "release-out")
    p.add_argument("--with-z3", action="store_true", help="include the solver, so `crust program` can prove")
    args = p.parse_args()
    arch = {"amd64": "x64", "x86_64": "x64", "aarch64": "arm64",
            "arm64": "arm64"}.get(platform.machine().lower())
    host = {"Darwin": "macos", "Windows": "windows", "Linux": "linux"}.get(platform.system())
    if args.target != f"{host}-{arch}" or not host or not arch:
        p.error(f"target label does not match this host ({host}-{arch})")
    out = args.out.resolve()
    out.mkdir(parents=True, exist_ok=True)
    executable = "crust.exe" if os.name == "nt" else "crust"
    with tempfile.TemporaryDirectory(prefix="crust-build-") as folder:
        job = Path(folder)
        sep = ";" if os.name == "nt" else ":"
        add_data = [
            "--add-data", f"{ROOT / 'prover/corpus'}{sep}prover/corpus",
            "--add-data", f"{ROOT / 'stdlib'}{sep}stdlib",
            "--add-data", f"{ROOT / 'chains/starter'}{sep}chains/starter",
            "--add-data", f"{ROOT / 'native/examples'}{sep}native/examples",
            "--add-data", f"{ROOT / 'examples/programs'}{sep}examples/programs",
            "--add-data", f"{ROOT / 'unlock.crust'}{sep}.",
        ]
        if args.with_z3:            # a much larger file that can also run `crust program`
            add_data += ["--collect-all", "z3"]
        subprocess.run([sys.executable, "-m", "PyInstaller", "--clean", "--onefile",
                        "--name", "crust", "--paths", str(ROOT),
                        "--distpath", str(job / "dist"), "--workpath", str(job / "work"),
                        "--specpath", str(job), *add_data,
                        str(ROOT / "crust")], cwd=ROOT, check=True)
        stage = job / "package"
        stage.mkdir()
        shutil.copy2(ROOT / "release/LICENSE-PREVIEW.md", stage / "LICENSE.md")
        notices = stage / "third-party"
        notices.mkdir()
        stdlib = Path(os.__file__).resolve().parent
        python_license = next((p for p in (
            stdlib / "LICENSE.txt", Path(sys.base_prefix) / "LICENSE.txt",
            stdlib / "LICENSE", Path(sys.base_prefix) / "LICENSE") if p.is_file()), None)
        if python_license is None:
            raise RuntimeError("Python distribution license is missing")
        shutil.copy2(python_license, notices / "Python-LICENSE.txt")
        pi = distribution("pyinstaller")
        copying = next((pi.locate_file(f) for f in pi.files or ()
                        if f.name.lower() == "copying.txt"), None)
        if copying is None or not copying.is_file():
            raise RuntimeError("PyInstaller licensing and bootloader exception are missing")
        shutil.copy2(copying, notices / "PyInstaller-COPYING.txt")
        shutil.copy2(ROOT / "release/THIRD-PARTY.md", notices / "README.md")
        shutil.copy2(job / "dist" / executable, stage)
        src = ROOT / "chains/examples/solana_transfer.crust"
        cli = str(stage / executable)
        subprocess.run([cli, "check", str(src)], cwd=job, check=True)
        subprocess.run([cli, "compile", str(src), "--chain", "solana",
                        "--out-dir", str(job / "compiled"), "--with-compact"], cwd=job, check=True)
        subprocess.run([cli, "compact", str(src), "--json"], cwd=job, check=True, stdout=subprocess.DEVNULL)
        subprocess.run([cli, "templates", "--json"], cwd=job, check=True, stdout=subprocess.DEVNULL)
        gen_hello = job / "gen_hello.crust"
        subprocess.run([cli, "new", "solana-hello", "--out", str(gen_hello)], cwd=job, check=True)
        subprocess.run([cli, "compile", str(gen_hello), "--target", "sbpf-hello",
                        "--out", str(job / "gen_hello.so")], cwd=job, check=True)
        subprocess.run([cli, "solana", "inspect", str(job / "gen_hello.so")], cwd=job, check=True, stdout=subprocess.DEVNULL)
        for name in ("hello", "counter"):
            fixture = ROOT / f"native/examples/{name}.crust"
            if fixture.is_file():
                subprocess.run([cli, "compile", str(fixture), "--target", f"sbpf-{name}",
                                "--out", str(job / f"{name}.so")], cwd=job, check=True)
        if args.with_z3:
            starter = job / "starter.crust"
            subprocess.run([cli, "new", "solana-program", "--out", str(starter)], cwd=job, check=True)
            subprocess.run([cli, "program", str(starter), "--out-dir", str(job / "proved")], cwd=job, check=True)
            limit = "    require amount <= budget.limit - budget.spent;\n"
            source = starter.read_text(encoding="utf-8")
            if source.count(limit) != 1:
                raise RuntimeError("the starter changed; update this check")
            starter.write_text(source.replace(limit, ""), encoding="utf-8")
            broken = subprocess.run([cli, "program", str(starter), "--out-dir", str(job / "broken")],
                                    cwd=job, capture_output=True)
            if broken.returncode == 0 or b"NOT PROVED" not in broken.stdout:
                raise RuntimeError("binary proved a program with a missing check")
        malformed = job / "invalid.crust"
        malformed.write_text("spec bad { chain nonsense; }", encoding="utf-8")
        bad = subprocess.run([cli, "check", str(malformed)], cwd=job, capture_output=True)
        if bad.returncode != 2 or b"unknown chain" not in bad.stderr:
            raise RuntimeError("binary did not reject malformed source")
        archive = out / ("crust-" + args.target + ("-z3" if args.with_z3 else "") + (".zip" if os.name == "nt" else ".tar.gz"))
        if os.name == "nt":
            with zipfile.ZipFile(archive, "w", zipfile.ZIP_DEFLATED) as dest:
                for path in sorted(stage.rglob("*")):
                    if path.is_file():
                        dest.write(path, path.relative_to(stage).as_posix())
        else:
            shutil.make_archive(str(archive)[:-7], "gztar", stage)
    with archive.open("rb") as src_file:
        digest = hashlib.file_digest(src_file, "sha256").hexdigest()
    archive.with_name(archive.name + ".sha256").write_text(
        f"{digest}  {archive.name}\n", encoding="ascii")
    print(archive)


if __name__ == "__main__":
    main()
