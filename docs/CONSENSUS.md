# Consensus

This document explains what validators check, why the rule is shaped this way, and what it cannot catch.

## One rule, on every write

The contract has a single write method. `record` fetches one yearly CSV file, keeps the rows inside the window the caller fixed, converts two rates per row into integers, and stores nineteen derived values. The leader returns a JSON object. The validator repeats the entire computation from its own fetch and compares:

```python
return proposed == checked
```

That equality covers `year`, `start_day`, `end_day`, `long_tenor`, `short_tenor`, `observed_days`, `inverted_days`, `longest_inverted_run`, `longest_run_start_day`, `longest_run_end_day`, `first_inverted_day`, `last_inverted_day`, `min_spread_bp`, `min_spread_day`, `max_spread_bp`, `max_spread_day`, `mean_spread_bp`, `verdict` and `source`. No field is decided by the leader alone, and nothing is merged across nodes. State is written only after `run_nondet` returns, so a disagreement leaves no record behind.

The caller's arguments are validated before the non deterministic block runs, and the record key is built from them. A leader cannot change which year, which window or which pair it was asked about.

## Why the run length needs care

Counting inverted days is a sum. Finding the longest unbroken run is a stateful walk, and a walk is only reproducible if the order is fixed. Two nodes that iterate the same file in different orders would report the same count and different run lengths, and the difference would show up as a validator rejection with no obvious cause.

So the rows are sorted first, by day and then by spread, into a plain list of tuples. Days are unique in the file, which means the second key never decides anything and the order is total. The walk then keeps a running length, its start day, and the best pair seen so far, and every one of those is compared field by field after the fact. Nothing about the result depends on the order the file happened to use, which is the property that makes the number checkable.

The publisher writes the file newest first. Reading it in that order without sorting would produce a run of 1 for any window with a single inverted day at the top, and the contract would look broken in a way that pointed at the wrong cause.

## Integer arithmetic as a determinism boundary

The reply is text, and text has to become a number before it can be subtracted. `_to_bp` never creates a float: it splits the published string at the decimal point, pads or trims the fraction, and returns an integer count of hundredths of a percent, which is one basis point exactly. Up to six decimals are read and rounded half up to two:

```python
read = int(whole) * 1000000 + int(padding[0:MAX_READ_DIGITS])
return (read + 5000) // 10000
```

The spread is then a subtraction of two integers, so it can be negative without a sign convention to agree on, and the mean is an integer sum divided by the count, which floors by definition. Because the window is one calendar year and the year is an argument, there is no date arithmetic left in the contract at all: days arrive as `YYYY-MM-DD` strings and are compared as strings, which is the same order as the calendar for a fixed padded format.

## Why there is no model

The question is arithmetic over a printed table. A language model reading that table would paraphrase numbers instead of computing them and would add a source of disagreement between nodes. The interesting part is agreeing on one read of a published series and on the arithmetic applied to it, which is what GenLayer provides.

## Determinism boundaries

| Value | Deterministic | Under consensus |
| --- | --- | --- |
| the CSV response | no | yes, through equality of every derived field |
| the two rate columns on each row | given the response and the caller's tenors | yes |
| the spread in basis points | yes, integer subtraction | yes |
| `observed_days` | yes, counting filtered rows | yes |
| `inverted_days` | yes, counting negative spreads | yes |
| the longest run and its two ends | yes, after a total sort | yes |
| the minimum and the maximum with their days | yes, first day in sorted order wins a tie | yes |
| `mean_spread_bp` | yes, integer division that floors | yes |
| `verdict` | yes, from the counted days | yes |
| caller inputs | yes, validated before any fetch | yes, part of the record key |

## What this rule stops

| Attempted by a leader | Stopped by |
| --- | --- |
| Report an inversion that did not happen | full equality against the validator's own computation |
| Hide an inverted day | the count, the first and last day, and the run all move together, and all are compared |
| Stretch a run across a break | the run length and its two end days are recomputed and compared |
| Report a deeper low or a higher peak than the file holds | the minimum and the maximum are compared with the days they fell on |
| Summarise a different window than the one asked for | the window comes from the caller's arguments, not from the leader |
| Read a different tenor column | both tenor names are inputs and the source string records the pair |
| Return a record from an earlier call | every field is recomputed from a fresh fetch |
| Write anything when validators disagree | state is written only after `run_nondet` returns |

## What it cannot catch

One publisher is trusted. Every node reads `home.treasury.gov`. If that host served a wrong file consistently, the record would preserve the wrong picture faithfully, and consensus adds no protection, because consensus here means agreement on what the publisher said. A second official curve, for example a central bank series covering the same maturities, would close that gap and is not implemented.

The instrument is a par yield curve. It is a published description of what a par bond at each maturity would yield, not a constant maturity series and not a traded rate. A spread computed from it is a fact about that table, and reading it as a tradeable spread would be a mistake the contract cannot prevent.

One pair per record. A caller who wants the whole curve makes one call per pair, and those are separate records rather than one shape. The contract has no view that combines two records, so a comparison across pairs is the reader's job.

Ties are resolved silently by the sort. If two days share the deepest spread, the earlier day is stored as `min_spread_day`. That rule is deterministic and applied by every node, but it is a choice, and a reader who needs every day at the extreme has to go to the file.

Flat is not inverted. A spread of exactly zero is not counted as inverted, which is the strict definition and the one the tests pin. A curve that sat exactly flat for a month would be reported as `NOT_INVERTED` with a minimum of zero, which is accurate and might surprise someone using a looser definition.

The window is one calendar year, and it needs at least five published days. A window that crosses a new year has to be recorded as two records, and a record with three published days reverts rather than being written. Both limits exist so that one call is one fetch and one honest summary.

There is no revision detection. A record is a statement about the day it was written. If the publisher were to change a published value afterwards, older records would keep the old numbers without flagging anything, and the contract has no recheck method.

The file size is bounded. A busy year is around 250 rows and the contract refuses anything above 400 lines, so a reply that grew for some other reason reverts instead of being silently truncated.

The verdict is not a forecast. `INVERTED` says the spread was negative on at least one published day inside the window. Whether inversion predicts anything is a separate argument, and this contract takes no position on it.

Host trust rests on TLS. The CSV is not signed and the contract checks no signature. The source string records which series was read, not that a particular server answered.

## Why exact equality and not a tolerance

A tolerance is tempting for a number that arrives as a decimal, and it is the wrong shape here. Every value in the comparison is an integer both nodes can compute exactly from the same text, so a tolerance would only allow the leader to be approximately right, and a record would stop being reproducible from the reply. Where rounding is unavoidable it happens once, in a documented rule that every node applies to the same digits, before anything is compared.

## A note on a guard that was removed

An earlier version refused windows longer than 370 days. The rule could never fire, because both days already have to fall inside the requested calendar year, so the longest possible window is 365 days. It was removed rather than kept as decoration: a check that cannot fail reads like protection while providing none, and a reviewer should not have to work that out. The bound that does the work is the same year rule, and it is tested.
