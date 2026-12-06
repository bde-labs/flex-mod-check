from decimal import Decimal
from typing import List, NamedTuple

from .calc import GATE, pct
from .model import STEPS, InputError, Worksheet
from .waterfall import run

LATE_FEE = "late_fee"


class Finding(NamedTuple):
    check: str
    severity: str
    message: str

    def line(self, name: str) -> str:
        return "%s %s %s: %s" % (name, self.check, self.severity, self.message)


def evaluate(w: Worksheet) -> List[Finding]:
    try:
        r = run(w)
    except ValueError as exc:
        raise InputError(str(exc))
    out = [Finding("capitalization", "info", "capitalized UPB %s, MTMLTV %s percent" % (r.capitalized, r.mtmltv))]
    st = w.stated
    late = sum((a.amount for a in w.arrears if a.kind == LATE_FEE), Decimal(0))
    if "capitalized_upb" in st and st["capitalized_upb"] != r.capitalized:
        if late > 0 and st["capitalized_upb"] == r.capitalized + late:
            out.append(Finding("capitalization", "error", "a late fee was capitalized: expected %s, stated %s" % (r.capitalized, st["capitalized_upb"])))
        else:
            out.append(Finding("capitalization", "error", "capitalized_upb: expected %s, stated %s" % (r.capitalized, st["capitalized_upb"])))
    if r.mtmltv < GATE * 100:
        out.append(Finding("rate-steps", "info", "MTMLTV is below 50 percent, so there is no rate reduction"))
    out.append(Finding("rate-steps", "info", "rate %s after %d reductions (set rate %s)" % (r.rate, r.rate_steps, r.set_rate)))
    if "rate" in st and st["rate"] != r.rate:
        out.append(Finding("rate-steps", "error", "rate: expected %s, stated %s" % (r.rate, st["rate"])))
    out.append(Finding("term-steps", "info", "term %d months after %d extension steps" % (r.term, r.term_steps)))
    if "term_months" in st and st["term_months"] != r.term:
        out.append(Finding("term-steps", "error", "term_months: expected %d, stated %d" % (r.term, st["term_months"])))
    cut = pct((w.pre_pi - r.new_pi) / w.pre_pi)
    out.append(Finding("forbearance-and-target", "info", "forborne %s, interest-bearing UPB %s, P&I %s, reduction %s percent, target reached at %s" % (
        r.forborne, r.ib_upb, r.new_pi, cut, r.reached)))
    for key, got in (("forborne", r.forborne), ("interest_bearing_upb", r.ib_upb), ("new_pi", r.new_pi)):
        if key in st and st[key] != got:
            out.append(Finding("forbearance-and-target", "error", "%s: expected %s, stated %s" % (key, got, st[key])))
    if (w.delinquency < 31 and r.new_pi >= w.pre_pi) or (w.delinquency >= 31 and r.new_pi > w.pre_pi):
        out.append(Finding("forbearance-and-target", "error", "final P&I %s must be %s pre-mod P&I %s" % (r.new_pi, "below" if w.delinquency < 31 else "no more than", w.pre_pi)))
    if r.reached != "none":
        for s in st.get("steps_applied", []):
            if STEPS.index(s) > STEPS.index(r.reached):
                out.append(Finding("forbearance-and-target", "error", "step %s was applied after the target was reached at %s" % (s, r.reached)))
    for check, sev, text in r.notes:
        out.append(Finding(check, sev, text))
    return out
