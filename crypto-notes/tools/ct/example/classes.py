import inputs


def classes(set, op, name, size, r):
    return inputs.vectors(0, 2 * 3329 - 1, 64, 2, r) if name == "Poly" else None


def relations(set, op, plain, r):
    return {"equal": lambda: plain()[:1] * 2} if op == "leak_relation" else {}
