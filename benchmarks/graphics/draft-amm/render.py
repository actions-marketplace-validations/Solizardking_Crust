#!/usr/bin/env python3
"""Render the draft-AMM Rootbit 3.5 comparison charts.

Reads native/receipts/draft-amm-802.json and writes SVG plus 2x PNG cards
into this directory. Numbers come from the receipt only.
"""
from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
from pathlib import Path

try:
    from PIL import Image, ImageDraw, ImageFont
except ImportError:  # pragma: no cover - exercised by the CLI error path
    Image = ImageDraw = ImageFont = None

ROOT = Path(__file__).resolve().parents[3]
HERE = Path(__file__).resolve().parent
RECEIPT = ROOT / "native/receipts/draft-amm-802.json"

SCALE = 2
W, H = 1600, 900

BG = (15, 15, 15)
PANEL = (25, 25, 25)
LINE = (51, 51, 51)
TEXT = (239, 239, 239)
MUTED = (156, 156, 156)
FAINT = (110, 110, 110)
CRUST = (51, 140, 237)
CRUST_OLD = (113, 113, 122)
ROOTBIT = (231, 102, 36)
GOLD = (251, 191, 36)
GREEN = (20, 241, 149)

FONT_REG = "sans"
FONT_MED = "sans-medium"
FONT_BOLD = "sans-bold"
FONT_MONO = "mono"
FONT_MONO_B = "mono-bold"

_FONT_FILES = {
    "sans": (
        "Inter-Regular.ttf", "Inter.ttc", "LiberationSans-Regular.ttf",
        "DejaVuSans.ttf", "NotoSans-Regular.ttf", "Arial.ttf", "Helvetica.ttc",
        "SFNS.ttf", "SFNSText.ttf",
    ),
    "sans-medium": (
        "Inter-Medium.ttf", "Inter-Regular.ttf", "LiberationSans-Regular.ttf",
        "DejaVuSans.ttf", "NotoSans-Regular.ttf", "Arial.ttf", "Helvetica.ttc",
    ),
    "sans-bold": (
        "Inter-Bold.ttf", "LiberationSans-Bold.ttf", "DejaVuSans-Bold.ttf",
        "NotoSans-Bold.ttf", "Arial Bold.ttf", "Arial-Bold.ttf", "Helvetica.ttc",
    ),
    "mono": (
        "JetBrainsMono-Medium.ttf", "JetBrainsMono-Regular.ttf",
        "DejaVuSansMono.ttf", "LiberationMono-Regular.ttf",
        "NotoSansMono-Regular.ttf", "Menlo.ttc", "Consolas.ttf", "SFNSMono.ttf",
    ),
    "mono-bold": (
        "JetBrainsMono-Bold.ttf", "DejaVuSansMono-Bold.ttf",
        "LiberationMono-Bold.ttf", "NotoSansMono-Bold.ttf", "Menlo.ttc",
        "Consolas.ttf",
    ),
}
_FC_FAMILIES = {
    "sans": ("Inter", "Liberation Sans", "DejaVu Sans", "Noto Sans", "Arial", "Helvetica"),
    "sans-medium": ("Inter", "Liberation Sans", "DejaVu Sans", "Noto Sans", "Arial"),
    "sans-bold": ("Inter", "Liberation Sans", "DejaVu Sans", "Noto Sans", "Arial"),
    "mono": ("JetBrains Mono", "DejaVu Sans Mono", "Liberation Mono", "Noto Sans Mono", "Menlo", "Consolas"),
    "mono-bold": ("JetBrains Mono", "DejaVu Sans Mono", "Liberation Mono", "Noto Sans Mono", "Menlo"),
}
_FONT_CACHE: dict[str, object] = {}
_FONT_NOTES: list[str] = []


def require_pillow() -> None:
    if Image is None:
        raise SystemExit(
            "Pillow is required to render the draft-AMM charts. "
            "Install it with: python3 -m pip install pillow"
        )


