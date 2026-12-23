#!/bin/sh
# Crust installer: https://crust.trade/install.sh
#
#   curl -fsSL https://crust.trade/install.sh | sh
#   curl -fsSL https://crust.trade/install.sh | sh -s -- --lean
#
# Installs for the current user only, under ~/.crust. It never uses sudo, never
# asks for a wallet or key, and never deploys anything.
#
# Options (or environment variables):
#   --lean             also install Lean 4.36.0, needed for `crust prove`   CRUST_WITH_LEAN=1
#   --minimal          skip the Python packages for replay and byte checks  CRUST_MINIMAL=1
#   --version X.Y.Z    install this release                                 CRUST_VERSION
#   --ref REF          branch, tag or commit to install                     CRUST_REF
#   --prefix DIR       install directory (default: ~/.crust)                CRUST_HOME
#   --no-modify-path   do not add ~/.crust/bin to your shell profile        CRUST_NO_MODIFY_PATH=1
#   --uninstall        remove the install directory and the profile line
#
# With neither --version nor --ref you get the release named below, held to its exact
# commit. Until there is one, you get the main branch, and the installer says so.
set -eu

REPO="https://github.com/Solizardking/Crust"
# The current release: its tag and the full commit it names. Set both, after the tag is
# published, as RELEASE-CHECKLIST.md describes. Leave both empty until then.
RELEASE=""
RELEASE_COMMIT=""
LEAN_TOOLCHAIN="leanprover/lean4:v4.36.0"
# elan installs Lean. Its own install script always fetches the latest release, so
# this installer downloads one fixed release and checks it instead.
ELAN_VERSION="4.5.0"
# The transfer program every correct install must reproduce, byte for byte.
EXPECT_SHA="3dcd429c04de41885be6747ee3b79aa0c55a5a2dd14e0aae2d3753dea1f20793"
EXPECT_BYTES=880
MARK="# added by the Crust installer"

if [ -t 1 ] && [ -z "${NO_COLOR:-}" ]; then
  BOLD=$(printf '\033[1m'); DIM=$(printf '\033[2m'); RED=$(printf '\033[31m')
  GREEN=$(printf '\033[38;2;20;241;149m'); PURPLE=$(printf '\033[38;2;153;69;255m'); OFF=$(printf '\033[0m')
else
  BOLD=; DIM=; RED=; GREEN=; PURPLE=; OFF=
fi

say()  { printf '%s\n' "$*"; }
step() { printf '%s==>%s %s\n' "$PURPLE" "$OFF" "$*"; }
ok()   { printf '%s ok %s %s\n' "$GREEN" "$OFF" "$*"; }
warn() { printf '%swarning:%s %s\n' "$BOLD" "$OFF" "$*" >&2; }
die()  { printf '%serror:%s %s\n' "$RED" "$OFF" "$*" >&2; exit 1; }
have() { command -v "$1" >/dev/null 2>&1; }

# Downloads use HTTPS only, including after a redirect.
fetch() { curl --proto '=https' --proto-redir '=https' --tlsv1.2 -fsSL --retry 3 "$1" -o "$2"; }

usage() {
  cat <<'EOF'
Usage: install.sh [--lean] [--minimal] [--version X.Y.Z] [--ref REF] [--prefix DIR] [--no-modify-path] [--uninstall]
EOF
}

find_python() {
  for candidate in ${CRUST_PYTHON:-} python3 python3.14 python3.13 python3.12 python3.11 python3.10; do
    if have "$candidate" &&
       "$candidate" -c 'import sys; raise SystemExit(sys.version_info < (3, 10))' >/dev/null 2>&1; then
      command -v "$candidate"
      return 0
    fi
  done
  return 1
}

sha256() {
  "$PYTHON" -c 'import hashlib,sys; print(hashlib.sha256(open(sys.argv[1],"rb").read()).hexdigest())' "$1"
}

profile_file() {
  case "$(basename "${SHELL:-sh}")" in
    zsh)  say "${ZDOTDIR:-$HOME}/.zshrc" ;;
    bash) if [ "$(uname -s)" = Darwin ]; then say "$HOME/.bash_profile"; else say "$HOME/.bashrc"; fi ;;
    *)    say "$HOME/.profile" ;;
  esac
}

