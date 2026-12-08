import pytest

from bankledger.amounts import indian, parse_amount, parse_mark, plain
from bankledger.dates import guess_format, parse_date


@pytest.mark.parametrize("text,paise,signed", [
    ("1,23,456.78", 12345678, 12345678),
    ("123456.78", 12345678, 12345678),
    ("(4,500.00)", 450000, -450000),
    ("-12.00", 1200, -1200),
    ("12,500.00 Dr", 1250000, -1250000),
    ("1,23,456.78Cr", 12345678, 12345678),
    ("Rs. 450.00", 45000, 45000),
    ("₹ 1,000.50", 100050, 100050),
])
def test_amounts(text, paise, signed):
    a = parse_amount(text)
    assert a.paise == paise and a.signed == signed


@pytest.mark.parametrize("text", ["000123", "12.5", "(1.00", "1,000.00)", "N372724777", "31/10/2026", "", "Dr"])
def test_not_amounts(text):
    assert parse_amount(text) is None


def test_marks_and_formats():
    assert parse_mark("Dr") == "dr" and parse_mark("(CR)") == "cr" and parse_mark("Draft") == ""
    assert indian(12345678) == "1,23,456.78"
    assert indian(123456789012) == "1,23,45,67,890.12"
    assert indian(-5) == "-0.05" and indian(None, "x") == "x"
    assert plain(-12345) == "-123.45"


def test_dates():
    assert guess_format(["05 Oct 2026", "06 Oct 2026", "x"]) == ("%d %b %Y", 2)
    assert guess_format(["05/10/2026", "13/10/2026"])[0] == "%d/%m/%Y"   # day first
    assert str(parse_date("05-10-26", "%d-%m-%y")) == "2026-10-05"
    assert str(parse_date("05 - Sept - 2026", "%d-%b-%Y")) == "2026-09-05"
    assert parse_date("31/02/2026", "%d/%m/%Y") is None
