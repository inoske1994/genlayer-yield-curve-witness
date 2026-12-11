# YieldCurveWitness

A GenLayer Intelligent Contract that records what one published yield curve did inside a window the caller fixed in advance: how many days the spread inverted, the longest unbroken inverted run with both of its end days, the first and the last inverted day, the deepest and the widest spread with their days, and the mean. All of it in whole basis points.

## What it records

A `record` fixes a calendar year, two dates and a pair of tenors, then reads the official daily Treasury par yield curve for that year:

```json
{
  "id": "2",
  "record_key": "2022|2022-01-01|2022-12-31|10 Yr|2 Yr",
  "curve": {
    "year": 2022,
    "start_day": "2022-01-01",
    "end_day": "2022-12-31",
    "long_tenor": "10 Yr",
    "short_tenor": "2 Yr",
    "observed_days": 249,
    "inverted_days": 125,
    "longest_inverted_run": 123,
    "longest_run_start_day": "2022-07-06",
    "longest_run_end_day": "2022-12-30",
    "first_inverted_day": "2022-04-01",
    "last_inverted_day": "2022-12-30",
    "min_spread_bp": -84,
    "min_spread_day": "2022-12-07",
    "max_spread_bp": 89,
    "max_spread_day": "2022-01-04",
    "mean_spread_bp": -4,
    "verdict": "INVERTED",
    "source": "ust:daily_treasury_yield_curve:2022:10 Yr-2 Yr"
  }
}
```

A spread is the long tenor minus the short tenor, in basis points, so `113` means the ten year sat 1.13 percentage points above the two year.

| Method | Question it answers | Outcomes |
| --- | --- | --- |
| `record(year, start_day, end_day, long_tenor, short_tenor)` | What did this spread do between these dates? | `INVERTED` or `NOT_INVERTED` |
| `get_record(record_id)` | What was stored for this record? | the JSON above, or `{}` |
| `count()` | How many records exist? | a number |
| `get_key(position)` | Which year, window and tenor pair sit at this position? | the record key, or an empty string |

## Why the count and the run are both stored

An inverted curve is usually discussed as a property of a period: "the curve was inverted for most of 2022". Two numbers are needed to support that kind of sentence, and each alone is misleading.

The count says how many days inverted. It cannot tell a stretch from a scatter: two days here and two days there score the same as four consecutive days at the height of a crisis. The longest run says how long the curve stayed inverted without a break, and it is the number that matches the ordinary meaning of the claim. In record `2` above the count is 125 and the longest run is 123, because two inverted days in April belonged to their own episode and the sustained stretch began on 2022-07-06. A mean spread cannot show any of this: a window that was inverted for two months and flat for ten has a similar mean to one that was mildly inverted all year.

Nothing in the verdict comes from the caller. There is no threshold parameter and no target to hit. The caller chooses the period and the pair, which is a question, and the contract derives the answer from the file. The record key carries the period and the pair, so a window cannot be quietly replaced after the fact, and the observation count sits next to the count of inverted days, so a thin window advertises itself.

## Consensus design

There is no language model in this contract. The only non deterministic step is one HTTP fetch of a static CSV file, and everything after it is string parsing and integer arithmetic.

`record` runs inside `gl.vm.run_nondet`. The leader fetches the file, keeps the rows inside the window, converts both rates on each row to basis points, computes the statistics, and returns a JSON object. The validator fetches the same file itself, repeats the whole computation, and accepts only on full equality:

```python
def validator_fn(leaders_res) -> bool:
    if not isinstance(leaders_res, gl.vm.Return):
        return False
    try:
        proposed = json.loads(leaders_res.calldata)
        checked = json.loads(leader_fn())
    except Exception:
        return False
    if not isinstance(proposed, dict):
        return False
    return proposed == checked
```

Every field is inside that comparison: the year, both days, both tenors, the observation count, the inverted count, the run length and its two ends, the first and last inverted day, the minimum and the maximum with their days, the mean, the verdict and the source name. No field is decided by the leader alone.

