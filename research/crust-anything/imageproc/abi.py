"""Packed Gray8 ABI primitives shared across generated functions."""


def prelude():
    weights = "\n".join(f"        {i} => {256**i}," for i in range(8))
    lanes = " +\n    ".join(
        f"(if length > {i} {{ ca_byte(pixels, route / {8**i} % 8) * ca_weight({i}) }} else {{ 0 }})"
        for i in range(8)
    )
    return f"""// Generated from image-rs/imageproc. See LICENSE-imageproc.
// Byte 0 is top left. Pixel order is row-major, least significant byte first.
fn ca_weight(i: u64) -> u64 {{
    match i {{
{weights}
        _ => trap("invalid lane"),
    }}
}}

fn ca_valid(pixels: u64, length: u64) -> bool {{
    if length >= 8 {{ length == 8 }} else {{ pixels < ca_weight(length) }}
}}

fn ca_byte(pixels: u64, i: u64) -> u64 {{
    pixels / ca_weight(i) % 256
}}

// Each base-8 digit of route selects a source lane for one output lane.
fn ca_shuffle(pixels: u64, route: u64, length: u64) -> u64 {{
    {lanes}
}}"""
