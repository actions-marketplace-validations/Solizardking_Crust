"""Check ordinary abstract transitions against the exact Lean definition."""
import argparse
import itertools
from pathlib import Path
import subprocess
import sys
import tempfile

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
from crustcli.ownership_model import State, next_state


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--lean", default="lean")
    args = parser.parse_args()
    source = Path(__file__).with_name("Correspondence.lean").read_text()
    ops = ("shared", "exclusive", "endShared", "endExclusive", "consume")
    expected = []
    commands = []
    # Bounded ordinary single-resource model domain; count all outcomes.
    for live, readers, writer in itertools.product((False, True), range(17), (False, True)):
        if (writer and readers) or (not live and (readers or writer)):
            continue
        s = State(live, readers, writer)
        for op in ops:
            r = next_state(s, op)
            a = str(live).lower()
            b = str(writer).lower()
            commands.append(f"#eval CrustOwnershipCorrespondence.next ⟨{a}, {readers}, {b}⟩ .{op}")
            expected.append(r)
    # Use structured line rendering from Lean rather than parsing Repr output.
    extra = '''
def showState (s : Option CrustOwnershipCorrespondence.State) : String :=
  match s with
  | none => "none"
  | some t => toString t.live ++ "," ++ toString t.readers ++ "," ++ toString t.writer
'''
    commands = [c.replace("#eval ", "#eval showState (") + ")" for c in commands]
    with tempfile.TemporaryDirectory() as tmp:
        p = Path(tmp) / "Replay.lean"
        p.write_text(source + extra + "\n".join(commands) + "\n")
        run = subprocess.run([args.lean, "-DwarningAsError=true", str(p)],
                             check=True, capture_output=True, text=True)
    lines = [line.strip('"') for line in run.stdout.splitlines() if line.startswith('"')]
    wanted = ["none" if r is None else f"{str(r.live).lower()},{r.readers},{str(r.writer).lower()}" for r in expected]
    if lines != wanted:
        raise SystemExit("Python/Lean model correspondence mismatch")
    print(f"PASS {len(wanted)} bounded single-resource Python/Lean transition comparisons")


if __name__ == "__main__":
    main()