The arithmetic is integer arithmetic. A published rate such as `4.19` becomes `419` by splitting the string at the decimal point, so a hundredth of a percent is one basis point and the conversion is exact. Up to six decimals are read and rounded half up to two, which keeps one stray extra digit in the file from breaking the call. The spread is a subtraction of two integers, so it can be negative without any special case, and the mean is an integer sum divided by the count, which floors by definition.

Sixteen paths revert instead of writing: a year outside 1990 to 2100, a tenor that is not in the published list, a pair where the long tenor is not longer than the short one, a day that is not `YYYY-MM-DD`, a day that does not exist in the calendar, an end day that is not later than the start day, a day outside the requested year, a duplicate year and window and pair, an error status from the data host, a reply with fewer than two lines, a reply with more lines than the contract reads, a reply with no column for one of the tenors, a reply with an unexpected column layout, a window with no published observation, a window with fewer than five observations, and a rate that cannot be read as a decimal.

The five observation floor is deliberate. A curve summarised from three days is not a period, and a record that pretended otherwise would be worse than no record.

## Live runs on Studionet

Chain `61999`, contract [`0xB8735c3712707637d5656Ce43Cb432D9D6e64EF5`](https://explorer-studio.genlayer.com/address/0xB8735c3712707637d5656Ce43Cb432D9D6e64EF5), deployer `0x264465Ee4bCe6E6ba6be6c976dE8CfccA2148B09`. Every call used 0 GEN in execution mode `Normal (Full Consensus)`.

| Step | Transaction | Consensus | Result |
| --- | --- | --- | --- |
| Deploy | [`0x3edc7aee...5fbefdbe1`](https://explorer-studio.genlayer.com/tx/0x3edc7aee7a36c99007aac74fb962579f1957371c5d02c1085a29ac55fbefdbe1) | Finalized, 4 of 5 agree, none against | contract created |
| `record` 2021, full year, `10 Yr` over `2 Yr` | [`0xf5a03372...73bca868e`](https://explorer-studio.genlayer.com/tx/0xf5a03372bd75e91f443318fc7967cb26df70f533b51e65cd7869acc73bca868e) | Finalized, 3 of 5 agree, none against | record `1`, 251 observations, 0 inverted, `NOT_INVERTED` |
| `record` 2022, full year, `10 Yr` over `2 Yr` | [`0x26e156ec...d5b7068fb2b92`](https://explorer-studio.genlayer.com/tx/0x26e156ecc9e7d0ab6d440679d43d9cf20f6a3f76496bfd996fcd5b7068fb2b92) | Finalized, 4 of 5 agree, none against | record `2`, 249 observations, 125 inverted, run of 123, `INVERTED` |
| `record` 2022, full year, `30 Yr` over `10 Yr` | [`0x8aa16510...47f639c7dc`](https://explorer-studio.genlayer.com/tx/0x8aa1651083ff809c56429a854689d443f44aad4706b16a308386cd47f639c7dc) | Finalized, 4 of 5 agree, none against | record `3`, 249 observations, 18 inverted, run of 8, `INVERTED` |

The first record is the control. In 2021 the ten year sat above the two year on every one of the 251 published days, the spread never fell below 72 basis points, and the verdict is `NOT_INVERTED` with empty strings where the inverted days would go.

The second and third records cover the same year and the same dates and differ only in the pair. The ten year against the two year inverted on 125 days with a sustained run of 123. The thirty year against the ten year inverted on 18 days with a longest run of 8, first on 2022-06-13. Both statements are true of 2022, which is the reason the pair is part of the record key rather than an afterthought.

## Deploy and call

1. In [Studio](https://studio.genlayer.com), paste `contracts/yield_curve_witness.py` and deploy with `Normal (Full Consensus)`.
2. Call `record` with `2022`, `2022-01-01`, `2022-12-31`, `10 Yr`, `2 Yr`. It returns `1` after roughly 20 to 60 seconds.
3. Call `record` again with the same dates and `30 Yr`, `10 Yr`. It returns `2` and stores a different picture.
4. Read `get_record("1")`, `count()`, or `get_key(0)`.

| Argument | Rule |
| --- | --- |
| `year` | A whole number from 1990 to 2100. It selects which yearly file is read |
| `start_day`, `end_day` | `YYYY-MM-DD`, a real calendar day, both inside `year`, end later than start |
| `long_tenor` | One of `1 Mo`, `1.5 Month`, `2 Mo`, `3 Mo`, `4 Mo`, `6 Mo`, `1 Yr`, `2 Yr`, `3 Yr`, `5 Yr`, `7 Yr`, `10 Yr`, `20 Yr`, `30 Yr` |
| `short_tenor` | The same list, strictly shorter than `long_tenor` |

The year is an argument because the publisher serves one file per calendar year. Keeping both days inside that year means one call is one fetch, and it means a record can never mix two files and call the result a window.

## Tests

```
python -m venv .venv && . .venv/bin/activate
pip install -r requirements-dev.txt
python -m pytest tests/direct -q
```

29 direct mode tests, all passing on the code that is deployed. They cover the full shape of a window, a run that is shorter than the count, a curve that never inverts, a flat curve where zero is not inversion, a negative mean that floors down, rows outside the window, rows from another year, rows with a missing rate, a malformed published date, a second tenor pair, two windows of the same year, duplicate rejection, three tenor validations, the year range, a day outside the requested year, three date validations, too few observations, an error status, a reply without the tenor column, a reply without rows, a malformed rate, too many decimals, and the three views.

Two things were wrong on the way. A guard that refused windows longer than 370 days could never fire, because both days already have to fall inside one calendar year, so it was removed rather than left in as decoration. And the date converter first raised on a malformed published date, where the right behaviour is to skip that row and keep the rest of the file.

Direct mode replaces the data host with a captured CSV body. It proves the parsing, the arithmetic and the validator rule, not that five validators agree. The live table above is the evidence for the network side.

## What this does not prove

- The contract reads one publisher. If the Treasury serves a wrong file to every validator, the record preserves the wrong picture faithfully. A second official curve would close that gap and is not implemented.
- The instrument is the par yield curve, not a constant maturity series and not a traded yield. A spread computed from it is a description of the published curve, not a rate anyone could have dealt at.
- It stores one pair per record. A caller who wants the whole curve has to make one call per pair, and the records are separate facts rather than one shape.
- Inversion is defined as a strictly negative spread. A flat curve at exactly zero is not counted as inverted, and the tests pin that choice.
- The window is limited to one calendar year and needs at least five published days. A cross year window has to be recorded as two records.
- Missing days are whatever the publisher skipped. The contract does without its own market calendar and does not fill gaps, so a holiday and a data problem look the same here.
- There is no revision detection. The publisher does not normally rewrite a daily curve, but if it did, older records would keep the old numbers silently.
- One file is fetched per call. A busy year is around 250 rows and the contract refuses anything above 400 lines, so a reply that grew for some other reason would revert instead of being truncated.
- The verdict says whether the spread inverted. It says nothing about whether inversion predicts anything, and this contract takes no position on that.
- The CSV is not signed. Trust in the host rests on TLS and on the domain recorded in the source string.

More detail, including what the consensus rule cannot catch, is in [docs/CONSENSUS.md](docs/CONSENSUS.md).

## Layout

```
contracts/yield_curve_witness.py   the contract, one file, only json imported
tests/direct/                      29 direct mode tests
docs/CONSENSUS.md                  consensus rule, threat table, and its limits
requirements-dev.txt               pinned test toolchain
```

## Data

The source is the United States Department of the Treasury at `home.treasury.gov`, reading the daily Treasury par yield curve files under `/resource-center/data-chart-center/interest-rates/daily-treasury-rates.csv/<year>/all` with `type=daily_treasury_yield_curve` and `_format=csv`. Each file holds one header row and one row per published business day, with the date as `MM/DD/YYYY` and fourteen tenor columns whose names include the unit, for example `10 Yr`. The contract reads only the date and the two named columns and ignores the rest. A 2022 file holds 249 observations. The files are free to read and need no key.

MIT licensed.
