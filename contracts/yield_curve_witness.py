# { "Depends": "py-genlayer:1jb45aa8ynh2a9c9xn3b7qqh8sm5q93hwfp7jqmwsfhh8jpz09h6" }
"""YieldCurveWitness: what one published yield curve did inside a fixed window.

An inverted yield curve is a claim people make about a period, not about a day:
"the curve was inverted for most of 2022". A single snapshot cannot support that
claim, and an average spread cannot either, because a window that was inverted
for two months and flat for ten has the same mean as one that was mildly
inverted all year.

This contract records the shape of the window instead of one number. The caller
fixes one calendar year, two dates and a pair of tenors before anything is read.
The contract then fetches the official daily Treasury par yield curve for that
year, computes the spread between the two tenors on every published day inside
the window, and stores the count of inverted days, the longest unbroken inverted
run with both of its end days, the first and last inverted day, the deepest and
the widest spread with their days, and the mean.

Every stored value is an integer number of basis points or a date. Validators
re-read the same published file and must reproduce every field.
"""

from genlayer import *
import json

ENDPOINT = (
    "https://home.treasury.gov/resource-center/data-chart-center/interest-rates/"
    "daily-treasury-rates.csv/{year}/all"
    "?type=daily_treasury_yield_curve&field_tdr_date_value={year}&page&_format=csv"
)
TENORS = (
    "1 Mo",
    "1.5 Month",
    "2 Mo",
    "3 Mo",
    "4 Mo",
    "6 Mo",
    "1 Yr",
    "2 Yr",
    "3 Yr",
    "5 Yr",
    "7 Yr",
    "10 Yr",
    "20 Yr",
    "30 Yr",
)
SOURCE_PREFIX = "ust:daily_treasury_yield_curve:"
FIRST_YEAR = 1990
LAST_YEAR = 2100
MIN_OBSERVATIONS = 5
MAX_CSV_LINES = 400
MAX_READ_DIGITS = 6
MAX_FRACTION_DIGITS = 2


def _is_leap(year: int) -> bool:
    return year % 4 == 0 and (year % 100 != 0 or year % 400 == 0)


def _is_day(value: str) -> bool:
    if len(value) != 10 or value[4] != "-" or value[7] != "-":
        return False
    if not (value[0:4] + value[5:7] + value[8:10]).isdigit():
        return False
    year = int(value[0:4])
    month = int(value[5:7])
    day = int(value[8:10])
    if year < FIRST_YEAR or year > LAST_YEAR or month < 1 or month > 12 or day < 1:
        return False
    days_in_month = [31, 28, 31, 30, 31, 30, 31, 31, 30, 31, 30, 31]
    if _is_leap(year):
        days_in_month[1] = 29
    return day <= days_in_month[month - 1]


def _to_bp(value: str) -> int:
    """Turn a published rate such as 4.19 into 419 basis points.

    The file prints two decimals, so a hundredth of a percent is one basis
    point and the conversion is exact. Up to six decimals are read and rounded
    half up to two, which keeps a stray extra digit from breaking a whole call.
    """
    text = value.strip()
    if len(text) < 1 or len(text) > 15:
        raise gl.vm.UserError("a published rate is not a plain decimal: " + text)
    parts = text.split(".")
    if len(parts) > 2:
        raise gl.vm.UserError("a published rate has more than one decimal point: " + text)
    whole = parts[0]
    if len(whole) < 1 or not whole.isdigit():
        raise gl.vm.UserError("a published rate has no integer part: " + text)
    fraction = ""
    if len(parts) == 2:
        fraction = parts[1]
        if len(fraction) < 1 or len(fraction) > MAX_READ_DIGITS or not fraction.isdigit():
            raise gl.vm.UserError("a published rate has an unusable fraction: " + text)
    padding = fraction + "000000"
    read = int(whole) * 1000000 + int(padding[0:MAX_READ_DIGITS])
    return (read + 5000) // 10000


def _to_iso(value: str) -> str:
    """Turn the published 12/10/2026 into 2026-12-10, or return an empty string."""
    parts = value.split("/")
    if len(parts) != 3:
        return ""
    month = parts[0]
    day = parts[1]
    year = parts[2]
    if not (month.isdigit() and day.isdigit() and year.isdigit()):
        return ""
    if len(year) != 4 or len(month) > 2 or len(day) > 2:
        return ""
    text = year + "-" + ("0" + month)[-2:] + "-" + ("0" + day)[-2:]
    if not _is_day(text):
        return ""
    return text


def _column(header_line: str, name: str) -> int:
    cells = header_line.split(",")
    index = 0
    while index < len(cells):
        if cells[index].strip().strip('"') == name:
            return index
        index = index + 1
    return -1


def _url(year: int) -> str:
    return ENDPOINT.replace("{year}", str(year))


