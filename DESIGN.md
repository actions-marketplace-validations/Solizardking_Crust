# Crust design system

Crust looks like a Solana cluster dashboard: pure black, thin zinc borders, one saturated purple, status pills, and a single purple call-to-action card. The structure comes from the edgenet cluster page at `edgenet.solana.com`, measured from its published CSS. The accents are Solana purple `#9945FF` and Solana green `#14F195`. The logotype is Crust's own.

Implementation: `site/tokens.css` (tokens, loaded by every page), `site/home.css` (home page), `site/edgenet.css` (the other site pages), `site/brand/*.svg` (logos). Studio carries the same tokens in `studio/studio.css`. The playground (`site/compiler.html`) keeps its desktop layout and takes only the tokens.

## Principles

1. Black first. The page is `#000`; sections sit on `#09090b`; cards go back to `#000` with a 1px border. Depth comes from borders and one purple glow, not shadows.
2. One loud thing per screen. Purple is the only saturated fill. The call-to-action card is the loudest block on the page.
3. Labels are quiet, values are loud. Labels are 11px uppercase sans in zinc. Values, hashes and numbers are monospace in white.
4. Green means verified or won, and only that. Never use green as decoration on an unverified claim.
5. Claims keep their scope sentence. Any benchmark or proof number sits next to what it covers and what it does not. Design never removes that sentence to make a block cleaner.

## Colour

| Token | Value | Use |
| --- | --- | --- |
| `--bg` / `--ink` | `#000000` | Page, cards, inputs |
| `--panel` | `#09090b` | Section surface |
| `--raised` | `#18181b` | Pills, chips, hover, code inline |
| `--line` | `#27272a` | Borders, dividers |
| `--line-strong` | `#3f3f46` | Button and pill borders |
| `--text` / `--fg` | `#fafafa` | Headings, values |
| `--muted` / `--dim` | `#a1a1aa` | Body secondary |
| `--faint` | `#71717a` | Labels, footer |
| `--purple` / `--primary` | `#9945FF` | Primary buttons, CTA card, focus ring |
| `--primary-deep` | `#6a2dbd` | Field fill inside the purple card |
| `--lav` / `--link` | `#c4a1ff` | Links on black |
| `--green` / `--ok` | `#14F195` | Verified, win, running |
| `--gold` / `--warn` | `#fbbf24` | Caveats, scope notes |
| `--coral` / `--bad` | `#f87171` | Rejected, failed |

Gradient: `linear-gradient(90deg, #9945FF, #14F195)`. Use it for the last word of a page headline and for the logomark. Nowhere else.

White text on `#9945FF` is 4.5:1, which passes for body text. Green on purple is 3.1:1, so never put green text on the purple card.

## Type

- Interface: Inter, self-hosted in `site/fonts/`, then system sans. 15px body, line-height 1.6, antialiased.
- Values and code: JetBrains Mono, self-hosted, then system monospace. 13 to 14px, tabular numerals. Ligatures stay off, so commands read exactly as typed.
- Page headline: 700, tight tracking (-0.04em), `clamp(36px, 5.6vw, 64px)`. Section heading: 700, `clamp(24px, 3vw, 34px)`.
- Label: 11px, 600, uppercase. On the home page, mono with 0.1em tracking in `--dim`. Elsewhere, Inter with 0.06em tracking in `--faint`.

## Layout

- Frame: `max-width: 1265px`, centred, 1px `--line` border on both sides, black outside.
- Padding: 32px inside the frame, 16px under 640px.
- Banner: a 32px grid (`rgba(255,255,255,.045)` lines) over a purple glow at the lower left and a green glow at the upper right, fading out at the bottom.
- Radius: 8px buttons and inputs, 12px cards and tables, 16px the call-to-action card, 999px pills.

## Components

- Status pill: 1px `--line-strong` border, 999px radius, 12px uppercase, 0.04em tracking, a 7px dot. Green variant for verified or running, with a slow 2s pulse on the dot (off for reduced motion).
- Button: 8px radius, 1px `--line-strong` border, 14px 600. Primary is `#9945FF` fill, white text, hover `brightness(1.1)`.
- Card: black, 1px border, 12px radius, 20 to 24px padding. A dashed border marks something proposed rather than shipped.
- Table: black surface, 12px radius, uppercase faint headers, 1px row borders, faint row hover.
- Call-to-action card: `#9945FF` fill, 16px radius, large soft shadow. Inside, fields are `--primary-deep`, secondary buttons are deep-purple pills, and the primary action is a white pill with uppercase 700 text.
- Byte map: one cell per program byte. Purple is built, green is matched with devnet, coral is changed. The words beside it always say the same thing.
- Key-value block: label left in faint caps, monospace value, optional Copy button right.

## Logotype

The logomark is three identical slabs stacked: layers of a program, its receipts and the independent check. Each slab is a 48 by 14 trapezoid with 14-unit chamfers, 6 units apart, filled with the purple-to-green gradient across the whole stack.

The wordmark is custom-built from one 12-unit stroke on a grid: letters 44 wide and 60 tall, 8 units between letters, 45 degree chamfers. Draw it from the SVGs; never typeset it.

The lockup puts the mark 24 units left of the wordmark, centred on cap height.

**Clearspace.** Let x be the height of one slab. Keep x clear on every side of the logomark and 2x clear on every side of the wordmark and lockup.

**Minimum size.** Logomark 16px tall. Wordmark 72px wide. Lockup 110px wide.

**Colour versions.** Gradient mark with white wordmark on dark. All white on photography or purple. All black on light. Files are in `site/brand/` and shown on `/brand.html`.

**Do not** stretch, rotate, outline, add effects, recolour, redraw or retype the marks, place them beside another project's logo (Solana's included), or use them for a token, fund or service. The logo is not derived from Solana's logo, and Crust is independent of the Solana Foundation and Solana Labs.

## Claims and honesty in the UI

- "Kernel checked" appears only beside the result that was separately verified. The exact-ELF proof badge belongs to the 880-byte transfer ELF only.
- Never compare a warm Crust run with a competitor's first run. Show program-only and full-transaction compute units separately, with ELF hashes and sizes.
- A benchmark card shows its corpus, its harness and its limits. The finance result reads as a development measurement, not a leaderboard result and not a formal proof.
- Bars start at zero.
- Never imply a connected wallet, a live compiler, a deployment or a signature where there is none. The playground says "Receipt replay", "No live compiler" and "No keys".

## Accessibility

- Focus ring: 2px `#9945FF`, 2 to 3px offset.
- Targets 44px tall for buttons on touch.
- Motion respects `prefers-reduced-motion`.
- Colour is never the only signal: pills carry words, rows carry icons or labels.

## Applying it to another surface

1. Load `tokens.css` first.
2. For a marketing page, add `edgenet.css` and put `class="site"` on `<body>`.
3. Use the inline lockup SVG in the header and `brand/favicon.svg` as the icon.
4. Keep the footer legal line: copyright, trademark and non-affiliation.
