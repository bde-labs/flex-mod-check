import json
from datetime import date
from decimal import Decimal, InvalidOperation
from typing import Any, Dict, List, NamedTuple, Optional, Tuple

MAX_BYTES = 1000000
AGENCIES = ("fannie", "freddie")
LOAN_TYPES = ("fixed", "arm_not_final", "step_not_final")
KINDS = ("accrued_interest", "escrow_advance", "servicing_advance", "prior_nib_balance", "late_fee")
STEPS = ("capitalize", "set_rate", "rate_reduction", "term_extension", "forbearance")
DIGITS = "0123456789"


class InputError(Exception):
    pass


class Arrear(NamedTuple):
    kind: str
    amount: Decimal
    third_party: bool
    before_effective: bool


class Worksheet(NamedTuple):
    agency: str
    evaluation: date
    delinquency: int
    loan_type: str
    contract_rate: Decimal
    lifetime_cap: Optional[Decimal]
    pre_pi: Decimal
    pre_upb: Decimal
    remaining: int
    curtailment: bool
    arrears: List[Arrear]
    value: Decimal
    valuation: date
    table: List[Tuple[date, Decimal]]
    stated: Dict[str, Any]


def _no_float(text: str) -> Any:
    raise InputError("a float literal is not allowed; use a decimal string")


def _no_const(text: str) -> Any:
    raise InputError("invalid JSON constant " + text)


def parse_bytes(data: bytes) -> Any:
    if len(data) > MAX_BYTES:
        raise InputError("file is larger than 1000000 bytes")
    try:
        text = data.decode("utf-8")
    except UnicodeDecodeError:
        raise InputError("not valid UTF-8")
    try:
        return json.loads(text, parse_float=_no_float, parse_constant=_no_const)
    except ValueError:
        raise InputError("invalid JSON")
    except RecursionError:
        raise InputError("invalid JSON")


def keys(obj: Any, names: List[str], where: str, optional: Optional[List[str]] = None) -> Dict[str, Any]:
    if not isinstance(obj, dict):
        raise InputError(where + " must be an object")
    allowed = set(names) | set(optional or [])
    for k in obj:
        if k not in allowed:
            raise InputError(where + ": unknown key " + str(k))
    for k in names:
        if k not in obj:
            raise InputError(where + ": missing key " + k)
    return obj


def whole(v: Any, where: str, low: int, high: int) -> int:
    if isinstance(v, bool) or not isinstance(v, int) or v < low or v > high:
        raise InputError("%s must be a whole number from %d to %d" % (where, low, high))
    return v


def flag(v: Any, where: str) -> bool:
    if not isinstance(v, bool):
        raise InputError(where + " must be true or false")
    return v


def money(v: Any, where: str, places: int = 2) -> Decimal:
    if not isinstance(v, str) or not v or len(v) > 20:
        raise InputError(where + " must be a decimal string")
    parts = v.split(".")
    if len(parts) > 2 or not all(p and all(c in DIGITS for c in p) for p in parts):
        raise InputError(where + " must be a decimal string")
    if len(parts) == 2 and len(parts[1]) > places:
        raise InputError("%s has more than %d decimal places" % (where, places))
    try:
        return Decimal(v)
    except InvalidOperation:
        raise InputError(where + " must be a decimal string")


def rate(v: Any, where: str) -> Decimal:
    r = money(v, where, 3)
    if r > 25:
        raise InputError(where + " must be at most 25")
    return r


def day(v: Any, where: str) -> date:
    if not isinstance(v, str) or len(v) != 10 or v[4] != "-" or v[7] != "-":
        raise InputError(where + " must be a date YYYY-MM-DD")
    try:
        d = date(int(v[0:4]), int(v[5:7]), int(v[8:10]))
    except ValueError:
        raise InputError(where + " must be a real date YYYY-MM-DD")
    if d.year < 1990 or d.year > 2040:
        raise InputError(where + " must be between 1990 and 2040")
    return d


