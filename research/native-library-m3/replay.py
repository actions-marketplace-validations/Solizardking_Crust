"""Ordinary fictional typed-array instruction; local VM only."""
import json
from pathlib import Path
from compiler.program import ERR_ARITHMETIC
from crust_sdk.programs import prove
from crust_sdk.vm import LocalVm
from solders import __version__ as solders_version

HERE = Path(__file__).resolve().parent

def replay():
    build = prove(HERE / "typed_label.crust")
    vm = LocalVm(build)
    label = vm.address("fictional typed label")
    cases = [(n, 255-n, i) for n in range(256) for i in (0, 1)]
    cases += [(256, 2, 0), (1, 256, 1), (1, 2, 2), (1, 2, 2**64-1)]
    ok = refused = 0
    units = []
    for first, second, index in cases:
        vm._put(label, vm.app.reserve("Label"), bytes(vm.app.space("Label")), vm.app.program_id)
        before = vm.data(label)
        got = vm.send(vm.app.instruction("initialize", {"label": label}, {"first": first, "second": second, "index": index}))
        if first <= 255 and second <= 255 and index < 2:
            assert got.ok, got
            assert vm.read("Label", label)["selected"] == (first, second)[index]
            ok += 1
            units.append(got.units)
        else:
            assert not got.ok and got.code == ERR_ARITHMETIC and vm.data(label) == before, got
            refused += 1
    proof = dict(build.receipt)
    proof.pop("seconds", None)
    return {"proof": proof, "vm": {"solders": solders_version, "success": ok, "refused": refused, "min_cu": min(units), "max_cu": max(units)}}

if __name__ == "__main__":
    print(json.dumps(replay(), indent=2, sort_keys=True))
