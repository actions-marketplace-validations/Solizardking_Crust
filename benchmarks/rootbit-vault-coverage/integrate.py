"""Replace the opcode-10 arithmetic arm of the exact Rootbit v2.5.0 full ELF.

Keep the original dispatcher and all other bytes. This is a hybrid
translation experiment, not a Crust implementation of the other 13 operations.
"""
import hashlib
import struct
from pathlib import Path
from coverage import compile_coverage

BASE = 'f30f6284959c2b461a8ddfed26ab3fc23017a3353d6d3ceda5aad2ae65c7f0fc'
word = struct.Struct('<BBhi')


def integrate(image, candidate):
    if hashlib.sha256(image).hexdigest() != BASE:
        raise ValueError('Unexpected Rootbit ELF')
    # Extract the checked-subtraction body and commit sequence produced by
    # Crust lowering. Operand indices are determined by the Crust AST.
    code = list(word.iter_unpack(candidate[120:]))
    body = code[22:-2]
    assert len(body) == 28, (len(body),len(code))
    # The full dispatcher already loads the leading operands into registers.
    # Reuse those loads instead of repeating the isolated build's first six.
    # Preserve the two later loads and keep the exact same checked operations.
    rows = []
    if [body[k][2] for k in (0, 10)] != [10408, 10440]:
        raise ValueError("Integrated opcode 10 fixes the gross slots for both halves")
    def emit(c,d=0,s=0,o=0,i=0):
        rows.append((c,d|s<<4,o,i))
    loads = {10408:9,10416:0,10424:8,10432:6,10440:7,10448:5}
    # Read the source-driven operand indices from the isolated lowerer's loads.
    for start,result in [(0,4),(10,5)]:
        offset = body[start][2]
        assert body[start][0] == 0x79
        if offset not in loads:
            raise ValueError('Integrated lane supports leading gross operands only')
        reg = loads[offset]
        for step in (1,4,7):
            source = body[start+step]
            assert source[0] == 0x79 and body[start+step+1][0] == 0xad
            rhs = loads.get(source[2],2)
            if source[2] not in loads:
                emit(0x79,2,1,source[2])
            emit(0xad,reg,rhs,1086-(28+len(rows))-1)
            emit(0x1f,reg,rhs)
        # Defer writes until both deductions have passed.
        if result==4:
            left=reg
        else:
            right=reg
    for off,value in [(96,1),(120,0),(128,0),(136,0)]:
        emit(0x7a,1,o=off,i=value)
    emit(0x7b,1,left,104)
    emit(0x7b,1,right,112)
    emit(0xb7,0)
    emit(0x95)
    # Preserve slot addresses and scrub dead trailing instructions. An
    # unreachable EXIT mirrors the original shared-exit design.
    assert len(rows)<=23
    while len(rows)<23:
        emit(0x95)
    out=bytearray(image)
    out[120+28*8:120+51*8]=b''.join(word.pack(*row) for row in rows)
    return bytes(out)

if __name__ == '__main__':
    source=Path('coverage.crust').read_text()
    Path('../hybrid.so').write_bytes(integrate(Path('../rootbit.so').read_bytes(),compile_coverage(source)))
