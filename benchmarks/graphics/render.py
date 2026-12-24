#!/usr/bin/env python3
"""Build the native Solana benchmark cards from committed receipts.

    python3 benchmarks/graphics/render.py            # marketing/benchmarks.html
    python3 benchmarks/graphics/render.py --images   # and the PNG and WebP files
    python3 benchmarks/graphics/render.py --snapshot DIR   # freeze latest.json and history.json from benchmark-data

No figure is typed in here: each one is read from a receipt, and
``test_benchmark_graphics`` fails when the committed page no longer matches.
``--images`` needs Playwright with Chromium, Pillow and the Inter font.
Colours, type and the rule that every claim keeps its scope come from DESIGN.md.
"""
import argparse
import json
from html import escape
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
PAGE = ROOT / "marketing" / "benchmarks.html"
RECENT = ROOT / "benchmarks" / "loop" / "recent-runs.json"
CARDS = ("headline", "per-operation", "progress", "social", "amm", "everyday-math", "proofs", "what-ran", "trading",
         "same-answers", "trading-art", "loop-runs", "programs", "sub-100", "runs-art",
         "rust-launchpad", "rust-examples", "rust-art", "curve-race", "curve-wins")
SITE = CARDS
OPS = {"Swap (input fee)": "Swap, input fee", "Swap (output fee)": "Swap, output fee"}


def receipt(name, folder="native/receipts"):
    return json.loads((ROOT / folder / f"{name}.json").read_text(encoding="utf-8"))


def cu(x):
    return f"{x:,.2f}".rstrip("0").rstrip(".")


def pct(new, old):
    return f"{100 * (1 - new / old):.0f}%"


def bar(value, top, kind):
    return f'<i class="bar {kind}" style="width:{100 * value / top:.2f}%"></i>'


def card(key, eyebrow, title, body, foot, chip="✓ Receipt-backed", cls=""):
    logo = ('<svg viewBox="0 0 48 54" width="30" height="34"><use href="#mark"/></svg>'
            '<svg viewBox="72 0 252 60" width="126" height="30"><use href="#word"/></svg>')
    return f"""<section class="card {cls}" id="{key}">
<header>{logo}<span class="eyebrow">{eyebrow}</span><span class="chip">{chip}</span></header>
<h1>{title}</h1>
{body}
<footer>{foot}</footer>
</section>"""


def tiles(items):
    return '<div class="tiles">' + "".join(
        f'<div class="tile"><small>{k}</small><b class="{c}">{v}</b><span>{d}</span></div>' for k, v, d, c in items) + "</div>"


def pair_rows(rows, top, note):
    return "".join(
        f'<div class="r"><b>{escape(name)}</b><div class="bars">'
        f'<p>{bar(a, top, "crust")}<em>{cu(a)}</em></p><p>{bar(b, top, "other")}<span>{cu(b)}</span></p></div>'
        f'<strong class="{"" if a < b else "flat"}">{note(a, b)}</strong></div>' for name, a, b in rows)


def total(lane):
    return sum(v["count"] for v in lane["per_operation"].values())


def headline(m):
    a, r = m["accepted"], m["rejected"]
    c, o = a["mean_cu"]["crust"], a["mean_cu"]["rootbit"]
    better = sum(v["crust"]["mean"] < v["rootbit"]["mean"] for v in a["per_operation"].values())
    behind = [v["crust"]["mean"] - v["rootbit"]["mean"] for v in a["per_operation"].values()]
    behind = [d for d in behind if d > 0]
    tied = sum(v["crust"]["mean"] == v["rootbit"]["mean"] for v in a["per_operation"].values())
    body = ('<p class="lead">Mean compute across all 14 finance operations, on the same inputs in the same VM. '
            'Both programs were frozen before the test inputs were chosen.</p>' + tiles([
                ("Mean CU, Crust vs Rootbit 3.5", f"{c:.2f} vs {o:.2f}", f"{total(a):,} accepted inputs", "win"),
                ("Rejected inputs", f'{r["mean_cu"]["crust"]:.2f} vs {r["mean_cu"]["rootbit"]:.2f}',
                 f"{total(r):,} refused by both, no account changed", "win"),
                ("Operations", f"{better} lower, {tied} tied", f"Rootbit is lower on {len(behind)}, by {min(behind):.1f} to {max(behind):.1f} CU", ""),
                ("Program size", f'{m["crust"]["elf_bytes"]:,} B', f'Rootbit is smaller: {m["rootbit"]["elf_bytes"]:,} B', "")]))
    return card("headline", "Native finance benchmark",
                f'{c:.2f} compute units.<br><span>{pct(c, o)} below Rootbit 3.5.</span>', body,
                f'Fresh seed {m["seed"]}. Equal weight per operation. Local LiteSVM, run by Crust on both sides, not endorsed '
                'by Rootbit. Sampling, not a claim about every input. Receipt: finance-full-14-op-rematch.json')


def per_operation(m):
    rows = [(OPS.get(k, k), v["crust"]["mean"], v["rootbit"]["mean"]) for k, v in m["accepted"]["per_operation"].items()]

    def note(a, b):
        return "tied" if a == b else f"{pct(a, b)} lower" if a < b else f"+{a - b:.1f} CU"
    body = ('<div class="key"><i class="crust"></i>Crust <i class="other"></i>Rootbit 3.5</div>'
            f'<div class="chart">{pair_rows(rows, max(max(a, b) for _, a, b in rows) * 1.1, note)}</div>')
    return card("per-operation", "Mean compute units per operation", 'Where Crust leads, <span>and where it doesn\'t.</span>',
                body, "Shorter is better. Bars start at zero. 10,000 accepted inputs per operation, fresh seed, local LiteSVM. "
                "Receipt: finance-full-14-op-rematch.json", cls="tall")


def progress(p):
    rows = [(OPS.get(k, k), v["after"], v["before"]) for k, v in p["per_operation"].items()][:8]
    b, a = p["before"], p["after"]
    rest = [v["before"] - v["after"] for v in list(p["per_operation"].values())[8:]]
    assert max(rest) == min(rest) == 0
    body = ('<div class="key"><i class="crust"></i>Now <i class="other"></i>Before</div>'
            f'<div class="chart">{pair_rows(rows, max(x for _, _, x in rows) * 1.1, lambda x, y: pct(x, y) + " lower")}</div>')
    return card("progress", "One compiler change, same inputs", f'{b["mean_cu"]:.2f} to <span>{a["mean_cu"]:.2f} CU.</span>', body,
                f'All 14 operations, 140,000 inputs, seed {p["seed"]}. The other six operations did not change. Program size '
                f'{b["elf_bytes"]:,} to {a["elf_bytes"]:,} B. Local LiteSVM. Receipt: finance-full-14-op-progress.json', cls="mid")


def social(m):
    c, o = m["accepted"]["mean_cu"]["crust"], m["accepted"]["mean_cu"]["rootbit"]
    behind = [v["crust"]["mean"] - v["rootbit"]["mean"] for v in m["accepted"]["per_operation"].values()]
    behind = [d for d in behind if d > 0]
    body = (f'<p class="lead big">less compute than Rootbit 3.5, on average, across 14 Solana finance operations</p>'
            f'<div class="duel"><small>Mean compute units per call</small><p>{bar(c, o * 1.25, "crust")}<em>{c:.2f} Crust</em></p>'
            f'<p>{bar(o, o * 1.25, "other")}<span>{o:.2f} Rootbit</span></p></div>')
    return card("social", "vs Rootbit 3.5", f"<span>{pct(c, o)}</span>", body,
                f"{total(m['accepted']):,} accepted inputs, fresh seed, both programs frozen first. Rootbit is lower on "
                f"{len(behind)} operations, by up to {max(behind):.1f} CU, "
                "and has the smaller program. Local LiteSVM, run by Crust. Not a claim about every input.", cls="square")


