import datetime
from fractions import Fraction
from typing import Dict, List, Optional, Tuple

from .model import Claimant, Finding, Project, Reserve, Stated, Worksheet
from .rules import (HB2237, SB929, Calendar, Deadline, ZERO, counted, effective_completion, fifteenth, fmt, foreclosure, monthly,
                    month_of, split)


def iso(d: datetime.date) -> str:
    return d.isoformat()


def joined(days: List[datetime.date]) -> str:
    return " or ".join(iso(d) for d in days)


def date_lines(cid: str, check: str, label: str, dl: Deadline, stated: Optional[datetime.date]) -> List[Finding]:
    out: List[Finding] = []
    shown = joined(dl.candidates)
    if dl.unclear:
        what = "rollover unclear before SB 929" if check != "day-counts" else "anniversary of a rolled last day is unclear"
        out.append(Finding(cid, "rollover" if check != "day-counts" else check, "warn", "%s: %s %s, either is accepted" % (what, label, shown)))
    elif stated is None or stated in dl.candidates:
        note = " (rolled from %s)" % iso(dl.nominal) if dl.rolled else ""
        tail = "(not stated)" if stated is None else "vs stated %s" % iso(stated)
        out.append(Finding(cid, "rollover" if dl.rolled else check, "info", "%s %s%s %s" % (label, shown, note, tail)))
    if stated is not None and stated not in dl.candidates:
        out.append(Finding(cid, check, "error", "%s %s vs stated %s" % (label, shown, iso(stated))))
    return out


def derivative(p: Project, c: Claimant, cal: Calendar, st: Stated) -> List[Finding]:
    out: List[Finding] = []
    if c.tier == "original":
        if st.notice:
            out.append(Finding(c.id, "monthly-deadlines", "warn", "notice is stated but an original contractor gives no 53.056 notice"))
        return out
    for m in c.months:
        dl = monthly(cal, fifteenth(m, 2 if p.residential else 3))
        out += date_lines(c.id, "monthly-deadlines", "notice for %s" % m, dl, st.notice.get(m))
        sent = c.notices.get(m)
        if sent is None:
            out.append(Finding(c.id, "monthly-deadlines", "warn", "no notice sent for %s" % m))
        elif sent > dl.candidates[-1]:
            out.append(Finding(c.id, "monthly-deadlines", "error", "notice for %s sent %s, after %s" % (m, iso(sent), iso(dl.candidates[-1]))))
    for m in st.notice:
        if m not in c.months:
            out.append(Finding(c.id, "monthly-deadlines", "error", "stated notice for %s, a month not worked" % m))
    return out


def start_month(p: Project) -> Optional[datetime.date]:
    days = [d for d in (p.completion, p.termination) if d is not None]
    return min(days) if days else None


def affidavit(p: Project, c: Claimant) -> Optional[datetime.date]:
    if c.retainage_done is not None:
        base = start_month(p)
        return None if base is None else fifteenth(month_of(base), 3)
    if c.tier == "original":
        base = start_month(p)
        return None if base is None else fifteenth(month_of(base), 3 if p.residential else 4)
    return fifteenth(c.last_month, 3 if p.residential else 4)


def day_counts(p: Project, c: Claimant, cal: Calendar, st: Stated, last: Optional[Deadline]) -> List[Finding]:
    name = "day-counts"
    out: List[Finding] = []
    if c.retainage_done is not None:
        due = c.retainage_done + datetime.timedelta(days=30)
        if p.termination is not None:
            due = min(due, p.termination + datetime.timedelta(days=30))
        out += date_lines(c.id, name, "retainage notice", counted(cal, due), st.dates.get("retainage_notice"))
    elif "retainage_notice" in st.dates:
        out.append(Finding(c.id, name, "error", "retainage notice is stated but the claimant has no retainage"))
    if c.affidavit_filed is not None:
        due = c.affidavit_filed + datetime.timedelta(days=5)
        out += date_lines(c.id, name, "affidavit copy", counted(cal, due), st.dates.get("affidavit_copy"))
        if last is not None and c.affidavit_filed > last.candidates[-1]:
            out.append(Finding(c.id, "monthly-deadlines", "error", "affidavit filed %s, after %s" % (iso(c.affidavit_filed), iso(last.candidates[-1]))))
    elif "affidavit_copy" in st.dates:
        out.append(Finding(c.id, name, "error", "affidavit copy is stated but no affidavit_filed date is given"))
    return out


