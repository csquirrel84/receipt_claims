from app import ocr


def test_uk_numeric_date():
    assert ocr.find_dates("Date 03/03/2026 14:02")[0] == "2026-03-03"


def test_ambiguous_date_uk_vs_us():
    assert ocr.find_dates("04/05/2026")[:2] == ["2026-05-04", "2026-04-05"]
    assert ocr.find_dates("04/05/2026", prefer_mdy=True)[:2] == ["2026-04-05", "2026-05-04"]


def test_trip_window_resolves_ambiguity():
    c = ocr.find_dates("04/05/2026")
    assert ocr.pick_date(c, "2026-04-01T07:00", "2026-04-10T19:00") == "2026-04-05"


def test_month_names_and_iso():
    assert ocr.find_dates("3 Mar 2026")[0] == "2026-03-03"
    assert ocr.find_dates("03-MAR-26")[0] == "2026-03-03"
    assert ocr.find_dates("March 3, 2026")[0] == "2026-03-03"
    assert ocr.find_dates("Order 2026-03-03")[0] == "2026-03-03"


def test_no_date_and_garbage():
    assert ocr.find_dates("total 12.50") == []
    assert ocr.find_dates("31/02/2026") == []


def test_apostrophe_year_and_dollar_for_s():
    assert ocr.find_dates("$ep25\u201926 06:54PM")[0] == "2026-09-25"
    assert ocr.find_dates("Sep 25'26")[0] == "2026-09-25"