def _font_dirs() -> list[Path]:
    home = Path.home()
    dirs = [
        Path("/usr/share/fonts"),
        Path("/usr/local/share/fonts"),
        home / ".local/share/fonts",
        home / ".fonts",
        Path("/System/Library/Fonts"),
        Path("/System/Library/Fonts/Supplemental"),
        Path("/Library/Fonts"),
        home / "Library/Fonts",
        Path(os.environ.get("WINDIR", r"C:\Windows")) / "Fonts",
        home / "AppData/Local/Microsoft/Windows/Fonts",
    ]
    extra = os.environ.get("CRUST_CHART_FONT_DIR")
    if extra:
        dirs.insert(0, Path(extra))
    return [path for path in dirs if path.is_dir()]


def _iter_font_files() -> list[Path]:
    files: list[Path] = []
    for directory in _font_dirs():
        files.extend(path for path in directory.rglob("*") if path.suffix.lower() in {".ttf", ".otf", ".ttc"})
    return files


def _match_named_file(names: tuple[str, ...], files: list[Path]) -> Path | None:
    by_name = {}
    for path in files:
        by_name.setdefault(path.name.lower(), path)
    for name in names:
        found = by_name.get(name.lower())
        if found is not None:
            return found
    return None


def _fc_match(family: str, weight: str) -> Path | None:
    if shutil.which("fc-match") is None:
        return None
    query = f"{family}:weight={weight}"
    try:
        output = subprocess.check_output(
            ["fc-match", "-f", "%{file}\n%{family}\n", query],
            text=True,
            stderr=subprocess.DEVNULL,
        )
    except (OSError, subprocess.CalledProcessError):
        return None
    lines = [line.strip() for line in output.splitlines() if line.strip()]
    if len(lines) < 2:
        return None
    path, matched = Path(lines[0]), lines[1].lower()
    if family.lower() not in matched or not path.is_file():
        return None
    return path


def resolve_font_path(role: str) -> Path | None:
    files = _iter_font_files()
    named = _match_named_file(_FONT_FILES[role], files)
    if named is not None:
        return named
    weight = "bold" if role.endswith("bold") else "medium" if role.endswith("medium") else "regular"
    for family in _FC_FAMILIES[role]:
        matched = _fc_match(family, weight)
        if matched is not None:
            return matched
    return None


def font(role: str, size: int):
    require_pillow()
    cached = _FONT_CACHE.get(role)
    if cached is None:
        path = resolve_font_path(role)
        if path is not None:
            cached = ("file", path)
            preferred = _FONT_FILES[role][0]
            if path.name != preferred:
                _FONT_NOTES.append(f"{role}: using {path.name} instead of {preferred}")
        else:
            cached = ("default", None)
            _FONT_NOTES.append(f"{role}: no system sans/mono font found; using Pillow's default font")
        _FONT_CACHE[role] = cached
    kind, path = cached
    if kind == "file":
        return ImageFont.truetype(str(path), size * SCALE)
    try:
        return ImageFont.load_default(size=size * SCALE)
    except TypeError:
        return ImageFont.load_default()


def load_receipt() -> dict:
    return json.loads(RECEIPT.read_text(encoding="utf-8"))


def new_canvas() -> tuple[Image.Image, ImageDraw.ImageDraw]:
    image = Image.new("RGB", (W * SCALE, H * SCALE), BG)
    return image, ImageDraw.Draw(image)


def xy(x: float, y: float) -> tuple[int, int]:
    return int(round(x * SCALE)), int(round(y * SCALE))


def rect(draw: ImageDraw.ImageDraw, box, fill, outline=None, width=1, radius=12):
    x0, y0, x1, y1 = box
    draw.rounded_rectangle(
        [*xy(x0, y0), *xy(x1, y1)],
        radius=radius * SCALE,
        fill=fill,
        outline=outline,
        width=width * SCALE if outline else 0,
    )


