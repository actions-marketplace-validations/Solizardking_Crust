"""Turns the raw times of sample.c into figures, flags and detection limits.

The rule:
  FLAG    a figure is flagged if it is more than 4.5 standard errors from 0;
  STANDS  it stands if new processes, on the same tables, give more than 3.5 with the same sign;
  CLEARED it is cleared if they give less than 2.5 and exclude the first size by 3
          (figures without a sign: less than 1.5);
          otherwise it is open;
  LIMIT   the detection limit is the inserted delay whose expected z is 5.8 (flagged 9 times in 10):
          6.4 standard errors with eight equal processes (see errors_needed).

A counter whose tick is longer than COARSE cycles reads a call as one of two values, and only plain means follow a small
shift in proportion.  There mean90 is the mean of all calls that are not late, late begins 2.5 ticks out at the least,
single inputs are clipped as widely, and medians give no limits.
"""
import json
import numpy as np
from numpy.lib.stride_tricks import sliding_window_view
from scipy import stats as st
from inputs import MEMBERS, DELAYS, REFERENCE

FLAG, STANDS, CLEARED, EXCLUDED, LIMIT = 4.5, 3.5, 2.5, 3.0, 5.8
HISTORIES = ("other", "same", "next")  # next: reference calls, by the class of the call before
STATES = ("quiet", "shared")
FIGURES = ("median", "mean90", "late", "early")
CROPS = (1.0, 0.99, 0.9, 0.75, 0.5, 0.25, 0.1)
LATE = 4.0  # a call is late beyond this many deviations of the lower half of the calls
LEAST_CALLS, LEAST_PROCESSES = 60, 4  # per group in a process; per figure
COARSE = 60


def read(path):
    with open(path, "rb") as f:
        h = json.loads(f.readline())
        get = lambda t, n: np.fromfile(f, t, n)
        status, digest = get("i4", h["records"]), get("u8", h["records"])
        time, probe, record = get("u4", h["calls"]), get("u2", h["calls"]), get("u2", h["calls"])
    assert len(record) == h["calls"] > 0, path + " is short"
    plain = (REFERENCE + len(DELAYS)) * MEMBERS
    assert not status[:plain].any(), "a random valid input was refused: the adapter is wrong"
    assert h["out"] < 8 or len(set(digest[:128])) == h["distinct"], "different inputs gave equal outputs: the adapter is wrong"
    return h, time, (probe - h["stamp"]) * h["cycles_per_tick"], record.astype(np.int64)


def residuals(x, k=8, rank=7):
    """x minus the median of its k neighbours on each side (removes drift; blind to classes), or the mean of ranks rank and rank + 1."""
    w = sliding_window_view(np.pad(x.astype(np.float32), k, "reflect"), 2 * k + 1)
    out = np.empty(len(x), np.float32)
    for a in range(0, len(x), 1 << 17):
        v = np.partition(np.delete(w[a:a + (1 << 17)], k, axis=1), (rank, rank + 1), axis=1)
        out[a:a + len(v)] = x[a:a + len(v)] - (v[:, rank] + v[:, rank + 1]) / 2
    return out


