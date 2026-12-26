"""Independent Python reference model for research/crust-net/net_account.crust.

Written directly from the documented code tables, using Python unbounded
integers, and deliberately not derived from the Crust source or its compiled
Python backend. Used only for finite differential testing.
"""

U64_MAX = 2**64 - 1


def classify_status(status):
    if status in range(200, 300):
        return 1
    if status in range(300, 400):
        return 2
    if status in range(400, 600):
        return 3
    return 0


def add_fits(a, b):
    return a + b <= U64_MAX


def sat_add(a, b):
    return min(a + b, U64_MAX)


def chunk_overflows(acc, chunk):
    return acc + chunk > U64_MAX


def chunk_step(acc, chunk):
    return min(acc + chunk, U64_MAX)


def byte_check(overflowed, body, max_body, used, total):
    if overflowed:
        return 1
    if body > max_body:
        return 2
    if used + body > U64_MAX:
        return 3
    if used + body > total:
        return 4
    return 0


def declared_length_ok(has_cl, cl, max_body):
    return (not has_cl) or cl <= max_body


def length_consistent(has_cl, cl, body):
    return (not has_cl) or cl == body


def request_allowed(started, max_requests):
    return started < max_requests


def is_terminal(state):
    return state in (1, 2, 3, 4)


def is_known_state(state):
    return state in (0, 1, 2, 3, 4)


def transition(state, event):
    if state != 0:
        return state
    return {1: 1, 2: 2, 3: 3, 4: 4}.get(event, 0)


def classify_result(status, state, overflowed, body, max_body, used, total,
                    has_cl, cl, started, max_requests):
    if started >= max_requests:
        return 9
    lifecycle = {2: 5, 3: 6, 4: 4, 0: 7}
    if state in lifecycle:
        return lifecycle[state]
    if state != 1:
        return 10
    if byte_check(overflowed, body, max_body, used, total) != 0:
        return 4
    if has_cl and cl > max_body:
        return 4
    if has_cl and cl != body:
        return 8
    return classify_status(status)
