"""Generate the Lean definitions of the Rise margin programs from their Crust sources."""
from pathlib import Path

from native.raydium_quote_lean import translate

EXAMPLES = Path(__file__).parent / "examples"
M32, TICK = {4294967295: "m32"}, {10000: "full"}
PROGRAMS = {
    "rise_margin": ("margin", {**M32, **TICK}), "rise_open": ("spare", {**M32, **TICK}),
    "rise_health": ("health", {**M32, **TICK}), "rise_bid": ("bid", {**M32, **TICK}),
    "rise_leverage": ("leverage", {}),
}


def source(name):
    return (EXAMPLES / f"{name}.crust").read_text(encoding="utf-8")


def generate():
    return "\n".join(translate(source(n), named).replace("kernel", lean) for n, (lean, named) in PROGRAMS.items())


if __name__ == "__main__":
    print(generate(), end="")
