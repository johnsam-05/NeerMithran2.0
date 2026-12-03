from datetime import date

from neermithran.history import download_window, parse_archive


def test_parse_archive_renames_and_skips_unfilled_days():
    payload = {
        "daily": {
            "time": ["2026-11-01", "2026-11-02"],
            "temperature_2m_max": [31.0, 30.0],
            "precipitation_sum": [2.5, None],
            "et0_fao_evapotranspiration": [4.1, None],
            "relative_humidity_2m_mean": [78, 80],
        }
    }
    days = parse_archive(payload)
    assert len(days) == 1
    assert days[0]["date"] == "2026-11-01"
    assert days[0]["temp_max"] == 31.0
    assert days[0]["rain_mm"] == 2.5
    assert days[0]["humidity_mean"] == 78
    assert days[0]["temp_min"] is None


def test_download_window_full_then_top_up():
    start, end = download_window(None, date(2026, 12, 4), years=6)
    assert end == date(2026, 11, 29)
    assert start == date(2020, 11, 30)
    assert download_window("2026-11-20", date(2026, 12, 4)) == (date(2026, 11, 21), date(2026, 11, 29))
    assert download_window("2026-11-29", date(2026, 12, 4)) is None
