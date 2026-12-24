"""Reference interpreter for the contract layer.

This is the oracle for differential traces: every generated target must
accept and reject exactly the calls this interpreter accepts and rejects,
with the same error name and the same resulting state.

Ids are plain ints here (0 is ZERO_ID); targets map them to Pubkey/bytes32.
"""
import copy

from .contract import ARITH_ERROR, U64_MAX, zero_value


class Reject(Exception):
    def __init__(self, err):
        super().__init__(err)
        self.err = err


class Machine:
    def __init__(self, ir, init_args=None):
        self.ir = ir
        self.records = {r["name"]: r for r in ir["records"]}
        self.state = {s["name"]: zero_value(ir, s["type"]) for s in ir["state"]}
        self.maps = {m["name"]: {} for m in ir["maps"]}
        self.map_types = {m["name"]: m for m in ir["maps"]}
        if ir["init"] is not None:
            self._run(ir["init"], init_args or {}, caller=None)
        elif init_args:
            raise ValueError("contract has no init")

    # -- public API
    def call(self, action, args, caller):
        """Run one action atomically. Returns None on success or the error name.

        Also returns, via self.last_keys, the key value used per map (the
        account hints an account-based target needs)."""
        spec = next((a for a in self.ir["actions"] if a["name"] == action), None)
        if spec is None:
            raise ValueError(f"unknown action {action}")
        snapshot = (copy.deepcopy(self.state), copy.deepcopy(self.maps))
        self.last_keys = {}
        try:
            self._run(spec, args, caller)
            return None
        except Reject as r:
            self.state, self.maps = snapshot
            return r.err

    def read(self, map_name, key):
        m = self.map_types[map_name]
        return copy.deepcopy(self.maps[map_name].get(key, zero_value(self.ir, m["value"])))

    def snapshot(self):
        return {"state": copy.deepcopy(self.state),
                "maps": {n: {k: v for k, v in sorted(d.items())} for n, d in self.maps.items()}}

    # -- execution
    def _run(self, spec, args, caller):
        expected = [p["name"] for p in spec["params"]]
        if sorted(args) != sorted(expected):
            raise ValueError(f"{spec['name']}: expected args {expected}, got {sorted(args)}")
        for p in spec["params"]:
            v = args[p["name"]]
            if p["type"] == "bool":
                if not isinstance(v, bool):
                    raise ValueError(f"{p['name']} must be bool")
            elif isinstance(v, bool) or not isinstance(v, int) or not 0 <= v <= U64_MAX:
                raise ValueError(f"{p['name']} must be an int in u64 range")
        env = {"params": dict(args), "locals": {}, "caller": caller}
        for stmt in spec["body"]:
            k = stmt["k"]
            if k == "require":
                if not self._eval(stmt["cond"], env):
                    raise Reject(stmt["err"])
            elif k == "let":
                env["locals"][stmt["name"]] = self._eval(stmt["expr"], env)
            else:
                value = self._eval(stmt["expr"], env)
                t = stmt["target"]
                if t["k"] == "name":
                    self.state[t["name"]] = value
                elif t["k"] == "index":
                    key = self._key(t, env)
                    self.maps[t["map"]][key] = copy.deepcopy(value)
                else:
                    base = t["base"]
                    key = self._key(base, env)
                    entry = self.maps[base["map"]].get(key)
                    if entry is None:
                        entry = zero_value(self.ir, self.map_types[base["map"]]["value"])
                    entry = dict(entry)
                    entry[t["name"]] = value
                    self.maps[base["map"]][key] = entry

    def _key(self, index_node, env):
        key = self._eval(index_node["key"], env)
        if hasattr(self, "last_keys"):
            self.last_keys[index_node["map"]] = key
        return key

    def _eval(self, e, env):
        k = e["k"]
        if k in ("int", "bool"):
            return e["v"]
        if k == "zero_id":
            return 0
        if k == "caller":
            return env["caller"]
        if k == "name":
            scope = e["scope"]
            if scope == "local":
                return env["locals"][e["name"]]
            if scope == "param":
                return env["params"][e["name"]]
            return self.state[e["name"]]
        if k == "index":
            key = self._key(e, env)
            m = self.map_types[e["map"]]
            return copy.deepcopy(self.maps[e["map"]].get(key, zero_value(self.ir, m["value"])))
        if k == "field":
            return self._eval(e["base"], env)[e["name"]]
        if k == "record":
            return {f: self._eval(v, env) for f, v in e["fields"].items()}
        if k == "not":
            return not self._eval(e["e"], env)
        if k == "and":
            return self._eval(e["l"], env) and self._eval(e["r"], env)
        if k == "or":
            return self._eval(e["l"], env) or self._eval(e["r"], env)
        if k == "cmp":
            a, b = self._eval(e["l"], env), self._eval(e["r"], env)
            return {"==": a == b, "!=": a != b, "<": a < b, "<=": a <= b,
                    ">": a > b, ">=": a >= b}[e["op"]]
        if k == "bin":
            a, b = self._eval(e["l"], env), self._eval(e["r"], env)
            op = e["op"]
            if op in ("/", "%") and b == 0:
                raise Reject(ARITH_ERROR)
            r = {"+": a + b, "-": a - b, "*": a * b, "/": a // max(b, 1),
                 "%": a % max(b, 1)}[op]
            if r < 0 or r > U64_MAX:
                raise Reject(ARITH_ERROR)
            return r
        raise ValueError(f"unknown expression {k}")
