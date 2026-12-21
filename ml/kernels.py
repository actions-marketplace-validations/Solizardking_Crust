"""Shape-specialized binary64 matrix kernels for Crust ML.

The generator first builds a *schedule*: for every output tile, the list of
operations one k-step performs on its registers.  The same schedule is
(1) printed as C with intrinsics and (2) executed symbolically by
``verify.lanes``, which checks every output lane against its specification
before anything is compiled.  Nothing in a C body is written by hand: an
edit to the schedule changes both, and a reordering or a wrong operand fails
the lane check.

Two accumulation modes:

``exact``  acc = acc + a*b: a separate rounded multiply and add, so every lane
           is the scalar left fold ``((0 + a0*b0) + a1*b1) + ...`` in index
           order, bit for bit (the Boros correctness standard).
``fused``  acc = fma(a, b, acc): one rounding per step, in the same order.
           Not bit-identical to the scalar fold; checked against the fused
           fold symbolically and against the reference with tolerances.

Operations in a tile body (one k-step):
    ("ldb", v, off, w)     b[v] = B[t, c0+off : c0+off+w]
    ("bc", r)              a[r] = broadcast A[i0+r, t]
    ("acc", r, v, expr)    acc[r][v] = expr over ("acc",), ("a", r), ("b", v),
                           ("add", x, y), ("mul", x, y), ("fma", x, y, z)
"""
from dataclasses import dataclass, field

# Register tile (rows, vectors) and vector width per instruction set.
ISA = {
    "avx2": dict(width=4, rows=4, vecs=2, flags=["-mavx2", "-mno-avx512f"]),
    "avx512": dict(width=8, rows=4, vecs=4, flags=["-mavx512f", "-mavx2"]),
}


def madd(r, v, mode="exact"):
    if mode == "fused":
        return ("acc", r, v, ("fma", ("a", r), ("b", v), ("acc",)))
    return ("acc", r, v, ("add", ("acc",), ("mul", ("a", r), ("b", v))))


@dataclass
class Tile:
    i0: int
    c0: int
    rows: int
    widths: list                    # width of each vector in the tile
    body: list = field(default_factory=list)

    def offsets(self):
        out, off = [], 0
        for w in self.widths:
            out.append(off)
            off += w
        return out


def column_groups(n, width=4, vecs=2):
    """Split n columns into tiles: full register tiles, then narrower vectors."""
    groups, c = [], 0
    while n - c >= width * vecs:
        groups.append((c, [width] * vecs)); c += width * vecs
    if n - c >= width:
        full = (n - c) // width
        groups.append((c, [width] * full)); c += width * full
    for w in (4, 2, 1):
        if w < width and n - c >= w:
            groups.append((c, [w])); c += w
    return groups


def schedule(m, k, n, isa="avx2", mode="exact"):
    cfg = ISA[isa]
    tiles = []
    for i0 in range(0, m, cfg["rows"]):
        rows = min(cfg["rows"], m - i0)
        for c0, widths in column_groups(n, cfg["width"], cfg["vecs"]):
            t = Tile(i0, c0, rows, widths)
            offs = t.offsets()
            t.body += [("ldb", v, offs[v], w) for v, w in enumerate(widths)]
            for r in range(rows):
                t.body.append(("bc", r))
                t.body += [madd(r, v, mode) for v in range(len(widths))]
            tiles.append(t)
    return tiles


_T = {8: "__m512d", 4: "__m256d", 2: "__m128d", 1: "double"}
_ZERO = {8: "_mm512_setzero_pd()", 4: "_mm256_setzero_pd()", 2: "_mm_setzero_pd()", 1: "0.0"}
_OP = {
    "add": {8: "_mm512_add_pd({}, {})", 4: "_mm256_add_pd({}, {})", 2: "_mm_add_pd({}, {})", 1: "({} + {})"},
    "mul": {8: "_mm512_mul_pd({}, {})", 4: "_mm256_mul_pd({}, {})", 2: "_mm_mul_pd({}, {})", 1: "({} * {})"},
    "fma": {8: "_mm512_fmadd_pd({}, {}, {})", 4: "_mm256_fmadd_pd({}, {}, {})",
            2: "_mm_fmadd_pd({}, {}, {})", 1: "fma({}, {}, {})"},
}
_LOAD = {8: "_mm512_loadu_pd({})", 4: "_mm256_loadu_pd({})", 2: "_mm_loadu_pd({})", 1: "*({})"}
_STORE = {8: "_mm512_storeu_pd({}, {});", 4: "_mm256_storeu_pd({}, {});",
          2: "_mm_storeu_pd({}, {});", 1: "*({}) = {};"}
_BC = {8: "_mm512_set1_pd({})", 4: "_mm256_set1_pd({})", 2: "_mm_set1_pd({})", 1: "({})"}


def _expr(e, r, v, w):
    tag = e[0]
    if tag == "acc":
        return f"c{r}_{v}"
    if tag == "a":
        return f"a{e[1]}_{w}"
    if tag == "b":
        return f"b{e[1]}"
    return _OP[tag][w].format(*(_expr(x, r, v, w) for x in e[1:]))


def emit_tile(t, k, n):
    """C block computing one tile; A, B, C are row-major with k and n fixed."""
    offs = t.offsets()
    widths = sorted(set(t.widths))
    lines = ["{"]
    for r in range(t.rows):
        for v, w in enumerate(t.widths):
            lines.append(f"  {_T[w]} c{r}_{v} = {_ZERO[w]};")
    lines.append(f"  for (int t = 0; t < {k}; t++) {{")
    for op in t.body:
        if op[0] == "ldb":
            _, v, off, w = op
            lines.append(f"    {_T[w]} b{v} = {_LOAD[w].format(f'B + t*{n} + {t.c0 + off}')};")
        elif op[0] == "bc":
            r = op[1]
            for w in widths:
                lines.append(f"    {_T[w]} a{r}_{w} = {_BC[w].format(f'A[{t.i0 + r}*{k} + t]')};")
        else:
            _, r, v, e = op
            lines.append(f"    c{r}_{v} = {_expr(e, r, v, t.widths[v])};")
    lines.append("  }")
    for r in range(t.rows):
        for v, w in enumerate(t.widths):
            lines.append("  " + _STORE[w].format(f"C + {(t.i0 + r) * n + t.c0 + offs[v]}", f"c{r}_{v}"))
    lines.append("}")
    return "\n".join(lines)


def emit_matmul(name, m, k, n, tiles):
    body = "\n".join(emit_tile(t, k, n) for t in tiles)
    return (f"/* C[{m}x{n}] = A[{m}x{k}] @ B[{k}x{n}]; schedule checked by verify.lanes. */\n"
            f"static void {name}(const double *restrict A, const double *restrict B, double *restrict C) {{\n"
            f"{body}\n}}\n")
