"""Run the compiler in a separate, short-lived process.

Each job gets its own Python process with no server secrets in its environment, an empty scratch
folder, limits on CPU, memory, file size and output, and a wall-clock deadline. A few jobs run at a
time; the rest are told to retry. Where the kernel allows it, the process also has no network.

The compiler reads source as data and never runs it, so this is a second wall, not the only one.
"""
from __future__ import annotations

import json
import os
from pathlib import Path
import signal
import subprocess
import sys
import tempfile
import threading

sys.path[0:0] = [] if __package__ else [str(Path(__file__).resolve().parents[1])]
from studio.evidence import commit  # noqa: E402

ROOT = Path(__file__).resolve().parents[1]
WALL_SECONDS, CPU_SECONDS, MEMORY_BYTES = 30, 20, 3 << 30
FILE_BYTES, OUTPUT_BYTES, JOBS = 8 << 20, 6 << 20, 4
LIMITS = {"wall_seconds": WALL_SECONDS, "cpu_seconds": CPU_SECONDS, "memory_bytes": MEMORY_BYTES,
          "output_bytes": OUTPUT_BYTES, "jobs_at_once": JOBS}
_SLOTS = threading.BoundedSemaphore(JOBS)


class SandboxBusy(RuntimeError):
    """Every slot is taken."""


class SandboxLimit(ValueError):
    """The job passed one of its limits. No result was produced."""


def run(operation: str, *args, wall_seconds: float = WALL_SECONDS):
    """One operation from OPERATIONS, in a fresh process. Compiler errors come back as ValueError."""
    if operation not in OPERATIONS:
        raise ValueError("Unknown sandbox operation.")
    if not _SLOTS.acquire(timeout=2):
        raise SandboxBusy("The compiler is busy. Try again in a few seconds.")
    try:
        with tempfile.TemporaryDirectory(prefix="crust-sandbox-") as scratch:
            keep = {k: os.environ[k] for k in ("PATH", "LANG", "SYSTEMROOT") if k in os.environ}
            keep.update({"CRUST_COMMIT": commit()} if commit() else {})
            env = dict(keep, HOME=scratch, TMPDIR=scratch, PYTHONDONTWRITEBYTECODE="1", PYTHONHASHSEED="0")
            with tempfile.TemporaryFile() as out:
                child = subprocess.Popen(
                    [sys.executable, "-I", str(Path(__file__).resolve())], cwd=scratch, env=env,
                    stdin=subprocess.PIPE, stdout=out, stderr=subprocess.DEVNULL, start_new_session=True)
                try:
                    child.communicate(json.dumps([operation, args]).encode(), timeout=wall_seconds)
                except subprocess.TimeoutExpired:
                    raise SandboxLimit(f"The build passed its {wall_seconds:g}-second limit and was stopped.") from None
                finally:
                    _stop(child)
                out.seek(0)
                raw = out.read(OUTPUT_BYTES + 1)
        if child.returncode or len(raw) > OUTPUT_BYTES:
            raise SandboxLimit("The build passed its CPU, memory or output limit and was stopped.")
        answer = json.loads(raw)
    finally:
        _SLOTS.release()
    if "error" in answer:
        raise ValueError(answer["error"])
    return answer["result"]


def _stop(child) -> None:
    """End the job and anything it started."""
    try:
        os.killpg(child.pid, signal.SIGKILL) if hasattr(os, "killpg") else child.kill()
    except (ProcessLookupError, PermissionError):
        pass
    child.wait()


# -- inside the child -------------------------------------------------------------------------------

def _build(source, target, replay=False):
    from studio.evidence import with_evidence
    from studio.playground import compile_any
    result = compile_any(source, target)
    return with_evidence(source, result, again=compile_any(source, target), replay=replay)


def _prove(source):
    """Compile a ``program`` file, then prove its bytes and rules. The receipt is the one the command line writes."""
    from compiler.program import idl, is_program
    from compiler.program_sbpf import compile_program
    from studio.evidence import live_proof, with_evidence
    from studio.playground import compile_any
    if not is_program(source):
        raise ValueError("Only a file that starts with 'program name;' has rules to prove. Load the starter to see one.")
    try:
        from verify.program import prove_program
    except ImportError:
        raise ValueError("The Z3 solver is not installed on this server, so nothing was proved.") from None
    made = compile_program(source)
    row = prove_program(source, made)
    result = with_evidence(source, compile_any(source, "sbpf-program"), again={"sha256": row["elf_sha256"]})
    name = made.program.name
    return dict(result, name=name, filename=f"{name}.so", idl=idl(made.program), receipt=row,
                evidence=dict(result["evidence"], proof=live_proof(row)))


def _pipeline(source):
    from studio.playground import inspect_pipeline
    return inspect_pipeline(source)


def _check(source):
    from studio.service import compile_source
    return compile_source(source)


def _tool(name, args):
    from studio import toolchain
    return {"crust_check": toolchain.check, "crust_compile": toolchain.compile_source, "crust_compute_profile": toolchain.compute_profile}[name](**args)


OPERATIONS = {"build": _build, "prove": _prove, "pipeline": _pipeline, "check": _check, "tool": _tool}


def _confine() -> str:
    """Apply the limits to this process. Returns whether the network was removed."""
    try:
        import resource
    except ImportError:                                     # Windows: only the deadline applies
        return "not isolated"
    for name, value in (("RLIMIT_CPU", CPU_SECONDS), ("RLIMIT_AS", MEMORY_BYTES), ("RLIMIT_FSIZE", FILE_BYTES),
                        ("RLIMIT_NOFILE", 128), ("RLIMIT_CORE", 0)):
        try:
            hard = resource.getrlimit(getattr(resource, name))[1]
            value = value if hard == resource.RLIM_INFINITY else min(value, hard)
            resource.setrlimit(getattr(resource, name), (value, value))
        except (AttributeError, ValueError, OSError):       # macOS refuses some of these
            pass
    try:
        os.unshare(os.CLONE_NEWUSER | os.CLONE_NEWNET)
        return "isolated"
    except (AttributeError, OSError):
        return "not isolated"


def _child() -> None:
    network = _confine()
    operation, args = json.loads(sys.stdin.buffer.read())
    from compiler.errors import CompileError
    answer_to, sys.stdout = sys.stdout, sys.stderr          # compiler messages must not mix with the answer
    try:
        result = OPERATIONS[operation](*args)
        if operation in ("build", "prove") and isinstance(result.get("evidence"), dict):
            result["evidence"]["sandbox"] = dict(LIMITS, network=network)
        answer = {"result": result}
    except CompileError as exc:
        answer = {"error": exc.format("playground.crust")}
    except (ValueError, NotImplementedError, RecursionError) as exc:
        answer = {"error": str(exc) or type(exc).__name__}
    answer_to.write(json.dumps(answer))


if __name__ == "__main__":
    _child()
