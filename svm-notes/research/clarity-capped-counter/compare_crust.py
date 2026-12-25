"""Compare an educational capped counter with local Clarity simnet outcomes."""
import json
import struct
import sys
from pathlib import Path
from compiler.program_sbpf import compile_program
from verify.program import prove_program
from tests.test_program import RealVm
root = Path.cwd()
source = (root / "examples/programs/piggy_bank.crust").read_text()
build = compile_program(source)
proof = prove_program(source)
assert proof["status"] == "proved"
vm = RealVm(build.elf)
tags = {i.name: struct.pack("<Q", i.tag) for i in build.program.instructions}
typ = build.program.accounts["Piggy"]
account = {"key":b"c"*32, "data":bytes(typ.size), "owner":RealVm.ID,
           "signer":True,"writable":True,"lamports":10**9,"fixed":False}
code, state = vm.send([account], tags["open"] + struct.pack("<Q",100))
assert code == 0
account.update(data=state[0][0], signer=False)
rows = []
for amount in [0,1,39,60,1,0,2**64-1,0]:
    code, state = vm.send([account], tags["save"] + struct.pack("<Q",amount))
    account["data"] = state[0][0]
    rows.append({"amount":str(amount), "ok":code==0, "saved":str(struct.unpack_from("<Q",account["data"],16)[0])})
expected = json.loads(Path(sys.argv[1]).read_text())
assert rows == expected, (rows,expected)
print(json.dumps({"cases":len(rows),"matches":len(rows),"rules_proved":sum(x["status"]=="proved" for x in proof["rules"]),"elf_sha256":proof["elf_sha256"],"elf_bytes":proof["elf_bytes"],"toolchain":proof["toolchain"],"rows":rows},indent=2))
