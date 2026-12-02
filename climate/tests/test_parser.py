import pytest

from climate.services.parser import ParseError, parse_metoffice_text, parse_value


def values(parsed):
    return {(r["year"], r["period"]): r["value"] for r in parsed.records}


def test_reads_header_metadata(sample_text):
    parsed = parse_metoffice_text(sample_text)
    assert parsed.last_updated == "01-Dec-2026 12:20"
    assert parsed.columns[:3] == ["year", "jan", "feb"]
    assert parsed.years == [1884, 1885, 2025, 2026]
    assert len(parsed.records) == 4 * 17


def test_complete_rows(sample_text):
    v = values(parse_metoffice_text(sample_text))
    assert v[(1884, "jan")] == 7.3
    assert v[(1885, "ann")] == 11.04
    assert v[(2025, "sum")] == 20.66


def test_dashes_mean_missing(sample_text):
    v = values(parse_metoffice_text(sample_text))
    assert v[(1884, "win")] is None


def test_partial_year_keeps_columns_aligned(sample_text):
    """The current year has blank cells; values must not shift columns."""
    v = values(parse_metoffice_text(sample_text))
    assert v[(2026, "nov")] == 8.5
    assert v[(2026, "dec")] is None
    assert v[(2026, "win")] == 7.43
    assert v[(2026, "aut")] == 13.72
    assert v[(2026, "ann")] is None


def test_header_found_regardless_of_description_length(sample_text):
    shorter = "\n".join(sample_text.splitlines()[3:])
    assert parse_metoffice_text(shorter).years == [1884, 1885, 2025, 2026]


def test_tab_separated_rows():
    text = "Title\nyear\tjan\tfeb\n2000\t1.5\t---\n"
    v = values(parse_metoffice_text(text))
    assert v[(2000, "jan")] == 1.5 and v[(2000, "feb")] is None


@pytest.mark.parametrize("text", ["", "no header here\n1 2 3", "year jan\n"])
def test_rejects_bad_files(text):
    with pytest.raises(ParseError):
        parse_metoffice_text(text)


def test_parse_value():
    assert parse_value(" 12.5 ") == 12.5
    assert parse_value("---") is None
    assert parse_value("") is None
    with pytest.raises(ValueError):
        parse_value("abc")