def text(draw, pos, value, face, fill, anchor="lt"):
    draw.text(xy(*pos), value, font=face, fill=fill, anchor=anchor)


def dashed_hline(draw, x0, x1, y, fill, dash=10, gap=7, width=2):
    x = x0
    while x < x1:
        draw.line([xy(x, y), xy(min(x + dash, x1), y)], fill=fill, width=width * SCALE)
        x += dash + gap


def footer(draw, copy: str):
    draw.line([xy(72, 828), xy(1528, 828)], fill=LINE, width=SCALE)
    text(draw, (72, 848), copy, font(FONT_REG, 15), MUTED, anchor="lt")


def legend(draw, x, y):
    items = [
        (CRUST_OLD, "Crust #112"),
        (ROOTBIT, "Rootbit 3.5 candidate"),
        (CRUST, "Crust main (PR #117)"),
    ]
    cursor = x
    face = font(FONT_MED, 16)
    for color, label in items:
        draw.rounded_rectangle([*xy(cursor, y), *xy(cursor + 14, y + 14)], radius=3 * SCALE, fill=color)
        text(draw, (cursor + 22, y + 7), label, face, TEXT, anchor="lm")
        cursor += 22 + draw.textlength(label, font=face) / SCALE + 28


def render_boundary(receipt: dict) -> Image.Image:
    image, draw = new_canvas()
    text(draw, (72, 48), "CRUST NATIVE SOLANA  ·  DRAFT AMM BOUNDARY", font(FONT_MED, 15), MUTED)
    text(draw, (72, 86), "One-unit swaps at the u32 boundary", font(FONT_BOLD, 40), TEXT)
    text(
        draw,
        (72, 140),
        "X = 5,000,000,000. Amount 454,805,675. Only the starting Y reserve changes. Lower CU is better.",
        font(FONT_REG, 18),
        MUTED,
    )
    legend(draw, 72, 176)

    plot = (72, 230, 1528, 800)
    rect(draw, plot, PANEL, LINE, radius=16)

    ymax = 160
    left, right, top, bottom = 150, 1288, 280, 730
    for tick in (0, 40, 80, 120, 160):
        y = bottom - (tick / ymax) * (bottom - top)
        draw.line([xy(left, y), xy(right, y)], fill=LINE, width=SCALE)
        text(draw, (left - 16, y), str(tick), font(FONT_MONO, 14), FAINT, anchor="rm")

    def y_of(cu: float) -> float:
        return bottom - (cu / ymax) * (bottom - top)

    # 118 and 117 are 1 CU apart, so only the Rootbit line crosses the plot.
    # The challenge target is a separate gold callout in the gutter.
    y118 = y_of(118)
    dashed_hline(draw, left, right, y118, ROOTBIT, dash=12, gap=8, width=2)
    text(draw, (1304, y118 - 16), "Rootbit 118 CU", font(FONT_MED, 14), ROOTBIT, anchor="lm")
    text(draw, (1304, y118 + 18), "target ≤ 117 CU", font(FONT_MED, 14), GOLD, anchor="lm")
    draw.line([xy(1292, y118 + 18), xy(1298, y118 + 18)], fill=GOLD, width=2 * SCALE)

    groups = receipt["boundary"]
    series = [
        ("crust_112_cu", CRUST_OLD),
        ("rootbit_cu", ROOTBIT),
        ("crust_main_cu", CRUST),
    ]
    group_w = 420
    bar_w = 78
    gap = 22
    origin = 250
    for i, row in enumerate(groups):
        gx = origin + i * group_w
        cluster_w = 3 * bar_w + 2 * gap
        start = gx + (group_w - cluster_w) / 2 - 40
        for j, (key, color) in enumerate(series):
            cu = row[key]
            x0 = start + j * (bar_w + gap)
            y0 = y_of(cu)
            draw.rounded_rectangle(
                [*xy(x0, y0), *xy(x0 + bar_w, bottom)],
                radius=6 * SCALE,
                fill=color,
            )
            text(draw, (x0 + bar_w / 2, y0 + 22), str(cu), font(FONT_MONO_B, 20), TEXT, anchor="mm")
        label = "Y = 2^32 − 1" if row["y"] == 4294967295 else "Y = 2^32"
        sub = f"{row['y']:,}"
        text(draw, (start + cluster_w / 2, bottom + 28), label, font(FONT_BOLD, 20), TEXT, anchor="mt")
        text(draw, (start + cluster_w / 2, bottom + 54), sub, font(FONT_MONO, 14), MUTED, anchor="mt")

    footer(
        draw,
        "Local solders 0.29.0 LiteSVM. Rootbit 118 CU is the 0sumTX candidate reference, not a local Rootbit ELF rerun. Not a leaderboard result.",
    )
    return image


