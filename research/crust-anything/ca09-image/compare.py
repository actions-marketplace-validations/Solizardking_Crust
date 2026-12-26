"""Differential checks for the 64-bit sample layout ABI."""
import hashlib
import itertools
import subprocess
from collections import Counter

from compiler import codegen_py, ir
from compiler.interp import CrustTrap, call, load_module
from lower import METHODS, parts

MAX = 2**64 - 1
WIDE = 2**32 - 1


def cases():
    # All small shapes incl. each empty axis, packed, planar, transposed,
    # padded and intentionally aliased strides. Hit both sides of fits().
    for c, w, h in itertools.product(range(4), repeat=3):
        for stride in [(1, c, c*w), (w*h, 1, w), (1, c*h, c), (1, c, c*w+2),
                       (0, 0, 0), (2, 1, 2)]:
            dims = (c, w, h)
            last = tuple(max(0, n-1) for n in dims)
            length = 1 + sum(i*s for i, s in zip(last, stride)) if all(dims) else 0
            for point in [(0, 0, 0), last, (c, 0, 0), (0, w, 0), (0, 0, h)]:
                for size in (max(0, length-1), length, length+1):
                    yield dims + stride + point + (size,) + point

    # An offset of MAX is representable. Its successor is not. Exercise
    # multiplication, intermediate sums and final +1 separately on each axis.
    for axis in range(3):
        for n, step, size in itertools.product(
                (0, 1, 2, 3, 255 if axis == 0 else WIDE),
                (0, 1, MAX//2, MAX//2+1, MAX-1, MAX), (0, MAX-1, MAX)):
            dims = [2, 2, 2]
            dims[axis] = n
            point = tuple(max(0, k-1) for k in dims)
            for other in (0, 1):
                strides = [other]*3
                strides[axis] = step
                raw = [1]*3
                raw[axis] = MAX
                yield (*dims, *strides, *point, size, *raw)


def invoke(row):
    extra = {'in_bounds': row[6:9], 'index': row[6:9], 'fits': row[9:10],
             'index_ignoring_bounds': row[10:]}
    for method in METHODS:
        for part in parts(method):
            yield method + part, row[:6] + extra.get(method, ())


def compare(source, oracle):
    module = load_module(source)
    typed = ir.lower_module(module, {})
    expected = {name + part for name in METHODS for part in parts(name)}
    if {f['name'] for f in typed['functions']} != expected:
        raise ValueError('unexpected IR functions')
    compiled = {}
    exec(compile(codegen_py.generate_python(module, {}), '<generated>', 'exec'), compiled)
    if not all(callable(compiled.get(name)) for name in expected):
        raise ValueError('missing Python backend entry')
    inputs = sorted(set(cases()))
    payload = ''.join(' '.join(map(str, row)) + '\n' for row in inputs).encode()
    output = subprocess.check_output([oracle], input=payload)
    labels = Counter()
    for row, line in zip(inputs, output.splitlines(), strict=True):
        rust = tuple(map(int, line.split()))
        for (name, args), answer in zip(invoke(row), rust, strict=True):
            interpreted = call(module, name, *args)
            emitted = compiled[name](*args)
            if interpreted != answer or emitted != answer:
                raise AssertionError((name, row, answer, interpreted, emitted))
        labels['empty' if 0 in row[:3] else 'nonempty'] += 1
        labels['min_some' if rust[14] else 'min_none'] += 1
        if rust[12] and rust[13] == MAX:
            labels['index_some_max'] += 1
        if rust[9] and not rust[12]:
            labels['in_bounds_index_overflow'] += 1
    if not labels['index_some_max'] or not labels['in_bounds_index_overflow']:
        raise AssertionError('missing checked arithmetic boundary')

    invalid = 0
    for name, args in invoke(inputs[0]):
        fields = [(0, 256), (1, WIDE+1), (2, WIDE+1)]
        if name in ('in_bounds', 'index_some', 'index_value'):
            fields += [(6, 256), (7, WIDE+1), (8, WIDE+1)]
        for index, value in fields:
            bad = list(args)
            bad[index] = value
            for fn, error in [(lambda: call(module, name, *bad), CrustTrap),
                              (lambda: compiled[name](*bad), compiled['CrustTrap'])]:
                try:
                    fn()
                except error:
                    continue
                raise AssertionError(('expected ABI rejection', name, bad))
            invalid += 1
    return dict(unique_inputs=len(inputs), calls_per_backend=len(inputs)*len(expected),
                abi_rejections_per_backend=invalid, coverage=dict(labels),
                input_sha256=hashlib.sha256(payload).hexdigest(),
                rust_output_sha256=hashlib.sha256(output).hexdigest())
