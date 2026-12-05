# lien-deadline-check

Check made-up Texas construction lien notice, affidavit, and reserve dates from local JSON.

[![Checks](https://github.com/bde-labs/lien-deadline-check/actions/workflows/checks.yml/badge.svg)](https://github.com/bde-labs/lien-deadline-check/actions/workflows/checks.yml) ![Python 3.9+](https://img.shields.io/badge/python-3.9%2B-blue) ![Zero Dependencies](https://img.shields.io/badge/dependencies-none-brightgreen) ![MIT License](https://img.shields.io/badge/license-MIT-green)

## Quickstart

Run directly with `uvx` or install with `pipx` (Python 3.9+, zero dependencies):

```sh
# Run without installing. Pass a file on your machine.
uvx --from git+https://github.com/bde-labs/lien-deadline-check lien-deadline-check path/to/project.json

# Or install as a CLI command, then pass a local file
pipx install git+https://github.com/bde-labs/lien-deadline-check
lien-deadline-check path/to/project.json

# Or clone the repository and run the module
git clone https://github.com/bde-labs/lien-deadline-check.git && cd lien-deadline-check
python3 -B -m lien_deadline_check samples/residential_ok.json
```

A clean run of `samples/residential_ok.json` ends with:

```
samples/residential_ok.json - law-version info: HB 2237 rules apply; SB 929 weekend and holiday rollover applies from 2025-05-21
samples/residential_ok.json O1 monthly-deadlines info: affidavit 2026-09-15 vs stated 2026-09-15
samples/residential_ok.json O1 rollover info: reserve affidavit 2026-07-27 (rolled from 2026-07-25) vs stated 2026-07-27
samples/residential_ok.json O1 day-counts info: foreclosure 2027-09-15 (not stated)
samples/residential_ok.json S1 monthly-deadlines info: notice for 2026-03 2026-05-15 vs stated 2026-05-15
samples/residential_ok.json S1 monthly-deadlines info: affidavit 2026-06-15 vs stated 2026-06-15
samples/residential_ok.json S1 rollover info: reserve affidavit 2026-07-27 (rolled from 2026-07-25) vs stated 2026-07-27
samples/residential_ok.json S1 day-counts info: foreclosure 2027-06-15 vs stated 2027-06-15
files: 1, errors: 0, warnings: 0
```

This is an engineering checker on **made-up** Texas construction project calendars. It is not legal advice. It works out the lien notice and affidavit dates of Texas Property Code chapter 53 for contracts dated on or after January 1, 2022, applies the weekend and holiday rollover, counts the day-based deadlines, finds the foreclosure anniversary and splits the 10 percent reserve, then flags a stated date or payout that does not match. The statutes are restated, not copied: Property Code 53.003(e) as amended by SB 929 (effective 2025-05-21), 53.052, 53.055, 53.056(a-1), 53.057(a-1), 53.101, 53.103, 53.104, 53.106(d), 53.158(a) and Government Code 662.003 and 311.014. Python 3 standard library only, no network, no files written.

## Use

    python3 -B -m lien_deadline_check PROJECT_FILE [PROJECT_FILE ...]
    bash check

A project file is JSON (see `samples/`). Dates are `YYYY-MM-DD`, months `YYYY-MM`, money a decimal string, percent a decimal string. A float literal, an unknown key or a bad date exits 2. Output is one line per finding, `<file> <claimant> <check-id> <severity>: <expected> vs <stated>`, with `-` for project-level lines, then `files: N, errors: X, warnings: W`. Exit 0 with no `error`, 1 with at least one, 2 for bad input or usage. A stated value that is absent prints the computed one with `(not stated)`.

## Checks

- `law-version`: a contract dated before 2022-01-01 is an `error` (pre-HB 2237, out of scope) and nothing else runs.
- `monthly-deadlines`: notice for each worked month = the 15th of the 2nd (residential) or 3rd (other) month after it; affidavit = the 15th of the 3rd (residential) or 4th (other) month after the last worked month. An original contractor uses the completion (or earlier termination) month. A claimant with retainage uses the 3rd month after the original contract's completion month. A notice sent or an affidavit filed after the deadline is an `error`.
- `rollover`: a deadline on a Saturday, Sunday or holiday moves to the next day that is none of those, repeating. The holidays are the Government Code 662.003(a) and (b) days computed by rule (not a table), the dates themselves with no observed days, plus `holidays` dates; `optional_holidays` dates count only when `optional_holidays_count` is true. For a 15th-of-month deadline before 2025-05-21 the move is unclear, so a `warn` gives both dates and either is accepted.
- `day-counts`: retainage notice = the earlier of 30 days after the claimant's contract ends and 30 days after the original contract is terminated; affidavit copy = 5 days after filing; reserve affidavit = 30 days after the earliest of completion and termination, where completion is the completion affidavit date when that was filed more than 10 days late; foreclosure = the first anniversary of the last day to file the affidavit. Day counts always roll. When the last day was rolled, a `warn` gives both the anniversary of the rolled day and the anniversary of the nominal day rolled again.
- `reserve`: required fund = 10 percent of the contract price, or 10 percent of the value of the work (percent complete times price); a smaller `fund_held` is an `error`. Wage claimants share the held fund pro rata, up to their claims, then other qualifying claimants share the rest. Shares round half up to the cent; a `warn` states any residue because the statute gives no rule for it.

## Open facts and the choices made here

Whether optional holidays count is an input flag. Pre-SB 929 rollover and the foreclosure date after a rolled last day are reported, not decided. A February 29 anniversary becomes February 28. `qualifies` (default true) marks which claimants share the reserve. Out of scope: pre-2022 contracts, homestead formalities, bond claims, lien waiver forms, pay application math, title premiums and closing prorations.

## Contributing

Bug reports and sanitized fixtures are welcome. Open an [issue](https://github.com/bde-labs/lien-deadline-check/issues) or start a [discussion](https://github.com/bde-labs/lien-deadline-check/discussions). Run `bash check` from the repository root to verify all tests offline.
