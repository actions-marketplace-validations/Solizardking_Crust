"""Concrete witness replay with gcc, and with UBSan for undefined behavior.

Unsigned wrap is defined in C, so a wrapping witness can exit 0 under
``-fsanitize=undefined``. The replay records that exit code; it does not
treat a silent UBSan run as a proof that the result matches the spec.
"""

import shutil
import subprocess
import tempfile
from pathlib import Path

from .limits import run


class ReplayError(Exception):
    pass


class ReplayUnavailable(ReplayError):
    """gcc is missing or did not finish, so there is no result either way."""


def find_gcc():
    return shutil.which("gcc")


def gcc_version(gcc: str) -> str | None:
    try:
        out = run([gcc, "--version"], 15)
    except (OSError, subprocess.SubprocessError):
        return None
    line = (out.stdout or "").splitlines()
    return line[0].strip() if line else None


def _c_type(type_name: str) -> str:
    if type_name == "uint128":
        return "unsigned __int128"
    if type_name.startswith("uint"):
        return f"uint{type_name[4:]}_t"
    if type_name.startswith("int"):
        return f"int{type_name[3:]}_t"
    raise ReplayError(f"no C type for {type_name}")


def _literal(type_name: str, value: int) -> str:
    if type_name == "uint128":
        return f"((unsigned __int128){value}ULL)"
    if type_name.startswith("uint"):
        return f"{value}ULL" if type_name == "uint64" else f"({_c_type(type_name)}){value}"
    return f"({_c_type(type_name)}){value}"


def _harness(source: Path, fn: dict, args: dict) -> str:
    ret = fn["return_type"]
    call_args = ", ".join(_literal(p["type"], int(args[p["name"]])) for p in fn["params"])
    if ret == "uint64":
        printer = 'printf("%llu\\n", (unsigned long long)r);'
    elif ret.startswith("uint") and ret != "uint128":
        printer = 'printf("%llu\\n", (unsigned long long)r);'
    elif ret.startswith("int"):
        printer = 'printf("%lld\\n", (long long)r);'
    elif ret == "uint128":                                   # printf has no 128-bit format
        printer = 'printf("0x%llx%016llx\\n", (unsigned long long)(r >> 64), (unsigned long long)r);'
    else:
        raise ReplayError(f"witness replay does not print return type {ret}")
    return (
        "#include <stdio.h>\n"
        "#include <stdint.h>\n"
        f'#include "{source.resolve()}"\n'
        "int main(void) {\n"
        f"  {_c_type(ret)} r = {fn['name']}({call_args});\n"
        f"  {printer}\n"
        "  return 0;\n"
        "}\n"
    )


def _compile_and_run(gcc: str, harness: str, ubsan: bool) -> dict:
    with tempfile.TemporaryDirectory(prefix="crust-c-replay-") as tmp:
        root = Path(tmp)
        src = root / "harness.c"
        exe = root / "harness"
        src.write_text(harness, encoding="utf-8")
        cmd = [gcc, "-std=c11", "-O0", "-o", str(exe), str(src)]
        if ubsan:
            cmd = [gcc, "-std=c11", "-O0", "-fsanitize=undefined",
                   "-fno-sanitize-recover=undefined", "-o", str(exe), str(src)]
        try:
            built = run(cmd, 30, cwd=tmp)
        except (OSError, subprocess.SubprocessError) as exc:
            raise ReplayUnavailable(f"cannot run gcc: {exc}") from exc
        if built.returncode != 0:
            raise ReplayError(
                "gcc failed to compile the witness harness: "
                + (built.stderr or built.stdout).strip()[:400])
        extra = {"UBSAN_OPTIONS": "halt_on_error=1:print_stacktrace=0"} if ubsan else None
        try:
            ran = run([str(exe)], 15, cwd=tmp, extra=extra)
        except (OSError, subprocess.SubprocessError) as exc:
            raise ReplayUnavailable(f"cannot run witness binary: {exc}") from exc
        return {
            "exit_code": ran.returncode,
            "stdout": ran.stdout,
            "stderr": ran.stderr,
            "command": cmd[:1] + (["-fsanitize=undefined"] if ubsan else []),
        }


def replay_witness(source: Path, fn: dict, args: dict) -> dict:
    gcc = find_gcc()
    if gcc is None:
        raise ReplayUnavailable("gcc not found; witness replay cannot run")
    harness = _harness(source, fn, args)
    plain = _compile_and_run(gcc, harness, ubsan=False)
    if plain["exit_code"] != 0:
        raise ReplayError(
            f"gcc witness exited {plain['exit_code']}: {plain['stderr'].strip()[:300]}")
    text = plain["stdout"].strip()
    try:
        value = int(text, 0)
    except ValueError as exc:
        raise ReplayError(f"gcc witness printed {text!r}, not an integer") from exc
    ubsan = _compile_and_run(gcc, harness, ubsan=True)
    return {
        "gcc": gcc,
        "gcc_version": gcc_version(gcc),
        "c_output": value,
        "c_stdout": plain["stdout"],
        "c_exit_code": plain["exit_code"],
        "ubsan_exit_code": ubsan["exit_code"],
        "ubsan_stdout": ubsan["stdout"],
        "ubsan_stderr": ubsan["stderr"],
        "ubsan_silent": ubsan["exit_code"] == 0 and ubsan["stderr"] == "",
    }