def by_group(first, second, g, groups, coarse=False):
    """Per group: each figure minus that of the reference calls, and the weights of the process.
    first: residuals of all calls; second: of the undisturbed ones among themselves, else NaN."""
    d, n = np.full((groups, len(FIGURES)), np.nan), np.bincount(g, minlength=groups)
    kept = ~np.isnan(second)
    x, k = second[kept], g[kept]
    order = np.lexsort((x, k))
    x, edge = x[order], np.searchsorted(k[order], np.arange(groups + 1))
    if np.diff(edge)[:REFERENCE].min() < LEAST_CALLS:
        return d, np.zeros(len(FIGURES))
    middle = lambda z: (np.median(z), (z if coarse else z[len(z) // 20:len(z) - len(z) // 20]).mean())  # z is sorted
    ref = np.sort(x[:edge[REFERENCE]])
    for i in range(groups):
        if edge[i + 1] - edge[i] >= LEAST_CALLS:
            d[i, :2] = np.subtract(middle(x[edge[i]:edge[i + 1]]), middle(ref))
    for j, mark in ((2, ~kept), (3, first < np.quantile(first[g < REFERENCE], 0.05))):
        share = np.bincount(g, mark, groups) / np.maximum(n, 1)
        d[:, j] = np.where(n >= LEAST_CALLS, 100 * (share - mark[g < REFERENCE].mean()), np.nan)
    spread = np.subtract(*np.quantile(ref, (0.75, 0.25)))
    return d, np.array([len(x) / spread ** 2, len(x) / spread ** 2, len(g) / (1 - kept.mean() + 0.01), len(g)])


def by_record(x, record, half, records, wide=0):
    """Calls and clipped mean of each record in two halves of the calls (late calls count as two deviations)."""
    key, (low, middle) = record * 2 + half, np.quantile(x, (0.16, 0.5))
    count = np.bincount(key, minlength=2 * records)
    total = np.bincount(key, np.clip(x, min(2 * low - middle, middle - wide), max(3 * middle - 2 * low, middle + wide)), 2 * records)
    return np.stack([count, total / np.maximum(count, 1)]).reshape(2, records, 2)


def scatter(count, m):
    """Do inputs differ from one another?  The correlation between the halves over the reference records
    (as a normal deviate, and the error of the covariance); and the record that lies farthest out in both
    halves, with the error of a half's mean."""
    n, have = REFERENCE * MEMBERS, count.min(axis=1) >= 8
    if have[:n].sum() < 100:
        return np.full(6, np.nan)
    t = (m - np.median(m[have], axis=0)) * np.sqrt(count)
    c, k = np.cov(m[:n][have[:n]].T), have[:n].sum()
    have[n:n + len(DELAYS) * MEMBERS] = False
    unit = 1.4826 * np.median(abs(t[have]))
    both = np.where(have, np.maximum(t.min(axis=1), -t.max(axis=1)), 0) / unit
    return (np.arctanh(c[0, 1] / np.sqrt(c[0, 0] * c[1, 1])) * np.sqrt(k - 3), np.sqrt(c[0, 0] * c[1, 1] / (k - 1)),
            both.max(), both.argmax(), unit / np.sqrt(count[have].mean()), have.sum())


def welch(x, g, groups):
    """dudect's statistic: Welch's t of each group against the reference calls, on raw
    ticks below fixed quantiles of all calls."""
    t = np.zeros((groups, len(CROPS)))
    for j, cut in enumerate(np.quantile(x, CROPS)):
        keep = x <= cut
        y, k = x[keep] - cut, g[keep]
        n, s, q = (np.bincount(k, v, groups) for v in (None, y, y * y))
        rn, rs, rq = (v[:REFERENCE].sum() - np.where(np.arange(groups) < REFERENCE, v, 0) for v in (n, s, q))
        with np.errstate(all="ignore"):
            var = lambda n, s, q: (q - s * s / n) / (n - 1) / n
            t[:, j] = (s / n - rs / rn) / np.sqrt(var(n, s, q) + var(rn, rs, rq))
    return np.nan_to_num(t)


def alone(paths):
    """Cycles of the probe on a core that runs one thread: what the quietest process saw,
    at most 622 with 180 nops and 710 with 400."""
    seen = [(np.quantile(p, 0.01), h["nops"]) for h, _, p, _ in map(read, paths)]
    return min(min(q for q, _ in seen), 550 + 0.4 * seen[0][1])


def reduce(path, groups, probe_alone):
    """The figures of one process."""
    h, time, probe, record = read(path)
    n = len(time) - 1
    before, after, time, record = probe[:-1], probe[1:], time[:n], record[:n]
    grain = max(h.get("grain", 1), np.gcd.reduce(time[:10000]))  # some counters advance by two or by 26; spread the ties
    x = (time + grain * (np.random.default_rng(h["seed"]).random(n) - 0.5)) * h["cycles_per_tick"]
    state = np.where(np.maximum(before, after) < 1.15 * probe_alone, 0,
                     np.where((np.minimum(before, after) > 1.5 * probe_alone) & (np.maximum(before, after) < 4 * probe_alone), 1, 2))
    coarse = grain * h["cycles_per_tick"] > COARSE
    wide = 2.5 * grain * h["cycles_per_tick"] * coarse
    if coarse:  # calls that ran on a faster kind of core
        state[(x < 0.8 * np.median(x)) & (state == 0)] = 2
    h["coarse"] = coarse
    group, index = record // MEMBERS, np.arange(n)
    previous, half = np.roll(group, 1), index // (8 * h["records"]) % 2  # halves: alternate deals
    out = dict(d=np.full((3, 2, groups, len(FIGURES)), np.nan), w=np.zeros((3, 2, len(FIGURES))),
               records=np.zeros((2, 2, 2, h["records"], 2), np.float32), welch=np.zeros((2, groups, len(CROPS))), share=np.zeros(2), median=np.full(2, np.nan))
    for i in (0, 1):
        out["welch"][i] = welch(time[i::2].astype(float), group[i::2], groups)
        for s in (0, 1):
            pick = np.flatnonzero((index % 2 == i) & (state == s))
            if len(pick) < LEAST_CALLS * groups:
                continue
            first = residuals(x[pick])
            second, kept = first.copy(), np.ones(len(pick), bool)
            if coarse:  # up to half of the calls may be slowed (seen on an M2): find the others from below
                below = residuals(x[pick], rank=3)
                low, middle = np.quantile(below, (0.05, 0.3))
                kept = below < middle + max(LATE * (middle - low), wide)
                second[kept], second[~kept] = residuals(x[pick][kept]), np.nan
            for _ in range(8):  # drop late calls (interrupts and the like) until few more go
                low, middle = np.quantile(second[kept], (0.16, 0.5))
                late = kept & (second >= middle + max(LATE * (middle - low), wide))
                kept &= ~late
                second[kept], second[late] = residuals(x[pick][kept]), np.nan
                if late.sum() < 0.005 * kept.sum():
                    break
            if coarse:  # all calls against the undisturbed neighbours; changes of the clock also give early outliers
                low, middle = np.quantile(second[kept], (0.16, 0.5))
                last = np.maximum.accumulate(np.where(kept, np.arange(len(pick)), -1))
                first = np.where(last < 0, first, x[pick] - (x[pick] - second)[np.maximum(last, 0)]).astype(np.float32)
                reach = max(LATE * (middle - low), wide)
                second = np.clip(second, middle - reach, middle + reach)
            out["d"][i, s], out["w"][i, s] = by_group(first, second, group[pick], groups, coarse)
            out["records"][i, s] = by_record(first, record[pick], half[pick], h["records"], wide)
            if i == 0:
                ref = group[pick] < REFERENCE
                out["d"][2, s], out["w"][2, s] = by_group(first[ref], second[ref], previous[pick][ref], groups, coarse)
    for s in (0, 1):
        out["share"][s] = (state == s).mean()
        if (state == s).any():
            out["median"][s] = np.median(x[state == s]) - h["stamp"] * h["cycles_per_tick"] - h["extra"]
    # is a class more often quiet?  (states are chosen with the probe after the call)
    out["kept"] = 100 * (np.bincount(group, state == 0, groups) / np.bincount(group, None, groups) - (state[group < REFERENCE] == 0).mean())
    return h, out


def normal(t, dof):
    """Student's t to the normal deviate with the same tail."""
    return np.where(abs(t) < 30, np.sign(t) * st.norm.isf(st.t.sf(np.minimum(abs(t), 30), dof)), t)


def errors_needed(weight, sigma, grid=np.linspace(0, 30, 301), cache=[]):
    """The shift, in errors of the weighted mean, whose expected z is LIMIT: 6.4 for eight equal
    processes, more if few carry the weight, since their contributions are cut off at 4."""
    if not cache:
        r = np.random.default_rng(0)
        noise, scale = r.normal(size=4000), np.sqrt(r.chisquare(REFERENCE - 1, 4000) / (REFERENCE - 1))
        cache.append(np.clip(normal((grid[:, None] + noise) / scale, REFERENCE - 1), -4, 4).mean(axis=1))
    a = weight * sigma
    error = np.sqrt(a @ a)
    z = np.interp(grid[:, None] * error / sigma, grid, cache[0]) @ a / error
    return np.interp(LIMIT, z, grid) if z[-1] > LIMIT else np.inf


def combine(d, w):
    """d[process, group], w[process] -> per group: weighted mean, its error, z, and the z
    of the sum of squares over the processes (for effects that change sign between them).
    If the time does not depend on the input, every group behaves like a reference group,
    so the variance of a process is taken from its reference groups alone."""
    use = (w > 0) & np.isfinite(d[:, :REFERENCE]).all(axis=1)
    if use.sum() < LEAST_PROCESSES:
        return None
    d, have = np.nan_to_num(d[use]), np.isfinite(d[use])
    count = have.sum(axis=0)
    w = np.minimum(w[use], np.sort(w[use])[-LEAST_PROCESSES])  # counted in cycles, a few processes can be far steadier than the rest
    w = w[:, None] * have / np.maximum(w @ have, 1e-300)
    var = (d[:, :REFERENCE] ** 2).sum(axis=1, keepdims=True) / (REFERENCE - 1) * (1 + 1 / REFERENCE) + 1e-12
    mean, error = (w * d).sum(axis=0), np.sqrt((w ** 2 * var).sum(axis=0)) + 1e-12
    each = normal(d / np.sqrt(var), REFERENCE - 1)  # cut off below, so that no single process can raise a flag
    z = (w * np.sqrt(var) * np.clip(each, -4, 4)).sum(axis=0) / error
    squares = np.minimum(each ** 2, 9).sum(axis=0)
    rms = np.sqrt(np.maximum(0, (w * (d ** 2 - var)).sum(axis=0)))
    z_rms = np.maximum(0, st.norm.isf(np.maximum(st.chi2.sf(squares, np.maximum(count, 1)), 1e-300)))
    freedom = (REFERENCE - 1) * error[0] ** 4 / ((w[:, 0] ** 2 * var[:, 0]) ** 2).sum()  # of the error
    return mean, error, z, rms, z_rms, count, errors_needed(w[:, 0], np.sqrt(var[:, 0])), freedom


def judge(processes, names):
    """Returns the rows (one per class, history, state and figure) and the summary of a cell."""
    heads, ps = [h for h, _ in processes], [p for _, p in processes]
    stack = lambda k: np.stack([p[k] for p in ps])
    d, w, step = stack("d"), stack("w"), np.median([h["step"] * h["unit"] for h in heads])
    delay = {k: names.index(k) for k in DELAYS}
    shifts = [k for k in DELAYS if DELAYS[k][2] == 1]
    for k in shifts:  # processes may have chosen different steps
        d[:, :2, :, delay[k], :2] *= np.array([step / (h["step"] * h["unit"]) for h in heads])[:, None, None, None]
    size = np.array([DELAYS[k][1] * step for k in shifts])
    rows, limit, null_z = [], {}, []

    def add(name, i, s, figure, e, error, z, k):
        rows.append(dict(cls=name, history=i, state=s, figure=figure, estimate=e, error=error, z=z, processes=k))

    for i, history in enumerate(HISTORIES):
        for s, state in enumerate(STATES):
            for j, figure in enumerate(FIGURES):
                c = combine(d[:, i, s, :, j], w[:, i, s, j])
                if c is None:
                    continue
                e, null, z, rms, z_rms, k, needed, freedom = c
                null_z += list(z[:REFERENCE] * np.sqrt((REFERENCE + 1) / (REFERENCE - 1)))
                for g in range(REFERENCE, len(names)):
                    if k[g] >= LEAST_PROCESSES:
                        add(names[g], history, state, figure, e[g], null[g], z[g], k[g])
                        add(names[g], history, state, figure + " rms", rms[g], 0.0, z_rms[g], k[g])
                y, rho = z[(k >= LEAST_PROCESSES) & (np.arange(len(z)) >= REFERENCE + len(DELAYS))], 1 / (REFERENCE + 1)  # all classes together; they share the reference and the error
                y = y if len(y) else np.zeros(1)
                squares = ((y - y.mean()) ** 2).sum() / (1 - rho) + len(y) * y.mean() ** 2 / (1 + (len(y) - 1) * rho)
                add("all classes", history, state, figure + " rms", null[0] * np.sqrt(max(0, squares / len(y) - 1)), 0.0,
                    max(0, st.norm.isf(max(st.f.sf(squares / len(y), len(y), freedom), 1e-300))), k[0])
                if history == "next":
                    continue
                blunt = figure == "median" and heads[0].get("coarse")
                if figure in ("median", "mean90"):  # response to one inserted cycle
                    seen = np.array([abs(z[delay[n]]) > FLAG and k[delay[n]] >= LEAST_PROCESSES for n in shifts])
                    use = abs(size) < 17 * step if 16 * step > 10 * null[0] else size != 0  # +64 may be cut off as late
                    late = np.nan_to_num(d[:, i, s, [delay[n] for n in shifts], FIGURES.index("late")]).mean(axis=0)
                    use &= late < 25  # and so may +4, where calls repeat to the cycle
                    slope = (e[[delay[n] for n in shifts]] * size)[use].sum() / ((size[use] ** 2).sum() + 1e-9)
                    found = seen.any() and 0.6 < slope < 1.5 and not blunt
                    limit[history, state, figure] = needed * null[0] / slope if found else np.inf
                slope = e[delay["delay:late"]] / (100 * DELAYS["delay:late"][2])  # response to one percent of late calls
                if figure != "early" and not blunt:
                    limit[history, state, figure + " late"] = needed * null[0] / slope if z[delay["delay:late"]] > FLAG else np.inf
            if i < 2 and not heads[0]["varies"]:
                z, error, far, which, unit, tried = np.array([scatter(*p["records"][i, s]) for p in ps]).T
                use = np.isfinite(z)
                if use.sum() >= LEAST_PROCESSES:
                    k, error = use.sum(), np.median(error[use])
                    z = z[use].sum() / np.sqrt(k)  # equal weights: few processes may hold the unusual secrets
                    add("ref:scatter", history, state, "deviation", np.sqrt(max(z, 0) * error / np.sqrt(k)), 0.0, max(z, 0), k)
                    limit[history, state, "scatter"] = np.sqrt(LIMIT * error / np.sqrt(k))
                    best, tried = np.nanargmax(far), tried[use].sum()
                    tail = min(0.5, max(2 * tried * st.norm.sf(far[best]) ** 2, 1e-300))
                    add("single input", history, state, "outlier", far[best] * unit[best], 0.0, st.norm.isf(tail), k)
                    rows[-1].update(note=names[int(which[best]) // MEMBERS], table=heads[best].get("table"))
                    limit[history, state, "single"] = (st.norm.isf(np.sqrt(st.norm.sf(FLAG) / 2 / tried)) + 1.6) * np.median(unit[use])
    c = combine(stack("kept"), np.array([h["calls"] for h in heads], float))
    for g in range(REFERENCE + len(DELAYS), len(names)) if c else ():
        add(names[g], "both", "all", "quiet share", c[0][g], c[1][g], c[2][g], c[5][g])
    t = stack("welch").sum(axis=0) / np.sqrt(len(ps))  # processes joined by Stouffer's rule
    t = np.take_along_axis(t, abs(t).argmax(axis=2)[..., None], 2)[..., 0]
    for i in (0, 1):
        for g in range(REFERENCE, len(names)):
            add(names[g], HISTORIES[i], "all", "welch", np.nan, np.nan, t[i, g], len(ps))

    tested = [r for r in rows if not r["cls"].startswith("delay:") and r["figure"] != "welch"]
    for r in rows:
        r["flag"] = ""
    for r in tested:
        r["flag"] = "flagged" if abs(r["z"]) > FLAG else ""
    h, share = heads[0], stack("share").mean(axis=0)
    worst = lambda state, *fs: max(min(limit.get((i, state, f), np.inf) for f in fs) for i in HISTORIES[:2])
    ordinary = slice(REFERENCE + len(DELAYS), None)
    cell = dict(lib=h["lib"], set=h["set"], op=h["op"], ssbd=h["ssbd"], dit=h.get("dit", 0), processes=len(ps), calls=sum(h["calls"] for h in heads),
                classes=len(names) - REFERENCE - len(DELAYS), figures=len(tested),
                cycles=np.nanmedian(stack("median")[:, 0]), quiet=share[0], shared=share[1], step=step,
                **{f"limit_{a}_{s}": worst(s, *fs) for s in STATES
                   for a, fs in (("shift", ("median", "mean90")), ("late", ("late late", "mean90 late", "median late")), ("scatter", ("scatter",)), ("single", ("single",)))},
                counter=h["counter"], late_cycles=64 * step, null_sd=np.std(null_z) if null_z else np.nan, null_max=max(map(abs, null_z), default=np.nan),
                welch_max=abs(t[:, ordinary]).max(initial=0), welch_null_max=abs(t[:, :REFERENCE]).max(),
                flags=sum(r["flag"] == "flagged" for r in rows))
    return rows, cell


def confirm(first, repeat):
    """Writes stands, cleared or open into the flagged rows of the first series."""
    key = lambda r: (r["cls"], r["history"], r["state"], r["figure"])
    again = {key(r): r for r in repeat}
    for r in first:
        if r["flag"]:
            a, sign = again.get(key(r)), np.sign(r["z"])
            r["repeat"], r["repeat_error"] = (a["estimate"], a["error"]) if a else (np.nan, np.nan)
            r["flag"] = ("open" if a is None else "stands" if sign * a["z"] > STANDS else
                         "cleared" if (a["z"] < CLEARED - 1 if a["error"] == 0 else
                                       abs(a["z"]) < CLEARED and sign * (r["estimate"] - a["estimate"]) >= EXCLUDED * a["error"]) else "open")


def verdict(rows, cell):
    flags = {r["flag"] for r in rows}
    if "stands" in flags:
        return "differs"
    if flags & {"open", "flagged"}:
        return "open"
    found = lambda s, *limits: all(np.isfinite(cell[f"limit_{a}_{s}"]) for a in ("shift", "scatter") + limits)
    return ("pass" if found("quiet", "late") else "pass, no late limit" if found("quiet") else
            "pass, shared only" if found("shared") else
            "pass, shift only" if np.isfinite(cell["limit_shift_quiet"]) else "noisy")


def means(path, probe_alone):
    """For the finer test: the mean time of each input in one process, overall and in two halves of its calls."""
    h, time, probe, record = read(path)
    n, calls = h["records"], len(time) - 1
    x = (time[:-1] + h["grain"] * (np.random.default_rng(1).random(calls) - 0.5)) * h["cycles_per_tick"]
    quiet, total, count, seen, reach = np.maximum(probe[:-1], probe[1:]) < 1.15 * probe_alone, np.zeros(2 * n), np.zeros(2 * n), np.zeros(n), 0
    record = record[:calls] + n * (np.arange(calls) * 16 // calls % 2)
    for history in (0, 1):
        pick = np.flatnonzero(quiet & (np.arange(calls) % 2 == history))
        if len(pick) > 20 * n:
            y = residuals(x[pick])
            low, middle = np.quantile(y, (0.16, 0.5))
            reach = max(60, 3 * (middle - low))
            near = abs(y - middle) < reach  # without interrupts and the like
            seen += np.bincount(record[pick] % n, None, n)
            total += np.bincount(record[pick][near], y[near] - middle, 2 * n)
            count += np.bincount(record[pick][near], None, 2 * n)
    total, count = total.reshape(2, n), count.reshape(2, n)
    if seen.min() <= 40:
        return None
    out = count.sum(0) < seen / 2  # an input that is mostly cut off counts as late by the width of the cut
    return np.where(out, reach, total.sum(0) / np.maximum(count.sum(0), 1)), np.where(out, reach, total / np.maximum(count, 1))


def finer(processes):
    """Do random inputs differ at all?  The r.m.s. difference that recurs from process to process, its limit, and z (the
    larger of mean and sum of squares over pairs of processes); and the number of processes whose two halves agree."""
    processes = [p for p in processes if p is not None]
    if len(processes) < 3:
        return dict(differ=np.nan, limit=np.nan, z=np.nan, varying="")
    y, halves = (np.array(v) for v in zip(*processes))
    y, pairs, n = y - y.mean(axis=1, keepdims=True), np.triu_indices(len(y), 1), y.shape[1]
    r = np.corrcoef(y)[pairs] * n ** 0.5
    together, error = np.cov(y)[pairs], np.outer(y.std(axis=1), y.std(axis=1))[pairs] / n ** 0.5
    common, limit = (together / error ** 2).sum() / (error ** -2).sum(), FLAG / (error ** -2).sum() ** 0.5
    z = max(r.sum() / len(r) ** 0.5, st.norm.isf(max(st.chi2.sf((r ** 2).sum(), len(r)), 1e-300)))
    varying = sum(np.corrcoef(h)[0, 1] * (n - 1) ** 0.5 > FLAG for h in halves)
    return dict(differ=max(common, 0) ** 0.5, limit=limit ** 0.5, z=z, varying=f"{varying} of {len(y)}")


def finer_flag(first, repeat):
    again = finer(repeat)["z"]
    return "" if not finer(first)["z"] > FLAG else "stands" if again > STANDS else "cleared" if again < CLEARED - 1 else "open"
