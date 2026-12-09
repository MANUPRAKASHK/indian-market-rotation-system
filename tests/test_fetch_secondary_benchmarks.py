from scripts.fetch_secondary_benchmarks import parse_constituents


def test_parse_official_csv_without_effective_date_stays_unknown():
    source = (
        "Company Name,Industry,Symbol,Series,ISIN Code\n"
        "Example Industries Ltd.,Chemicals,EXAMPLE,EQ,INE123A01016\n"
    )
    rows = parse_constituents(
        source, "Nifty Chemicals", "SECTOR",
        "https://www.niftyindices.com/example.csv", "2026-12-09T00:00:00Z"
    )
    assert len(rows) == 1
    row = rows[0]
    assert row["isin"] == "INE123A01016"
    assert row["membership_status"] == "SNAPSHOT_DATE_UNKNOWN"
    assert row["as_of_date"] == ""
    assert row["effective_from"] == ""
    assert row["verification_status"] if "verification_status" in row else True


def test_explicit_as_of_date_is_recorded_but_not_used_as_effective_from():
    source = (
        "Company Name,Industry,Symbol,Series,ISIN Code\n"
        "Example Industries Ltd.,Chemicals,EXAMPLE,EQ,INE123A01016\n"
    )
    row = parse_constituents(
        source, "Nifty Chemicals", "SECTOR",
        "https://www.niftyindices.com/example.csv", "2026-12-09T00:00:00Z",
        "2026-11-30"
    )[0]
    assert row["as_of_date"] == "2026-11-30"
    assert row["membership_status"] == "SNAPSHOT_DATE_RECORDED"
    assert row["effective_from"] == ""


def test_invalid_isin_is_rejected():
    source = (
        "Company Name,Industry,Symbol,Series,ISIN Code\n"
        "Example Industries Ltd.,Chemicals,EXAMPLE,EQ,NOT-AN-ISIN\n"
    )
    try:
        parse_constituents(
            source, "Nifty Chemicals", "SECTOR",
            "https://www.niftyindices.com/example.csv", "2026-12-09T00:00:00Z"
        )
    except ValueError as exc:
        assert "invalid ISIN" in str(exc)
    else:
        raise AssertionError("invalid ISIN must fail validation")
