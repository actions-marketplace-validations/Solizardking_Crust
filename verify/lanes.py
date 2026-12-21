"""Crust Verify, lane front end: prove a SIMD matmul schedule equals the scalar fold.

``check(m, k, n, tiles, mode)`` executes the kernel schedule from ``ml.kernels``
symbolically, lane by lane, over hash-consed binary64 expression terms, and
compares every stored output with the scalar reference
``acc = 0; for t in 0..k: acc = acc + A[i,t] * B[t,j]`` (mode ``exact``), or
``acc = fma(A[i,t], B[t,j], acc)`` in the same order (mode ``fused``).  IEEE 754 add and
multiply are deterministic functions of their operands, so equal terms
evaluate to equal bits for every input.  The check fails with the first
differing output and a readable form of both terms, before any code runs.

Scope: the schedule, i.e. exactly the operations the C emitter prints.  It
does not verify GCC, the intrinsics' implementation or the timing harness;
those are covered by bit-exact differential tests instead.
"""
ZERO = ("0",)


class Terms:
    def __init__(self):
        self.ids, self.nodes = {}, []

    def make(self, *node):
        key = node
        if key not in self.ids:
            self.ids[key] = len(self.nodes)
            self.nodes.append(key)
        return self.ids[key]

    def show(self, i, depth=3):
        node = self.nodes[i]
        if node[0] in ("A", "B"):
            return f"{node[0]}[{node[1]},{node[2]}]"
        if node[0] == "0":
            return "0"
        if depth == 0:
            return "..."
        parts = [self.show(j, depth - 1) for j in node[1:]]
        if node[0] == "fma":
            return f"fma({', '.join(parts)})"
        return f"({parts[0]} {'+' if node[0] == 'add' else '*'} {parts[1]})"


class LaneError(AssertionError):
    pass


def check(m, k, n, tiles, mode="exact"):
    T = Terms()
    zero = T.make(*ZERO)
    A = [[T.make("A", i, t) for t in range(k)] for i in range(m)]
    B = [[T.make("B", t, j) for j in range(n)] for t in range(k)]
    expect = {}
    for i in range(m):
        for j in range(n):
            acc = zero
            for t in range(k):
                if mode == "fused":
                    acc = T.make("fma", A[i][t], B[t][j], acc)
                else:
                    acc = T.make("add", acc, T.make("mul", A[i][t], B[t][j]))
            expect[i, j] = acc
    written = {}
    for tile in tiles:
        offs = tile.offsets()
        acc = [[[zero] * w for w in tile.widths] for _ in range(tile.rows)]
        for t in range(k):
            a, b = {}, {}
            for op in tile.body:
                if op[0] == "ldb":
                    _, v, off, w = op
                    b[v] = [B[t][tile.c0 + off + lane] for lane in range(w)]
                elif op[0] == "bc":
                    a[op[1]] = A[tile.i0 + op[1]][t]
                elif op[0] == "acc":
                    _, r, v, e = op
                    w = tile.widths[v]

                    def ev(e, lane):
                        tag = e[0]
                        if tag == "acc":
                            return acc[r][v][lane]
                        if tag == "a":
                            return a[e[1]]
                        if tag == "b":
                            if len(b[e[1]]) != w:
                                raise LaneError(f"tile {tile.i0},{tile.c0}: vector width mismatch")
                            return b[e[1]][lane]
                        return T.make(tag, *(ev(x, lane) for x in e[1:]))
                    acc[r][v] = [ev(e, lane) for lane in range(w)]
                else:
                    raise LaneError(f"unknown operation {op[0]!r}")
        for r in range(tile.rows):
            for v, w in enumerate(tile.widths):
                for lane in range(w):
                    cell = (tile.i0 + r, tile.c0 + offs[v] + lane)
                    if cell in written or not (cell[0] < m and cell[1] < n):
                        raise LaneError(f"output {cell} written twice or out of bounds")
                    written[cell] = acc[r][v][lane]
    for cell, want in expect.items():
        got = written.get(cell)
        if got is None:
            raise LaneError(f"output C[{cell[0]},{cell[1]}] is never written")
        if got != want:
            raise LaneError(f"C[{cell[0]},{cell[1]}] differs from the scalar fold:\n"
                            f"  kernel: {T.show(got)}\n  scalar: {T.show(want)}")
    return dict(mode=mode, m=m, k=k, n=n, outputs=len(expect), tiles=len(tiles), terms=len(T.nodes))
