# Crust on E2B · Compiler Sandbox, Runtime & Crust Computer

This package provides:

1. **Private E2B Compiler & Prover Template** (`build_template.py` + `runtime.py`)
   - Pinned `Solizardking/Crust` checkout + `crust` CLI
   - Python 3 venv with `solders==0.29.0`, `cryptography`, `jsonalias`, `typing_extensions`
   - Pinned Lean `v4.36.0` (SHA-256 verified)
   - Optional Agave Solana CLI (`--with-solana-cli`) for isolated Solana EdgeNet/Devnet/Mainnet deploys
2. **One-Shot Isolated Sandbox Runner** (`run_sandbox.py`)
   - Runs `compile`, `transfer`, `lifecycle`, `lean-model`, or `compile-source` inside an isolated E2B VM (`secure=True`, `allow_internet_access=False` for verification jobs) and checks every artifact's SHA-256 digest.
3. **E2B Crust Computer** (`computer.py` + `controller.py`)
   - Launches an Ubuntu XFCE desktop sandbox via `e2b-desktop` with authenticated VNC browser streaming (`stream.get_url(...)`), terminal command execution, file push into `/home/user/crust-workspace`, browser URL launcher, and screenshot capture.

## Quickstart

```bash
python3 -m pip install -r e2b_runtime/requirements.txt
export E2B_API_KEY=...
python3 -m e2b_runtime.build_template --alias crust-studio --with-solana-cli --confirm-build
python3 -m e2b_runtime.run_sandbox transfer --template crust-studio --out /tmp/crust-transfer --confirm-run
```

## A Crust Computer with `crust` already on it

`build_computer.py` adds a real `crust` binary, with the Z3 solver inside, to E2B's desktop. The build stops
if that binary cannot prove the starter program.

The easy way is **Actions → Crust Computer template → Run workflow**, which needs the `E2B_API_KEY` secret.
By hand, on Ubuntu 22.04 so the binary matches the desktop's system libraries:

```bash
python3 -m pip install pyinstaller==6.13.0 z3-solver==5.5.0 e2b==2.67.1
python3 scripts/build_release.py --target linux-x64 --with-z3
python3 -m e2b_runtime.build_computer --binary release-out/crust-linux-x64-z3.tar.gz --confirm-build
```

Then set `CRUST_COMPUTER_TEMPLATE=crust-computer` on the site. Without it, a computer starts from the plain
desktop and installs Crust in the background, which takes a minute or two.
