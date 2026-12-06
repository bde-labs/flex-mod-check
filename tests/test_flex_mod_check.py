import contextlib
import copy
import io
import json
import os
import unittest
from datetime import date
from decimal import Decimal
from typing import Any, Dict, List, Tuple

from flex_mod_check.calc import Result, curtailed_term, forbearance, met, mod_rate, pi
from flex_mod_check.checks import evaluate
from flex_mod_check.cli import main
from flex_mod_check.model import InputError, Worksheet, load_worksheet
from flex_mod_check.waterfall import run

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
D = Decimal


def path(name: str) -> str:
    return os.path.join(ROOT, "samples", name)


def sample(name: str) -> Dict[str, Any]:
    with open(path(name), "rb") as fh:
        data: Dict[str, Any] = json.loads(fh.read().decode("utf-8"))
    return data


def ws(**kw: Any) -> Dict[str, Any]:
    d: Dict[str, Any] = {"agency": "fannie", "evaluation_date": "2026-11-20", "delinquency_days": 90, "loan_type": "fixed", "contract_rate": "5.000", "lifetime_cap": None,
                         "pre_mod_pi": "1000.00", "pre_mod_upb": "200000.00", "remaining_term_months": 360, "arrears": [], "property_value": "250000.00",
                         "valuation_date": "2026-10-01", "mod_rate_table": [{"effective": "2026-01-01", "rate": "5.000"}], "stated": {}}
    d.update(kw)
    return d


def build(o: Dict[str, Any]) -> Worksheet:
    return load_worksheet(json.dumps(o).encode("utf-8"))


def go(o: Dict[str, Any]) -> Result:
    return run(build(o))


def lines(o: Dict[str, Any]) -> List[str]:
    return [f.line("x") for f in evaluate(build(o))]


def has(out: List[str], text: str) -> bool:
    return any(text in x for x in out)


def run_cli(args: List[str]) -> Tuple[int, str, str]:
    out, err = io.StringIO(), io.StringIO()
    with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
        code = main(args)
    return code, out.getvalue(), err.getvalue()


def cut(r: Result, pre: str) -> Decimal:
    return ((D(pre) - r.new_pi) / D(pre) * 100).quantize(D("0.01"))


