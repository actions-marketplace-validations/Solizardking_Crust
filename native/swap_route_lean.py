"""Generate the Lean definitions of the swap-route programs from their Crust sources."""
from pathlib import Path

from native.raydium_quote_lean import translate

EXAMPLES = Path(__file__).parent / "examples"
FEES = {100000000: "cap", 1000000000: "billion"}
PROGRAMS = {
    "dlmm_sell_x": ("sellX", {**FEES, 4294967296: "half"}),
    "dlmm_sell_y": ("sellY", {**FEES, 18446744073709551615: "max"}),
    "round_trip": ("roundTrip", {**FEES, 4294967296: "half", 999999: "most", 1000000: "million"}),
    "settle_swap": ("settle", {}),
}


def source(name):
    return (EXAMPLES / f"{name}.crust").read_text(encoding="utf-8")


def generate():
    return "\n".join(translate(source(n), named).replace("kernel", lean) for n, (lean, named) in PROGRAMS.items())


if __name__ == "__main__":
    print(generate(), end="")