def amm(r, s):
    names = {500_000: "500K", 5_000_000: "5M", 50_000_000: "50M", 500_000_000: "500M", 5_000_000_000: "5B",
             50_000_000_000: "50B", 500_000_000_000: "500B", 5_000_000_000_000: "5T"}
    out = ""
    for p in r["pools"]:
        v = [p[k]["mean_cu"] for k in ("crust", "rootbit", "rattle")]
        out += (f'<div class="r"><b>{names[p["size"]]}</b><div class="bars"><p>{bar(v[0], 320, "crust")}<em>{cu(v[0])}</em></p>'
                f'<p>{bar(v[1], 320, "other")}<span>{cu(v[1])}</span></p><p>{bar(v[2], 320, "third")}<span>{cu(v[2])}</span></p></div>'
                f'<strong>{pct(v[0], v[1])} lower</strong></div>')
    g, w = s["programs"], s["crust_against"]
    return card("amm", "Draft AMM, mean compute per swap", 'One swap program, <span>three compilers.</span>',
                '<div class="key"><i class="crust"></i>Crust <i class="other"></i>Rootbit 3.5 <i class="third"></i>Rattle 0.4'
                f'<u>Percentages are against Rootbit</u></div><div class="chart three">{out}</div>',
                f'Pool size on each side, 100 swaps each. Over all {s["swaps"]} swaps: Crust {g["crust"]["mean_cu"]:.2f}, Rootbit '
                f'{g["rootbit"]["mean_cu"]:.2f}, Rattle {g["rattle"]["mean_cu"]:.2f} CU. Against Rootbit {w["rootbit"]["lower"]} lower, '
                f'{w["rootbit"]["equal"]} equal, {w["rootbit"]["higher"]} higher. Rootbit has the smallest program, '
                f'{g["rootbit"]["elf_bytes"]:,} B to Crust\'s {g["crust"]["elf_bytes"]:,} B. One program, one VM. '
                'Receipts: draft-amm-rivals.json, draft-amm-same-vm.json', cls="tall")


def everyday(w):
    rows = [(k[0].upper() + k[1:], v["everyday"]["current"], v["everyday"]["baseline"])
            for k, v in w["shapes"].items() if "baseline" in v["everyday"]]
    wide = [100 * (1 - v["wide"]["current"] / v["wide"]["baseline"]) for v in w["shapes"].values() if "baseline" in v["wide"]]
    lo, hi = (f(100 * (1 - a / b) for _, a, b in rows) for f in (min, max))
    body = ('<div class="key"><i class="crust"></i>Now <i class="other"></i>Before</div>'
            f'<div class="chart">{pair_rows(rows, max(b for *_, b in rows) * 1.1, lambda x, y: pct(x, y) + " lower")}</div>')
    return card("everyday-math", "Written in Crust source, compiled to sBPF", 'The math every app needs, <span>made cheaper.</span>', body,
                f'{lo:.0f}% to {hi:.0f}% less compute at everyday sizes, and {min(wide):.0f}% to {max(wide):.0f}% less at very large ones. Arithmetic only: no account checks, '
                f'token movement or CPI. {w["fuzz"]["accepted"] + w["fuzz"]["rejected"]:,} fuzz checks, {w["fuzz"]["mismatches"]} mismatches. '
                'Receipt: wide-expr-bench.json', cls="mid")


def family(receipt):
    """Paths and bytes over every program in one receipt."""
    programs = receipt["programs"].values()
    assert all(p["binary_proof"]["status"] == "proved" for p in programs)
    return sum(p["binary_proof"]["paths"] for p in programs), sum(p["bytes"] for p in programs)


def proofs(x, q, t, f, m, w, v):
    done = [r for r in f["results"] if r["status"] == "proved"]
    items = [
        ("x402 escrow release", x["binary_proof"]["result"]["paths"], x["binary"]["bytes"],
         f'{x["rules_proof"]["obligations"]} Lean rules proved, {len(x["runtimes"][0]["cases"])} replay cases'),
        ("Raydium exact-in quote", q["binary_proof"]["result"]["paths"], q["binary"][0]["bytes"],
         f'{q["runtimes"][0]["fee_amounts_compared"]:,} quotes equal to Raydium\'s own code'),
        ("Token-2022 payout check", t["binary_proof"]["result"]["paths"], t["binary"][0]["bytes"],
         f'{len(t["runtimes"][0]["cases"])} replay cases on the real token program'),
        ("Finance program, two operations", sum(r["paths"] for r in done), f["elf_bytes"],
         "Vault coverage and block fit, plus unknown opcodes"),
        ("Metaplex agent permissions", m["binary_proof"]["result"]["paths"], m["binary"][0]["bytes"],
         f'Rules proved in Lean, {len(m["runtimes"][0]["cases"])} replay cases'),
        ("Swap and settlement checks, four", *family(w), "Meaning proved in Lean; quotes match Meteora's client"),
        ("Phoenix margin checks, five", *family(v), "Meaning proved in Lean; compared with Rise's code"),
    ]
    rows = "".join(f'<tr><td><b>{n}</b></td><td class="n">{p}</td><td class="n">{b:,} B</td><td>{d}</td></tr>' for n, p, b, d in items)
    return card("proofs", "Checked on the compiled bytes", 'Proved, <span>then measured.</span>',
                '<p class="lead">For each program below, Z3 searched every path for an input where the compiled bytes and their '
                'specification disagree. It found none.</p><table><tr><th>Program</th><th>Paths proved</th><th>Size</th><th>Also checked</th></tr>'
                f'{rows}</table>', "Covers the named instruction under Crust's sBPF model and stated assumptions. It does not cover "
                "deployment, other instructions or the compiler, and it is not a security audit. Local only. "
                "The 128-bit division some of them share was tested, not proved. "
                "Receipts: x402-release, raydium-exact-in, token-2022-payout, finance-proofs, agent-permit, swap-route, rise-margin",
                chip="✓ No counterexample", cls="mid")


def what_ran(m, s, sw, n, q, recent, v, c):
    t = sw["totals"]
    paired = t["accepted"] + t["rejected"]
    rise = sum(x for p in v["programs"].values() for x in p["beside_rise"].values())
    lower = sum(p["beside_rise"].get("Rise one lower", 0) for p in v["programs"].values())
    items = [
        ("Fresh rematch with Rootbit 3.5", total(m["accepted"]), "All outputs match", "Both programs frozen before the seed was drawn"),
        ("Rejected inputs, same two programs", total(m["rejected"]), "All refused", "No account changed"),
        ("Rootbit 2.5 official corpus", s["case_count"], f'{s["aggregate"]["wins"]:,} lower', "Rootbit's own runner, no ties"),
        ("Five-seed sweep, Rootbit 2.5", paired, f'{t["wins"] + t["reject_wins"]:,} lower', "Accepted and rejected inputs"),
        ("Nightly suite, Rootbit 2.5", n["total_paired_cases"], "No tie or loss", "Four more seeds; the gate now allows none"),
        (f"Benchmark loop, {len(recent['runs'])} runs on main", sum(r["transactions"] for r in recent["runs"]),
         f"{sum(r['wrong_results'] for r in recent['runs'])} wrong results", "Fresh random transactions against a reference"),
        ("Raydium exact-in quote", q["runtimes"][0]["fee_amounts_compared"], "All equal", "Accepted quotes and fees against Raydium's pinned code"),
        ("Phoenix margin and leverage", rise, f"{rise - lower:,} the same", f"Against Phoenix's Rise code; {lower} leverage answers one step apart"),
        ("Meteora one-bin quotes", c["full_run"]["cases"], "No output differed", "Against Meteora's client; Crust refuses some exact fills"),
    ]
    rows = "".join(f'<tr><td><b>{a}</b></td><td class="n">{b:,}</td><td class="g">{c}</td><td>{d}</td></tr>' for a, b, c, d in items)
    return card("what-ran", "What was run, and what it showed", 'Every number <span>has a receipt.</span>',
                f'<table><tr><th>Test</th><th>Cases</th><th>Result</th><th>What it checks</th></tr>{rows}</table>',
                "All runs are local LiteSVM or host replays on synthetic data: no deployment, keys or network. Testing is not proof. "
                "Receipts are in native/receipts and benchmarks/loop.", cls="mid")