class FlexModCheckTests(unittest.TestCase):
    def test_ll2024_rate_target_5125(self) -> None:
        r = go(ws(contract_rate="7.625", pre_mod_pi="1778.43", pre_mod_upb="250000.00", remaining_term_months=335))
        self.assertEqual((r.rate, r.new_pi, cut(r, "1778.43"), r.reached, r.term_steps), (D("5.125"), D("1404.63"), D("21.02"), "rate_reduction", 0))
        self.assertEqual(pi(D(250000), D("5.250"), 335), D("1423.55"))

    def test_pi_preserves_exact_half_cent_ties(self) -> None:
        self.assertEqual(pi(D("120001.00"), D("6.000"), 1), D("120601.01"))
        self.assertEqual(pi(D("0.01"), D("0.000"), 2), D("0.01"))
        o = ws(
            contract_rate="6.000",
            pre_mod_pi="200000.00",
            pre_mod_upb="120001.00",
            remaining_term_months=1,
            property_value="400000.00",
            stated={"new_pi": "120601.01"},
        )
        r = go(o)
        self.assertEqual((r.term, r.new_pi, r.reached), (1, D("120601.01"), "set_rate"))
        self.assertEqual([f for f in evaluate(build(o)) if f.severity == "error"], [])

    def test_ll2024_term_target_473(self) -> None:
        r = go(ws(pre_mod_pi="1696.00", pre_mod_upb="280000.00", property_value="400000.00"))
        self.assertEqual((r.rate, r.term, r.new_pi, r.reached, r.forborne), (D("5.000"), 473, D("1356.45"), "term_extension", D(0)))
        self.assertEqual(pi(D(280000), D(5), 472), D("1357.37"))

    def test_ll2024_forbear_13621_26(self) -> None:
        r = go(ws(pre_mod_pi="1235.98", pre_mod_upb="218679.73", property_value="270000.00", remaining_term_months=400))
        self.assertEqual((r.term, r.forborne, r.new_pi, r.reached), (480, D("13621.26"), D("988.78"), "forbearance"))
        self.assertEqual(r.ib_upb, D("205058.47"))

    def test_ll2024_exact_20_fails_799_99(self) -> None:
        r = go(ws(pre_mod_pi="1000.00", pre_mod_upb="190017.83", property_value="250000.00", remaining_term_months=480))
        self.assertEqual((r.forborne, r.new_pi), (D("24111.44"), D("799.99")))
        self.assertEqual(pi(D("190017.83") - D("24109.81"), D(5), 480), D("800.00"))
        self.assertFalse(met(D("800.00"), D("1000.00")))
        self.assertTrue(met(D("799.99"), D("1000.00")))
        self.assertEqual(forbearance(D("190017.83"), D(5), 480, D("1000.00"), D("57005.34")), (D("24111.44"), True))

    def test_partial_increment_to_floor(self) -> None:
        o = ws(loan_type="arm_not_final", contract_rate="5.025", lifetime_cap="9.000", pre_mod_pi="1305.19", pre_mod_upb="200000.00", remaining_term_months=360)
        r = go(o)
        self.assertEqual((r.set_rate, r.rate, r.rate_steps), (D("5.025"), D("5.000"), 1))
        at_floor = pi(D("200000.00"), D("5.000"), 360)
        self.assertEqual(((D("1305.19") - at_floor) / D("1305.19") * 100).quantize(D("0.01")), D("17.74"))
        self.assertFalse(met(at_floor, D("1305.19")))
        self.assertTrue(r.term_steps > 0 and r.rate == D("5.000"))

    def test_floor_and_target_together(self) -> None:
        r = go(ws(contract_rate="5.125", pre_mod_pi="1629.98", pre_mod_upb="242664.41", property_value="300000.00"))
        self.assertEqual((r.rate, r.new_pi, cut(r, "1629.98"), r.reached, r.term_steps, r.forborne), (D("5.000"), D("1302.68"), D("20.08"), "rate_reduction", 0, D(0)))

    def test_mtmltv_66_89_not_66_69(self) -> None:
        r = go(ws(pre_mod_upb="200670.00", property_value="300000.00"))
        self.assertEqual(r.mtmltv, D("66.89"))
        self.assertNotEqual(r.mtmltv, D("66.69"))
        self.assertTrue(has(lines(ws(pre_mod_upb="200670.00", property_value="300000.00")), "MTMLTV 66.89 percent"))

    def test_gate_50_exact_rate_yes_forbear_no(self) -> None:
        r = go(ws(contract_rate="6.000", pre_mod_pi="899.33", pre_mod_upb="150000.00", property_value="300000.00"))
        self.assertEqual(r.mtmltv, D("50.00"))
        self.assertEqual((r.rate, r.rate_steps, r.term, r.forborne, r.reached), (D("5.000"), 8, 480, D(0), "none"))
        below = go(ws(contract_rate="6.000", pre_mod_pi="899.33", pre_mod_upb="150000.00", property_value="300001.00"))
        self.assertEqual((below.rate_steps, below.rate), (0, D("6.000")))
        above = go(ws(contract_rate="6.000", pre_mod_pi="899.33", pre_mod_upb="150000.00", property_value="299999.00"))
        self.assertEqual((above.rate_steps, above.reached, above.forborne), (8, "none", D("0.50")))

    def test_late_fee_capitalized_flagged(self) -> None:
        fee = {"kind": "late_fee", "amount": "500.00", "paid_to_third_party": False, "paid_before_effective": False}
        o = ws(arrears=[fee], stated={"capitalized_upb": "200500.00"})
        self.assertTrue(has(lines(o), "capitalization error: a late fee was capitalized: expected 200000.00, stated 200500.00"))
        self.assertEqual(go(o).capitalized, D("200000.00"))

    def test_mod_rate_table_nov16_2026_switch(self) -> None:
        table = [(date(2026, 10, 15), D("6.875")), (date(2026, 11, 16), D("7.375"))]
        self.assertEqual(mod_rate(table, date(2026, 11, 15)), D("6.875"))
        self.assertEqual(mod_rate(table, date(2026, 11, 16)), D("7.375"))
        o = ws(loan_type="arm_not_final", contract_rate="6.500", lifetime_cap="9.000", mod_rate_table=[{"effective": "2026-10-15", "rate": "6.875"}, {"effective": "2026-11-16", "rate": "7.375"}])
        self.assertEqual(go(dict(o, evaluation_date="2026-11-15")).set_rate, D("6.875"))
        self.assertEqual(go(dict(o, evaluation_date="2026-11-16")).set_rate, D("7.375"))

    def test_current_borrower_requires_strict_decrease(self) -> None:
        o = ws(pre_mod_pi=str(pi(D("100000.00"), D(5), 480)), pre_mod_upb="100000.00", remaining_term_months=480, property_value="400000.00")
        self.assertTrue(has(lines(dict(o, delinquency_days=10)), "forbearance-and-target error: final P&I 482.20 must be below pre-mod P&I 482.20"))
        self.assertFalse(has(lines(dict(o, delinquency_days=31)), "error"))
        self.assertFalse(has(lines(dict(o, delinquency_days=45)), "error"))

    def test_float_input_exit_2(self) -> None:
        code, out, err = run_cli([path("float.json")])
        self.assertEqual((code, out), (2, ""))
        self.assertTrue(err.startswith("error: ") and "float literal" in err)
        self.assertEqual(run_cli(["--bogus"])[0], 2)
        with self.assertRaises(InputError):
            build(ws(contract_rate="7.6255"))

    def test_cli_clean_sample_exit_0(self) -> None:
        code, out, err = run_cli([path("worksheet.json")])
        self.assertEqual((code, err), (0, ""))
        self.assertTrue(out.endswith("files: 1, errors: 0, warnings: 0" + chr(10)))
        self.assertIn("forborne 32804.47, interest-bearing UPB 224395.53, P&I 1455.99, reduction 20.00 percent, target reached at forbearance", out)

    def test_cli_bad_sample_exit_1(self) -> None:
        code, out, err = run_cli([path("bad_worksheet.json")])
        self.assertEqual((code, err), (1, ""))
        self.assertTrue(out.endswith("files: 1, errors: 3, warnings: 1" + chr(10)))
        self.assertIn("capitalization error: a late fee was capitalized: expected 257200.00, stated 257350.00", out)
        self.assertIn("capitalization warn: valuation is 172 days old (more than 90)", out)
        self.assertTrue(all(32 <= ord(c) < 127 or c == chr(10) for c in out))
        early = ws(contract_rate="7.625", pre_mod_pi="1778.43", pre_mod_upb="250000.00", remaining_term_months=335,
                   stated={"steps_applied": ["capitalize", "set_rate", "rate_reduction", "term_extension"]})
        self.assertTrue(has(lines(early), "step term_extension was applied after the target was reached at rate_reduction"))
        spoiled = copy.deepcopy(sample("worksheet.json"))
        spoiled["mod_rate_table"] = [{"effective": "2027-01-01", "rate": "5.000"}]
        with self.assertRaises(InputError):
            build(spoiled)

    def test_zero_rate_curtailment_derives_term(self) -> None:
        self.assertEqual(curtailed_term(D("120000.00"), D("0.000"), D("1000.00")), 120)
        self.assertEqual(curtailed_term(D("120000.01"), D("0.000"), D("1000.00")), 121)
        self.assertEqual(curtailed_term(D("500.00"), D("0.000"), D("1000.00")), 1)
        self.assertIsNone(curtailed_term(D("120000.00"), D("0.000"), D("0.00")))

        o = ws(
            contract_rate="0.000",
            pre_mod_upb="120000.00",
            pre_mod_pi="1000.00",
            remaining_term_months=360,
            curtailment=True,
            property_value="150000.00",
            mod_rate_table=[{"effective": "2026-01-01", "rate": "5.000"}],
        )
        r = go(o)
        self.assertEqual((r.rate, r.term, r.term_steps, r.new_pi, r.reached), (D("0.000"), 151, 31, D("794.70"), "term_extension"))
        self.assertTrue(has(lines(o), "curtailment: remaining term 120 months from the contractual payment"))

        too_long = ws(
            contract_rate="0.000",
            pre_mod_upb="500000.00",
            pre_mod_pi="1000.00",
            remaining_term_months=360,
            curtailment=True,
            property_value="600000.00",
        )
        with self.assertRaises(InputError):
            evaluate(build(too_long))

    def test_exact_integer_curtailment_term_not_rounded_up(self) -> None:
        self.assertEqual(curtailed_term(D("28812.00"), D("1.000"), D("14424.01")), 2)
        self.assertEqual(curtailed_term(D("28812.00"), D("1.000"), D("14424.00")), 3)
        self.assertEqual(curtailed_term(D("28812.00"), D("1.000"), D("14424.02")), 2)
        self.assertEqual(curtailed_term(D("1200.00"), D("12.000"), D("1212.00")), 1)
        self.assertEqual(curtailed_term(D("1200.00"), D("12.000"), D("1211.99")), 2)
        self.assertIsNone(curtailed_term(D("120000.00"), D("1.000"), D("100.00")))

        o = ws(
            contract_rate="1.000",
            pre_mod_upb="28812.00",
            pre_mod_pi="14424.01",
            remaining_term_months=360,
            curtailment=True,
            property_value="50000.00",
            mod_rate_table=[{"effective": "2026-01-01", "rate": "1.000"}],
            stated={"term_months": 3, "steps_applied": ["capitalize", "set_rate", "term_extension"]},
        )
        r = go(o)
        self.assertEqual((r.term, r.term_steps, r.reached), (3, 1, "term_extension"))
        out = lines(o)
        self.assertFalse(has(out, " error: "))
        self.assertTrue(has(out, "curtailment: remaining term 2 months from the contractual payment"))


if __name__ == "__main__":
    unittest.main()
