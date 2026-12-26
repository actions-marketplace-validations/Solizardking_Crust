# SPDX-License-Identifier: Apache-2.0
"""JSON glue for JUP-01. Receives a Crust scalar call and a schema-admitted dict."""
import json


class ProfileError(Exception):
    pass


def unsigned(value, maximum):
    if type(value) is not int or not 0 <= value <= maximum:
        raise ProfileError("unsigned width")
    return value


def magnitude(call, text):
    if not text or not text.isascii() or not text.isdecimal():
        raise ProfileError("ASCII digit string")
    acc = 0
    for ch in text:
        acc = call("push_digit", acc, ord(ch) - 48)
    return str(acc)


def rebuild(call, step):
    # Extract the two optional scalars. Do not copy these fields through.
    obj = step.copy()
    p_seen, b_seen = "percent" in obj, "bps" in obj
    p, b = obj.pop("percent", 0), obj.pop("bps", 0)
    p_key = call("pct_key", p_seen, p is None, 0 if p is None else unsigned(p, 2**64 - 1))
    b_key = call("bp_key", b_seen, unsigned(b, 2**64 - 1))
    state = call("pct_state", p_key)
    if state == "integer":
        obj["percent"] = call("pct_value", p_key)
    elif state == "null":
        obj["percent"] = None
    elif state != "absent":
        raise RuntimeError("unknown state")
    display = None
    if call("bp_present", b_key):
        obj["bps"] = call("bp_value", b_key)
        display = call("nearest_whole", obj["bps"])
    return obj, [state, display, call("relation", p_key, b_key)]


def encode(node):
    # Our UTF-8 fixture convention. Never sort the array elements.
    if isinstance(node, dict):
        return "{" + ",".join(encode(k) + ":" + encode(node[k]) for k in sorted(node)) + "}"
    if isinstance(node, list):
        return "[" + ",".join(encode(x) for x in node) + "]"
    return json.dumps(node, ensure_ascii=False, allow_nan=False)


def normalize(call, record):
    unsigned(record["slippageBps"], 65535)
    if "contextSlot" in record:
        unsigned(record["contextSlot"], 2**64 - 1)
    audit = {"magnitudes": [], "steps": []}

    def take(container, *keys):
        for k in keys:
            audit["magnitudes"].append(magnitude(call, container[k]))

    take(record, "inAmount", "outAmount", "otherAmountThreshold")
    if "platformFee" in record:
        fee = record["platformFee"]
        if "feeBps" in fee:
            unsigned(fee["feeBps"], 65535)
        if "amount" in fee:
            take(fee, "amount")
    target = dict(record, routePlan=[])
    for step in record["routePlan"]:
        take(step["swapInfo"], "inAmount", "outAmount")
        new_step, stats = rebuild(call, step)
        target["routePlan"].append(new_step)
        audit["steps"].append(stats)
    return encode(target).encode("utf-8"), audit
