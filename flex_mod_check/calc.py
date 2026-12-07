from datetime import date
from decimal import ROUND_CEILING, ROUND_FLOOR, ROUND_HALF_UP, Context, Decimal
from fractions import Fraction
from typing import List, NamedTuple, Optional, Tuple

CTX = Context(prec=60)
ZERO = Decimal(0)
CENT = Decimal("0.01")
STEP = Decimal("0.125")
TARGET = Decimal("0.8")
GATE = Decimal("0.5")
MAX_TERM = 480


class Result(NamedTuple):
    capitalized: Decimal
    mtmltv: Decimal
    set_rate: Decimal
    rate: Decimal
    rate_steps: int
    term: int
    term_steps: int
    forborne: Decimal
    ib_upb: Decimal
    new_pi: Decimal
    reached: str
    notes: List[Tuple[str, str, str]]


def _round_half_up_cent(num: int, den: int) -> Decimal:
    sign = -1 if num < 0 else 1
    q, rem = divmod(abs(num) * 100, den)
    if rem * 2 >= den:
        q += 1
    return Decimal(sign * q).scaleb(-2)


def pi(balance: Decimal, rate_pct: Decimal, months: int) -> Decimal:
    """Principal and interest, rounded half up to the cent: B * r / (1 - (1 + r) ** -n), r = rate / 1200."""
    if months < 1:
        raise ValueError("term must be at least one month")
    if rate_pct < 0:
        raise ValueError("rate must be non-negative")
    b_exact = Fraction(balance)
    if rate_pct == 0:
        return _round_half_up_cent(b_exact.numerator, b_exact.denominator * months)
    r_exact = Fraction(rate_pct) / 1200
    a, b = r_exact.numerator, r_exact.denominator
    u = (b + a) ** months
    v = b ** months
    return _round_half_up_cent(b_exact.numerator * a * u, b_exact.denominator * b * (u - v))


def pct(x: Decimal) -> Decimal:
    return (x * 100).quantize(CENT, rounding=ROUND_HALF_UP)


def mod_rate(table: List[Tuple[date, Decimal]], when: date) -> Decimal:
    rows = sorted((d, r) for d, r in table if d <= when)
    return rows[-1][1]


def met(new: Decimal, pre: Decimal) -> bool:
    """The target is a cut of more than 20 percent; exactly 20.00 percent is not enough."""
    return new < TARGET * pre


def curtailed_term(upb: Decimal, rate_pct: Decimal, payment: Decimal) -> Optional[int]:
    if upb <= 0 or payment <= 0 or rate_pct < 0:
        return None
    if rate_pct == 0:
        q = Fraction(upb) / Fraction(payment)
        return (q.numerator + q.denominator - 1) // q.denominator
    r_exact = Fraction(rate_pct) / 1200
    p_exact = Fraction(payment)
    interest = Fraction(upb) * r_exact
    if p_exact <= interest:
        return None
    base = Fraction(1) + r_exact
    target = p_exact / (p_exact - interest)
    if base >= target:
        return 1
    r = CTX.divide(rate_pct, Decimal(1200))
    target_dec = CTX.divide(Decimal(target.numerator), Decimal(target.denominator))
    n = CTX.divide(CTX.ln(target_dec), CTX.ln(CTX.add(Decimal(1), r)))
    m = max(2, int(n.to_integral_value(rounding=ROUND_CEILING)))
    if m <= 2000:
        power = base ** (m - 1)
        while m > 1 and power >= target:
            m -= 1
            power /= base
        power *= base
        while power < target:
            m += 1
            power *= base
    return m


def forbearance(balance: Decimal, rate_pct: Decimal, term: int, pre: Decimal, cap: Decimal) -> Tuple[Decimal, bool]:
    """Smallest whole-cent forbearance whose P&I meets the target, or the cap when none does."""
    top = int((cap * 100).to_integral_value(rounding=ROUND_FLOOR))
    if top <= 0:
        return Decimal("0.00"), False
    if not met(pi(balance - Decimal(top) / 100, rate_pct, term), pre):
        return Decimal(top) / 100, False
    lo, hi = 0, top
    while lo < hi:
        mid = (lo + hi) // 2
        if met(pi(balance - Decimal(mid) / 100, rate_pct, term), pre):
            hi = mid
        else:
            lo = mid + 1
    return Decimal(lo) / 100, True
