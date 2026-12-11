import json

CONTRACT = "contracts/yield_curve_witness.py"
PATTERN = r".*home\.treasury\.gov.*"

HEADER = (
    'Date,"1 Mo","1.5 Month","2 Mo","3 Mo","4 Mo","6 Mo","1 Yr","2 Yr","3 Yr",'
    '"5 Yr","7 Yr","10 Yr","20 Yr","30 Yr"'
)
ORDER = [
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
]


def rate(bp):
    return str(bp // 100) + "." + ("0" + str(bp % 100))[-2:]


def row(mdyt, rates):
    cells = []
    for tenor in ORDER:
        if tenor in rates:
            cells.append(rate(rates[tenor]))
        else:
            cells.append("1.00")
    return mdyt + "," + ",".join(cells)


def as_mdyt(iso):
    return iso[5:7] + "/" + iso[8:10] + "/" + iso[0:4]


def spread_rows(pairs, long_bp=400):
    """Build rows where 10 Yr sits at long_bp + spread and 2 Yr sits at long_bp."""
    lines = []
    for iso, spread in pairs:
        lines.append(row(as_mdyt(iso), {"10 Yr": long_bp + spread, "2 Yr": long_bp}))
    return lines


def tamper(line, tenor, value):
    cells = line.split(",")
    cells[1 + ORDER.index(tenor)] = value
    return ",".join(cells)


def make_csv(lines):
    return "\r\n".join([HEADER] + lines) + "\r\n"


JANUARY = [
    ("2022-01-03", 50),
    ("2022-01-04", 40),
    ("2022-01-05", -10),
    ("2022-01-06", -20),
    ("2022-01-07", -30),
    ("2022-01-10", 5),
    ("2022-01-11", -1),
    ("2022-01-12", 60),
    ("2022-01-13", 55),
    ("2022-01-14", 70),
]


def install(direct_vm, body=None, status=200):
    direct_vm.clear_mocks()
    text = make_csv(spread_rows(JANUARY)) if body is None else body
    direct_vm.mock_web(PATTERN, {"method": "GET", "status": status, "body": text})


def january(direct_vm, direct_deploy):
    contract = direct_deploy(CONTRACT)
    install(direct_vm)
    return contract, contract.record(2022, "2022-01-01", "2022-01-31", "10 Yr", "2 Yr")


def test_records_the_shape_of_the_window(direct_vm, direct_deploy):
    contract, record_id = january(direct_vm, direct_deploy)
    assert record_id == "1"

    stored = json.loads(contract.get_record("1"))
    assert stored["record_key"] == "2022|2022-01-01|2022-01-31|10 Yr|2 Yr"
    curve = stored["curve"]
    assert curve["year"] == 2022
    assert curve["long_tenor"] == "10 Yr"
    assert curve["short_tenor"] == "2 Yr"
    assert curve["observed_days"] == 10
    assert curve["inverted_days"] == 4
    assert curve["longest_inverted_run"] == 3
    assert curve["longest_run_start_day"] == "2022-01-05"
    assert curve["longest_run_end_day"] == "2022-01-07"
    assert curve["first_inverted_day"] == "2022-01-05"
    assert curve["last_inverted_day"] == "2022-01-11"
    assert curve["min_spread_bp"] == -30
    assert curve["min_spread_day"] == "2022-01-07"
    assert curve["max_spread_bp"] == 70
    assert curve["max_spread_day"] == "2022-01-14"
    assert curve["mean_spread_bp"] == 21
    assert curve["verdict"] == "INVERTED"
    assert curve["source"] == "ust:daily_treasury_yield_curve:2022:10 Yr-2 Yr"


def test_the_longest_run_is_not_the_same_as_the_count(direct_vm, direct_deploy):
    contract = direct_deploy(CONTRACT)
    pairs = [
        ("2022-02-01", -5),
        ("2022-02-02", -5),
        ("2022-02-03", -5),
        ("2022-02-04", 5),
        ("2022-02-07", -5),
        ("2022-02-08", 5),
        ("2022-02-09", -5),
        ("2022-02-10", -5),
    ]
    install(direct_vm, make_csv(spread_rows(pairs)))
    contract.record(2022, "2022-02-01", "2022-02-28", "10 Yr", "2 Yr")

    curve = json.loads(contract.get_record("1"))["curve"]
    assert curve["observed_days"] == 8
    assert curve["inverted_days"] == 6
    assert curve["longest_inverted_run"] == 3
    assert curve["longest_run_start_day"] == "2022-02-01"
    assert curve["longest_run_end_day"] == "2022-02-03"
    assert curve["first_inverted_day"] == "2022-02-01"
    assert curve["last_inverted_day"] == "2022-02-10"


def test_a_curve_that_never_inverts(direct_vm, direct_deploy):
    contract = direct_deploy(CONTRACT)
    pairs = [
        ("2022-03-01", 30),
        ("2022-03-02", 25),
        ("2022-03-03", 20),
        ("2022-03-04", 15),
        ("2022-03-07", 10),
    ]
    install(direct_vm, make_csv(spread_rows(pairs)))
    contract.record(2022, "2022-03-01", "2022-03-31", "10 Yr", "2 Yr")

    curve = json.loads(contract.get_record("1"))["curve"]
    assert curve["inverted_days"] == 0
    assert curve["longest_inverted_run"] == 0
    assert curve["longest_run_start_day"] == ""
    assert curve["longest_run_end_day"] == ""
    assert curve["first_inverted_day"] == ""
    assert curve["last_inverted_day"] == ""
    assert curve["min_spread_bp"] == 10
    assert curve["max_spread_bp"] == 30
    assert curve["verdict"] == "NOT_INVERTED"


def test_a_flat_curve_is_not_inverted(direct_vm, direct_deploy):
    contract = direct_deploy(CONTRACT)
    pairs = [("2022-04-0" + str(n), 0) for n in (1, 4, 5, 6, 7)]
    install(direct_vm, make_csv(spread_rows(pairs)))
    contract.record(2022, "2022-04-01", "2022-04-30", "10 Yr", "2 Yr")

    curve = json.loads(contract.get_record("1"))["curve"]
    assert curve["observed_days"] == 5
    assert curve["inverted_days"] == 0
    assert curve["min_spread_bp"] == 0
    assert curve["max_spread_bp"] == 0
    assert curve["verdict"] == "NOT_INVERTED"


def test_a_negative_mean_floors_down(direct_vm, direct_deploy):
    contract = direct_deploy(CONTRACT)
    pairs = [
        ("2022-05-02", -1),
        ("2022-05-03", -1),
        ("2022-05-04", -1),
        ("2022-05-05", -1),
        ("2022-05-06", -2),
    ]
    install(direct_vm, make_csv(spread_rows(pairs)))
    contract.record(2022, "2022-05-01", "2022-05-31", "10 Yr", "2 Yr")

    curve = json.loads(contract.get_record("1"))["curve"]
    assert curve["mean_spread_bp"] == -2


def test_rows_outside_the_window_are_ignored(direct_vm, direct_deploy):
    contract = direct_deploy(CONTRACT)
    pairs = [
        ("2022-01-03", 50),
        ("2022-01-04", -20),
        ("2022-01-05", 30),
        ("2022-01-06", 25),
        ("2022-01-07", 20),
        ("2022-02-01", -99),
        ("2022-02-02", -99),
    ]
    install(direct_vm, make_csv(spread_rows(pairs)))
    contract.record(2022, "2022-01-01", "2022-01-31", "10 Yr", "2 Yr")

    curve = json.loads(contract.get_record("1"))["curve"]
    assert curve["observed_days"] == 5
    assert curve["min_spread_bp"] == -20
    assert curve["max_spread_bp"] == 50


def test_rows_from_another_year_are_ignored(direct_vm, direct_deploy):
    contract = direct_deploy(CONTRACT)
    pairs = [
        ("2022-01-03", 20),
        ("2022-01-04", 30),
        ("2021-01-05", -80),
        ("2022-01-05", 40),
        ("2023-01-06", -80),
        ("2022-01-06", 10),
        ("2022-01-07", 15),
    ]
    lines = spread_rows(pairs)
    install(direct_vm, make_csv(lines))
    contract.record(2022, "2022-01-01", "2022-01-31", "10 Yr", "2 Yr")

    curve = json.loads(contract.get_record("1"))["curve"]
    assert curve["observed_days"] == 5
    assert curve["inverted_days"] == 0
    assert curve["min_spread_bp"] == 10


def test_rows_without_a_rate_are_skipped(direct_vm, direct_deploy):
    contract = direct_deploy(CONTRACT)
    pairs = [
        ("2022-01-03", 20),
        ("2022-01-04", -20),
        ("2022-01-05", 10),
        ("2022-01-06", 0),
        ("2022-01-07", 5),
        ("2022-01-10", 15),
    ]
    lines = spread_rows(pairs)
    lines[1] = tamper(lines[1], "2 Yr", "")
    install(direct_vm, make_csv(lines))
    contract.record(2022, "2022-01-01", "2022-01-31", "10 Yr", "2 Yr")

    curve = json.loads(contract.get_record("1"))["curve"]
    assert curve["observed_days"] == 5
    assert curve["inverted_days"] == 0


def test_a_malformed_published_date_is_skipped(direct_vm, direct_deploy):
    contract = direct_deploy(CONTRACT)
    pairs = [("2022-01-03", 20), ("2022-01-04", 25), ("2022-01-05", 30), ("2022-01-06", 35), ("2022-01-07", 40)]
    lines = spread_rows(pairs)
    lines.append("13/45/2022," + ",".join(["1.00"] * 14))
    install(direct_vm, make_csv(lines))
    contract.record(2022, "2022-01-01", "2022-01-31", "10 Yr", "2 Yr")

    curve = json.loads(contract.get_record("1"))["curve"]
    assert curve["observed_days"] == 5


def test_another_tenor_pair_works(direct_vm, direct_deploy):
    contract = direct_deploy(CONTRACT)
    pairs = [("2022-06-0" + str(n), 10) for n in (1, 2, 3, 6, 7)]
    lines = []
    for iso, _ in pairs:
        lines.append(row(as_mdyt(iso), {"30 Yr": 320, "10 Yr": 400}))
    install(direct_vm, make_csv(lines))
    contract.record(2022, "2022-06-01", "2022-06-30", "30 Yr", "10 Yr")

    stored = json.loads(contract.get_record("1"))
    curve = stored["curve"]
    assert curve["long_tenor"] == "30 Yr"
    assert curve["short_tenor"] == "10 Yr"
    assert curve["min_spread_bp"] == -80
    assert curve["observed_days"] == 5
    assert stored["record_key"] == "2022|2022-06-01|2022-06-30|30 Yr|10 Yr"
    assert curve["source"] == "ust:daily_treasury_yield_curve:2022:30 Yr-10 Yr"


def test_two_windows_of_the_same_year_are_two_records(direct_vm, direct_deploy):
    contract = direct_deploy(CONTRACT)
    install(direct_vm)
    contract.record(2022, "2022-01-01", "2022-01-31", "10 Yr", "2 Yr")
    contract.record(2022, "2022-01-01", "2022-01-10", "10 Yr", "2 Yr")

    first = json.loads(contract.get_record("1"))["curve"]
    second = json.loads(contract.get_record("2"))["curve"]
    assert first["observed_days"] == 10
    assert second["observed_days"] == 6
    assert contract.count() == 2


def test_the_same_window_twice_is_rejected(direct_vm, direct_deploy):
    contract, _ = january(direct_vm, direct_deploy)
    with direct_vm.expect_revert("already recorded"):
        contract.record(2022, "2022-01-01", "2022-01-31", "10 Yr", "2 Yr")


def test_an_unknown_tenor_is_rejected(direct_vm, direct_deploy):
    contract = direct_deploy(CONTRACT)
    install(direct_vm)
    with direct_vm.expect_revert("not a published tenor"):
        contract.record(2022, "2022-01-01", "2022-01-31", "11 Yr", "2 Yr")


def test_the_long_tenor_must_be_longer(direct_vm, direct_deploy):
    contract = direct_deploy(CONTRACT)
    install(direct_vm)
    with direct_vm.expect_revert("must be longer"):
        contract.record(2022, "2022-01-01", "2022-01-31", "2 Yr", "10 Yr")


def test_the_same_tenor_twice_is_rejected(direct_vm, direct_deploy):
    contract = direct_deploy(CONTRACT)
    install(direct_vm)
    with direct_vm.expect_revert("must be longer"):
        contract.record(2022, "2022-01-01", "2022-01-31", "10 Yr", "10 Yr")


def test_the_year_must_be_in_range(direct_vm, direct_deploy):
    contract = direct_deploy(CONTRACT)
    install(direct_vm)
    with direct_vm.expect_revert("outside the range"):
        contract.record(1989, "1989-01-01", "1989-01-31", "10 Yr", "2 Yr")
    with direct_vm.expect_revert("outside the range"):
        contract.record(2101, "2101-01-01", "2101-01-31", "10 Yr", "2 Yr")


def test_a_start_day_in_another_year_is_rejected(direct_vm, direct_deploy):
    contract = direct_deploy(CONTRACT)
    install(direct_vm)
    with direct_vm.expect_revert("inside the requested year"):
        contract.record(2022, "2021-12-01", "2022-01-31", "10 Yr", "2 Yr")


def test_a_bad_start_day_is_rejected(direct_vm, direct_deploy):
    contract = direct_deploy(CONTRACT)
    install(direct_vm)
    with direct_vm.expect_revert("start_day must look like"):
        contract.record(2022, "01/01/2022", "2022-01-31", "10 Yr", "2 Yr")


def test_a_bad_end_day_is_rejected(direct_vm, direct_deploy):
    contract = direct_deploy(CONTRACT)
    install(direct_vm)
    with direct_vm.expect_revert("end_day must look like"):
        contract.record(2022, "2022-01-01", "2022-02-30", "10 Yr", "2 Yr")


def test_the_window_must_move_forward(direct_vm, direct_deploy):
    contract = direct_deploy(CONTRACT)
    install(direct_vm)
    with direct_vm.expect_revert("later than start_day"):
        contract.record(2022, "2022-01-31", "2022-01-31", "10 Yr", "2 Yr")


def test_an_end_day_in_another_year_is_rejected(direct_vm, direct_deploy):
    contract = direct_deploy(CONTRACT)
    install(direct_vm)
    with direct_vm.expect_revert("inside the requested year"):
        contract.record(2022, "2022-12-01", "2023-01-31", "10 Yr", "2 Yr")


def test_the_whole_year_is_accepted(direct_vm, direct_deploy):
    contract = direct_deploy(CONTRACT)
    lines = []
    iso = "2022-01-03"
    install(direct_vm)
    contract.record(2022, "2022-01-01", "2022-12-31", "10 Yr", "2 Yr")
    curve = json.loads(contract.get_record("1"))["curve"]
    assert curve["observed_days"] == 10
    assert curve["start_day"] == "2022-01-01"
    assert curve["end_day"] == "2022-12-31"


def test_too_few_observations_is_rejected(direct_vm, direct_deploy):
    contract = direct_deploy(CONTRACT)
    pairs = [("2022-01-03", 10), ("2022-01-04", 20), ("2022-01-05", 30)]
    install(direct_vm, make_csv(spread_rows(pairs)))
    with direct_vm.expect_revert("too few"):
        contract.record(2022, "2022-01-01", "2022-01-31", "10 Yr", "2 Yr")


def test_an_error_status_is_rejected(direct_vm, direct_deploy):
    contract = direct_deploy(CONTRACT)
    install(direct_vm, "not found", status=404)
    with direct_vm.expect_revert("answered by status"):
        contract.record(2022, "2022-01-01", "2022-01-31", "10 Yr", "2 Yr")


def test_a_reply_without_the_tenor_column_is_rejected(direct_vm, direct_deploy):
    contract = direct_deploy(CONTRACT)
    broken = HEADER.replace('"10 Yr"', '"9 Yr"')
    install(direct_vm, broken + "\r\n" + row("01/03/2022", {"10 Yr": 400}) + "\r\n")
    with direct_vm.expect_revert("no column for one of the tenors"):
        contract.record(2022, "2022-01-01", "2022-01-31", "10 Yr", "2 Yr")


def test_a_reply_without_rows_is_rejected(direct_vm, direct_deploy):
    contract = direct_deploy(CONTRACT)
    install(direct_vm, HEADER + "\r\n")
    with direct_vm.expect_revert("no observation rows"):
        contract.record(2022, "2022-01-01", "2022-01-31", "10 Yr", "2 Yr")


def test_a_malformed_rate_is_rejected(direct_vm, direct_deploy):
    contract = direct_deploy(CONTRACT)
    lines = spread_rows(JANUARY)
    lines[2] = tamper(lines[2], "10 Yr", "3.7.0")
    install(direct_vm, make_csv(lines))
    with direct_vm.expect_revert("more than one decimal point"):
        contract.record(2022, "2022-01-01", "2022-01-31", "10 Yr", "2 Yr")


def test_a_rate_with_too_many_decimals_is_rejected(direct_vm, direct_deploy):
    contract = direct_deploy(CONTRACT)
    lines = spread_rows(JANUARY)
    lines[0] = tamper(lines[0], "10 Yr", "4.500000000")
    install(direct_vm, make_csv(lines))
    with direct_vm.expect_revert("unusable fraction"):
        contract.record(2022, "2022-01-01", "2022-01-31", "10 Yr", "2 Yr")


def test_the_views_report_the_stored_order(direct_vm, direct_deploy):
    contract, _ = january(direct_vm, direct_deploy)
    assert contract.count() == 1
    assert contract.get_key(0) == "2022|2022-01-01|2022-01-31|10 Yr|2 Yr"
    assert contract.get_key(1) == ""
    assert contract.get_key(-1) == ""
    assert contract.get_record("2") == "{}"
    assert contract.get_record("first") == "{}"