def render_pools(receipt: dict) -> Image.Image:
    image, draw = new_canvas()
    text(draw, (72, 42), "CRUST NATIVE SOLANA  ·  DRAFT AMM POOL SIZES", font(FONT_MED, 15), MUTED)
    text(draw, (72, 78), "Mean CU across all eight pool sizes", font(FONT_BOLD, 38), TEXT)
    text(
        draw,
        (72, 128),
        "100 swaps per size, 800 swaps total. Crust main mean CU is lower than Rootbit 3.5 on every size.",
        font(FONT_REG, 18),
        MUTED,
    )
    legend(draw, 72, 164)

    rect(draw, (72, 208, 1528, 808), PANEL, LINE, radius=16)

    pools = receipt["pools"]
    xmax = 240
    left, right = 200, 1048
    top = 248
    row_h = 66
    bar_h = 12
    col_112, col_root, col_main, col_wtl = 1168, 1288, 1408, 1504
    series = [
        ("crust_112_mean", CRUST_OLD),
        ("rootbit_mean", ROOTBIT),
        ("crust_main_mean", CRUST),
    ]

    text(draw, (col_112, 224), "#112", font(FONT_MED, 13), MUTED, anchor="rm")
    text(draw, (col_root, 224), "Rootbit", font(FONT_MED, 13), MUTED, anchor="rm")
    text(draw, (col_main, 224), "main", font(FONT_MED, 13), MUTED, anchor="rm")
    text(draw, (col_wtl, 224), "W/T/L", font(FONT_MED, 13), MUTED, anchor="rm")

    for tick in (0, 60, 120, 180, 240):
        x = left + (tick / xmax) * (right - left)
        draw.line([xy(x, top - 8), xy(x, top + row_h * len(pools) - 10)], fill=LINE, width=SCALE)
        text(draw, (x, top - 16), str(tick), font(FONT_MONO, 13), FAINT, anchor="mb")

    for i, row in enumerate(pools):
        y_base = top + i * row_h
        text(draw, (92, y_base + 24), row["label"], font(FONT_BOLD, 18), TEXT, anchor="lm")
        for j, (key, color) in enumerate(series):
            value = row[key]
            y0 = y_base + 6 + j * (bar_h + 4)
            x1 = left + (value / xmax) * (right - left)
            draw.rounded_rectangle(
                [*xy(left, y0), *xy(max(x1, left + 4), y0 + bar_h)],
                radius=3 * SCALE,
                fill=color,
            )
        text(draw, (col_112, y_base + 24), f"{row['crust_112_mean']:.2f}", font(FONT_MONO, 14), TEXT, anchor="rm")
        text(draw, (col_root, y_base + 24), f"{row['rootbit_mean']:.2f}", font(FONT_MONO, 14), TEXT, anchor="rm")
        text(draw, (col_main, y_base + 24), f"{row['crust_main_mean']:.2f}", font(FONT_MONO_B, 14), CRUST, anchor="rm")
        wtl = f"{row['wins']}/{row['ties']}/{row['losses']}"
        text(draw, (col_wtl, y_base + 24), wtl, font(FONT_MONO, 14), GREEN if row["losses"] == 0 else TEXT, anchor="rm")
    footer(
        draw,
        "W/T/L is per-swap vs Rootbit 3.5. Mean CU is lower on all 8 sizes; 50B, 500B and 5T still include per-swap losses. Local LiteSVM measurement.",
    )
    return image


