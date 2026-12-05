"""Texas Property Code ch. 53 deadline and reserve arithmetic, restated from the public statutes.

Sources (restated, not quoted): Property Code 53.003(e) as amended by SB 929 (eff. 2025-05-21), 53.052, 53.055,
53.056(a-1), 53.057(a-1), 53.101, 53.103, 53.104, 53.106(d), 53.158(a); Government Code 311.014(a) and 662.003(a)-(c).
"""
import datetime
from fractions import Fraction
from typing import Dict, List, NamedTuple, Optional, Set, Tuple

SB929 = datetime.date(2025, 5, 21)
HB2237 = datetime.date(2022, 1, 1)
ZERO = Fraction(0)
ONE_DAY = datetime.timedelta(days=1)


def cents(x: Fraction) -> Fraction:
    return Fraction((x * 100 + Fraction(1, 2)).__floor__(), 100)


def fmt(x: Fraction) -> str:
    n = int(cents(x) * 100)
    sign = "-" if n < 0 else ""
    return "%s%d.%02d" % (sign, abs(n) // 100, abs(n) % 100)


def nth_weekday(year: int, month: int, weekday: int, n: int) -> datetime.date:
    first = datetime.date(year, month, 1)
    return first + datetime.timedelta(days=(weekday - first.weekday()) % 7 + 7 * (n - 1))


def last_monday_may(year: int) -> datetime.date:
    d = datetime.date(year, 5, 31)
    return d - datetime.timedelta(days=d.weekday())


def state_holidays(year: int) -> Set[datetime.date]:
    """Government Code 662.003(a) national and (b) state holidays; the dates themselves, no observed days."""
    thanks = nth_weekday(year, 11, 3, 4)
    days = [(1, 1), (7, 4), (11, 11), (12, 25), (1, 19), (3, 2), (4, 21), (6, 19), (8, 27), (12, 24), (12, 26)]
    out = {datetime.date(year, m, d) for m, d in days}
    out.update([nth_weekday(year, 1, 0, 3), nth_weekday(year, 2, 0, 3), last_monday_may(year), nth_weekday(year, 9, 0, 1), thanks, thanks + ONE_DAY])
    return out


class Calendar(NamedTuple):
    extra: Set[datetime.date]

    def holiday(self, d: datetime.date) -> bool:
        return d in self.extra or d in state_holidays(d.year)

    def closed(self, d: datetime.date) -> bool:
        return d.weekday() >= 5 or self.holiday(d)

    def roll(self, d: datetime.date) -> datetime.date:
        while self.closed(d):
            d += ONE_DAY
        return d


def add_months(year: int, month: int, n: int) -> Tuple[int, int]:
    index = year * 12 + (month - 1) + n
    return index // 12, index % 12 + 1


def fifteenth(month: str, n: int) -> datetime.date:
    y, m = add_months(int(month[:4]), int(month[5:]), n)
    return datetime.date(y, m, 15)


def month_of(d: datetime.date) -> str:
    return "%04d-%02d" % (d.year, d.month)


def anniversary(d: datetime.date) -> datetime.date:
    if d.month == 2 and d.day == 29:
        return datetime.date(d.year + 1, 2, 28)
    return datetime.date(d.year + 1, d.month, d.day)


class Deadline(NamedTuple):
    nominal: datetime.date
    candidates: List[datetime.date]
    rolled: bool
    unclear: bool


def monthly(cal: Calendar, nominal: datetime.date) -> Deadline:
    """A 15th-of-the-month deadline. Before SB 929 the weekend and holiday move is unclear, so both dates are kept."""
    rolled = cal.roll(nominal)
    if rolled == nominal:
        return Deadline(nominal, [nominal], False, False)
    if nominal < SB929:
        return Deadline(nominal, [nominal, rolled], True, True)
    return Deadline(nominal, [rolled], True, False)


def counted(cal: Calendar, nominal: datetime.date) -> Deadline:
    """A period of days: always moves to the next day that is not a Saturday, Sunday or holiday."""
    rolled = cal.roll(nominal)
    return Deadline(nominal, [rolled], rolled != nominal, False)


def foreclosure(cal: Calendar, last_day: Deadline) -> Deadline:
    found: List[datetime.date] = []
    for d in last_day.candidates:
        found.append(cal.roll(anniversary(d)))
    if last_day.rolled and last_day.nominal not in last_day.candidates:
        found.append(cal.roll(anniversary(last_day.nominal)))
    found = sorted(set(found))
    return Deadline(last_day.nominal, found, len(found) > 1, len(found) > 1)


def effective_completion(completion: Optional[datetime.date], affidavit: Optional[datetime.date]) -> Optional[datetime.date]:
    if completion is not None and affidavit is not None and (affidavit - completion).days > 10:
        return affidavit
    return completion


def split(pool: Fraction, claims: Dict[str, Fraction]) -> Tuple[Dict[str, Fraction], Fraction]:
    """Pro rata shares to the cent of the pool (never above a claim); returns the shares and the rounding residue."""
    total = sum(claims.values(), ZERO)
    if total == 0:
        return {k: ZERO for k in claims}, ZERO
    if total <= pool:
        return dict(claims), ZERO
    shares = {k: cents(pool * v / total) for k, v in claims.items()}
    return shares, pool - sum(shares.values(), ZERO)