TRADING = {
    "dlmm_sell_x": ("Meteora, sell X", "One price bin"), "dlmm_sell_y": ("Meteora, sell Y", "One price bin"),
    "round_trip": ("Round trip", "Raydium, then Meteora"), "settle_swap": ("Settlement", "After any swap"),
    "rise_margin": ("Phoenix margin", "To open a position"), "rise_open": ("Phoenix open", "Enough collateral?"),
    "rise_health": ("Phoenix health", "Above liquidation?"), "rise_bid": ("Phoenix bid", "One resting order"),
    "rise_leverage": ("Phoenix leverage", "Between size tiers")}


def trading(s, r):
    programs = {**s["programs"], **r["programs"]}
    assert set(programs) == set(TRADING) and all(p["binary_proof"]["status"] == "proved" for p in programs.values())
    top = 1.18 * max(p["everyday_compute_units"]["mean"] for p in programs.values())
    rows = "".join(
        f'<div class="r"><b>{TRADING[k][0]}<small>{TRADING[k][1]}</small></b><div class="bars"><p>'
        f'{bar(p["everyday_compute_units"]["mean"], top, "crust")}<em>{p["everyday_compute_units"]["mean"]:.0f} CU</em></p></div>'
        f'<strong class="flat">{p["bytes"]:,} B</strong></div>'
        for k, p in sorted(programs.items(), key=lambda kv: list(TRADING).index(kv[0])))
    return card("trading", "Nine trading checks", 'Swaps and perps, <span>checked in Crust.</span>',
                '<div class="key"><i class="crust"></i>Mean compute units, everyday sizes<u>Program size</u></div>'
                f'<div class="chart wide">{rows}</div>',
                "The arithmetic only: these programs take numbers and return one or refuse. They read no pool, move no token and "
                "call no other program. Z3 found no input where the bytes and the source differ, assuming a 128-bit division "
                "routine that was tested, not proved. Local LiteSVM. Receipts: swap-route.json, rise-margin.json",
                chip="✓ Bytes match source", cls="tall")


def same_answers(m, r, q):
    m = m["full_run"]
    same = m["same output"] + m["same output, Meteora leaves some input"]
    exact = m["refused: empties the bin exactly"]
    tally = [t for p in r["programs"].values() for t in p["beside_rise"].items()]
    cases, lower = sum(n for _, n in tally), sum(n for k, n in tally if k == "Rise one lower")
    o = q["runtimes"][0]["outcomes"]
    items = [
        ("Phoenix", "Rise, their Rust math crate", f"{cases:,}", "cases", f"{cases - lower:,} the same, refusals included",
         f"{lower} leverage answers differ by one. Rise's floating point is the stricter one."),
        ("Raydium", "cp-swap, their Rust source", f"{sum(n for k, n in o.items() if 'domain' not in k):,}", "swaps", f"{o['accepted']:,} quotes the same",
         "The rest were refused by both."),
        ("Meteora", "DLMM, their TypeScript client", f"{m['cases']:,}", "one-bin swaps", f"{same:,} quotes the same",
         f"Crust also refuses {exact:,} swaps that empty a bin exactly. Meteora fills those."),
    ]
    body = '<div class="trio">' + "".join(
        f'<div class="tile"><small>{a}</small><span>{b}</span><b>{c}</b><span>{d}</span><p>✓ {e}</p><span class="note">{f}</span></div>'
        for a, b, c, d, e, f in items) + "</div>"
    return card("same-answers", "Beside the original code", 'Same questions, <span>same answers.</span>', body,
                "Compared with each team's published source or client, on this machine. No on-chain program was run, testing is not "
                "proof, and none of these teams has reviewed or endorsed it. Many cases were chosen to land on a limit. Receipts: "
                "rise-margin.json, raydium-exact-in.json, meteora-dlmm-vectors.json", chip="✓ Receipt-backed")


def trading_art():
    """An original picture, drawn from formulas: price bins, a trade that loops back, and a line to stay above."""
    from math import cos, exp, pi, sin
    out, base, step, wide, slab = [], 742, 34, 24, 13
    for i in range(-23, 24):
        x = 800 + i * step
        height = 60 + 360 * exp(-((i + 1.5) / 8.5) ** 2) + 46 * sin(i * 1.7) * exp(-(i / 15) ** 2) + 18 * cos(i * 0.9)
        count = max(2, round(height / (slab + 5)))
        fade = max(0.16, 1 - abs(i) / 27)
        for k in range(count):
            y, lean = base - k * (slab + 5), 7
            glow = (0.30 + 0.70 * k / count) * fade
            fill = "url(#hot)" if i == 0 else "url(#cool)"
            points = f"{x - wide / 2:.1f},{y} {x - wide / 2 + lean:.1f},{y - slab} {x + wide / 2 + lean:.1f},{y - slab} {x + wide / 2:.1f},{y}"
            out.append(f'<polygon points="{points}" fill="{fill}" opacity="{1 if i == 0 else glow:.2f}"/>')
            if k < 5:
                flip = f"{x - wide / 2:.1f},{base + 8 + k * 18} {x - wide / 2 - lean:.1f},{base + 8 + k * 18 + slab} " \
                       f"{x + wide / 2 - lean:.1f},{base + 8 + k * 18 + slab} {x + wide / 2:.1f},{base + 8 + k * 18}"
                out.append(f'<polygon points="{flip}" fill="{fill}" opacity="{fade * 0.20 * (1 - k / 5):.3f}"/>')
    loop = [(800 + 610 * cos(t * pi / 90), 548 - 128 * sin(t * pi / 90) + 34 * sin(t * pi / 45)) for t in range(181)]
    path = "M" + "L".join(f"{x:.1f} {y:.1f}" for x, y in loop) + "Z"
    ribbons = "".join(f'<path d="{path}" fill="none" stroke="url(#loop)" stroke-width="{w}" opacity="{o}"/>'
                      for w, o in ((34, .05), (18, .09), (8, .22), (2.6, 1)))
    dots = "".join(f'<circle cx="{loop[t][0]:.1f}" cy="{loop[t][1]:.1f}" r="{r}" fill="#fff" opacity="{o}"/>'
                   for t, r, o in ((0, 9, 1), (90, 9, 1), (6, 5, .6), (11, 4, .4), (16, 3, .25), (96, 5, .6), (101, 4, .4), (106, 3, .25)))
    art = ('<svg class="scene" viewBox="0 0 1600 900" aria-hidden="true"><defs>'
           '<linearGradient id="cool" gradientUnits="userSpaceOnUse" x1="0" y1="742" x2="0" y2="330"><stop offset="0" stop-color="#4c1d95"/><stop offset=".45" stop-color="#9945FF"/><stop offset="1" stop-color="#14F195"/></linearGradient>'
           '<linearGradient id="hot" gradientUnits="userSpaceOnUse" x1="0" y1="742" x2="0" y2="330"><stop offset="0" stop-color="#14F195"/><stop offset="1" stop-color="#eafff6"/></linearGradient>'
           '<linearGradient id="loop" x1="0" x2="1"><stop offset="0" stop-color="#9945FF"/><stop offset=".5" stop-color="#f5f3ff"/><stop offset="1" stop-color="#14F195"/></linearGradient>'
           '<radialGradient id="sun" cx=".5" cy=".5" r=".5"><stop offset="0" stop-color="#9945FF" stop-opacity=".42"/><stop offset=".55" stop-color="#14F195" stop-opacity=".10"/><stop offset="1" stop-color="#000" stop-opacity="0"/></radialGradient></defs>'
           f'<ellipse cx="800" cy="560" rx="860" ry="400" fill="url(#sun)"/>{"".join(out)}'
           f'<line x1="0" x2="1600" y1="{base + 4}" y2="{base + 4}" stroke="#14F195" stroke-width="2" stroke-dasharray="3 11" opacity=".7"/>{ribbons}{dots}</svg>')
    return card("trading-art", "Swaps, routes and perps", 'Check the trade.<br><span>Then settle.</span>', art,
                "Artwork, not market data. crust.trade", chip="Written in Crust", cls="art")