def svg_escape(value: str) -> str:
    return (
        value.replace("&", "&amp;")
        .replace("<", "&lt;")
        .replace(">", "&gt;")
    )


def write_boundary_svg(receipt: dict, path: Path) -> None:
    groups = receipt["boundary"]
    ymax = 160
    left, right, top, bottom = 150, 1288, 280, 730

    def y_of(cu: float) -> float:
        return bottom - (cu / ymax) * (bottom - top)

    parts = [
        f'<svg xmlns="http://www.w3.org/2000/svg" width="{W}" height="{H}" viewBox="0 0 {W} {H}">',
        f'<rect width="{W}" height="{H}" fill="#0f0f0f"/>',
        '<text x="72" y="58" fill="#9c9c9c" font-family="Inter, sans-serif" font-size="15" font-weight="500">CRUST NATIVE SOLANA  ·  DRAFT AMM BOUNDARY</text>',
        '<text x="72" y="112" fill="#efefef" font-family="Inter, sans-serif" font-size="40" font-weight="700">One-unit swaps at the u32 boundary</text>',
        '<text x="72" y="154" fill="#9c9c9c" font-family="Inter, sans-serif" font-size="18">X = 5,000,000,000. Amount 454,805,675. Only the starting Y reserve changes. Lower CU is better.</text>',
        '<rect x="72" y="230" width="1456" height="570" rx="16" fill="#191919" stroke="#333333"/>',
    ]
    # legend
    legend_items = [("#71717a", "Crust #112", 72), ("#e76624", "Rootbit 3.5 candidate", 210), ("#338ced", "Crust main (PR #117)", 430)]
    for color, label, x in legend_items:
        parts.append(f'<rect x="{x}" y="176" width="14" height="14" rx="3" fill="{color}"/>')
        parts.append(f'<text x="{x + 22}" y="188" fill="#efefef" font-family="Inter, sans-serif" font-size="16">{svg_escape(label)}</text>')

    for tick in (0, 40, 80, 120, 160):
        y = y_of(tick)
        parts.append(f'<line x1="{left}" y1="{y:.1f}" x2="{right}" y2="{y:.1f}" stroke="#333333"/>')
        parts.append(f'<text x="{left - 16}" y="{y + 5:.1f}" fill="#6e6e6e" font-family="JetBrains Mono, monospace" font-size="14" text-anchor="end">{tick}</text>')

    y118 = y_of(118)
    parts.append(f'<line x1="{left}" y1="{y118:.1f}" x2="{right}" y2="{y118:.1f}" stroke="#e76624" stroke-width="2" stroke-dasharray="12 8"/>')
    parts.append(f'<text x="1304" y="{y118 - 10:.1f}" fill="#e76624" font-family="Inter, sans-serif" font-size="14">Rootbit 118 CU</text>')
    parts.append(f'<line x1="1292" y1="{y118 + 18:.1f}" x2="1298" y2="{y118 + 18:.1f}" stroke="#fbbf24" stroke-width="2"/>')
    parts.append(f'<text x="1304" y="{y118 + 23:.1f}" fill="#fbbf24" font-family="Inter, sans-serif" font-size="14">target ≤ 117 CU</text>')

    series = [("crust_112_cu", "#71717a"), ("rootbit_cu", "#e76624"), ("crust_main_cu", "#338ced")]
    group_w, bar_w, gap, origin = 420, 78, 22, 250
    for i, row in enumerate(groups):
        gx = origin + i * group_w
        cluster_w = 3 * bar_w + 2 * gap
        start = gx + (group_w - cluster_w) / 2 - 40
        for j, (key, color) in enumerate(series):
            cu = row[key]
            x0 = start + j * (bar_w + gap)
            y0 = y_of(cu)
            parts.append(f'<rect x="{x0:.1f}" y="{y0:.1f}" width="{bar_w}" height="{bottom - y0:.1f}" rx="6" fill="{color}"/>')
            parts.append(f'<text x="{x0 + bar_w / 2:.1f}" y="{y0 + 28:.1f}" fill="#efefef" font-family="JetBrains Mono, monospace" font-size="20" font-weight="700" text-anchor="middle">{cu}</text>')
        label = "Y = 2^32 − 1" if row["y"] == 4294967295 else "Y = 2^32"
        cx = start + cluster_w / 2
        parts.append(f'<text x="{cx:.1f}" y="{bottom + 42}" fill="#efefef" font-family="Inter, sans-serif" font-size="20" font-weight="700" text-anchor="middle">{label}</text>')
        parts.append(f'<text x="{cx:.1f}" y="{bottom + 66}" fill="#9c9c9c" font-family="JetBrains Mono, monospace" font-size="14" text-anchor="middle">{row["y"]:,}</text>')

    parts.append('<line x1="72" y1="828" x2="1528" y2="828" stroke="#333333"/>')
    parts.append('<text x="72" y="858" fill="#9c9c9c" font-family="Inter, sans-serif" font-size="15">Local solders 0.29.0 LiteSVM. Rootbit 118 CU is the 0sumTX candidate reference, not a local Rootbit ELF rerun. Not a leaderboard result.</text>')
    parts.append("</svg>")
    path.write_text("\n".join(parts) + "\n", encoding="utf-8")


