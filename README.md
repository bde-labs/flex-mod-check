# flex-mod-check

Check a made-up mortgage worksheet against the five-step Flex Modification waterfall.

[![Checks](https://github.com/bde-labs/flex-mod-check/actions/workflows/checks.yml/badge.svg)](https://github.com/bde-labs/flex-mod-check/actions/workflows/checks.yml) ![Python 3.9+](https://img.shields.io/badge/python-3.9%2B-blue) ![Zero Dependencies](https://img.shields.io/badge/dependencies-none-brightgreen) ![MIT License](https://img.shields.io/badge/license-MIT-green)

## Quickstart

Run directly with `uvx` or install with `pipx` (Python 3.9+, zero dependencies):

```sh
# Run without installing. Pass a worksheet on your machine.
uvx --from git+https://github.com/bde-labs/flex-mod-check flex-mod-check path/to/worksheet.json

# Or install as a CLI command, then pass a local file
pipx install git+https://github.com/bde-labs/flex-mod-check
flex-mod-check path/to/worksheet.json

# Or clone the repository and run on a bundled sample
git clone https://github.com/bde-labs/flex-mod-check.git && cd flex-mod-check
python3 -B -m flex_mod_check samples/worksheet.json
```

`uvx` and `pipx` do not ship the bundled samples. Pass a file that already exists on your machine. After you clone the repository, `samples/worksheet.json` exits 0:

```
samples/worksheet.json capitalization info: capitalized UPB 257200.00, MTMLTV 85.73 percent
samples/worksheet.json rate-steps info: rate 7.375 after 2 reductions (set rate 7.625)
samples/worksheet.json term-steps info: term 480 months after 145 extension steps
samples/worksheet.json forbearance-and-target info: forborne 32804.47, interest-bearing UPB 224395.53, P&I 1455.99, reduction 20.00 percent, target reached at forbearance
files: 1, errors: 0, warnings: 0
```

Pass one or more `WORKSHEET.json` paths. A flag, including `--bogus`, exits 2. Exit 1 if any finding is an `error`, 0 otherwise, and 2 for bad input. Money and rates must be decimal strings, so a float literal exits 2.

An offline engineering checker and teaching aid for made-up mortgage modification worksheets that follow the five-step Flex Modification waterfall the agencies have required since Dec. 1, 2024. It is not servicing, legal or financial advice. All loans are synthetic; the rate table in each worksheet is a committed synthetic copy. Standard library only, Python 3.9 or newer, no network.

## Run

```
python3 -B -m flex_mod_check WORKSHEET.json [WORKSHEET.json ...]
bash check
```

Output is one line per finding: `<worksheet> <check-id> <severity>: <message>`, then `files: N, errors: X, warnings: W`. Exit 1 if any `error`, 0 otherwise, 2 for bad input (one stderr line `error: <file>: <reason>`; money and rates must be decimal strings, so a float literal exits 2).

## Money

P&I = B x r / (1 - (1 + r) ** -n), with r = rate / 1200, rounded half up to the cent. A payment cut counts only when the new P&I is strictly below 80 percent of the pre-modification P&I, so exactly 20.00 percent is not enough (the printed reduction is rounded to 0.01, so a worksheet can show 20.00 percent and still pass).

## Checks

1. `capitalization` (step 1): accrued interest, escrow and servicing advances paid to a third party before the effective date, and prior non-interest-bearing balances are added to the UPB; a late fee never is. MTMLTV is the capitalized UPB divided by the property value. A valuation more than 90 days old is a `warn`.
2. `rate-steps` (steps 2 and 3): a fixed loan keeps its contract rate; an ARM or step loan that is not at its final rate takes the larger of the contract rate and the modification rate in effect on the evaluation date, capped at its lifetime cap. With MTMLTV of 50 percent or more and a rate above the modification rate, the rate falls in 0.125 steps (one partial step may land on the modification rate) until the target is met.
3. `term-steps` (step 4): if the target is still missed, the term grows month by month up to 480 months until it is met. With `curtailment`, the remaining term is first derived from the pre-modification UPB, contract rate and contractual P&I (rounded up to a whole month, which the agencies do not specify, so a `warn` says so).
4. `forbearance-and-target` (step 5 and the result): only if MTMLTV is more than 50 percent and the target is still missed, the smallest whole-cent forbearance that meets the target, capped at the smaller of 30 percent of the capitalized UPB and the UPB minus 50 percent of the value. No interest accrues on the forborne part. A current borrower (under 31 days delinquent) needs a final P&I strictly below the pre-modification P&I; 31 days or more needs no more than it. A step applied after the target was reached is an `error`.

Out of scope: trial-plan timing and notices, escrow analysis, payment deferral, FHA, VA and USDA modifications, imminent-default scoring and buydown subsidy math.

## Contributing

Bug reports and sanitized fixtures are welcome. Open an [issue](https://github.com/bde-labs/flex-mod-check/issues) or start a [discussion](https://github.com/bde-labs/flex-mod-check/discussions). Run `bash check` from the repository root to verify all tests offline.