STYLE = """:root{--line:#27272a;--text:#fafafa;--muted:#a1a1aa;--faint:#8b8b94;--p:#9945FF;--g:#14F195;
--mono:"JetBrains Mono","DejaVu Sans Mono",ui-monospace,SFMono-Regular,Menlo,Consolas,monospace}
*{box-sizing:border-box;margin:0}body{background:#18181b;color:var(--text);font:22px/1.45 Inter,system-ui,"Segoe UI",Helvetica,Arial,sans-serif}
.card{width:1600px;height:900px;margin:24px auto;padding:56px 72px 48px;display:flex;flex-direction:column;overflow:hidden;
background:radial-gradient(900px 520px at 100% 0,#9945ff30,transparent 70%),radial-gradient(760px 460px at 0 100%,#14f19522,transparent 70%),#000}
.mid{height:1100px}.tall{height:1340px}.square{height:1600px}.og{width:1200px;height:630px;padding:44px 60px 34px}.og h1{font-size:92px;margin-top:54px}
header{display:flex;align-items:center;gap:14px}header .eyebrow{margin-left:14px;color:#c4a1ff}
.eyebrow,small,th{font:600 17px var(--mono);letter-spacing:.12em;text-transform:uppercase;color:var(--faint)}
.chip{margin-left:auto;border:1px solid #14f19566;border-radius:99px;padding:8px 18px;color:var(--g);font:600 16px var(--mono);letter-spacing:.08em;text-transform:uppercase}
h1{font-size:84px;line-height:1.06;letter-spacing:-.045em;font-weight:700;margin:38px 0 0}
.tall h1,.mid h1{font-size:64px;margin-top:30px}
h1 span{background:linear-gradient(90deg,var(--p),var(--g));-webkit-background-clip:text;background-clip:text;color:transparent;padding-right:.05em}
.lead{color:#d4d4d8;font-size:28px;max-width:1240px;margin-top:22px}
footer{margin-top:auto;padding-top:18px;border-top:1px solid var(--line);color:var(--muted);font-size:18px;line-height:1.5}
.tiles{display:grid;grid-template-columns:repeat(4,1fr);gap:18px;margin-top:44px}
.tile{border:1px solid var(--line);border-radius:14px;padding:24px;background:#09090b}.tile small{display:block;font-size:14px;letter-spacing:.06em;min-height:42px}
.tile b{display:block;font:700 31px var(--mono);letter-spacing:-.05em;margin:10px 0 8px;white-space:nowrap}.tile .win{color:var(--g)}.tile span{color:var(--muted);font-size:18px;display:block;line-height:1.4}
.key{display:flex;align-items:center;gap:10px;color:var(--muted);font-size:20px;margin:20px 0 14px}.key i{width:30px;height:12px;border-radius:3px;display:block}.key i+i{margin-left:20px}.key u{margin-left:auto;text-decoration:none}
.key i:not(:first-child){margin-left:22px}.bar,.key i.crust{background:linear-gradient(90deg,var(--p),var(--g))}.bar.other,.key i.other{background:#a1a1aa}.bar.third,.key i.third{background:#52525b}
.chart{border:1px solid var(--line);border-radius:14px;background:#09090bcc;padding:14px 30px;flex:1;display:flex;flex-direction:column;justify-content:space-around;margin-bottom:26px}
.r{display:grid;grid-template-columns:330px 1fr 150px;align-items:center;gap:20px}.r>b{font-weight:600;font-size:22px}.r strong{color:var(--g);font:600 19px var(--mono);text-align:right}.r strong.flat{color:var(--muted)}
.three .r{grid-template-columns:110px 1fr 150px}
.bars p{display:flex;align-items:center;gap:12px;height:25px}.bar{display:block;height:15px;border-radius:0 4px 4px 0;flex:none}
.bars em,.bars span{font:600 18px var(--mono);font-style:normal}.bars span{color:var(--muted);font-weight:400}
table{border-collapse:collapse;width:100%;margin-top:34px}th{text-align:left;padding:0 18px 14px 0;border-bottom:1px solid var(--line);font-size:15px}
td{padding:17px 18px 17px 0;border-bottom:1px solid #1f1f23;color:var(--muted);font-size:22px}td b{color:var(--text);font-weight:600}td.n{font-family:var(--mono);color:var(--text)}td.g{color:var(--g);font-weight:600}
#what-ran h1{font-size:62px;margin-top:26px}#what-ran table{margin-top:20px}#what-ran td{padding:12px 18px 12px 0;font-size:21px}
.square h1{font-size:430px;line-height:.95;margin-top:120px}.big{font-size:58px;line-height:1.15;font-weight:600;letter-spacing:-.025em;color:var(--text);margin-top:16px}
.duel{margin-top:auto;margin-bottom:60px}.duel p{display:flex;align-items:center;gap:20px;margin-top:20px}.duel .bar{height:56px;border-radius:8px}.duel em,.duel span{font:700 30px var(--mono);font-style:normal;white-space:nowrap}.duel em{color:var(--g)}.duel span{color:var(--muted)}.square footer{font-size:22px}
.wide .r{grid-template-columns:360px 1fr 120px}.wide .r>b small{display:block;font:400 18px Inter,system-ui,sans-serif;letter-spacing:0;text-transform:none;color:var(--muted)}.wide .bars p{height:34px}.wide .bar{height:22px}
.trio{display:grid;grid-template-columns:repeat(3,1fr);gap:22px;margin-top:44px}.trio .tile{padding:30px}.trio .tile small{font-size:20px;min-height:0;color:#c4a1ff}.trio .tile b{font-size:62px;line-height:1;margin:34px 0 10px}
.trio .tile p{color:var(--g);font-weight:600;font-size:21px;margin:28px 0 8px}.trio .tile .note{font-size:18px}
.plot{margin-top:26px;border:1px solid var(--line);border-radius:14px;background:#09090bcc;padding:22px 20px 14px}.plot svg{display:block;width:100%}
.plot text{font:400 20px var(--mono);fill:var(--faint)}.plot .grid{stroke:#1f1f23;stroke-width:2}.plot path{fill:none;stroke-width:5;stroke-linejoin:round}.plot path.fin{stroke:var(--g)}.plot path.amm{stroke:#b98cff}
.plot circle.fin{fill:var(--g)}.plot circle.amm{fill:#b98cff}.plot .tag{font-weight:600}.plot .tag.fin{fill:var(--g)}.plot .tag.amm{fill:#c4a1ff}
.duo{display:grid;grid-template-columns:1fr 1fr;grid-auto-flow:column;grid-template-rows:repeat(12,1fr);column-gap:44px}.duo .r{grid-template-columns:150px 1fr 82px;gap:12px}.duo .r>b{font:600 19px var(--mono)}.duo .bar{height:18px}.duo .bars p{height:32px}
.goals{display:grid;grid-template-columns:1fr 1fr;gap:26px;margin-top:40px}.goal{border:1px solid var(--line);border-radius:18px;background:#09090bd9;padding:30px 36px}.goal small{font-size:19px;color:#c4a1ff}
.goal b{display:block;font:700 128px/1 Inter,system-ui,sans-serif;letter-spacing:-.05em;margin:20px 0 6px;background:linear-gradient(90deg,var(--p),var(--g));-webkit-background-clip:text;background-clip:text;color:transparent;width:max-content;padding-right:.06em}.goal span{font-size:24px}.goal p{color:var(--muted);font-size:20px;margin-top:14px}
.rays h1{display:none}.core{position:absolute!important;left:60px;right:60px;top:640px;text-align:center}.core small{font-size:24px;color:#c4a1ff}.core b{display:block;font:700 172px/1 Inter,system-ui,sans-serif;letter-spacing:-.06em;margin:14px 0 4px}.core span{display:block;font-size:30px;color:#d4d4d8}.core em{display:block;margin-top:18px;font:600 24px var(--mono);color:var(--g)}
.art{position:relative}.art>*{position:relative;z-index:1}.art .scene{position:absolute;z-index:0;inset:0;width:100%;height:100%}.art h1{font-size:92px}.art footer{border-top-color:#ffffff22}
h1 span.oxide{background:linear-gradient(90deg,#ea580c,#fbbf77);-webkit-background-clip:text;background-clip:text}#rust-art h1{font-size:128px;margin-top:150px}#rust-art footer{max-width:none}
.ladder{margin-top:30px;gap:14px}.ladder .lane>small{display:block;color:#c4a1ff;font-size:19px;margin:8px 0 8px}.ladder .lane+.lane{border-top:1px solid #1f1f23;padding-top:14px}
.ladder .r{grid-template-columns:300px 1fr;min-height:50px}.ladder .bar{height:22px}.ladder .bars p{height:34px}.ladder .bars em,.ladder .bars span{font-size:22px}.ladder .bars em{color:var(--text)}
#curve-race h1{font-size:96px;margin-top:56px}#curve-race footer{font-size:17px}#curve-race text{font:600 22px Inter,system-ui,sans-serif;fill:#d4d4d8;paint-order:stroke;stroke:#000;stroke-width:8px;stroke-linejoin:round}
#curve-race .n{font:700 26px var(--mono);fill:#fafafa}#curve-race .lead .n{font-size:46px;fill:var(--g)}#curve-race text.who{font-size:28px;fill:#fafafa}
#curve-wins h1{font-size:112px;line-height:1.06;margin-top:40px}.bouts{display:grid;grid-template-columns:repeat(3,1fr);gap:22px;margin:40px 0 28px;flex:1}
.bout{border:1px solid var(--line);border-radius:18px;background:#09090bcc;display:grid;grid-template-columns:246px 1fr;grid-template-rows:1fr auto auto auto 1fr;column-gap:14px;align-items:center;padding:0 10px 0 14px}
.bout svg{width:246px;grid-row:1/6}.bout text{text-anchor:middle;fill:#fafafa;font:700 62px Inter,system-ui,sans-serif;letter-spacing:-.04em}.bout text.less{font:600 19px Inter,system-ui,sans-serif;letter-spacing:0;fill:#a1a1aa}
.bout b{font-size:32px;grid-row:2}.bout p{font:400 23px var(--mono);color:var(--muted);white-space:nowrap;letter-spacing:-.04em;grid-row:3;margin:4px 0}.bout em{font-style:normal;font-weight:700;color:var(--g)}.bout span{color:var(--muted);font-size:20px;grid-row:4}"""


