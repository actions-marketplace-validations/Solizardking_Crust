"""LIB-04: pure offline display types for documented routing/quote metadata.

Original implementation from the public field documentation catalogued in
README.md (Jupiter Swap API v2 ``/order`` and legacy Swap API v1 OpenAPI).
Display and validation only: no network, no route selection, no transaction
building, no signing, no trading.

Units are explicit everywhere. Amounts in both documented interfaces are
decimal strings of *atomic* (smallest) units; converting to a human display
value requires the mint's decimals, which the quote payload itself does not
carry -- so decimals are a required, separate input here, never guessed.
"""

from __future__ import annotations

from dataclasses import dataclass
from fractions import Fraction

BPS_DENOMINATOR = 10_000  # 1 bp = 0.01%; slippageBps range 0..10000 (v2 docs)
PERCENT_DENOMINATOR = 100


class QuoteDisplayError(ValueError):
    """Raised when quote metadata is malformed or unit-inconsistent."""


def _parse_atomic(value: object, field: str) -> int:
    """Parse a documented atomic-amount decimal string exactly."""
    if not isinstance(value, str) or not value or not value.isdigit():
        raise QuoteDisplayError(
            f"{field} must be a non-negative integer decimal string of "
            f"atomic units, got {value!r}"
        )
    return int(value)


def _check_decimals(decimals: object, field: str) -> int:
    if not isinstance(decimals, int) or isinstance(decimals, bool):
        raise QuoteDisplayError(f"{field} decimals must be an int, got {decimals!r}")
    if not 0 <= decimals <= 18:
        raise QuoteDisplayError(f"{field} decimals out of range 0..18: {decimals}")
    return decimals


@dataclass(frozen=True)
class AtomicAmount:
    """An amount in atomic units plus the decimals needed to display it."""

    mint: str
    atomic: int
    decimals: int

    def __post_init__(self) -> None:
        if not isinstance(self.mint, str) or not self.mint:
            raise QuoteDisplayError("mint must be a non-empty string")
        if not isinstance(self.atomic, int) or isinstance(self.atomic, bool):
            raise QuoteDisplayError(f"atomic amount must be int, got {self.atomic!r}")
        if self.atomic < 0:
            raise QuoteDisplayError(f"atomic amount must be >= 0, got {self.atomic}")
        _check_decimals(self.decimals, self.mint)

    @classmethod
    def from_quote_field(cls, mint: str, value: object, decimals: int) -> "AtomicAmount":
        return cls(mint=mint, atomic=_parse_atomic(value, "amount"), decimals=decimals)

    def display(self) -> str:
        """Exact decimal display string; no float rounding, ever."""
        scale = 10 ** self.decimals
        whole, frac = divmod(self.atomic, scale)
        if self.decimals == 0:
            return str(whole)
        return f"{whole}.{frac:0{self.decimals}d}".rstrip("0").rstrip(".") or "0"

    def as_fraction(self) -> Fraction:
        return Fraction(self.atomic, 10 ** self.decimals)


def bps_to_percent(bps: int) -> Fraction:
    """Basis points to percent as an exact fraction (50 bps = 1/2 %)."""
    if not isinstance(bps, int) or isinstance(bps, bool) or not 0 <= bps <= BPS_DENOMINATOR:
        raise QuoteDisplayError(f"bps must be an int in 0..10000, got {bps!r}")
    return Fraction(bps, 100)


