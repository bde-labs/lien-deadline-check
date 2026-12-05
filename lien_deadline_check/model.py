import datetime
import json
import string
from fractions import Fraction
from typing import Any, Dict, List, NamedTuple, Optional, Set, Tuple

MAX_BYTES = 1000000
TIERS = ("original", "sub")
KEYS = ("notice", "affidavit", "retainage_notice", "affidavit_copy", "reserve_affidavit", "foreclosure")


class InputError(Exception):
    pass


class Finding(NamedTuple):
    claimant: str
    check: str
    severity: str
    message: str

    def line(self, name: str) -> str:
        return "%s %s %s %s: %s" % (name, self.claimant, self.check, self.severity, self.message)


class Project(NamedTuple):
    residential: bool
    contract: datetime.date
    completion: Optional[datetime.date]
    termination: Optional[datetime.date]
    completion_affidavit: Optional[datetime.date]


class Claimant(NamedTuple):
    id: str
    tier: str
    months: List[str]
    last_month: str
    retainage_done: Optional[datetime.date]
    wage: bool
    amount: Fraction
    affidavit_filed: Optional[datetime.date]
    notices: Dict[str, datetime.date]
    qualifies: bool


class Reserve(NamedTuple):
    price: Fraction
    percent: Optional[Fraction]
    held: Fraction
    payouts: Dict[str, Fraction]


class Stated(NamedTuple):
    notice: Dict[str, datetime.date]
    dates: Dict[str, datetime.date]


class Worksheet(NamedTuple):
    project: Project
    holidays: Set[datetime.date]
    claimants: List[Claimant]
    reserve: Optional[Reserve]
    stated: Dict[str, Stated]


def _no_float(text: str) -> Any:
    raise InputError("a float literal is not allowed; use a decimal string")


def _no_const(text: str) -> Any:
    raise InputError("invalid JSON constant " + text)


def show(text: str) -> str:
    return "".join(c if 32 <= ord(c) < 127 else "?" for c in text)[:40]


def obj(x: Any, what: str, req: List[str], opt: List[str]) -> Dict[str, Any]:
    if not isinstance(x, dict):
        raise InputError("%s must be an object" % what)
    for k in x:
        if k not in req and k not in opt:
            raise InputError("%s: unknown key %s" % (what, show(str(k))))
    for k in req:
        if k not in x:
            raise InputError("%s: missing key %s" % (what, k))
    return x


def text(x: Any, what: str, allowed: Tuple[str, ...]) -> str:
    if not isinstance(x, str) or x not in allowed:
        raise InputError("%s must be one of %s" % (what, ", ".join(allowed)))
    return x


def flag(x: Any, what: str) -> bool:
    if not isinstance(x, bool):
        raise InputError("%s must be true or false" % what)
    return x


def money(x: Any, what: str, zero: bool) -> Fraction:
    if not isinstance(x, str):
        raise InputError("%s must be a decimal string" % what)
    parts = x.split(".")
    ok = 1 <= len(parts) <= 2 and all(p != "" and all(c in string.digits for c in p) for p in parts)
    if not ok or len(parts[0]) > 12 or (len(parts) == 2 and len(parts[1]) > 2):
        raise InputError("%s must be a non-negative decimal string with at most 2 decimals" % what)
    value = Fraction(x)
    if value == 0 and not zero:
        raise InputError("%s must be greater than 0" % what)
    return value


def day(x: Any, what: str) -> datetime.date:
    ok = isinstance(x, str) and len(x) == 10 and x[4] == "-" and x[7] == "-"
    ok = ok and all(c in string.digits for c in x[:4] + x[5:7] + x[8:])
    if not ok:
        raise InputError("%s must be a date written YYYY-MM-DD" % what)
    try:
        d = datetime.date(int(x[:4]), int(x[5:7]), int(x[8:]))
    except ValueError:
        raise InputError("%s is not a real date" % what)
    if not 2000 <= d.year <= 2100:
        raise InputError("%s must be in the years 2000 to 2100" % what)
    return d


def month(x: Any, what: str) -> str:
    ok = isinstance(x, str) and len(x) == 7 and x[4] == "-" and all(c in string.digits for c in x[:4] + x[5:])
    if not ok or not 1 <= int(x[5:]) <= 12 or not 2000 <= int(x[:4]) <= 2100:
        raise InputError("%s must be a month written YYYY-MM" % what)
    return str(x)


def opt_day(o: Dict[str, Any], key: str, what: str) -> Optional[datetime.date]:
    return day(o[key], what + "." + key) if key in o else None


def day_list(x: Any, what: str) -> Set[datetime.date]:
    if not isinstance(x, list) or len(x) > 200:
        raise InputError("%s must be a list of at most 200 dates" % what)
    return {day(d, what + " entry") for d in x}


def month_map(x: Any, what: str) -> Dict[str, datetime.date]:
    if not isinstance(x, dict) or len(x) > 60:
        raise InputError("%s must be an object keyed by month" % what)
    return {month(k, what + " key"): day(v, what + "." + show(k)) for k, v in x.items()}