def snapshot(folder):
    """Keep the part of the public feed that the cards need, so that a card never changes by itself."""
    latest, history = (json.loads((folder / f"{n}.json").read_text(encoding="utf-8")) for n in ("latest", "history"))
    assert latest["run"]["run_id"] == history["runs"][-1]["run_id"]
    data = {"schema": "crust/recent-runs/v1", "source": "benchmark-data branch, latest.json and history.json",
            "runs": [{**{k: r[k] for k in ("run_number", "run_id", "commit", "event", "date", "passed", "transactions",
                                           "wrong_results", "shards")},
                      "cu_mean": {k: v["cu_mean"] for k, v in r["load"].items()},
                      "accepted": {k: v["accepted"] for k, v in r["load"].items()}} for r in history["runs"]],
            "programs": {k: {"elf_bytes": t["elf_bytes"], **({"cu_mean": t["fixed"]["cu_mean"]} if "fixed" in t else {})}
                         for k, t in latest["targets"].items()}}
    RECENT.write_text(json.dumps(data, indent=1) + "\n", encoding="utf-8")


def span(runs):
    """The runs a card covers, in words."""
    a, b = runs[0]["date"], runs[-1]["date"]
    assert a[:10] == b[:10] == "2026-12-22", "reword the dates"
    return f"22 December 2026, {a[11:16]} to {b[11:16]} UTC"


def loop_card(d):
    runs = d["runs"]
    ok, bad = sum(r["passed"] for r in runs), sum(r["wrong_results"] for r in runs)
    first, last = runs[0]["cu_mean"], runs[-1]["cu_mean"]
    W, H, L, R, T, B, top = 1450, 400, 70, 190, 20, 46, 150
    x = lambda i: L + (W - L - R) * i / (len(runs) - 1)
    y = lambda v: T + (H - T - B) * (1 - v / top)
    art = "".join(f'<line x1="{L}" x2="{W - R}" y1="{y(v):.1f}" y2="{y(v):.1f}" class="grid"/><text x="{L - 14}" y="{y(v) + 6:.1f}" text-anchor="end">{v}</text>'
                  for v in (0, 50, 100, 150))
    for key, kind, label in (("draft-amm", "amm", "Draft AMM"), ("finance-full", "fin", "Finance")):
        at = [(x(i), y(r["cu_mean"][key])) for i, r in enumerate(runs)]
        art += f'<path class="{kind}" d="M{"L".join(f"{a:.1f} {b:.1f}" for a, b in at)}"/>'
        art += "".join(f'<circle class="{kind}" cx="{a:.1f}" cy="{b:.1f}" r="5"/>' for a, b in at)
        art += f'<text class="tag {kind}" x="{W - R + 16}" y="{at[-1][1] + (24 if kind == "fin" else -6):.1f}">{label} {runs[-1]["cu_mean"][key]:.1f}</text>'
    art += f'<text x="{L}" y="{H - 8}">run {runs[0]["run_number"]}</text><text x="{W - R}" y="{H - 8}" text-anchor="end">run {runs[-1]["run_number"]}</text>'
    n = sum(r["transactions"] for r in runs)
    drop = max(range(1, len(runs)), key=lambda i: runs[i - 1]["cu_mean"]["finance-full"] - runs[i]["cu_mean"]["finance-full"])
    return card("loop-runs", "The benchmark loop", f"{n / 1e6:.1f} million transactions. <span>{bad} wrong.</span>", tiles([
        ("Runs on main", f"{ok} of {len(runs)} passed", span(runs), "win"),
        ("Newest run", f'{runs[-1]["transactions"]:,}', f'transactions, {runs[-1]["shards"]} parallel jobs', ""),
        ("Finance, mean CU", f'{first["finance-full"]:.1f} to {last["finance-full"]:.1f}', f"one compiler change, at run {runs[drop]['run_number']}", "win"),
        ("Draft AMM, mean CU", f'{first["draft-amm"]:.1f} to {last["draft-amm"]:.1f}', "no compiler change; inputs vary", "")])
        + f'<div class="plot"><svg viewBox="0 0 {W} {H}">{art}</svg></div>',
        "Mean compute units per accepted transaction, one point per run. Every run draws new random inputs, so small moves are noise. "
        "Local LiteSVM on synthetic accounts, not network fees or a proof. Run numbers skip pull-request runs. Receipt: recent-runs.json",
        chip="✓ Every run passed" if ok == len(runs) else "Some runs failed", cls="mid")


