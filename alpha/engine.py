"""Checked integer linear SGD. Features/targets are integer; weights are Q10."""
import hashlib
import json
import struct
from dataclasses import dataclass
from pathlib import Path

SCALE = 1024
FEATURES_MAX, ROWS_MAX, STEPS_MAX = 16, 4096, 10_000
MAX_FILE = 2_000_000
DOMAIN = b"Crust Alpha Q10 ordered SGD v1\0"
CHECKPOINT = struct.Struct("<4sBI")
SCHEMA = "crust/alpha-segment/v1"


def canonical(x):
    return json.dumps(x, sort_keys=True, separators=(",", ":"), allow_nan=False).encode()


def digest(data):
    return hashlib.sha256(data).hexdigest()


def read_small(path):
    with Path(path).open("rb") as f:
        data = f.read(MAX_FILE + 1)
    if len(data) > MAX_FILE:
        raise ValueError("file exceeds size limit")
    return data


def word(x):
    if type(x) is not int or not -(1 << 63) <= x < (1 << 63):
        raise ValueError("expected signed 64-bit integer")
    return x


@dataclass(frozen=True)
class Run:
    rows: tuple
    rate: int

    @classmethod
    def from_object(cls, d):
        if not isinstance(d, dict) or set(d) != {"rate_q10", "rows"}:
            raise ValueError("expected rate_q10 and rows")
        rate, rows = word(d["rate_q10"]), d["rows"]
        if not 1 <= rate <= SCALE or not isinstance(rows, list) or not 1 <= len(rows) <= ROWS_MAX:
            raise ValueError("rate/row count outside profile")
        if not isinstance(rows[0], list) or not 2 <= len(rows[0]) <= FEATURES_MAX + 1:
            raise ValueError("expected 1–16 features followed by target")
        width = len(rows[0])
        if any(not isinstance(r, list) or len(r) != width for r in rows):
            raise ValueError("nonrectangular dataset")
        return cls(tuple(tuple(map(word, r)) for r in rows), rate)

    @property
    def width(self):
        return len(self.rows[0])  # features plus intercept

    @property
    def id(self):
        return digest(DOMAIN + canonical({"rate_q10": self.rate, "rows": self.rows}))


def zero(run):
    return (0, (0,) * run.width)


def encode(run, state):
    step, weights = state
    if type(step) is not int or not 0 <= step <= STEPS_MAX or len(weights) != run.width:
        raise ValueError("invalid checkpoint shape")
    return (CHECKPOINT.pack(b"CA01", run.width, step) + bytes.fromhex(run.id)
            + struct.pack(f"<{run.width}q", *map(word, weights)))


def decode(run, raw):
    if len(raw) != CHECKPOINT.size + 32 + 8 * run.width:
        raise ValueError("bad checkpoint length")
    magic, width, step = CHECKPOINT.unpack_from(raw)
    if magic != b"CA01" or width != run.width or step > STEPS_MAX:
        raise ValueError("bad checkpoint metadata")
    if raw[CHECKPOINT.size:CHECKPOINT.size + 32] != bytes.fromhex(run.id):
        raise ValueError("checkpoint is not for this ordered dataset/configuration")
    return step, struct.unpack_from(f"<{width}q", raw, CHECKPOINT.size + 32)


def transition(run, state):
    step, weights = state
    if step >= STEPS_MAX:
        raise ValueError("step limit")
    row = run.rows[step % len(run.rows)]
    # Bias last. Accumulate left-to-right, checking every signed i64 result.
    xs = (*row[:-1], 1)
    pred = 0
    for x, w in zip(xs, weights):
        pred = word(pred + word(x * w))
    residual = word(pred - word(SCALE * row[-1]))
    # Use exact integer intermediates for the gradient numerator; floor even
    # for negative values. Compute all coordinates from the old state.
    nxt = tuple(word(w - (run.rate * residual * x // SCALE)) for w, x in zip(weights, xs))
    return step + 1, nxt


def produce(run, before, count):
    state = decode(run, before)
    if type(count) is not int or not 1 <= count <= STEPS_MAX - state[0]:
        raise ValueError("count outside step budget")
    trace = []
    for _ in range(count):
        state = transition(run, state)
        trace.append(list(state[1]))
    after = encode(run, state)
    report = dict(schema=SCHEMA, run=run.id, parent=digest(before), result=digest(after), trace=trace)
    return after, report


def verify_segment(run, before, after, report):
    # Accept only the schema we understand. Treat every field as untrusted.
    if (not isinstance(report, dict) or set(report) != {"schema", "run", "parent", "result", "trace"}
            or report["schema"] != SCHEMA or report["run"] != run.id
            or report["parent"] != digest(before) or report["result"] != digest(after)):
        raise ValueError("segment binding mismatch")
    state = decode(run, before)
    end = decode(run, after)
    trace = report["trace"]
    if not isinstance(trace, list) or not 1 <= len(trace) <= STEPS_MAX - state[0]:
        raise ValueError("invalid trace length")
    for claimed in trace:
        if not isinstance(claimed, list) or len(claimed) != run.width:
            raise ValueError("invalid trace row")
        state = transition(run, state)
        if tuple(map(word, claimed)) != state[1]:
            raise ValueError("training trace mismatch")
    if state != end:
        raise ValueError("final checkpoint mismatch")
    return state


def verify_chain(run, segments):
    parent = encode(run, zero(run))
    for after, report in segments:
        verify_segment(run, parent, after, report)
        parent = after
    return parent


def ordered_matmul(left, right, *, tile=16):
    """Reference i64 kernel. Independent columns may share a tile, not a sum."""
    if type(tile) is not int or not 1 <= tile <= 16:
        raise ValueError("tile must be 1 to 16")
    if (not left or not right or not right[0] or len(left) > 64
            or len(right) > 64 or len(right[0]) > 64
            or any(len(row) != len(right) for row in left)
            or any(len(row) != len(right[0]) for row in right)):
        raise ValueError("matrix shape outside 64 by 64 profile")
    left = [list(map(word, row)) for row in left]
    right = [list(map(word, row)) for row in right]
    answer = []
    for row in left:
        out = []
        for start in range(0, len(right[0]), tile):
            stop = min(start + tile, len(right[0]))
            acc = [0] * (stop - start)
            for i, v in enumerate(row):
                for j in range(start, stop):
                    acc[j-start] = word(acc[j-start] + word(v * right[i][j]))
            out.extend(acc)
        answer.append(out)
    return answer