def write_pools_svg(receipt: dict, path: Path) -> None:
    pools = receipt["pools"]
    xmax = 240
    left, right, top, row_h, bar_h = 200, 1048, 248, 66, 12
    col_112, col_root, col_main, col_wtl = 1168, 1288, 1408, 1504
    parts = [
        f'<svg xmlns="http://www.w3.org/2000/svg" width="{W}" height="{H}" viewBox="0 0 {W} {H}">',
        f'<rect width="{W}" height="{H}" fill="#0f0f0f"/>',
        '<text x="72" y="52" fill="#9c9c9c" font-family="Inter, sans-serif" font-size="15" font-weight="500">CRUST NATIVE SOLANA  ·  DRAFT AMM POOL SIZES</text>',
        '<text x="72" y="104" fill="#efefef" font-family="Inter, sans-serif" font-size="38" font-weight="700">Mean CU across all eight pool sizes</text>',
        '<text x="72" y="142" fill="#9c9c9c" font-family="Inter, sans-serif" font-size="18">100 swaps per size, 800 swaps total. Crust main mean CU is lower than Rootbit 3.5 on every size.</text>',
        '<rect x="72" y="208" width="1456" height="600" rx="16" fill="#191919" stroke="#333333"/>',
    ]
    legend_items = [("#71717a", "Crust #112", 72), ("#e76624", "Rootbit 3.5 candidate", 210), ("#338ced", "Crust main (PR #117)", 430)]
    for color, label, x in legend_items:
        parts.append(f'<rect x="{x}" y="164" width="14" height="14" rx="3" fill="{color}"/>')
        parts.append(f'<text x="{x + 22}" y="176" fill="#efefef" font-family="Inter, sans-serif" font-size="16">{svg_escape(label)}</text>')
    parts.append(f'<text x="{col_112}" y="226" fill="#9c9c9c" font-family="Inter, sans-serif" font-size="13" text-anchor="end">#112</text>')
    parts.append(f'<text x="{col_root}" y="226" fill="#9c9c9c" font-family="Inter, sans-serif" font-size="13" text-anchor="end">Rootbit</text>')
    parts.append(f'<text x="{col_main}" y="226" fill="#9c9c9c" font-family="Inter, sans-serif" font-size="13" text-anchor="end">main</text>')
    parts.append(f'<text x="{col_wtl}" y="226" fill="#9c9c9c" font-family="Inter, sans-serif" font-size="13" text-anchor="end">W/T/L</text>')

    for tick in (0, 60, 120, 180, 240):
        x = left + (tick / xmax) * (right - left)
        parts.append(f'<line x1="{x:.1f}" y1="{top - 8}" x2="{x:.1f}" y2="{top + row_h * len(pools) - 10}" stroke="#333333"/>')
        parts.append(f'<text x="{x:.1f}" y="{top - 18}" fill="#6e6e6e" font-family="JetBrains Mono, monospace" font-size="13" text-anchor="middle">{tick}</text>')

    series = [("crust_112_mean", "#71717a"), ("rootbit_mean", "#e76624"), ("crust_main_mean", "#338ced")]
    for i, row in enumerate(pools):
        y_base = top + i * row_h
        parts.append(f'<text x="92" y="{y_base + 30}" fill="#efefef" font-family="Inter, sans-serif" font-size="18" font-weight="700">{row["label"]}</text>')
        for j, (key, color) in enumerate(series):
            value = row[key]
            y0 = y_base + 6 + j * (bar_h + 4)
            x1 = left + (value / xmax) * (right - left)
            parts.append(f'<rect x="{left}" y="{y0}" width="{max(x1 - left, 4):.1f}" height="{bar_h}" rx="3" fill="{color}"/>')
        parts.append(f'<text x="{col_112}" y="{y_base + 30}" fill="#efefef" font-family="JetBrains Mono, monospace" font-size="14" text-anchor="end">{row["crust_112_mean"]:.2f}</text>')
        parts.append(f'<text x="{col_root}" y="{y_base + 30}" fill="#efefef" font-family="JetBrains Mono, monospace" font-size="14" text-anchor="end">{row["rootbit_mean"]:.2f}</text>')
        parts.append(f'<text x="{col_main}" y="{y_base + 30}" fill="#338ced" font-family="JetBrains Mono, monospace" font-size="14" font-weight="700" text-anchor="end">{row["crust_main_mean"]:.2f}</text>')
        color = "#14f195" if row["losses"] == 0 else "#efefef"
        parts.append(f'<text x="{col_wtl}" y="{y_base + 30}" fill="{color}" font-family="JetBrains Mono, monospace" font-size="14" text-anchor="end">{row["wins"]}/{row["ties"]}/{row["losses"]}</text>')

    parts.append('<line x1="72" y1="828" x2="1528" y2="828" stroke="#333333"/>')
    parts.append('<text x="72" y="858" fill="#9c9c9c" font-family="Inter, sans-serif" font-size="15">W/T/L is per-swap vs Rootbit 3.5. Mean CU is lower on all 8 sizes; 50B, 500B and 5T still include per-swap losses. Local LiteSVM measurement.</text>')
    parts.append("</svg>")
    path.write_text("\n".join(parts) + "\n", encoding="utf-8")


def main() -> None:
    require_pillow()
    receipt = load_receipt()
    boundary = render_boundary(receipt)
    pools = render_pools(receipt)
    boundary_png = HERE / "boundary-swaps.png"
    pools_png = HERE / "pool-sizes.png"
    boundary.save(boundary_png, "PNG")
    pools.save(pools_png, "PNG")
    write_boundary_svg(receipt, HERE / "boundary-swaps.svg")
    write_pools_svg(receipt, HERE / "pool-sizes.svg")
    print(boundary_png)
    print(pools_png)
    for note in dict.fromkeys(_FONT_NOTES):
        print(f"note: {note}", file=sys.stderr)


if __name__ == "__main__":
    main()