# Only ever delete a directory this installer made.
guard_prefix() {
  case "$PREFIX" in
    /*) ;;
    *) die "--prefix must be an absolute path." ;;
  esac
  case "$PREFIX" in
    *[!A-Za-z0-9_./@+-]*) die "--prefix may only use letters, digits and _ . / @ + -" ;;
    */../*|*/..|*/./*|*/.|*//*) die "--prefix must be a plain path without . or .. parts." ;;
  esac
  PREFIX=${PREFIX%/}
  if [ -L "$PREFIX" ]; then die "$PREFIX is a symbolic link. Pass --prefix with a real directory."; fi
  if [ -z "$PREFIX" ] || [ "$PREFIX" = "${HOME%/}" ]; then
    die "Refusing to use ${PREFIX:-/} as the install directory."
  fi
  if [ -d "$PREFIX" ] && [ ! -f "$PREFIX/.crust-install" ] && [ -n "$(ls -A "$PREFIX")" ]; then
    die "$PREFIX already exists and was not made by this installer. Pass --prefix with another directory."
  fi
}

uninstall() {
  [ -f "$PREFIX/.crust-install" ] || die "No Crust install found in $PREFIX."
  rm -rf "$PREFIX"
  profile=$(profile_file)
  if [ -f "$profile" ] && grep -qF "$MARK" "$profile"; then
    cleaned=$(mktemp)
    grep -vF "$MARK" "$profile" > "$cleaned" || true
    cat "$cleaned" > "$profile"   # keeps the file's owner, mode and any symlink
    rm -f "$cleaned"
  fi
  ok "Removed $PREFIX. Lean, if you installed it, is still in ~/.elan."
}

# Decide what to install, and what to call it.
choose_ref() {
  NOTE=
  VERSION=${VERSION#v}
  if [ -n "$REF" ] && [ -n "$VERSION" ]; then die "Pass --version or --ref, not both."; fi
  if [ -n "$VERSION" ]; then
    case "$VERSION" in *[!0-9.]*|.*|*.|*..*) die "--version takes a number such as 0.1.0." ;; esac
    LABEL="v$VERSION"
    if [ "$LABEL" = "$RELEASE" ]; then REF=$RELEASE_COMMIT; else REF="refs/tags/$LABEL"; fi
  elif [ -n "$REF" ]; then
    LABEL=$REF
  elif [ -n "$RELEASE" ]; then
    LABEL=$RELEASE
    REF=$RELEASE_COMMIT
  else
    LABEL=main
    REF=main
    NOTE="There is no numbered release yet, so this installs the development branch, main."
  fi
}

fetch_source() {
  if have git; then
    git init -q "$WORK/src"
    git -C "$WORK/src" remote add origin "$REPO"
    GIT_TERMINAL_PROMPT=0 GIT_ALLOW_PROTOCOL=https git -C "$WORK/src" fetch -q --depth 1 origin "$REF" ||
      die "Could not download '$REF' from $REPO."
    git -C "$WORK/src" -c advice.detachedHead=false checkout -q FETCH_HEAD
    COMMIT=$(git -C "$WORK/src" rev-parse HEAD)
    # A full commit ID names exact contents, so hold the download to it.
    case "$REF" in
      *[!0-9a-f]*) ;;
      *) if [ ${#REF} -eq 40 ] && [ "$COMMIT" != "$REF" ]; then die "Asked for $REF but received $COMMIT."; fi ;;
    esac
  else
    have curl || die "Install git or curl, then run this again."
    have tar || die "Install git or tar, then run this again."
    fetch "$REPO/archive/$REF.tar.gz" "$WORK/src.tgz" ||
      die "Could not download '$REF' from $REPO."
    mkdir "$WORK/src"
    tar -xzf "$WORK/src.tgz" --strip-components=1 -C "$WORK/src"
    COMMIT="$REF (archive)"
  fi
  [ -f "$WORK/src/crust" ] || die "'$REF' does not contain the Crust toolchain."
}

install_lean() {
  if [ ! -x "$HOME/.elan/bin/elan" ] && ! have elan; then
    have curl || die "Lean needs curl to install."
    have tar || die "Lean needs tar to install."
    case "$(uname -s)-$(uname -m)" in
      Linux-x86_64)
        host=x86_64-unknown-linux-gnu
        want=797beeb1244d07a6887942f85b32b5c03339c5a69adbb24ffa6ca747eb6bd5e4 ;;
      Linux-aarch64|Linux-arm64)
        host=aarch64-unknown-linux-gnu
        want=bcbd317af7c5b6a14c55cbaa601045f4bd2513ec36ae38cc0764bd894e270695 ;;
      Darwin-x86_64)
        host=x86_64-apple-darwin
        want=bc2d0b6e303237480fe03080469f758748775a3f84d84c979e6ecce0517f425e ;;
      Darwin-arm64)
        host=aarch64-apple-darwin
        want=168e74a381e01c4d6d322f04dc72ab08fec416cbfb3aaa7805f209231f61acf6 ;;
      *) die "No checked Lean installer for this machine. Install elan yourself, then run this again." ;;
    esac
    step "Installing elan $ELAN_VERSION, the Lean version manager"
    fetch "https://github.com/leanprover/elan/releases/download/v$ELAN_VERSION/elan-$host.tar.gz" "$WORK/elan.tgz" ||
      die "Could not download the Lean installer."
    got=$(sha256 "$WORK/elan.tgz")
    [ "$got" = "$want" ] || die "The Lean installer does not match its expected hash ($got). It was not run."
    tar -xzf "$WORK/elan.tgz" -C "$WORK" elan-init
    "$WORK/elan-init" -y --no-modify-path --default-toolchain none >/dev/null ||
      die "The Lean installer failed."
  fi
  ELAN="$HOME/.elan/bin/elan"
  [ -x "$ELAN" ] || ELAN=$(command -v elan)
  step "Installing Lean 4.36.0 (a large download)"
  "$ELAN" toolchain install "$LEAN_TOOLCHAIN" >/dev/null 2>&1 ||
    "$ELAN" run "$LEAN_TOOLCHAIN" lean --version >/dev/null 2>&1 ||
    die "Could not install Lean 4.36.0."
  LEAN_BIN=$("$ELAN" which --toolchain "$LEAN_TOOLCHAIN" lean 2>/dev/null ||
             ELAN_TOOLCHAIN="$LEAN_TOOLCHAIN" "$ELAN" which lean)
  ok "Lean 4.36.0"
}