def reserve_affidavit(p: Project, c: Claimant, cal: Calendar, st: Stated) -> List[Finding]:
    done = effective_completion(p.completion, p.completion_affidavit)
    days = [d for d in (done, p.termination) if d is not None]
    if not days:
        return [Finding(c.id, "day-counts", "warn", "no completion or termination date; reserve affidavit not computed")]
    dl = counted(cal, min(days) + datetime.timedelta(days=30))
    return date_lines(c.id, "day-counts", "reserve affidavit", dl, st.dates.get("reserve_affidavit"))


def claimant_lines(p: Project, c: Claimant, cal: Calendar, st: Stated) -> List[Finding]:
    out = derivative(p, c, cal, st)
    nominal = affidavit(p, c)
    last: Optional[Deadline] = None
    if nominal is None:
        out.append(Finding(c.id, "monthly-deadlines", "warn", "no completion or termination date; affidavit deadline not computed"))
    else:
        last = monthly(cal, nominal)
        out += date_lines(c.id, "monthly-deadlines", "affidavit", last, st.dates.get("affidavit"))
    out += day_counts(p, c, cal, st, last)
    out += reserve_affidavit(p, c, cal, st)
    if last is not None:
        out += date_lines(c.id, "day-counts", "foreclosure", foreclosure(cal, last), st.dates.get("foreclosure"))
    return out


def shares(r: Reserve, claimants: List[Claimant]) -> Tuple[Dict[str, Fraction], Fraction]:
    live = [c for c in claimants if c.qualifies]
    wage_claims = {c.id: c.amount for c in live if c.wage}
    trade_claims = {c.id: c.amount for c in live if not c.wage}
    wages, residue = split(r.held, wage_claims)
    paid = sum(wages.values(), ZERO)
    if sum(wage_claims.values(), ZERO) >= r.held:
        rest = {k: ZERO for k in trade_claims}
        residue2 = ZERO
    else:
        rest, residue2 = split(r.held - paid, trade_claims)
    out = {c.id: ZERO for c in claimants}
    out.update(wages)
    out.update(rest)
    return out, residue + residue2


def reserve_lines(r: Reserve, claimants: List[Claimant]) -> List[Finding]:
    name = "reserve"
    out: List[Finding] = []
    if r.percent is None:
        need = r.price / 10
        out.append(Finding("-", name, "info", "required fund %s (10 percent of the contract price)" % fmt(need)))
    else:
        need = r.price * r.percent / 100 / 10
        out.append(Finding("-", name, "info", "required fund %s (10 percent of the value of the work, %s percent complete)" % (fmt(need), fmt(r.percent))))
    if r.held < need:
        out.append(Finding("-", name, "error", "fund held %s is below the required %s" % (fmt(r.held), fmt(need))))
    got, residue = shares(r, claimants)
    for c in claimants:
        stated = r.payouts.get(c.id)
        if stated is None:
            out.append(Finding(c.id, name, "info", "payout %s (not stated)" % fmt(got[c.id])))
        elif stated == got[c.id]:
            out.append(Finding(c.id, name, "info", "payout %s vs stated %s" % (fmt(got[c.id]), fmt(stated))))
        else:
            out.append(Finding(c.id, name, "error", "payout %s vs stated %s" % (fmt(got[c.id]), fmt(stated))))
    if residue != 0:
        out.append(Finding("-", name, "warn", "rounding residue %s is left over; the statute gives no rule for it" % fmt(residue)))
    return out


def evaluate(ws: Worksheet) -> List[Finding]:
    p = ws.project
    if p.contract < HB2237:
        return [Finding("-", "law-version", "error", "pre-HB 2237 contract; out of scope")]
    out = [Finding("-", "law-version", "info", "HB 2237 rules apply; SB 929 weekend and holiday rollover applies from %s" % iso(SB929))]
    cal = Calendar(ws.holidays)
    empty = Stated({}, {})
    for c in ws.claimants:
        out += claimant_lines(p, c, cal, ws.stated.get(c.id, empty))
    if ws.reserve is not None:
        out += reserve_lines(ws.reserve, ws.claimants)
    return out