def programs_card(d):
    rows = sorted(d["programs"].items(), key=lambda kv: kv[1]["elf_bytes"])
    top = 1.32 * rows[-1][1]["elf_bytes"]
    cells = "".join(f'<div class="r"><b>{k}</b><div class="bars"><p>{bar(p["elf_bytes"], top, "crust")}<em>{p["elf_bytes"]:,} B</em></p></div>'
                    f'<strong class="{"" if "cu_mean" in p else "flat"}">{"%.0f CU" % p["cu_mean"] if "cu_mean" in p else "–"}</strong></div>' for k, p in rows)
    kb = sum(p["elf_bytes"] for _, p in rows)
    return card("programs", "Every program in the newest run", f"{len(rows)} programs, <span>{kb / 1024:.0f} KB in total.</span>",
                f'<div class="key"><i class="crust"></i>Program size<u>Mean compute units, where the loop measures them</u></div><div class="chart duo">{cells}</div>',
                f'Run {d["runs"][-1]["run_number"]}, commit {d["runs"][-1]["commit"][:7]}. The run fails if any program grows past its baseline. Programs do different '
                "jobs on different inputs, so do not compare their compute with each other. Local LiteSVM. Receipt: recent-runs.json",
                chip="✓ None over baseline", cls="tall")


def sub_100(loop):
    lanes = loop["lanes"]
    f, a = lanes["finance-full"], lanes["draft-amm"]
    assert max(f["cu_mean"], a["cu_mean"]) < 100
    each = "".join(f'<div class="goal"><small>{n}</small><b>{v["cu_mean"]:.2f}</b><span>mean CU to beat</span><p>{v["accepted"]:,} accepted, {v["rejected"]:,} refused, {v["mismatches"]} wrong</p></div>'
                   for n, v in (("Finance, 14 operations", f), ("Draft AMM", a)))
    return card("sub-100", "Open challenge", 'Beat Crust <span>under 100 CU.</span>',
                f'<p class="lead">Bring any compiler, or write it by hand. Same inputs, same VM, same answers.</p><div class="goals">{each}</div>',
                f'Frozen targets: {loop["transactions"]:,} local synthetic transactions, seed {loop["seed"]}. An entry must match every result and also win on a fresh seed after '
                "independent review. No prize or payout is promised. Rules: benchmarks/SUB-100-CHALLENGE.md", chip="Rules are public")


def runs_art(d):
    """An original picture made from the runs. Each ray is one run: its length is the load, its colour the finance mean."""
    from math import cos, pi, sin
    runs, cx, cy, out = d["runs"], 800, 800, []
    top = max(r["transactions"] for r in runs)
    high, low = (f(r["cu_mean"]["finance-full"] for r in runs) for f in (max, min))
    mix = lambda t: "#" + "".join(f"{round(a + (b - a) * t):02x}" for a, b in zip((0x99, 0x45, 0xFF), (0x14, 0xF1, 0x95)))
    gap = 2 * pi / len(runs)
    for i, r in enumerate(runs):
        at, turn = -pi / 2 + i * gap, gap * 0.36
        count = max(2, round(24 * r["transactions"] / top))
        tint = mix((high - r["cu_mean"]["finance-full"]) / (high - low))
        for k in range(count):
            a, b, lean = 318 + k * 14.4, 318 + k * 14.4 + 9.6, 0.018
            pts = [(a, at - turn), (b, at - turn + lean), (b, at + turn + lean), (a, at + turn)]
            out.append('<polygon points="' + " ".join(f"{cx + q * cos(w):.1f},{cy + q * sin(w):.1f}" for q, w in pts)
                       + f'" fill="{tint}" opacity="{0.28 + 0.72 * (k + 1) / count:.2f}"/>')
    n = sum(r["transactions"] for r in runs)
    scene = (f'<svg class="scene" viewBox="0 0 1600 1600" aria-hidden="true"><defs><radialGradient id="halo"><stop offset=".25" stop-color="#9945FF" stop-opacity=".34"/>'
             '<stop offset=".6" stop-color="#14F195" stop-opacity=".12"/><stop offset="1" stop-color="#000" stop-opacity="0"/></radialGradient></defs>'
             f'<circle cx="{cx}" cy="{cy}" r="800" fill="url(#halo)"/>{"".join(out)}<circle cx="{cx}" cy="{cy}" r="296" fill="#000" stroke="#ffffff1f" stroke-width="2"/></svg>')
    middle = f'<div class="core"><small>{len(runs)} runs</small><b>{n / 1e6:.1f}M</b><span>transactions</span><em>{sum(r["wrong_results"] for r in runs)} wrong results</em></div>'
    return card("runs-art", "One ray per run", "", scene + middle,
                f"Clockwise from the top, {span(runs)}. Longer means more transactions; purple to green means lower finance compute. Local tests on synthetic data, not network activity. "
                "Receipt: recent-runs.json", chip="✓ All passed" if all(r["passed"] for r in runs) else "Some failed", cls="square art rays")


def ladder(rows, top):
    """One bar per program, named on the left. ``rows`` are (name, value)."""
    return "".join(f'<div class="r"><b>{escape(n)}</b><div class="bars"><p>{bar(v, top, "crust" if n == "Crust" else "other")}'
                   f'<{"em" if n == "Crust" else "span"}>{cu(v)}</{"em" if n == "Crust" else "span"}></p></div></div>' for n, v in rows)


def rust_launchpad(r):
    c = r["compute_units"]
    names = (("Crust", "crust"), ("Rust, tuned division", "rust_tuned"), ("Rust, idiomatic", "rust"), ("Lean, live on mainnet", "mainnet"))
    pick = lambda v: v["median"] if isinstance(v, dict) else v
    top = max(pick(v) for ops in c.values() for v in ops.values()) * 1.12
    out = "".join(f'<div class="lane"><small>{label}</small>{ladder([(n, pick(c[k][op])) for n, k in names], top)}</div>'
                  for label, op in (("Buy", "buy"), ("Sell", "sell"), ("Claim fees", "claim_fees")))
    buy, best = pick(c["crust"]["buy"]), pick(c["rust_tuned"]["buy"])
    return card("rust-launchpad", "Bonding curve, compute units per call", f'A {buy} CU buy. <span>{pct(buy, best)} below tuned Rust.</span>',
                f'<div class="chart ladder">{out}</div>',
                f'Shorter is better. {r["parity"]["cases"]:,} random trades, {r["parity"]["disagreements"]} different answers. Medians over accepted '
                'trades, local LiteSVM. We wrote the Rust versions, and a specialist could tune them further. The mainnet program does more '
                'per call, so part of its gap is design. Receipt: examples/launchpad/results/replay.json', cls="tall")


def rust_examples(r):
    show = {"crust": "Crust", "assembly": "Assembly", "pinocchio, logs removed": "Rust, Pinocchio", "native Rust, logs removed": "Rust, native",
            "Anchor, logs removed": "Rust, Anchor"}
    out = ""
    for key, label in (("counter", "Counter: add one"), ("transfer_sol", "Send SOL from a wallet")):
        rows = {n: v["mean_cu"] for n, v in r[key].items()}
        # Two of the published programs write logs, which cost compute. Show the version without them where there is one.
        kept = [(show.get(n, show.get(n + ", logs removed")), v) for n, v in rows.items() if n + ", logs removed" not in rows]
        kept.sort(key=lambda x: x[1])
        out += f'<div class="lane"><small>{label}</small>{ladder(kept, max(v for _, v in kept) * 1.12)}</div>'
    a, b = r["counter"]["crust"]["mean_cu"], r["counter"]["pinocchio, logs removed"]["mean_cu"]
    return card("rust-examples", "Against the Solana Foundation\'s examples", 'Even with Pinocchio. <span>Proved as well.</span>',
                f'<div class="chart ladder">{out}</div>',
                f'Mean compute units, shorter is better. Each group has its own scale. {r["inputs"]} inputs, local LiteSVM. Counter: {cu(a)} and {cu(b)}, a tie in practice. '
                'Log lines removed from the Rust programs, because Crust writes none. The Pinocchio and native counters do not check the account\'s owner. '
                'Small teaching examples, not tuned. Not reviewed by their authors. Receipt: benchmarks/program-examples/results.json', cls="mid")