main() {
  PREFIX="${CRUST_HOME:-$HOME/.crust}"
  REF="${CRUST_REF:-}"
  VERSION="${CRUST_VERSION:-}"
  WITH_LEAN="${CRUST_WITH_LEAN:-0}"
  MINIMAL="${CRUST_MINIMAL:-0}"
  NO_PATH="${CRUST_NO_MODIFY_PATH:-0}"
  REMOVE=0
  LEAN_BIN=
  while [ $# -gt 0 ]; do
    case "$1" in
      --lean) WITH_LEAN=1 ;;
      --minimal) MINIMAL=1 ;;
      --no-modify-path) NO_PATH=1 ;;
      --uninstall) REMOVE=1 ;;
      --ref|--prefix|--version)
        [ $# -ge 2 ] || die "$1 needs a value."
        case "$1" in --ref) REF=$2 ;; --version) VERSION=$2 ;; *) PREFIX=$2 ;; esac
        shift ;;
      -h|--help) usage; exit 0 ;;
      *) usage >&2; die "Unknown option: $1" ;;
    esac
    shift
  done
  choose_ref
  case "$REF" in
    -*|*[!A-Za-z0-9_./-]*|"") die "--ref is not a valid branch, tag or commit." ;;
  esac
  guard_prefix
  if [ "$REMOVE" = 1 ]; then uninstall; return; fi

  say ""
  say "${BOLD}Crust${OFF} developer preview"
  say "${DIM}Open source under Apache 2.0. Unaudited, so not for real funds yet:"
  say "$REPO/blob/main/LICENSING.md${OFF}"
  say ""

  case "$(uname -s)" in
    Linux|Darwin) ;;
    *) die "This installer supports Linux and macOS. On Windows, run it inside WSL." ;;
  esac
  PYTHON=$(find_python) || die "Crust needs Python 3.10 or newer. Install it, then run this again."

  if [ "$(id -u)" = 0 ]; then warn "Running as root. Crust does not need it; a normal user account is safer."; fi

  umask 022
  WORK=$(mktemp -d)
  trap 'rm -rf "$WORK"' EXIT
  trap 'exit 130' INT TERM

  if [ -n "$NOTE" ]; then say "$NOTE"; say ""; fi
  step "Downloading Crust ($LABEL)"
  fetch_source
  ok "Source at $COMMIT"

  # Build and check in the temporary copy first, so a failed run changes nothing.
  step "Checking the compiler"
  "$PYTHON" "$WORK/src/crust" check "$WORK/src/chains/demos/usdc_checkout.crust" >/dev/null ||
    die "The Crust checker did not run."
  "$PYTHON" "$WORK/src/crust" compile "$WORK/src/stdlib/token.crust" --target sbpf-token \
    --out "$WORK/token.so" >/dev/null || die "The Crust compiler did not run."
  got=$(sha256 "$WORK/token.so")
  [ "$got" = "$EXPECT_SHA" ] ||
    die "The compiler built a different transfer program than expected ($got). Nothing was installed."
  ok "Built the $EXPECT_BYTES-byte transfer program, and its hash matches"

  if [ "$WITH_LEAN" = 1 ]; then install_lean; fi

  mkdir -p "$PREFIX/bin"
  say "$COMMIT" > "$PREFIX/.crust-install"
  rm -rf "$PREFIX/src.old"
  if [ -d "$PREFIX/src" ]; then mv "$PREFIX/src" "$PREFIX/src.old"; fi
  mv "$WORK/src" "$PREFIX/src"
  rm -rf "$PREFIX/src.old"

  RUNTIME=$PYTHON
  if [ "$MINIMAL" != 1 ]; then
    step "Installing the replay and byte-check packages"
    if { [ -x "$PREFIX/venv/bin/python" ] || "$PYTHON" -m venv "$PREFIX/venv" >/dev/null 2>&1; } &&
       "$PREFIX/venv/bin/python" -m pip install --quiet --disable-pip-version-check --only-binary=:all: \
         --require-hashes -r "$PREFIX/src/native/requirements-install.lock" >"$WORK/pip.log" 2>&1; then
      RUNTIME="$PREFIX/venv/bin/python"
      ok "solders and z3-solver, in a private environment"
    else
      rm -rf "$PREFIX/venv"
      warn "Those packages did not install. check, compile and prove still work."
      warn "program, bench and verify-artifact need them. On Debian or Ubuntu, install python3-venv and run this again."
    fi
  fi

  {
    say '#!/bin/sh'
    if [ -n "$LEAN_BIN" ]; then
      say "export CRUST_LEAN=\"\${CRUST_LEAN:-$LEAN_BIN}\""
    fi
    say "exec \"$RUNTIME\" \"$PREFIX/src/crust\" \"\$@\""
  } > "$PREFIX/bin/crust.new"
  chmod 755 "$PREFIX/bin/crust.new"
  mv -f "$PREFIX/bin/crust.new" "$PREFIX/bin/crust"
  "$PREFIX/bin/crust" --help >/dev/null || die "The installed crust command did not start."
  ok "Installed $("$PREFIX/bin/crust" --version)"
  if [ "$RUNTIME" != "$PYTHON" ]; then
    step "Building and proving the starter program"
    if "$PREFIX/bin/crust" program "$PREFIX/src/examples/programs/agent_budget.crust" >"$WORK/first.log" 2>&1; then
      ok "$(tail -n 1 "$WORK/first.log")"
    else
      tail -n 5 "$WORK/first.log" >&2
      warn "The starter program was not proved on this machine. Please report it: $REPO/issues"
    fi
  fi

  NEW_SHELL=0
  case ":$PATH:" in
    *":$PREFIX/bin:"*) ;;
    *)
      NEW_SHELL=1
      if [ "$NO_PATH" != 1 ]; then
        profile=$(profile_file)
        if ! { [ -f "$profile" ] && grep -qF "$PREFIX/bin" "$profile"; }; then
          printf '\nexport PATH="%s/bin:$PATH" %s\n' "$PREFIX" "$MARK" >> "$profile"
        fi
        ok "Added it to your PATH in $profile"
      fi ;;
  esac

  say ""
  say "${BOLD}Crust is ready.${OFF}"
  if [ "$NEW_SHELL" = 1 ]; then
    say "  Open a new terminal, or run:  export PATH=\"$PREFIX/bin:\$PATH\""
  fi
  if [ "$RUNTIME" != "$PYTHON" ]; then
    say "  crust new solana-program --out my_program.crust"
    say "  crust program my_program.crust --out-dir build"
    say "  crust studio my_program.crust      # the same, in a browser on this machine"
  else
    say "  crust check $PREFIX/src/examples/programs/agent_budget.crust"
  fi
  if [ "$WITH_LEAN" = 1 ]; then
    say "  crust prove $PREFIX/src/chains/demos/usdc_checkout.crust --out usdc.json"
  else
    say "  To prove specs too:  curl -fsSL https://crust.trade/install.sh | sh -s -- --lean"
  fi
  say "  Five-minute guide: $REPO/blob/main/docs/FIVE-MINUTES.md"
  case "$COMMIT" in
    *[!0-9a-f]*) ;;
    *) say "  To repeat this exact install:  curl -fsSL https://crust.trade/install.sh | sh -s -- --ref $COMMIT" ;;
  esac
  say ""
}

# Everything runs from this last line, so a partial download does nothing.
main "$@"
