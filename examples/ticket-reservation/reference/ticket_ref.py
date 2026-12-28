"""Independent integer reference for the fictional ticket reservation ledger.

Plain Python integers with the same refusal order as
examples/programs/ticket_reservation.crust. It imports nothing from Crust and
reads no Crust source.

Fictional seats only. No money, keys, signing or network access.
"""

U64_MAX = (1 << 64) - 1


class Refused(Exception):
    def __init__(self, code):
        super().__init__(code)
        self.code = code


class Event:
    def __init__(self, owner, capacity):
        self.owner = owner
        self.capacity = capacity
        self.held = 0
        self.confirmed = 0

    def hold(self, count):
        if count == 0:
            raise Refused("hold:zero_count")
        if count > self.capacity - self.held - self.confirmed:
            raise Refused("hold:exceeds_available")
        self.held += count

    def release_hold(self, count):
        if count == 0:
            raise Refused("release_hold:zero_count")
        if count > self.held:
            raise Refused("release_hold:exceeds_held")
        self.held -= count

    def confirm(self, count):
        if count == 0:
            raise Refused("confirm:zero_count")
        if count > self.held:
            raise Refused("confirm:exceeds_held")
        self.held -= count
        self.confirmed += count

    def cancel(self, count):
        if count == 0:
            raise Refused("cancel:zero_count")
        if count > self.confirmed:
            raise Refused("cancel:exceeds_confirmed")
        self.confirmed -= count

    def resize(self, signer, new_capacity):
        if signer != self.owner:
            raise Refused("resize:not_owner")
        if new_capacity < self.held + self.confirmed:
            raise Refused("resize:below_sold")
        self.capacity = new_capacity

    def invariants(self):
        return {
            "allocated_le_capacity": self.held + self.confirmed <= self.capacity,
            "u64_bounds": 0 <= self.held <= U64_MAX and 0 <= self.confirmed <= U64_MAX,
        }


def apply_step(ev, step):
    op = step["op"]
    try:
        if op == "hold":
            ev.hold(step["count"])
        elif op == "release_hold":
            ev.release_hold(step["count"])
        elif op == "confirm":
            ev.confirm(step["count"])
        elif op == "cancel":
            ev.cancel(step["count"])
        elif op == "resize":
            ev.resize(step["signer"], step["new_capacity"])
        else:
            raise ValueError("unknown op: %r" % (op,))
    except Refused as exc:
        return exc.code
    return None
