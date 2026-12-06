from decimal import Decimal
from typing import List, Tuple

from .calc import GATE, MAX_TERM, STEP, ZERO, Result, curtailed_term, forbearance, met, mod_rate, pct, pi
from .model import Worksheet

THIRD_PARTY_KINDS = ("escrow_advance", "servicing_advance")
STALE_DAYS = 90


def eligible(w: Worksheet) -> Decimal:
    """Accrued interest, third-party advances paid before the effective date, and prior non-interest-bearing balances; never late fees."""
    total = ZERO
    for a in w.arrears:
        if a.kind in ("accrued_interest", "prior_nib_balance"):
            total += a.amount
        elif a.kind in THIRD_PARTY_KINDS and a.third_party and a.before_effective:
            total += a.amount
    return total


def run(w: Worksheet) -> Result:
    notes: List[Tuple[str, str, str]] = []
    cap_upb = w.pre_upb + eligible(w)
    mtmltv = cap_upb / w.value
    if (w.evaluation - w.valuation).days > STALE_DAYS:
        notes.append(("capitalization", "warn", "valuation is %d days old (more than %d)" % ((w.evaluation - w.valuation).days, STALE_DAYS)))
    floor = mod_rate(w.table, w.evaluation)
    rate = w.contract_rate
    if w.loan_type != "fixed":
        rate = max(w.contract_rate, floor)
        if w.lifetime_cap is not None:
            rate = min(rate, w.lifetime_cap)
    set_rate = rate
    term = w.remaining
    if w.curtailment:
        derived = curtailed_term(w.pre_upb, w.contract_rate, w.pre_pi)
        if derived is None or derived > MAX_TERM:
            raise ValueError("the contractual payment does not give a remaining term of 1 to 480 months")
        term = derived
        notes.append(("term-steps", "warn", "curtailment: remaining term %d months from the contractual payment; rounding of a fractional month is unspecified" % derived))
    reached = "none"
    rate_steps = term_steps = 0
    new = pi(cap_upb, rate, term)
    if met(new, w.pre_pi):
        reached = "set_rate"
    elif mtmltv >= GATE:
        while rate > floor:
            rate = max(floor, rate - STEP)
            rate_steps += 1
            new = pi(cap_upb, rate, term)
            if met(new, w.pre_pi):
                reached = "rate_reduction"
                break
    if reached == "none":
        while term < MAX_TERM:
            term += 1
            term_steps += 1
            new = pi(cap_upb, rate, term)
            if met(new, w.pre_pi):
                reached = "term_extension"
                break
    forborne = Decimal("0.00")
    if reached == "none" and mtmltv > GATE:
        cap = min(Decimal("0.3") * cap_upb, cap_upb - GATE * w.value)
        forborne, ok = forbearance(cap_upb, rate, term, w.pre_pi, cap)
        new = pi(cap_upb - forborne, rate, term)
        if ok:
            reached = "forbearance"
        else:
            notes.append(("forbearance-and-target", "info", "the forbearance cap %s was reached without meeting the target" % forborne))
    return Result(cap_upb, pct(mtmltv), set_rate, rate, rate_steps, term, term_steps, forborne, cap_upb - forborne, new, reached, notes)