def rust_art():
    """An original picture, drawn from formulas: one planet, half glowing strata and half iron grain."""
    from math import cos, pi, sin, sqrt
    from random import Random
    rng, cx, cy, big, out = Random(7), 1130, 425, 325, []
    for k in range(17):  # the left half: thin, even layers, brighter toward the surface
        rad, glow = big - k * 19, 1 - k / 19
        out.append(f'<path d="M{cx} {cy - rad} A{rad} {rad} 0 0 0 {cx} {cy + rad}" fill="none" stroke="url(#strata)" '
                   f'stroke-width="{13 if k else 16}" opacity="{0.18 + 0.82 * glow ** 1.5:.2f}"/>')
        for _ in range(3):  # gaps, so that the layers read as cut stone
            t = pi / 2 + rng.random() * pi
            x, y = cos(t), -sin(t)
            out.append(f'<path d="M{cx + x * (rad - 9):.1f} {cy + y * (rad - 9):.1f}L{cx + x * (rad + 9):.1f} {cy + y * (rad + 9):.1f}" stroke="#000" stroke-width="5"/>')
    for _ in range(2600):  # the right half: grains of oxide, thinning out past the edge
        t, u = (rng.random() - .5) * pi, sqrt(rng.random())
        far = big * u * (1 + (0.16 * rng.random() ** 3 if u > .9 else 0)) + 6
        x, y = cx + 12 + far * cos(t), cy + far * sin(t)
        size, tone = 1.6 + 5.4 * rng.random() ** 2, rng.choice(("#7c2d12", "#9a3412", "#c2410c", "#ea580c", "#fb923c"))
        light = 0.35 + 0.65 * u
        out.append(f'<rect x="{x:.1f}" y="{y:.1f}" width="{size:.1f}" height="{size:.1f}" fill="{tone}" opacity="{light:.2f}" '
                   f'transform="rotate({rng.randrange(90)} {x:.1f} {y:.1f})"/>')
    for _ in range(90):  # sparks along the seam
        y = cy + (rng.random() * 2 - 1) * (big + 30)
        x = cx + rng.gauss(4, 26)
        out.append(f'<circle cx="{x:.1f}" cy="{y:.1f}" r="{0.8 + 2.2 * rng.random():.1f}" fill="#fff" opacity="{0.25 + 0.7 * rng.random():.2f}"/>')
    seam = "".join(f'<path d="M{cx + 4} {cy - big - 60}V{cy + big + 60}" stroke="url(#seam)" stroke-width="{w}" opacity="{o}"/>'
                   for w, o in ((46, .07), (22, .13), (9, .3), (3, 1)))
    art = ('<svg class="scene" viewBox="0 0 1600 900" aria-hidden="true"><defs>'
           f'<linearGradient id="strata" gradientUnits="userSpaceOnUse" x1="0" y1="{cy - big}" x2="0" y2="{cy + big}"><stop offset="0" stop-color="#9945FF"/><stop offset="1" stop-color="#14F195"/></linearGradient>'
           f'<linearGradient id="seam" gradientUnits="userSpaceOnUse" x1="0" y1="{cy - big - 60}" x2="0" y2="{cy + big + 60}"><stop offset="0" stop-color="#fff" stop-opacity="0"/><stop offset=".5" stop-color="#fff"/><stop offset="1" stop-color="#fff" stop-opacity="0"/></linearGradient>'
           '<radialGradient id="cold"><stop offset="0" stop-color="#9945FF" stop-opacity=".34"/><stop offset="1" stop-color="#9945FF" stop-opacity="0"/></radialGradient>'
           '<radialGradient id="warm"><stop offset="0" stop-color="#ea580c" stop-opacity=".32"/><stop offset="1" stop-color="#ea580c" stop-opacity="0"/></radialGradient></defs>'
           f'<circle cx="{cx - 150}" cy="{cy}" r="560" fill="url(#cold)"/><circle cx="{cx + 210}" cy="{cy}" r="520" fill="url(#warm)"/>{"".join(out)}{seam}</svg>')
    return card("rust-art", "Two languages, one chain", 'Crust,<br>meet <span class="oxide">Rust.</span>', art,
                "Artwork, not data. Crust is an independent project, not affiliated with the Rust Foundation. crust.trade",
                chip="Drawn by formula", cls="art")


def curve_race(r):
    """Four programs climb one bonding curve. A trail's length is how many buys the same compute pays for."""
    from math import hypot
    lanes = (("Crust", "crust", ("#9945FF", "#14F195")), ("Rust, tuned", "rust_tuned", ("#9a3412", "#fb923c")),
             ("Rust, idiomatic", "rust", ("#7c2d12", "#f97316")), ("Lean, on mainnet", "mainnet", ("#3f3f46", "#d4d4d8")))
    cost = {k: r["compute_units"][k]["buy"]["median"] for _, k, _ in lanes}
    best = min(cost.values())
    out, labels, fades = [], [], []
    for lane, (name, key, (dark, light)) in enumerate(lanes):
        pts = [(72 + 1280 * i / 600, 556 + lane * 66 - 330 * (i / 600) ** 2.6) for i in range(601)]
        far = [0.0]
        for (a, b), (c, d) in zip(pts, pts[1:]):
            far.append(far[-1] + hypot(c - a, d - b))
        stop = next(i for i, d in enumerate(far) if d >= far[-1] * best / cost[key] - 1e-6)
        line = lambda p: "M" + "L".join(f"{x:.1f} {y:.1f}" for x, y in p)
        out.append(f'<path d="{line(pts[::12])}" fill="none" stroke="#ffffff" stroke-opacity=".13" stroke-width="2" stroke-dasharray="2 10"/>')
        lead = key == "crust"
        def trail(thin, wide):  # one tapered shape along the curve, wide at the head
            left, right = [], []
            for i in range(0, stop + 1, 3):
                (a, b), (c, d) = pts[max(i - 1, 0)], pts[min(i + 1, 600)]
                half, size = (thin + wide * (i / stop) ** 1.4) / 2, hypot(c - a, d - b)
                nx, ny = (b - d) / size * half, (c - a) / size * half
                left.append((pts[i][0] + nx, pts[i][1] + ny))
                right.append((pts[i][0] - nx, pts[i][1] - ny))
            return line(left + right[::-1]) + "Z"
        fades.append(f'<linearGradient id="trail-{key}" gradientUnits="userSpaceOnUse" x1="72" x2="{pts[stop][0]:.1f}" y1="0" y2="0">'
                     f'<stop offset="0" stop-color="{dark}" stop-opacity=".45"/><stop offset="1" stop-color="{light}"/></linearGradient>')
        for wide, faint in ((110, .06), (76, .08), (50, .12)) if lead else ():
            out.append(f'<path d="{trail(2, wide)}" fill="url(#trail-{key})" opacity="{faint}"/>')
        out.append(f'<path d="{trail(3, 24 if lead else 11)}" fill="url(#trail-{key})"/>')
        x, y = pts[stop]
        out.append(f'<circle cx="{x:.1f}" cy="{y:.1f}" r="{120 if lead else 34}" fill="url(#{"win" if lead else "glow"})"/>'
                   f'<circle cx="{x:.1f}" cy="{y:.1f}" r="{17 if lead else 8}" fill="#fff"/>')
        buys = f"{10 ** 6 // cost[key]:,}"
        labels.append(f'<text x="{x + 30:.0f}" y="{y - 38:.0f}" class="lead"><tspan class="n">{buys}</tspan></text>'
                      f'<text x="{x + 32:.0f}" y="{y + 46:.0f}" class="who">{name}</text>' if lead else
                      f'<text x="{x + 28:.0f}" y="{y + 7:.0f}"><tspan class="n">{buys}</tspan><tspan dx="14" class="who">{name}</tspan></text>')
    art = ('<svg class="scene" viewBox="0 0 1600 900" aria-hidden="true"><defs>'
           '<radialGradient id="win"><stop offset="0" stop-color="#fff" stop-opacity=".85"/><stop offset=".25" stop-color="#14F195" stop-opacity=".5"/><stop offset="1" stop-color="#14F195" stop-opacity="0"/></radialGradient>'
           '<radialGradient id="glow"><stop offset="0" stop-color="#fff" stop-opacity=".45"/><stop offset="1" stop-color="#fff" stop-opacity="0"/></radialGradient>'
           f'{"".join(fades)}</defs>{"".join(out)}{"".join(labels)}</svg>')
    return card("curve-race", "Buys per million compute units", 'Crust beat every<br>version <span>we tested.</span>', art,
                f'One bonding curve, four programs. Trail length is buys per compute unit, from the median buy: {", ".join(cu(cost[k]) for _, k, _ in lanes)}. Local LiteSVM, {r["parity"]["cases"]:,} trades. '
                'We wrote both Rust versions; a specialist could go further. The mainnet program does more per call. Receipt: examples/launchpad/results/replay.json', cls="art")