def slippage_threshold_atomic(out_atomic: int, slippage_bps: int, swap_mode: str) -> int:
    """Recompute ``otherAmountThreshold`` for display cross-checking.

    ExactIn (the only mode Swap v2 ``/order`` documents): minimum output =
    floor(outAmount * (10000 - slippageBps) / 10000), in output atomic units.
    ExactOut (legacy v1): maximum input = ceil(inAmount * (10000 +
    slippageBps) / 10000), in input atomic units; pass the input amount.
    This recomputes a documented display field; it selects nothing.
    """
    if out_atomic < 0:
        raise QuoteDisplayError("amount must be >= 0")
    bps_to_percent(slippage_bps)  # range check
    if swap_mode == "ExactIn":
        return out_atomic * (BPS_DENOMINATOR - slippage_bps) // BPS_DENOMINATOR
    if swap_mode == "ExactOut":
        num = out_atomic * (BPS_DENOMINATOR + slippage_bps)
        return -(-num // BPS_DENOMINATOR)
    raise QuoteDisplayError(f"unknown swapMode {swap_mode!r}")


def price_impact_fraction_v1(price_impact_pct: object) -> Fraction:
    """Legacy v1 ``priceImpactPct``: decimal-string *ratio* (0.0012 = 0.12%).

    Despite the ``Pct`` suffix this is not a percentage number. The v2 docs
    mark it deprecated in favour of ``priceImpact`` (percentage points).
    """
    return _parse_decimal_fraction(price_impact_pct, "priceImpactPct")


def price_impact_fraction_v2(price_impact: object) -> Fraction:
    """Swap v2 ``priceImpact``: percentage *points* (-0.1 = -0.1%).

    Documented conversion: divide by 100 to get a decimal fraction. Mixing
    this up with the v1 ratio is a 100x display error; the two helpers are
    deliberately separate and named by interface version.
    """
    if isinstance(price_impact, bool) or not isinstance(price_impact, (int, float, str)):
        raise QuoteDisplayError(f"priceImpact must be a number, got {price_impact!r}")
    return _parse_decimal_fraction(str(price_impact), "priceImpact") / 100


def _parse_decimal_fraction(value: object, field: str) -> Fraction:
    if not isinstance(value, str) or not value:
        raise QuoteDisplayError(f"{field} must be a decimal string, got {value!r}")
    text = value.strip()
    sign = 1
    if text.startswith("-"):
        sign, text = -1, text[1:]
    whole, dot, frac = text.partition(".")
    if not whole.isdigit() or (dot and not frac.isdigit()):
        raise QuoteDisplayError(f"{field} is not a plain decimal: {value!r}")
    scale = 10 ** len(frac)
    return sign * Fraction(int(whole) * scale + (int(frac) if frac else 0), scale)


@dataclass(frozen=True)
class RouteStepDisplay:
    label: str
    input_mint: str
    output_mint: str
    in_amount: AtomicAmount
    out_amount: AtomicAmount
    percent: int | None  # share of input, whole percent (uint8, nullable in v1)
    bps: int | None      # share of input, basis points (uint16 in v1)


@dataclass(frozen=True)
class QuoteDisplay:
    """Validated, display-ready view of one documented quote payload."""

    interface: str  # "jupiter-swap-v2-order" or "jupiter-swap-v1-quote"
    input_amount: AtomicAmount
    output_amount: AtomicAmount
    other_amount_threshold: AtomicAmount
    swap_mode: str
    slippage_bps: int
    price_impact: Fraction  # decimal fraction, version-normalised
    route_plan: tuple[RouteStepDisplay, ...]

    def threshold_matches(self) -> bool:
        """True iff the payload threshold equals the documented recomputation."""
        base = (
            self.output_amount.atomic
            if self.swap_mode == "ExactIn"
            else self.input_amount.atomic
        )
        return self.other_amount_threshold.atomic == slippage_threshold_atomic(
            base, self.slippage_bps, self.swap_mode
        )

    def route_share_totals(self) -> tuple[int | None, int | None]:
        """(percent total, bps total); None when any step omits that field."""
        percents = [s.percent for s in self.route_plan]
        bps = [s.bps for s in self.route_plan]
        return (
            sum(percents) if all(p is not None for p in percents) else None,
            sum(bps) if all(b is not None for b in bps) else None,
        )


def parse_quote(
    payload: dict,
    *,
    interface: str,
    decimals_by_mint: dict[str, int],
) -> QuoteDisplay:
    """Validate a synthetic/documented-shape payload into display types.

    ``decimals_by_mint`` is mandatory provenance: neither interface returns
    mint decimals in the quote, so a display conversion without it would be
    a unit guess. Missing decimals are an error, not a default.
    """
    if interface not in ("jupiter-swap-v2-order", "jupiter-swap-v1-quote"):
        raise QuoteDisplayError(f"unknown interface {interface!r}")

    def amount(mint_field: str, amount_field: str) -> AtomicAmount:
        mint = payload.get(mint_field)
        if not isinstance(mint, str) or not mint:
            raise QuoteDisplayError(f"{mint_field} must be a non-empty string")
        if mint not in decimals_by_mint:
            raise QuoteDisplayError(
                f"no decimals provenance for mint {mint!r}; refusing to guess units"
            )
        return AtomicAmount.from_quote_field(
            mint, payload.get(amount_field), decimals_by_mint[mint]
        )

    swap_mode = payload.get("swapMode")
    if swap_mode not in ("ExactIn", "ExactOut"):
        raise QuoteDisplayError(f"swapMode must be ExactIn/ExactOut, got {swap_mode!r}")
    if interface == "jupiter-swap-v2-order" and swap_mode != "ExactIn":
        raise QuoteDisplayError("Swap v2 /order documents ExactIn only")

    slippage_bps = payload.get("slippageBps")
    bps_to_percent(slippage_bps)  # type + range check

    if interface == "jupiter-swap-v2-order":
        if "priceImpact" not in payload:
            raise QuoteDisplayError("v2 payload missing priceImpact (percentage points)")
        impact = price_impact_fraction_v2(payload["priceImpact"])
    else:
        impact = price_impact_fraction_v1(payload.get("priceImpactPct"))

    steps = []
    raw_plan = payload.get("routePlan")
    if not isinstance(raw_plan, list) or not raw_plan:
        raise QuoteDisplayError("routePlan must be a non-empty array")
    for i, step in enumerate(raw_plan):
        info = step.get("swapInfo") if isinstance(step, dict) else None
        if not isinstance(info, dict):
            raise QuoteDisplayError(f"routePlan[{i}].swapInfo missing")
        for mint in (info.get("inputMint"), info.get("outputMint")):
            if mint not in decimals_by_mint:
                raise QuoteDisplayError(
                    f"routePlan[{i}] mint {mint!r} has no decimals provenance"
                )
        percent, bps = step.get("percent"), step.get("bps")
        for name, val, hi in (("percent", percent, 100), ("bps", bps, BPS_DENOMINATOR)):
            if val is not None and (
                not isinstance(val, int) or isinstance(val, bool) or not 0 <= val <= hi
            ):
                raise QuoteDisplayError(f"routePlan[{i}].{name} out of range: {val!r}")
        steps.append(
            RouteStepDisplay(
                label=str(info.get("label", "")),
                input_mint=info["inputMint"],
                output_mint=info["outputMint"],
                in_amount=AtomicAmount.from_quote_field(
                    info["inputMint"], info.get("inAmount"),
                    decimals_by_mint[info["inputMint"]],
                ),
                out_amount=AtomicAmount.from_quote_field(
                    info["outputMint"], info.get("outAmount"),
                    decimals_by_mint[info["outputMint"]],
                ),
                percent=percent,
                bps=bps,
            )
        )

    threshold_mint_field = "outputMint" if swap_mode == "ExactIn" else "inputMint"
    return QuoteDisplay(
        interface=interface,
        input_amount=amount("inputMint", "inAmount"),
        output_amount=amount("outputMint", "outAmount"),
        other_amount_threshold=amount(threshold_mint_field, "otherAmountThreshold"),
        swap_mode=swap_mode,
        slippage_bps=slippage_bps,
        price_impact=impact,
        route_plan=tuple(steps),
    )
