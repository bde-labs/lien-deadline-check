import contextlib
import copy
import datetime
import io
import json
import os
import unittest
from typing import Any, Dict, List, Optional

from lien_deadline_check.checks import evaluate, shares
from lien_deadline_check.cli import main
from lien_deadline_check.model import InputError, Worksheet, load_worksheet
from lien_deadline_check.rules import Calendar, anniversary, fmt, state_holidays

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def sample(name: str) -> Dict[str, Any]:
    with open(os.path.join(ROOT, "samples", name + ".json"), "rb") as fh:
        data: Dict[str, Any] = json.loads(fh.read().decode("utf-8"))
    return data


def build(o: Dict[str, Any]) -> Worksheet:
    return load_worksheet(json.dumps(o).encode("utf-8"))


def lines(o: Dict[str, Any]) -> List[str]:
    return [f.line("x") for f in evaluate(build(o))]


def has(out: List[str], text: str) -> bool:
    return any(text in x for x in out)


def claimant(cid: str, tier: str = "sub", months: Optional[List[str]] = None, amount: str = "1000.00", **more: Any) -> Dict[str, Any]:
    m = months or ["2026-03"]
    o: Dict[str, Any] = {"id": cid, "tier": tier, "months_worked": m, "last_month": m[-1], "claim_amount": amount, "notices_sent": {}}
    o.update(more)
    return o


def make(residential: bool, claimants: List[Dict[str, Any]], date: str = "2026-01-05", **project: Any) -> Dict[str, Any]:
    p: Dict[str, Any] = {"residential": residential, "original_contract_date": date}
    p.update(project)
    return {"project": p, "claimants": claimants, "stated": {}}


def run(args: List[str]) -> List[Any]:
    out, err = io.StringIO(), io.StringIO()
    with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
        code = main(args)
    return [code, out.getvalue(), err.getvalue()]


def d(text: str) -> datetime.date:
    return datetime.date.fromisoformat(text)


