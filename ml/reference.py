"""Independent ordered binary64 references for the Boros CPU workloads.

Python floats are IEEE binary64 and every sum below is a left fold in index
order with no fused multiply-add, so these are the bit patterns a correct
kernel must produce.  ``DIGESTS`` are the SHA-256 digests of the same
references (little-endian f64) recorded in Boros ``benchmark/results.json``
at 8a1a3046; ``test_ml`` checks that both agree.
"""
import hashlib
import struct

SHAPES = [(13, 17, 11), (32, 32, 32), (64, 64, 64)]
RATE, STEPS = 0.001, 20
X4 = [1.0, -2.0, 0.5, 0.25, 1.0, -1.0, -0.5, 0.75, 2.0, 1.25, -0.25, 0.75]
Y4 = [1.0, -1.0, 0.5, 0.25, -0.75, 1.5, 0.125, -0.5]
BATCHES = {
    (4, 3, 2): (X4, Y4, [0.125, -0.25, 0.375, 0.5, -0.125, 0.25], [0.0625, -0.125]),
    (32, 16, 8): ([((i % 19) - 9) / 8.0 for i in range(32 * 16)],
                  [((i % 13) - 6) / 8.0 for i in range(32 * 8)], [0.0] * 128, [0.0] * 8),
}
DIGESTS = {
    "matmul_13x17x11": "24aed9bd2dda22ce453ee0a503e1d2f1fc509a3e7e4c9003193c5f710c6cbac7",
    "matmul_32x32x32": "dde36df1c63bbfccc79b1816604c90a9bb302e9275f2ec43e029dca9927be61d",
    "matmul_64x64x64": "fdfd174790dd27b051d855e2eb4057b18c7e0b65d04c7f7e4c4d75a904f1fff6",
    "training_4x3x2": "dd792ded8089dbdd3e66ff07c92de8a9d4ccd5f9ebcb889e302f17b0285fbfac",
    "training_32x16x8": "795648583d8c7df1b8c245d347a6cf0fcea191db00a6540cfe9294de454c86af",
}


def inputs(m, k, n):
    return [((i % 19) - 9) / 8.0 for i in range(m * k)], [((i % 13) - 6) / 8.0 for i in range(k * n)]


def product(m, k, n, a, b):
    out = []
    for i in range(m):
        for j in range(n):
            acc = 0.0
            for t in range(k):
                acc = acc + a[i * k + t] * b[t * n + j]
            out.append(acc)
    return out


def training(shape):
    m, k, n = shape
    x, y, w, b = BATCHES[shape]
    xt = [x[i * k + j] for j in range(k) for i in range(m)]
    for _ in range(STEPS):
        err = [v + b[i % n] - y[i] for i, v in enumerate(product(m, k, n, x, w))]
        dw, db = product(k, m, n, xt, err), product(1, m, n, [1.0] * m, err)
        w = [v - RATE * (g + g) for v, g in zip(w, dw)]
        b = [v - RATE * (g + g) for v, g in zip(b, db)]
    return w + b


def loss(shape, params):
    m, k, n = shape
    x, y, _, _ = BATCHES[shape]
    p = product(m, k, n, x, params[: k * n])
    return sum((v + params[k * n + i % n] - y[i]) ** 2 for i, v in enumerate(p))


def digest(values):
    return hashlib.sha256(struct.pack(f"<{len(values)}d", *values)).hexdigest()


def references():
    refs = {f"matmul_{m}x{k}x{n}": product(m, k, n, *inputs(m, k, n)) for m, k, n in SHAPES}
    for shape in BATCHES:
        tag = "x".join(map(str, shape))
        refs[f"training_{tag}"] = refs[f"autodiff_{tag}"] = training(shape)
    return refs