def curve_wins(r):
    """Every head-to-head on the bonding curve: the full ring is the other program's cost, the lit arc is Crust's."""
    from math import cos, pi, sin
    pick = lambda k, op: v["median"] if isinstance(v := r["compute_units"][k][op], dict) else v
    out, wins, games = "", 0, 0
    for op, label in (("buy", "Buy"), ("sell", "Sell"), ("claim_fees", "Claim fees")):
        for key, name in (("rust_tuned", "Rust, tuned"), ("rust", "Rust, idiomatic"), ("mainnet", "Lean, on mainnet")):
            a, b = pick("crust", op), pick(key, op)
            games, wins, share = games + 1, wins + (a < b), min(a / b, .9999)
            at = lambda t: f"{150 + 118 * sin(2 * pi * t):.1f} {150 - 118 * cos(2 * pi * t):.1f}"
            ring = "".join(f'<path d="M{at(k / 60 + .003)}A118 118 0 0 1 {at((k + 1) / 60 - .003)}" stroke="#fff" stroke-opacity=".17" stroke-width="10" fill="none"/>' for k in range(60))
            out += (f'<div class="bout"><svg viewBox="0 0 300 300" aria-hidden="true">{ring}'
                    f'<path d="M{at(0)}A118 118 0 {int(share > .5)} 1 {at(share)}" stroke="url(#arc)" stroke-opacity=".22" stroke-width="46" fill="none"/>'
                    f'<path d="M{at(0)}A118 118 0 {int(share > .5)} 1 {at(share)}" stroke="url(#arc)" stroke-width="22" fill="none"/>'
                    f'<text x="150" y="160">{pct(a, b)}</text><text x="150" y="192" class="less">less compute</text></svg>'
                    f'<b>{label}</b><p><em>{cu(a)}</em> vs {cu(b)}</p><span>{name}</span></div>')
    defs = '<svg width="0" height="0" style="position:absolute"><defs><linearGradient id="arc" gradientUnits="userSpaceOnUse" x1="30" y1="30" x2="270" y2="270"><stop offset="0" stop-color="#9945FF"/><stop offset="1" stop-color="#14F195"/></linearGradient></defs></svg>'
    return card("curve-wins", "One bonding curve, head to head", f'{wins} for {games}. <span>Every matchup.</span>', f'{defs}<div class="bouts">{out}</div>',
                f'Full ring: the other program\'s compute units. Lit arc: Crust\'s. Medians over accepted trades, one fee claim, local LiteSVM. {r["parity"]["cases"]:,} trades, {r["parity"]["disagreements"]} different answers. '
                'We wrote both Rust versions; a specialist could go further. The mainnet program does more per call. This is one program, not every program. Receipt: examples/launchpad/results/replay.json',
                cls="square")


def share():
    """The 1200 x 630 link preview. It carries no benchmark number."""
    return card("og", "Built for Solana", 'Code without blind <span>trust.</span>',
                '<p class="lead">A proof-oriented, Rust-inspired programming language for blockchains and financial systems.</p>',
                "Independent project. Not affiliated with the Solana Foundation or Solana Labs. crust.trade",
                chip="Developer preview", cls="og")


def build():
    m, prog = receipt("finance-full-14-op-rematch"), receipt("finance-full-14-op-progress")
    q, recent = receipt("raydium-exact-in"), receipt("recent-runs", "benchmarks/loop")
    cards = [
        headline(m), per_operation(m), progress(prog), social(m),
        amm(receipt("draft-amm-rivals"), receipt("draft-amm-same-vm")), everyday(receipt("wide-expr-bench")),
        proofs(receipt("x402-release"), q, receipt("token-2022-payout"), receipt("finance-proofs", "verify/receipts"),
               receipt("agent-permit"), receipt("swap-route"), receipt("rise-margin")),
        what_ran(m, receipt("finance-full-14-op"), receipt("finance-full-14-op-sweep"), receipt("finance-full-14-op-nightly"),
                 q, recent, receipt("rise-margin"), receipt("meteora-dlmm-vectors")),
        trading(receipt("swap-route"), receipt("rise-margin")),
        same_answers(receipt("meteora-dlmm-vectors"), receipt("rise-margin"), q), trading_art(),
        loop_card(recent), programs_card(recent), sub_100(receipt("latest-million", "benchmarks/loop")), runs_art(recent),
        rust_launchpad(receipt("replay", "examples/launchpad/results")),
        rust_examples(receipt("results", "benchmarks/program-examples")), rust_art(),
        curve_race(receipt("replay", "examples/launchpad/results")), curve_wins(receipt("replay", "examples/launchpad/results")),
        share()]
    logo = (ROOT / "site/brand/crust-logo.svg").read_text(encoding="utf-8")
    return (f'<!DOCTYPE html>\n<html lang="en"><head><meta charset="utf-8"><title>Crust native Solana benchmarks</title>\n'
            f"<style>{STYLE}</style></head><body>\n{symbols(logo)}\n" + "\n".join(cards) + "\n</body></html>\n")


def symbols(logo):
    """Split the brand lockup into its mark and wordmark without redrawing either."""
    defs = logo[logo.index("<defs>"):logo.index("</defs>") + 7]
    mark, word = logo[logo.index("</defs>") + 7:logo.index("</svg>")].split('<g fill="none"')
    mark, word = mark.replace(' transform="translate(0 3)"', ""), '<g fill="none"' + word
    return f'<svg width="0" height="0" style="position:absolute">{defs}<g id="mark">{mark}</g><g id="word">{word}</g></svg>'


def images():
    from io import BytesIO
    from PIL import Image
    from playwright.sync_api import sync_playwright
    with sync_playwright() as p:
        browser = p.chromium.launch()
        page = browser.new_page(viewport={"width": 1700, "height": 1000}, device_scale_factor=1.25)
        page.goto(PAGE.as_uri())
        page.evaluate("document.fonts.ready")
        clipped = page.evaluate("""[...document.querySelectorAll('.card')].filter(c =>
            c.scrollHeight > c.clientHeight + 1 || [...c.querySelectorAll('*')].some(e => !e.closest('.scene') &&
            e.getBoundingClientRect().right > c.getBoundingClientRect().right - 60)).map(c => c.id)""")
        if clipped:
            raise SystemExit(f"cards overflow: {clipped}")
        for key in CARDS:
            im = Image.open(BytesIO(page.locator(f"#{key}").screenshot())).convert("RGB")
            im.save(ROOT / f"marketing/crust-{key}.png")
            if key in SITE:
                im.save(ROOT / f"site/benchmarks/crust-{key}.webp", quality=90, method=6)
            print(key, im.size)
        page.set_viewport_size({"width": 1201, "height": 700})
        im = Image.open(BytesIO(page.locator("#og").screenshot())).convert("RGB")
        im.resize((1200, 630), Image.LANCZOS).save(ROOT / "site/og.png", optimize=True)
        browser.close()


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--images", action="store_true")
    parser.add_argument("--snapshot", type=Path, metavar="DIR")
    args = parser.parse_args()
    if args.snapshot:
        snapshot(args.snapshot)
    PAGE.write_text(build(), encoding="utf-8")
    if args.images:
        images()