def _curve(
    body: str,
    year: int,
    start_day: str,
    end_day: str,
    long_tenor: str,
    short_tenor: str,
) -> dict:
    lines = []
    for raw_line in body.split(chr(10)):
        line = raw_line.strip()
        if line != "":
            lines.append(line)
    if len(lines) < 2:
        raise gl.vm.UserError("the reply has no observation rows")
    if len(lines) > MAX_CSV_LINES:
        raise gl.vm.UserError("the reply has more rows than this contract reads")

    long_index = _column(lines[0], long_tenor)
    short_index = _column(lines[0], short_tenor)
    if long_index < 0 or short_index < 0:
        raise gl.vm.UserError("the reply has no column for one of the tenors")
    if long_index > 30 or short_index > 30:
        raise gl.vm.UserError("the reply has an unexpected column layout")
    needed = long_index
    if short_index > needed:
        needed = short_index

    rows = []
    for line in lines[1:]:
        columns = line.split(",")
        if len(columns) <= needed:
            continue
        day = _to_iso(columns[0].strip())
        if day == "":
            continue
        if day[0:4] != str(year):
            continue
        if day < start_day or day > end_day:
            continue
        long_text = columns[long_index].strip()
        short_text = columns[short_index].strip()
        if long_text == "" or short_text == "":
            continue
        rows.append((day, _to_bp(long_text) - _to_bp(short_text)))

    if len(rows) == 0:
        raise gl.vm.UserError("the window has no published observation")
    if len(rows) < MIN_OBSERVATIONS:
        raise gl.vm.UserError(
            "the window has only " + str(len(rows)) + " observations, which is too few"
        )
    rows.sort()

    observed_days = len(rows)
    inverted_days = 0
    first_inverted_day = ""
    last_inverted_day = ""
    longest_run = 0
    longest_run_start = ""
    longest_run_end = ""
    run = 0
    run_start = ""
    total = 0
    lowest = rows[0][1]
    lowest_day = rows[0][0]
    highest = rows[0][1]
    highest_day = rows[0][0]

    for day, spread in rows:
        total = total + spread
        if spread < lowest:
            lowest = spread
            lowest_day = day
        if spread > highest:
            highest = spread
            highest_day = day
        if spread < 0:
            inverted_days = inverted_days + 1
            if first_inverted_day == "":
                first_inverted_day = day
            last_inverted_day = day
            run = run + 1
            if run_start == "":
                run_start = day
            if run > longest_run:
                longest_run = run
                longest_run_start = run_start
                longest_run_end = day
        else:
            run = 0
            run_start = ""

    if inverted_days > 0:
        verdict = "INVERTED"
    else:
        verdict = "NOT_INVERTED"

    return {
        "year": year,
        "start_day": start_day,
        "end_day": end_day,
        "long_tenor": long_tenor,
        "short_tenor": short_tenor,
        "observed_days": observed_days,
        "inverted_days": inverted_days,
        "longest_inverted_run": longest_run,
        "longest_run_start_day": longest_run_start,
        "longest_run_end_day": longest_run_end,
        "first_inverted_day": first_inverted_day,
        "last_inverted_day": last_inverted_day,
        "min_spread_bp": lowest,
        "min_spread_day": lowest_day,
        "max_spread_bp": highest,
        "max_spread_day": highest_day,
        "mean_spread_bp": total // observed_days,
        "verdict": verdict,
    }


class YieldCurveWitness(gl.Contract):
    next_id: u256
    records: TreeMap[str, str]
    order: DynArray[str]

    def __init__(self):
        self.next_id = u256(1)

    @gl.public.write
    def record(
        self,
        year: u32,
        start_day: str,
        end_day: str,
        long_tenor: str,
        short_tenor: str,
    ) -> str:
        wanted_year = int(year)
        if wanted_year < FIRST_YEAR or wanted_year > LAST_YEAR:
            raise gl.vm.UserError("year is outside the range this contract reads")
        if long_tenor not in TENORS:
            raise gl.vm.UserError("long_tenor is not a published tenor")
        if short_tenor not in TENORS:
            raise gl.vm.UserError("short_tenor is not a published tenor")
        long_position = TENORS.index(long_tenor)
        short_position = TENORS.index(short_tenor)
        if long_position <= short_position:
            raise gl.vm.UserError("long_tenor must be longer than short_tenor")
        if not _is_day(start_day):
            raise gl.vm.UserError("start_day must look like 2022-01-01")
        if not _is_day(end_day):
            raise gl.vm.UserError("end_day must look like 2022-12-31")
        if end_day <= start_day:
            raise gl.vm.UserError("end_day must be later than start_day")
        if start_day[0:4] != str(wanted_year) or end_day[0:4] != str(wanted_year):
            raise gl.vm.UserError("both days must fall inside the requested year")

        record_key = (
            str(wanted_year)
            + "|"
            + start_day
            + "|"
            + end_day
            + "|"
            + long_tenor
            + "|"
            + short_tenor
        )
        if self.records.get(record_key, "") != "":
            raise gl.vm.UserError("this year, window and tenor pair are already recorded")

        url = _url(wanted_year)
        source = SOURCE_PREFIX + str(wanted_year) + ":" + long_tenor + "-" + short_tenor

        def leader_fn() -> str:
            response = gl.nondet.web.get(url)
            if response.status != 200:
                raise gl.vm.UserError("the data host answered by status " + str(response.status))
            body = response.body.decode("utf-8", "replace")

            summary = _curve(body, wanted_year, start_day, end_day, long_tenor, short_tenor)
            summary["source"] = source

            return json.dumps(summary, sort_keys=True)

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

        result = json.loads(gl.vm.run_nondet(leader_fn, validator_fn))

        record_id = str(int(self.next_id))
        record = {"id": record_id, "record_key": record_key, "curve": result}
        self.records[record_key] = json.dumps(record, sort_keys=True)
        self.order.append(record_key)
        self.next_id = u256(int(self.next_id) + 1)
        return record_id

    @gl.public.view
    def get_record(self, record_id: str) -> str:
        index = record_id.strip()
        if not index.isdigit():
            return "{}"
        position = int(index) - 1
        if position < 0 or position >= len(self.order):
            return "{}"
        return self.records.get(self.order[position], "{}")

    @gl.public.view
    def count(self) -> u32:
        return len(self.order)

    @gl.public.view
    def get_key(self, position: int) -> str:
        if position < 0 or position >= len(self.order):
            return ""
        return self.order[position]