class LienDeadlineTests(unittest.TestCase):
    def test_monthly_deadlines_march_2026(self) -> None:
        home = lines(make(True, [claimant("S1")]))
        self.assertTrue(has(home, "S1 monthly-deadlines info: notice for 2026-03 2026-05-15 (not stated)"))
        self.assertTrue(has(home, "S1 monthly-deadlines info: affidavit 2026-06-15 (not stated)"))
        other = lines(make(False, [claimant("S1")]))
        self.assertTrue(has(other, "notice for 2026-03 2026-06-15 (not stated)"))
        self.assertTrue(has(other, "affidavit 2026-07-15 (not stated)"))
        o = make(True, [claimant("O1", "original")], completion_date="2026-06-10")
        self.assertTrue(has(lines(o), "O1 monthly-deadlines info: affidavit 2026-09-15 (not stated)"))
        o = make(False, [claimant("O1", "original")], completion_date="2026-06-10")
        self.assertTrue(has(lines(o), "affidavit 2026-10-15 (not stated)"))
        o["claimants"][0]["retainage"] = {"contract_completed": "2026-03-03", "amount": "5.00"}
        self.assertTrue(has(lines(o), "affidavit 2026-09-15 (not stated)"))
        o = make(True, [claimant("S1", months=["2026-03", "2026-04"], notices_sent={"2026-03": "2026-05-20", "2026-04": "2026-06-01"})])
        out = lines(o)
        self.assertTrue(has(out, "error: notice for 2026-03 sent 2026-05-20, after 2026-05-15"))
        self.assertFalse(has(out, "error: notice for 2026-04"))
        o["stated"] = {"S1": {"notice": {"2026-03": "2026-05-14", "2026-02": "2026-04-15"}}}
        out = lines(o)
        self.assertTrue(has(out, "error: notice for 2026-03 2026-05-15 vs stated 2026-05-14"))
        self.assertTrue(has(out, "error: stated notice for 2026-02, a month not worked"))
        self.assertTrue(has(lines(sample("residential_ok")), "S1 monthly-deadlines info: notice for 2026-03 2026-05-15 vs stated 2026-05-15"))

    def test_rollover_may_2026(self) -> None:
        o = make(True, [claimant("S1", months=["2026-05"])])
        self.assertTrue(has(lines(o), "S1 rollover info: affidavit 2026-08-17 (rolled from 2026-08-15) (not stated)"))
        o["stated"] = {"S1": {"affidavit": "2026-08-17"}}
        self.assertTrue(has(lines(o), "affidavit 2026-08-17 (rolled from 2026-08-15) vs stated 2026-08-17"))
        o["stated"] = {"S1": {"affidavit": "2026-08-15"}}
        self.assertTrue(has(lines(o), "error: affidavit 2026-08-17 vs stated 2026-08-15"))
        o = make(False, [claimant("S1", months=["2026-05"])])
        self.assertTrue(has(lines(o), "rollover info: notice for 2026-05 2026-08-17 (rolled from 2026-08-15)"))
        self.assertTrue(has(lines(sample("other_rollover")), "S2 rollover info: notice for 2026-05 2026-08-17 (rolled from 2026-08-15) vs stated 2026-08-17"))

    def test_double_roll_holidays(self) -> None:
        o = make(True, [claimant("S1", months=["2025-12"])])
        self.assertTrue(has(lines(o), "notice for 2025-12 2026-02-17 (rolled from 2026-02-15)"))
        o = make(True, [claimant("S1", months=["2027-11"])])
        self.assertTrue(has(lines(o), "notice for 2027-11 2028-01-18 (rolled from 2028-01-15)"))
        o = make(False, [claimant("S1", months=["2026-11"])])
        self.assertTrue(has(lines(o), "notice for 2026-11 2027-02-16 (rolled from 2027-02-15)"))
        o = make(True, [claimant("S1", months=["2025-12"])])
        o["holidays"] = ["2026-02-17"]
        self.assertTrue(has(lines(o), "notice for 2025-12 2026-02-18 (rolled from 2026-02-15)"))
        o = make(True, [claimant("S1", months=["2025-12"])])
        o["optional_holidays"] = ["2026-02-17"]
        self.assertTrue(has(lines(o), "notice for 2025-12 2026-02-17 (rolled"))
        o["optional_holidays_count"] = True
        self.assertTrue(has(lines(o), "notice for 2025-12 2026-02-18 (rolled"))
        cal = Calendar(set())
        for text in ("2026-01-01", "2026-01-19", "2026-02-16", "2026-03-02", "2026-04-21", "2026-05-25", "2026-06-19", "2026-07-04", "2026-08-27",
                     "2026-09-07", "2026-11-11", "2026-11-26", "2026-11-27", "2026-12-24", "2026-12-25", "2026-12-26"):
            self.assertTrue(cal.holiday(d(text)), text)
        self.assertEqual(len(state_holidays(2026)), 16)
        self.assertEqual(len(state_holidays(2027)), 17)
        self.assertFalse(cal.holiday(d("2026-02-17")))
        self.assertEqual(cal.roll(d("2026-12-24")), d("2026-12-28"))

    def test_pre_sb929_unclear(self) -> None:
        o = make(True, [claimant("S4", months=["2024-12"])], date="2024-11-01")
        out = lines(o)
        self.assertTrue(has(out, "S4 rollover warn: rollover unclear before SB 929: notice for 2024-12 2025-02-15 or 2025-02-18, either is accepted"))
        for text in ("2025-02-15", "2025-02-18"):
            o["stated"] = {"S4": {"notice": {"2024-12": text}}}
            self.assertFalse(has(lines(o), "error"), text)
        o["stated"] = {"S4": {"notice": {"2024-12": "2025-02-17"}}}
        self.assertTrue(has(lines(o), "error: notice for 2024-12 2025-02-15 or 2025-02-18 vs stated 2025-02-17"))
        after = lines(make(False, [claimant("S4", months=["2025-08"])]))
        self.assertTrue(has(after, "notice for 2025-08 2025-11-17 (rolled from 2025-11-15)"))
        self.assertFalse(has(after, "warn: rollover unclear"))
        self.assertTrue(has(lines(sample("pre_sb929")), "affidavit 2025-03-15 or 2025-03-17"))

    def test_day_counts(self) -> None:
        o = make(True, [claimant("S5", retainage={"contract_completed": "2026-03-03", "amount": "5.00"}, affidavit_filed="2026-07-09")], completion_date="2026-06-10")
        out = lines(o)
        self.assertTrue(has(out, "retainage notice 2026-04-02 (not stated)"))
        self.assertTrue(has(out, "affidavit copy 2026-07-14 (not stated)"))
        self.assertTrue(has(out, "reserve affidavit 2026-07-10 (not stated)"))
        o["stated"] = {"S5": {"affidavit_copy": "2026-07-16", "retainage_notice": "2026-04-02"}}
        out = lines(o)
        self.assertTrue(has(out, "S5 day-counts error: affidavit copy 2026-07-14 vs stated 2026-07-16"))
        self.assertTrue(has(out, "retainage notice 2026-04-02 vs stated 2026-04-02"))
        o["project"]["termination_date"] = "2026-02-20"
        self.assertTrue(has(lines(o), "S5 day-counts error: retainage notice 2026-03-23 vs stated 2026-04-02"))
        o = make(True, [claimant("S5")], completion_date="2026-06-10", completion_affidavit_filed="2026-06-25")
        self.assertTrue(has(lines(o), "reserve affidavit 2026-07-27 (rolled from 2026-07-25) (not stated)"))
        o["project"]["completion_affidavit_filed"] = "2026-06-20"
        self.assertTrue(has(lines(o), "reserve affidavit 2026-07-10 (not stated)"))
        o["project"]["termination_date"] = "2026-05-01"
        self.assertTrue(has(lines(o), "reserve affidavit 2026-06-01 (rolled from 2026-05-31) (not stated)"))
        o = make(True, [claimant("S5")])
        self.assertTrue(has(lines(o), "warn: no completion or termination date; reserve affidavit not computed"))
        o["stated"] = {"S5": {"retainage_notice": "2026-04-02", "affidavit_copy": "2026-07-14"}}
        out = lines(o)
        self.assertTrue(has(out, "error: retainage notice is stated but the claimant has no retainage"))
        self.assertTrue(has(out, "error: affidavit copy is stated but no affidavit_filed date is given"))
        self.assertTrue(has(lines(sample("day_counts_error")), "S5 day-counts error: affidavit copy 2026-07-14 vs stated 2026-07-16"))

    def test_foreclosure_anniversary(self) -> None:
        o = make(False, [claimant("S1", months=["2026-03"])])
        o["stated"] = {"S1": {"foreclosure": "2027-07-15"}}
        out = lines(o)
        self.assertTrue(has(out, "S1 day-counts info: foreclosure 2027-07-15 vs stated 2027-07-15"))
        o = make(False, [claimant("S1", months=["2026-04"])])
        out = lines(o)
        self.assertTrue(has(out, "S1 day-counts warn: anniversary of a rolled last day is unclear: foreclosure 2027-08-16 or 2027-08-17, either is accepted"))
        for text in ("2027-08-16", "2027-08-17"):
            o["stated"] = {"S1": {"foreclosure": text}}
            self.assertFalse(has(lines(o), "error"), text)
        o["stated"] = {"S1": {"foreclosure": "2027-08-18"}}
        self.assertTrue(has(lines(o), "error: foreclosure 2027-08-16 or 2027-08-17 vs stated 2027-08-18"))
        self.assertEqual(anniversary(d("2028-02-29")), d("2029-02-28"))
        self.assertEqual(anniversary(d("2026-07-15")), d("2027-07-15"))
        self.assertTrue(has(lines(sample("residential_ok")), "S1 day-counts info: foreclosure 2027-06-15 vs stated 2027-06-15"))

    def test_reserve_required_fund(self) -> None:
        o = make(False, [claimant("S1")])
        o["reserve"] = {"contract_price": "1250000.00", "fund_held": "125000.00", "payouts": {}}
        out = lines(o)
        self.assertTrue(has(out, "- reserve info: required fund 125000.00 (10 percent of the contract price)"))
        self.assertFalse(has(out, "error"))
        o["reserve"]["percent_complete"] = "60"
        out = lines(o)
        self.assertTrue(has(out, "required fund 75000.00 (10 percent of the value of the work, 60.00 percent complete)"))
        self.assertFalse(has(out, "error"))
        o["reserve"]["fund_held"] = "74999.99"
        self.assertTrue(has(lines(o), "- reserve error: fund held 74999.99 is below the required 75000.00"))
        for bad in ("0", "101", "x", "1.5.5", ""):
            o["reserve"]["percent_complete"] = bad
            with self.assertRaises(InputError):
                build(o)

    def test_reserve_pro_rata(self) -> None:
        def got(fund: str, wages: List[str], trades: List[str]) -> Dict[str, str]:
            rows = [claimant("W%d" % i, amount=a, wage_claim=True) for i, a in enumerate(wages)] + [claimant("T%d" % i, amount=a) for i, a in enumerate(trades)]
            o = make(False, rows)
            o["reserve"] = {"contract_price": "1000000.00", "fund_held": fund, "payouts": {}}
            ws = build(o)
            assert ws.reserve is not None
            payouts, residue = shares(ws.reserve, ws.claimants)
            res = {k: fmt(v) for k, v in payouts.items()}
            res["residue"] = fmt(residue)
            return res
        a = got("125000.00", ["8000.00", "4500.00"], ["60000.00", "45000.00", "30000.00", "15000.00"])
        self.assertEqual([a[k] for k in ("W0", "W1", "T0", "T1", "T2", "T3", "residue")], ["8000.00", "4500.00", "45000.00", "33750.00", "22500.00", "11250.00", "0.00"])
        b = got("5000.00", ["3000.00", "4500.00"], ["1000.00"])
        self.assertEqual([b[k] for k in ("W0", "W1", "T0")], ["2000.00", "3000.00", "0.00"])
        c = got("10000.00", [], ["5000.00", "5000.00", "5000.00"])
        self.assertEqual([c[k] for k in ("T0", "T1", "T2", "residue")], ["3333.33", "3333.33", "3333.33", "0.01"])
        o = make(False, [claimant("T%d" % i, amount="5000.00") for i in range(3)])
        o["reserve"] = {"contract_price": "100000.00", "fund_held": "10000.00", "payouts": {"T0": "3333.33", "T1": "3333.34", "T2": "3333.33"}}
        out = lines(o)
        self.assertTrue(has(out, "- reserve warn: rounding residue 0.01 is left over"))
        self.assertTrue(has(out, "T0 reserve info: payout 3333.33 vs stated 3333.33"))
        self.assertTrue(has(out, "T1 reserve error: payout 3333.33 vs stated 3333.34"))
        o["claimants"][2]["qualifies"] = False
        o["reserve"]["payouts"] = {"T2": "0.00"}
        out = lines(o)
        self.assertTrue(has(out, "T0 reserve info: payout 5000.00 (not stated)"))
        self.assertTrue(has(out, "T2 reserve info: payout 0.00 vs stated 0.00"))
        self.assertTrue(has(lines(sample("reserve_split")), "W2 reserve info: payout 3000.00 vs stated 3000.00"))
        o["reserve"]["payouts"] = {"ZZ": "1.00"}
        with self.assertRaises(InputError):
            build(o)

    def test_reserve_claimant_named_residue_and_wage_rounding(self) -> None:
        o = make(False, [claimant("residue", amount="5000.00")])
        o["reserve"] = {"contract_price": "50000.00", "fund_held": "5000.00", "payouts": {"residue": "5000.00"}}
        out = lines(o)
        self.assertTrue(has(out, "residue reserve info: payout 5000.00 vs stated 5000.00"))
        self.assertFalse(has(out, "reserve error"))
        self.assertFalse(has(out, "rounding residue"))

        rows = [claimant("W%d" % i, amount="5000.00", wage_claim=True) for i in range(6)] + [claimant("T0", amount="5000.00")]
        o2 = make(False, rows)
        o2["reserve"] = {"contract_price": "100000.00", "fund_held": "10000.00", "payouts": {"W0": "1666.67", "T0": "0.00"}}
        out2 = lines(o2)
        self.assertTrue(has(out2, "W0 reserve info: payout 1666.67 vs stated 1666.67"))
        self.assertTrue(has(out2, "T0 reserve info: payout 0.00 vs stated 0.00"))
        self.assertTrue(has(out2, "- reserve warn: rounding residue -0.02 is left over"))
        self.assertFalse(has(out2, "reserve error"))

        rows3 = [claimant("W%d" % i, amount="5000.00", wage_claim=True) for i in range(3)] + [claimant("T0", amount="5000.00")]
        o3 = make(False, rows3)
        o3["reserve"] = {"contract_price": "100000.00", "fund_held": "10000.00", "payouts": {"W0": "3333.33", "T0": "0.00"}}
        out3 = lines(o3)
        self.assertTrue(has(out3, "W0 reserve info: payout 3333.33 vs stated 3333.33"))
        self.assertTrue(has(out3, "T0 reserve info: payout 0.00 vs stated 0.00"))
        self.assertTrue(has(out3, "- reserve warn: rounding residue 0.01 is left over"))
        self.assertFalse(has(out3, "reserve error"))

    def test_contract_before_2022(self) -> None:
        out = lines(make(True, [claimant("S1")], date="2021-12-31"))
        self.assertEqual(out, ["x - law-version error: pre-HB 2237 contract; out of scope"])
        out = lines(make(True, [claimant("S1")], date="2022-01-01"))
        self.assertTrue(has(out, "- law-version info: HB 2237 rules apply"))
        code, text, err = run([os.path.join(ROOT, "samples", "pre2022.json")])
        self.assertEqual((code, err), (1, ""))
        self.assertTrue(text.endswith("files: 1, errors: 1, warnings: 0" + chr(10)))

    def test_cli_exit_codes(self) -> None:
        def path(n: str) -> str:
            return os.path.join(ROOT, "samples", n + ".json")

        code, out, err = run([path("residential_ok"), path("other_rollover")])
        self.assertEqual((code, err), (0, ""))
        self.assertTrue(out.endswith("files: 2, errors: 0, warnings: 0" + chr(10)))
        self.assertTrue(out.startswith(path("residential_ok") + " - law-version info:"))
        code, out, err = run([path("day_counts_error")])
        self.assertEqual(code, 1)
        self.assertTrue(out.endswith("files: 1, errors: 1, warnings: 0" + chr(10)))
        code, out, err = run([path("float")])
        self.assertEqual((code, out), (2, ""))
        self.assertTrue(err.startswith("error: ") and "a float literal is not allowed" in err)
        for args in ([], [""], ["--bogus"], [path("pre2022"), "--x"]):
            code, out, err = run(args)
            self.assertEqual((code, out, err), (2, "", "error: expected one or more project files" + chr(10)))
        code, out, err = run([path("missing")])
        self.assertEqual((code, out), (2, ""))
        self.assertTrue(err.endswith("cannot read file" + chr(10)))
        base = sample("residential_ok")
        bad: List[Any] = [{"project": {}}, dict(base, extra=1), dict(base, claimants=[]), dict(base, holidays="x"), dict(base, stated={"nobody": {}})]
        for key, value in (("claim_amount", 5), ("last_month", "2026-02"), ("tier", "other"), ("months_worked", ["2026-13"]), ("id", "a b"), ("notices_sent", {"2026-03": "2026-5-1"})):
            o = copy.deepcopy(base)
            o["claimants"][1][key] = value
            bad.append(o)
        o = copy.deepcopy(base)
        o["claimants"].append(copy.deepcopy(o["claimants"][0]))
        bad.append(o)
        o = copy.deepcopy(base)
        o["project"]["original_contract_date"] = "2026-02-30"
        bad.append(o)
        o = copy.deepcopy(base)
        o["project"]["residential"] = "yes"
        bad.append(o)
        for b in bad:
            with self.assertRaises(InputError):
                build(b)
        for data in (b"", b"[]", b"{", b"NaN", bytes([255]), b" " * 1000001):
            with self.assertRaises(InputError):
                load_worksheet(data)
