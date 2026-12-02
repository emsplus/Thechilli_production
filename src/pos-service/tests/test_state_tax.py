"""Excise on alcohol, INCLUDED in the menu price: an information row on the printed bill; totals and GST are untouched."""
import os

os.environ.setdefault("ENV", "development")

from decimal import Decimal as D
from types import SimpleNamespace as NS

import pytest

gst = pytest.importorskip("app.services.gst")


class _Db:
    def __init__(self, items, rest): self.items, self.rest = items, rest
    def scalars(self, q): return iter(self.items)
    def get(self, model, key): return self.rest


def _bill(lines, mode="gst_engine"): return NS(restaurant_id="r1", lines=lines, tax_mode=mode)
def _line(item_id, total, gross=None, code="none"): return NS(item_id=item_id, line_total=D(total), gross_amount=None if gross is None else D(gross), tax_code=code)


def _cfg(pct=None, label="Excise"):
    c = {"state_code": "08"}
    if pct is not None: c["state_tax_percent"] = pct
    if label != "Excise": c["state_tax_label"] = label
    return c


def test_vat_part_of_an_inclusive_price():
    db = _Db([NS(id="beer", gst_rate_code="state_tax")], NS(gst_config=_cfg("20")))
    rows = gst.state_tax_rows(db, _bill([_line("beer", "600.00"), _line("roll", "120.00")]))
    assert rows == [("Excise 20% incl. on alcohol", D("100.00"))]  # 600 * 20 / 120


def test_uses_the_amount_after_discount_when_the_bill_has_it():
    db = _Db([NS(id="beer", gst_rate_code="state_tax")], NS(gst_config=_cfg("20")))
    assert gst.state_tax_rows(db, _bill([_line("beer", "600.00", "300.00")]))[0][1] == D("50.00")


def test_no_alcohol_dish_no_row():
    db = _Db([], NS(gst_config=_cfg("20")))
    assert gst.state_tax_rows(db, _bill([_line("roll", "120.00")])) == []


def test_rate_not_configured_only_says_it_is_included():
    db = _Db([NS(id="beer", gst_rate_code="state_tax")], NS(gst_config=_cfg()))
    assert gst.state_tax_rows(db, _bill([_line("beer", "600.00")])) == [("Excise included in alcohol price", D("0"))]


def test_label_is_the_restaurants_own():
    db = _Db([NS(id="beer", gst_rate_code="state_tax")], NS(gst_config=_cfg("12.5", "Excise")))
    assert gst.state_tax_rows(db, _bill([_line("beer", "450.00")]))[0] == ("Excise 12.5% incl. on alcohol", D("50.00"))


def test_rate_must_be_between_0_and_100():
    with pytest.raises(ValueError):
        gst.GstConfig.model_validate(_cfg("101"))


def test_no_row_on_a_bill_that_was_not_issued_by_the_gst_engine():
    db = _Db([NS(id="beer", gst_rate_code="state_tax")], NS(gst_config=_cfg("20")))
    assert gst.state_tax_rows(db, _bill([_line("beer", "600.00")], mode="off")) == []


def test_a_bill_made_before_the_dish_was_marked_as_alcohol_shows_no_row():
    """The line was issued with GST (stored tax_code gst_5); marking the dish as alcohol later must not change that old invoice."""
    db = _Db([NS(id="beer", gst_rate_code="state_tax")], NS(gst_config=_cfg("20")))
    assert gst.state_tax_rows(db, _bill([_line("beer", "600.00", code="gst_5")])) == []


def test_only_the_no_tax_alcohol_lines_are_counted():
    db = _Db([NS(id="beer", gst_rate_code="state_tax")], NS(gst_config=_cfg("20")))
    rows = gst.state_tax_rows(db, _bill([_line("beer", "600.00"), _line("beer", "600.00", code="gst_5")]))
    assert rows == [("Excise 20% incl. on alcohol", D("100.00"))]