def parse_project(x: Any) -> Project:
    o = obj(x, "project", ["residential", "original_contract_date"], ["completion_date", "termination_date", "completion_affidavit_filed"])
    return Project(flag(o["residential"], "project.residential"), day(o["original_contract_date"], "project.original_contract_date"),
                   opt_day(o, "completion_date", "project"), opt_day(o, "termination_date", "project"), opt_day(o, "completion_affidavit_filed", "project"))


def parse_claimant(x: Any, i: int) -> Claimant:
    what = "claimants[%d]" % i
    o = obj(x, what, ["id", "tier", "months_worked", "last_month", "claim_amount", "notices_sent"], ["retainage", "wage_claim", "affidavit_filed", "qualifies"])
    cid = o["id"]
    if not isinstance(cid, str) or not 1 <= len(cid) <= 20 or not all(c in string.ascii_letters + string.digits + "_-" for c in cid):
        raise InputError("%s.id must be 1 to 20 letters, digits, - or _" % what)
    raw = o["months_worked"]
    if not isinstance(raw, list) or not 1 <= len(raw) <= 36:
        raise InputError("%s.months_worked must list 1 to 36 months" % what)
    months = [month(m, what + ".months_worked entry") for m in raw]
    if months != sorted(set(months)):
        raise InputError("%s.months_worked must be ascending without repeats" % what)
    last = month(o["last_month"], what + ".last_month")
    if last != months[-1]:
        raise InputError("%s.last_month must be the latest of months_worked" % what)
    done: Optional[datetime.date] = None
    if "retainage" in o:
        r = obj(o["retainage"], what + ".retainage", ["contract_completed", "amount"], [])
        done = day(r["contract_completed"], what + ".retainage.contract_completed")
        money(r["amount"], what + ".retainage.amount", False)
    return Claimant(cid, text(o["tier"], what + ".tier", TIERS), months, last, done, flag(o.get("wage_claim", False), what + ".wage_claim"),
                    money(o["claim_amount"], what + ".claim_amount", False), opt_day(o, "affidavit_filed", what),
                    month_map(o["notices_sent"], what + ".notices_sent"), flag(o.get("qualifies", True), what + ".qualifies"))


def parse_reserve(x: Any, ids: List[str]) -> Reserve:
    o = obj(x, "reserve", ["contract_price", "fund_held", "payouts"], ["percent_complete"])
    pct: Optional[Fraction] = None
    if "percent_complete" in o:
        p = o["percent_complete"]
        parts = p.split(".") if isinstance(p, str) else []
        if not parts or len(parts) > 2 or not all(q != "" and len(q) < 8 and all(c in string.digits for c in q) for q in parts) or not 0 < Fraction(p) <= 100:
            raise InputError("reserve.percent_complete must be a percent above 0 and up to 100")
        pct = Fraction(p)
    pay = o["payouts"]
    if not isinstance(pay, dict):
        raise InputError("reserve.payouts must be an object keyed by claimant id")
    for k in pay:
        if k not in ids:
            raise InputError("reserve.payouts: unknown claimant %s" % show(str(k)))
    return Reserve(money(o["contract_price"], "reserve.contract_price", False), pct, money(o["fund_held"], "reserve.fund_held", True),
                   {k: money(v, "reserve.payouts." + k, True) for k, v in pay.items()})


def parse_stated(x: Any, ids: List[str]) -> Dict[str, Stated]:
    if not isinstance(x, dict):
        raise InputError("stated must be an object keyed by claimant id")
    out: Dict[str, Stated] = {}
    for k, v in x.items():
        if k not in ids:
            raise InputError("stated: unknown claimant %s" % show(str(k)))
        o = obj(v, "stated." + k, [], list(KEYS))
        notice = month_map(o["notice"], "stated.%s.notice" % k) if "notice" in o else {}
        out[k] = Stated(notice, {n: day(o[n], "stated.%s.%s" % (k, n)) for n in KEYS[1:] if n in o})
    return out


def load_worksheet(data: bytes) -> Worksheet:
    if len(data) > MAX_BYTES:
        raise InputError("file is larger than %d bytes" % MAX_BYTES)
    try:
        raw = json.loads(data.decode("utf-8"), parse_float=_no_float, parse_constant=_no_const)
    except (UnicodeDecodeError, ValueError, RecursionError):
        raise InputError("not valid UTF-8 JSON")
    o = obj(raw, "project file", ["project", "claimants", "stated"], ["holidays", "optional_holidays", "optional_holidays_count", "reserve"])
    rows = o["claimants"]
    if not isinstance(rows, list) or not 1 <= len(rows) <= 50:
        raise InputError("claimants must list 1 to 50 claimants")
    claimants = [parse_claimant(c, i) for i, c in enumerate(rows)]
    ids = [c.id for c in claimants]
    if len(set(ids)) != len(ids):
        raise InputError("claimant ids must be unique")
    extra = day_list(o.get("holidays", []), "holidays")
    optional = day_list(o.get("optional_holidays", []), "optional_holidays")
    if flag(o.get("optional_holidays_count", False), "optional_holidays_count"):
        extra |= optional
    reserve = parse_reserve(o["reserve"], ids) if "reserve" in o else None
    return Worksheet(parse_project(o["project"]), extra, claimants, reserve, parse_stated(o["stated"], ids))