def load_arrear(raw: Any, n: int) -> Arrear:
    w = "arrears[%d]" % n
    a = keys(raw, ["kind", "amount", "paid_to_third_party", "paid_before_effective"], w)
    if a["kind"] not in KINDS:
        raise InputError(w + ".kind must be one of " + ", ".join(KINDS))
    return Arrear(a["kind"], money(a["amount"], w + ".amount"), flag(a["paid_to_third_party"], w + ".paid_to_third_party"), flag(a["paid_before_effective"], w + ".paid_before_effective"))


def load_stated(raw: Any) -> Dict[str, Any]:
    s = keys(raw, [], "stated", ["capitalized_upb", "rate", "term_months", "forborne", "interest_bearing_upb", "new_pi", "steps_applied"])
    out: Dict[str, Any] = {}
    for k in ("capitalized_upb", "forborne", "interest_bearing_upb", "new_pi"):
        if k in s:
            out[k] = money(s[k], "stated " + k)
    if "rate" in s:
        out["rate"] = rate(s["rate"], "stated rate")
    if "term_months" in s:
        out["term_months"] = whole(s["term_months"], "stated term_months", 1, 1000)
    if "steps_applied" in s:
        steps = s["steps_applied"]
        if not isinstance(steps, list) or len(steps) > 10 or any(x not in STEPS for x in steps):
            raise InputError("stated.steps_applied must be a list of " + ", ".join(STEPS))
        out["steps_applied"] = list(steps)
    return out


def load_worksheet(data: bytes) -> Worksheet:
    r = keys(parse_bytes(data), ["agency", "evaluation_date", "delinquency_days", "loan_type", "contract_rate", "lifetime_cap", "pre_mod_pi", "pre_mod_upb",
                                 "remaining_term_months", "arrears", "property_value", "valuation_date", "mod_rate_table", "stated"], "worksheet", ["curtailment"])
    if r["agency"] not in AGENCIES or r["loan_type"] not in LOAN_TYPES:
        raise InputError("agency must be fannie or freddie and loan_type fixed, arm_not_final or step_not_final")
    arrears_raw = r["arrears"]
    table_raw = r["mod_rate_table"]
    if not isinstance(arrears_raw, list) or len(arrears_raw) > 50 or not isinstance(table_raw, list) or not 1 <= len(table_raw) <= 100:
        raise InputError("arrears must be a list of at most 50 and mod_rate_table a list of 1 to 100")
    table = []
    for i, t in enumerate(table_raw):
        row = keys(t, ["effective", "rate"], "mod_rate_table[%d]" % i)
        table.append((day(row["effective"], "mod_rate_table.effective"), rate(row["rate"], "mod_rate_table.rate")))
    evaluation = day(r["evaluation_date"], "evaluation_date")
    if not any(d <= evaluation for d, _ in table):
        raise InputError("mod_rate_table has no row in effect on evaluation_date")
    cap = None if r["lifetime_cap"] is None else rate(r["lifetime_cap"], "lifetime_cap")
    value = money(r["property_value"], "property_value")
    pre_pi, pre_upb = money(r["pre_mod_pi"], "pre_mod_pi"), money(r["pre_mod_upb"], "pre_mod_upb")
    if value <= 0 or pre_pi <= 0 or pre_upb <= 0:
        raise InputError("property_value, pre_mod_pi and pre_mod_upb must be above zero")
    return Worksheet(r["agency"], evaluation, whole(r["delinquency_days"], "delinquency_days", 0, 3650), r["loan_type"], rate(r["contract_rate"], "contract_rate"), cap,
                     pre_pi, pre_upb, whole(r["remaining_term_months"], "remaining_term_months", 1, 480), flag(r.get("curtailment", False), "curtailment"),
                     [load_arrear(x, i) for i, x in enumerate(arrears_raw)], value, day(r["valuation_date"], "valuation_date"), table, load_stated(r["stated"]))
