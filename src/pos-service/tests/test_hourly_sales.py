"""Hourly sales: the 24 buckets, totals, per-day average and the busiest hour."""
import os

os.environ.setdefault("ENV", "development")

from decimal import Decimal as D

from app.services import reports as r


def test_fills_all_24_hours_and_totals():
    out = r.hourly_buckets([(12, 3, D("900.00")), (13, 5, D("1500.50"))], days=2)
    assert [h["hour"] for h in out["hours"]] == list(range(24))
    assert out["totals"] == {"bills": 8, "gross_total": D("2400.50")}
    assert out["hours"][0] == {"hour": 0, "bills": 0, "gross_total": D(0), "avg_bills_per_day": 0.0, "avg_gross_per_day": D(0)}


def test_per_day_average_and_peak_hour():
    out = r.hourly_buckets([(19, 4, D("2000")), (20, 6, D("3000"))], days=2)
    h20 = out["hours"][20]
    assert (h20["avg_bills_per_day"], h20["avg_gross_per_day"]) == (3.0, D("1500.00"))
    assert out["peak_hour"] == 20 and out["days"] == 2


def test_no_sales_no_peak():
    out = r.hourly_buckets([], days=1)
    assert out["peak_hour"] is None and out["totals"]["bills"] == 0
