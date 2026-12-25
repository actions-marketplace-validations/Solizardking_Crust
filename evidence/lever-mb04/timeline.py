"""MB-04: offline model, integer seconds relative to a successful synthetic open."""
from collections import Counter
from dataclasses import dataclass
from itertools import product

EXPIRY, REFUND, RESCUE = 10, 20, 70
TRIES = 25


@dataclass(frozen=True)
class Event:
    at: int
    sample: int | None = None  # already accepted by the oracle reader
    rescue: bool = False
    commits: bool = True


def close(events):
    """Return first committed close. Order equal timestamps by input order."""
    last = 0
    for e in events:
        if e.at < last:
            raise ValueError("events must be in execution order")
        last = e.at
        if not e.commits:
            continue
        if e.rescue:
            if e.at >= RESCUE:
                return "rescue", e.at
        elif e.at >= REFUND:
            return "refund", e.at
        elif e.at >= EXPIRY and e.sample is not None and EXPIRY <= e.sample < REFUND:
            return "settle", e.at
    return "open", None


def classify(first, ready):
    # Project out pre-expiry slots: each is the identity whether missed or run.
    times = range(first, first + TRIES)
    active = [t for t in times if t >= EXPIRY]
    multiplicity = 2 ** (TRIES - len(active))
    events = [Event(t, t if t in ready else None) for t in active]
    counts = Counter()
    for bits in product((False, True), repeat=len(active)):
        # Independent set specification, with no event interpreter.
        ran = set(t for t, bit in zip(active, bits) if bit)
        eligible = ran & ready & set(range(EXPIRY, REFUND))
        late = ran & set(range(REFUND, first + TRIES))
        expected = (("settle", min(eligible)) if eligible else
                    ("refund", min(late)) if late else ("open", None))
        trace = [e for e, bit in zip(events, bits) if bit]
        result = close(trace)
        assert result == expected, (trace, result, expected)
        if not late and not eligible:
            assert close(trace + [Event(70, rescue=True)]) == ("rescue", 70)
        counts[result[0]] += multiplicity
    k = len(ready & set(range(EXPIRY, REFUND)))
    r = len(set(times) & set(range(REFUND, first + TRIES)))
    no_settle = 2 ** (TRIES - k)
    left = 2 ** (TRIES - k - r)
    assert counts == Counter(settle=2**TRIES - no_settle,
                             refund=no_settle - left, open=left)
    print(first, k, r, counts["settle"], counts["refund"], counts["open"])


def boundaries():
    for t in range(10):
        assert close([Event(t, t)]) == ("open", None)
    cases = [
        ([Event(9, 9), Event(10, 10)], ("settle", 10)),
        ([Event(10, 9), Event(19, 19)], ("settle", 19)),
        ([Event(19, 20)], ("open", None)),
        ([Event(20, 19)], ("refund", 20)),
        ([Event(12, 12, commits=False), Event(24)], ("refund", 24)),
        ([Event(19), Event(69, rescue=True)], ("open", None)),
        ([Event(70, rescue=True, commits=False)], ("open", None)),
        ([Event(70), Event(70, rescue=True)], ("refund", 70)),
        ([Event(70, rescue=True), Event(70)], ("rescue", 70)),
        ([Event(10, 10), Event(25), Event(70, rescue=True)], ("settle", 10)),
        ([Event(10), Event(10, 10)], ("settle", 10)),
        ([], ("open", None)),
    ]
    for trace, expected in cases:
        assert close(trace) == expected, trace
    for first in (0, 1):
        ticks = set(range(first, first + TRIES))
        for missed, expected in [
            ({first}, ("settle", 10)),
            (set(range(9, 14)), ("settle", 14)),
            ({max(ticks)}, ("settle", 10)),
            (set(range(10, 20)), ("refund", 20)),
            (set(range(10, max(ticks))), ("refund", max(ticks))),
            (set(range(10, max(ticks) + 1)), ("open", None)),
        ]:
            assert close(Event(t, t) for t in sorted(ticks - missed)) == expected


if __name__ == "__main__":
    if not __debug__:
        raise SystemExit("Assertions required: run without -O")
    boundaries()
    print("first eligible refund_slots settle refund still_open")
    for start in (0, 1):
        for samples in (set(range(10, 20)), {19}, set()):
            classify(start, samples)
